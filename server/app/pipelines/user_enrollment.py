import json
import shutil
import time
import logging
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from torch.utils.data import Dataset, DataLoader
    from torch.optim import AdamW
    _TORCH_AVAILABLE = True
except ImportError:  # pragma: no cover - allows lightweight unit testing without torch
    torch = None  # type: ignore
    nn = None  # type: ignore
    F = None  # type: ignore
    DataLoader = None  # type: ignore
    AdamW = None  # type: ignore
    _TORCH_AVAILABLE = False

    class Dataset:  # type: ignore
        pass

from app.pipelines.preprocess import (
    TARGET_FRAMES,
    LANDMARKS_DIM_201,
    N_UPPER_BODY_POSE,
    N_HAND_LANDMARKS,
    LEFT_SHOULDER_IDX,
    RIGHT_SHOULDER_IDX,
    LEFT_WRIST_IDX,
    RIGHT_WRIST_IDX,
    preprocess_window,
)

from app.utils.path_safety import (
    matches_user_artifact_name as _matches_user_artifact_name,
    resolve_within as _resolve_within,
    safe_path_segment as _safe_path_segment,
)

logger = logging.getLogger(__name__)


@dataclass
class EnrollmentConfig:
    # Paths
    base_model_dir  : str = 'app/models'
    user_model_dir  : str = 'app/models/users'
    user_profile_dir: str = 'app/user_profiles'

    # Calibration
    min_calibration_frames: int   = 30   # tối thiểu frames để calibrate
    calibration_fps       : float = 30.0

    # Fine-tune
    finetune_epochs       : int   = 50
    finetune_lr           : float = 1e-3
    finetune_batch_size   : int   = 8
    min_samples_per_word  : int   = 2    # tối thiểu 2 lần ký mỗi từ

    # Sample collection
    sample_words          : List[str] = None  # None = dùng list mặc định

    def __post_init__(self):
        Path(self.user_model_dir).mkdir(parents=True, exist_ok=True)
        Path(self.user_profile_dir).mkdir(parents=True, exist_ok=True)

        if self.sample_words is None:
            # 10 từ mẫu phổ biến trong VSL (đã verify trong label_map)
            self.sample_words = [
                'chào', 'chàomừng', 'xinlỗi', 'bạn', 'giúpđỡ',
                'cha', 'ănuống', 'bạntrai', 'bạngái', 'chamẹ'
            ]


@dataclass
class UserProfile:
    user_id             : str
    region              : str           # 'all' | 'bac' | 'nam' | 'trung'

    # Body measurements (từ calibration)
    shoulder_width_mean : float = 0.0
    shoulder_width_std  : float = 0.0
    arm_length_mean     : float = 0.0   # wrist-to-shoulder distance

    # Status
    is_calibrated       : bool  = False
    is_finetuned        : bool  = False
    calibrated_at       : str   = ''
    finetuned_at        : str   = ''
    finetune_accuracy   : float = 0.0

    # Model path
    model_path          : str   = ''    # path tới model đã fine-tune

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict) -> 'UserProfile':
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def resolve_checkpoint_target_frames(config: Optional[Dict]) -> int:
    """Read target_frames from a checkpoint config dict, defaulting to unified TARGET_FRAMES (60)."""
    if not isinstance(config, dict):
        return TARGET_FRAMES
    for key in ('target_frames', 'max_frames', 'seq_len', 'window_size'):
        val = config.get(key)
        if isinstance(val, (int, float)) and int(val) > 0:
            return int(val)
    return TARGET_FRAMES


# ══════════════════════════════════════════════════════════════════════════════
# Body Calibrator
# ══════════════════════════════════════════════════════════════════════════════

class BodyCalibrator:
    """
    Đo các thông số body từ ~30s video.
    User chỉ cần đứng tự nhiên trước camera.
    """

    N_UPPER_BODY_POSE  = N_UPPER_BODY_POSE
    N_HAND_LANDMARKS   = N_HAND_LANDMARKS
    LEFT_SHOULDER_IDX  = LEFT_SHOULDER_IDX
    RIGHT_SHOULDER_IDX = RIGHT_SHOULDER_IDX
    LEFT_WRIST_IDX     = LEFT_WRIST_IDX
    RIGHT_WRIST_IDX    = RIGHT_WRIST_IDX

    def __init__(self):
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.holistic = mp.solutions.holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,
                smooth_landmarks         = True,
                min_detection_confidence = 0.5,
                min_tracking_confidence  = 0.5,
            )
            self.available = True
        except Exception:
            self.holistic = None
            self.available = False
            logger.warning("MediaPipe not available")

    def calibrate_from_frames(self, frames_bgr: List[np.ndarray]) -> Dict:
        """
        Args:
            frames_bgr: list of frames từ webcam (~30s = ~900 frames @ 30fps)

        Returns:
            measurements dict với shoulder_width_mean, arm_length_mean, ...
        """
        if not self.available:
            raise RuntimeError("MediaPipe không available")

        import cv2

        shoulder_widths = []
        arm_lengths_l   = []
        arm_lengths_r   = []
        valid_frames    = 0

        logger.info(f"📐 Calibrating từ {len(frames_bgr)} frames...")

        for frame in frames_bgr:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results   = self.holistic.process(frame_rgb)

            if not results.pose_landmarks:
                continue

            lms = results.pose_landmarks.landmark

            ls = np.array([lms[self.LEFT_SHOULDER_IDX].x,
                           lms[self.LEFT_SHOULDER_IDX].y,
                           lms[self.LEFT_SHOULDER_IDX].z])
            rs = np.array([lms[self.RIGHT_SHOULDER_IDX].x,
                           lms[self.RIGHT_SHOULDER_IDX].y,
                           lms[self.RIGHT_SHOULDER_IDX].z])
            lw = np.array([lms[self.LEFT_WRIST_IDX].x,
                           lms[self.LEFT_WRIST_IDX].y,
                           lms[self.LEFT_WRIST_IDX].z])
            rw = np.array([lms[self.RIGHT_WRIST_IDX].x,
                           lms[self.RIGHT_WRIST_IDX].y,
                           lms[self.RIGHT_WRIST_IDX].z])

            sw = np.linalg.norm(ls - rs)
            if sw < 1e-6:
                continue

            shoulder_widths.append(sw)
            arm_lengths_l.append(np.linalg.norm(ls - lw))
            arm_lengths_r.append(np.linalg.norm(rs - rw))
            valid_frames += 1

        if valid_frames < 10:
            raise ValueError(
                f"Chỉ detect được {valid_frames} frames. "
                f"Cần ít nhất 10 frames. Đứng gần camera hơn!"
            )

        measurements = {
            'shoulder_width_mean': float(np.mean(shoulder_widths)),
            'shoulder_width_std' : float(np.std(shoulder_widths)),
            'arm_length_mean'    : float(np.mean(arm_lengths_l + arm_lengths_r)),
            'valid_frames'       : valid_frames,
            'total_frames'       : len(frames_bgr),
        }

        logger.info("✅ Calibration xong:")
        logger.info(f"   shoulder_width = {measurements['shoulder_width_mean']:.4f} "
                    f"± {measurements['shoulder_width_std']:.4f}")
        logger.info(f"   arm_length     = {measurements['arm_length_mean']:.4f}")
        logger.info(f"   valid frames   = {valid_frames}/{len(frames_bgr)}")

        return measurements

    def close(self):
        if self.available and self.holistic is not None:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Sample Collector
# ══════════════════════════════════════════════════════════════════════════════

class SampleCollector:
    """
    Thu thập sequences từ user ký từng từ mẫu.
    Sử dụng unified preprocessing (`app.pipelines.preprocess`, TARGET_FRAMES = 60).
    """

    TARGET_FRAMES = TARGET_FRAMES

    def __init__(self, user_profile: UserProfile):
        self.user_profile = user_profile
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.holistic = mp.solutions.holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,
                smooth_landmarks         = True,
                min_detection_confidence = 0.5,
                min_tracking_confidence  = 0.5,
            )
            self.available = True
        except Exception:
            self.holistic = None
            self.available = False

    def extract_sequence_from_frames(
        self,
        frames_bgr: List[np.ndarray],
        target_frames: Optional[int] = None,
    ) -> Optional[np.ndarray]:
        """
        Extract raw landmarks and run unified preprocessing.
        Returns `(target_frames, 201)` float32 array (default `(60, 201)`).
        """
        if not self.available:
            return None

        import cv2

        raw_sequence = []

        for frame in frames_bgr:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results   = self.holistic.process(frame_rgb)

            if not results.pose_landmarks:
                continue

            pose  = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
            left  = np.zeros((N_HAND_LANDMARKS,  3), dtype=np.float32)
            right = np.zeros((N_HAND_LANDMARKS,  3), dtype=np.float32)

            for i in range(N_UPPER_BODY_POSE):
                if i < len(results.pose_landmarks.landmark):
                    lm = results.pose_landmarks.landmark[i]
                    pose[i] = [lm.x, lm.y, lm.z]

            if results.left_hand_landmarks:
                left = np.array(
                    [[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark],
                    dtype=np.float32,
                )
            if results.right_hand_landmarks:
                right = np.array(
                    [[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark],
                    dtype=np.float32,
                )

            frame_data = np.concatenate([pose, left, right], axis=0)  # (67, 3)
            raw_sequence.append(frame_data.flatten())

        if len(raw_sequence) < 5:
            return None

        raw_arr = np.asarray(raw_sequence, dtype=np.float32)
        t_frames = int(target_frames) if target_frames is not None else self.TARGET_FRAMES
        return preprocess_window(raw_arr, target_frames=t_frames)

    def close(self):
        if self.available and self.holistic is not None:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Fine-tune Dataset
# ══════════════════════════════════════════════════════════════════════════════

class FineTuneDataset(Dataset):
    """
    Dataset nhỏ từ các samples user ký.
    word_samples: {'bạn': [seq1, seq2, ...], 'tôi': [...], ...}
    label_map: word → class_id (từ model checkpoint)
    Validates each sequence against `(target_frames, input_dim)` from checkpoint config.
    """

    def __init__(
        self,
        word_samples: Dict[str, List[np.ndarray]],
        label_map: Dict[str, int],
        bg_class_id: int,
        target_frames: int = TARGET_FRAMES,
        input_dim: int = LANDMARKS_DIM_201,
    ):
        self.target_frames = int(target_frames)
        self.input_dim = int(input_dim)
        self.bg_class_id = bg_class_id
        self.samples = []
        skipped_words = 0
        skipped_shapes = 0

        expected_shape = (self.target_frames, self.input_dim)

        for word, seqs in word_samples.items():
            class_id = label_map.get(word)
            if class_id is None:
                logger.warning(f"  ⚠️  '{word}' không có trong label_map, bỏ qua")
                skipped_words += 1
                continue
            for seq in seqs:
                if seq is None:
                    skipped_shapes += 1
                    continue
                arr = np.asarray(seq, dtype=np.float32)
                if arr.shape == expected_shape:
                    self.samples.append((arr, class_id))
                else:
                    logger.warning(
                        f"  ⚠️  Sample '{word}' has shape {arr.shape}, expected {expected_shape}; skipped"
                    )
                    skipped_shapes += 1

        logger.info(
            f"  FineTuneDataset: {len(self.samples)} samples "
            f"(expected={expected_shape}, {skipped_words} words skipped, {skipped_shapes} bad shapes)"
        )

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        seq, label = self.samples[idx]
        if _TORCH_AVAILABLE and torch is not None:
            return torch.from_numpy(seq), torch.tensor(label, dtype=torch.long)
        return seq, label


# ══════════════════════════════════════════════════════════════════════════════
# Fine-tuner
# ══════════════════════════════════════════════════════════════════════════════

class ModelFineTuner:
    """
    Fine-tune model vùng theo samples của user.
    Chỉ fine-tune classifier head để tránh catastrophic forgetting.
    """

    def __init__(self, cfg: EnrollmentConfig):
        self.cfg    = cfg
        self.device = (
            torch.device('cuda' if torch.cuda.is_available() else 'cpu')
            if _TORCH_AVAILABLE and torch is not None
            else 'cpu'
        )

    def finetune(self, user_profile: UserProfile,
                 word_samples: Dict[str, List[np.ndarray]]) -> str:
        """
        Fine-tune model và lưu model riêng cho user.
        Reads `target_frames` and `input_dim` from the loaded checkpoint config.
        """
        if not _TORCH_AVAILABLE or torch is None:
            raise RuntimeError("PyTorch is required for model fine-tuning")

        region = user_profile.region

        base_model_path = (Path(self.cfg.base_model_dir) /
                           f'vsl_bilstm_{region}_best.pth')
        if not base_model_path.exists():
            raise FileNotFoundError(
                f"Model gốc không thấy: {base_model_path}\n"
                f"Train model v3 trước!"
            )

        ckpt      = torch.load(base_model_path, map_location=self.device, weights_only=False)
        label_map = ckpt['label_map']
        bg_id     = ckpt.get('background_class_id', len(label_map) - 1)
        config    = ckpt.get('config', {})

        target_frames = resolve_checkpoint_target_frames(config)
        input_dim     = int(config.get('input_dim', LANDMARKS_DIM_201))

        from app.pipelines.inference import VSLBiLSTM
        model = VSLBiLSTM(
            input_dim     = input_dim,
            hidden_dim    = config.get('hidden_dim',    256),
            num_layers    = config.get('num_layers',    3),
            num_classes   = config.get('num_classes',   len(label_map)),
            dropout       = config.get('dropout',       0.3),
            attention_dim = config.get('attention_dim', 128),
        )
        model.load_state_dict(ckpt['model_state'])
        model.to(self.device)

        # Freeze LSTM, chỉ fine-tune classifier head
        for name, param in model.named_parameters():
            if 'classifier' in name:
                param.requires_grad = True
            else:
                param.requires_grad = False

        trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
        logger.info(
            f"  Fine-tune: {trainable:,} trainable params (classifier only) | "
            f"target_frames={target_frames} input_dim={input_dim}"
        )

        dataset = FineTuneDataset(
            word_samples,
            label_map,
            bg_id,
            target_frames=target_frames,
            input_dim=input_dim,
        )
        if len(dataset) == 0:
            raise ValueError(
                f"Không có samples hợp lệ để fine-tune (cần shape ({target_frames}, {input_dim}))!"
            )

        loader = DataLoader(
            dataset,
            batch_size = min(self.cfg.finetune_batch_size, len(dataset)),
            shuffle    = True,
            drop_last  = False,
        )

        optimizer = AdamW(
            filter(lambda p: p.requires_grad, model.parameters()),
            lr           = self.cfg.finetune_lr,
            weight_decay = 1e-4,
        )

        logger.info(f"  Fine-tuning {self.cfg.finetune_epochs} epochs...")
        model.train()

        best_acc    = -1.0
        best_state  = {k: v.clone() for k, v in model.state_dict().items()}

        for epoch in range(1, self.cfg.finetune_epochs + 1):
            total_loss = 0.0
            correct    = 0
            total      = 0

            for seqs, labels in loader:
                seqs   = seqs.to(self.device)
                labels = labels.to(self.device)

                optimizer.zero_grad()
                logits, _ = model(seqs)
                loss      = F.cross_entropy(logits, labels)
                loss.backward()
                optimizer.step()

                total_loss += loss.item()
                correct    += (logits.argmax(dim=-1) == labels).sum().item()
                total      += labels.size(0)

            acc = correct / total if total > 0 else 0.0
            logger.info(f"    Epoch {epoch:2d}/{self.cfg.finetune_epochs} | "
                        f"Loss {total_loss/len(loader):.4f} | Acc {acc:.4f}")

            if acc > best_acc:
                best_acc   = acc
                best_state = {k: v.clone() for k, v in model.state_dict().items()}

        user_model_path = (Path(self.cfg.user_model_dir) /
                           f'vsl_bilstm_{region}_{user_profile.user_id}.pth')

        updated_config = dict(config)
        updated_config['target_frames'] = target_frames
        updated_config['input_dim'] = input_dim

        torch.save({
            'epoch'              : self.cfg.finetune_epochs,
            'model_state'        : best_state,
            'label_map'          : label_map,
            'background_class_id': bg_id,
            'config'             : updated_config,
            'region'             : region,
            'user_id'            : user_profile.user_id,
            'finetune_accuracy'  : best_acc,
            'user_profile'       : user_profile.to_dict(),
        }, user_model_path)

        user_profile.finetune_accuracy = float(best_acc)
        logger.info(f"  ✅ Saved user model: {user_model_path}")
        logger.info(f"     Fine-tune accuracy: {best_acc:.4f}")

        return str(user_model_path)


# ══════════════════════════════════════════════════════════════════════════════
# User Enrollment Manager
# ══════════════════════════════════════════════════════════════════════════════

class UserEnrollmentManager:
    """
    High-level manager cho toàn bộ enrollment flow.
    """

    def __init__(self, cfg: EnrollmentConfig = None):
        self.cfg        = cfg or EnrollmentConfig()
        self.calibrator = BodyCalibrator()
        self.finetuner  = ModelFineTuner(self.cfg)

    def get_target_frames_for_region(self, region: str) -> int:
        """Inspect base checkpoint config to determine target_frames (default 60)."""
        base_model_path = Path(self.cfg.base_model_dir) / f'vsl_bilstm_{region}_best.pth'
        if _TORCH_AVAILABLE and torch is not None and base_model_path.exists():
            try:
                ckpt = torch.load(base_model_path, map_location='cpu', weights_only=False)
                return resolve_checkpoint_target_frames(ckpt.get('config', {}))
            except Exception:
                pass
        return TARGET_FRAMES

    def calibrate(self, user_id: str, region: str,
                  frames_bgr: List[np.ndarray]) -> UserProfile:
        """Step 1: Calibrate body measurements từ ~30s video."""
        logger.info(f"\n📐 Calibrating user: {user_id} | region: {region}")

        if len(frames_bgr) < self.cfg.min_calibration_frames:
            raise ValueError(
                f"Cần ít nhất {self.cfg.min_calibration_frames} frames. "
                f"Got {len(frames_bgr)}."
            )

        measurements = self.calibrator.calibrate_from_frames(frames_bgr)

        profile = UserProfile(
            user_id              = user_id,
            region               = region,
            shoulder_width_mean  = measurements['shoulder_width_mean'],
            shoulder_width_std   = measurements['shoulder_width_std'],
            arm_length_mean      = measurements['arm_length_mean'],
            is_calibrated        = True,
            calibrated_at        = time.strftime('%Y-%m-%d %H:%M:%S'),
        )

        self._save_profile(profile)
        return profile

    def finetune(self, user_id: str,
                 word_frames: Dict[str, List[List[np.ndarray]]]) -> str:
        """Step 2: Fine-tune từ samples user ký."""
        profile = self._load_profile(user_id)
        if not profile.is_calibrated:
            raise ValueError("User chưa calibrate. Chạy calibrate() trước!")

        logger.info(f"\n🎯 Fine-tuning user: {user_id} | region: {profile.region}")

        target_frames = self.get_target_frames_for_region(profile.region)
        collector    = SampleCollector(profile)
        word_samples = {}

        try:
            for word, all_attempts in word_frames.items():
                sequences = []
                for attempt_frames in all_attempts:
                    seq = collector.extract_sequence_from_frames(
                        attempt_frames,
                        target_frames=target_frames,
                    )
                    if seq is not None:
                        sequences.append(seq)

                if len(sequences) >= self.cfg.min_samples_per_word:
                    word_samples[word] = sequences
                    logger.info(f"  '{word}': {len(sequences)} sequences")
                else:
                    logger.warning(f"  '{word}': chỉ có {len(sequences)} sequences "
                                   f"(cần {self.cfg.min_samples_per_word}), bỏ qua")
        finally:
            collector.close()

        if not word_samples:
            raise ValueError("Không đủ samples hợp lệ để fine-tune!")

        model_path = self.finetuner.finetune(profile, word_samples)

        profile.is_finetuned  = True
        profile.finetuned_at  = time.strftime('%Y-%m-%d %H:%M:%S')
        profile.model_path    = model_path
        self._save_profile(profile)

        return model_path

    def create_engine(self, user_id: str):
        """Tạo VSLInferenceEngine với model và profile của user."""
        from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

        profile = self._load_profile(user_id)
        model_path = profile.model_path if profile.is_finetuned else None

        cfg    = InferenceConfig(
            region     = profile.region,
            model_path = model_path,
        )
        engine = VSLInferenceEngine(cfg)
        engine.load()

        if profile.is_calibrated:
            engine.set_user_profile({
                'shoulder_width_mean': profile.shoulder_width_mean,
                'region'             : profile.region,
                'user_id'            : user_id,
            })

        return engine

    def get_profile(self, user_id: str) -> Optional[UserProfile]:
        """Lấy profile của user (None nếu chưa enroll)."""
        try:
            return self._load_profile(user_id)
        except FileNotFoundError:
            return None

    def save_profile(self, user_id: str, profile: UserProfile):
        """Public wrapper để lưu profile (dùng trong endpoints)."""
        profile.user_id = user_id
        self._save_profile(profile)

    def delete_profile(self, user_id: str) -> Dict[str, int]:
        """
        Purge all local enrollment profiles, samples, and personalized user models
        matching `user_id` (used by reset and Apple/Google Play account deletion).
        """
        safe_uid = _safe_path_segment(user_id, 'user_id')
        deleted_profiles = 0
        deleted_models = 0

        profile_dir = Path(self.cfg.user_profile_dir)
        if profile_dir.exists():
            # Delete ONLY exact `<safe_uid>.json` and `<safe_uid>/` (never prefix-match other users)
            profile_file = _resolve_within(profile_dir, f'{safe_uid}.json')
            if profile_file.is_file():
                profile_file.unlink(missing_ok=True)
                deleted_profiles += 1

            user_dir = _resolve_within(profile_dir, safe_uid)
            if user_dir.is_dir():
                shutil.rmtree(user_dir, ignore_errors=True)
                deleted_profiles += 1

        model_dir = Path(self.cfg.user_model_dir)
        if model_dir.exists():
            # Match exact `<safe_uid>.<ext>` or `<safe_uid>_<suffix>` boundary (never `user_1` matching `user_10`)
            for entry in list(model_dir.iterdir()):
                if not _matches_user_artifact_name(entry.name, safe_uid):
                    continue
                if entry.is_file():
                    entry.unlink(missing_ok=True)
                    deleted_models += 1
                elif entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                    deleted_models += 1

        logger.info(
            f"  🗑️  Deleted profile + models for {safe_uid} "
            f"(profiles={deleted_profiles}, models={deleted_models})"
        )
        return {'deleted_profiles': deleted_profiles, 'deleted_models': deleted_models}

    def save_sample(self, user_id: str, word: str, landmarks_seq: list):
        """Lưu 1 sample landmarks cho 1 từ vào disk."""
        safe_uid = _safe_path_segment(user_id, 'user_id')
        safe_word = _safe_path_segment(word, 'word')
        samples_dir = _resolve_within(Path(self.cfg.user_profile_dir), safe_uid, 'samples')
        samples_dir.mkdir(parents=True, exist_ok=True)
        word_dir = _resolve_within(samples_dir, safe_word)
        word_dir.mkdir(exist_ok=True)
        existing = list(word_dir.glob('*.json'))
        idx = len(existing)
        sample_path = word_dir / f'attempt_{idx}.json'
        with open(sample_path, 'w', encoding='utf-8') as f:
            json.dump(landmarks_seq, f)
        logger.info(f"  💾 Saved sample {safe_word}/attempt_{idx} for {safe_uid}")

    def get_collected_samples(self, user_id: str) -> List[tuple]:
        """Trả về list (word, attempt_path) của tất cả samples đã collect."""
        safe_uid = _safe_path_segment(user_id, 'user_id')
        samples_dir = _resolve_within(Path(self.cfg.user_profile_dir), safe_uid, 'samples')
        if not samples_dir.exists():
            return []
        results = []
        for word_dir in samples_dir.iterdir():
            if word_dir.is_dir():
                for f in word_dir.glob('*.json'):
                    results.append((word_dir.name, f))
        return results

    def _save_profile(self, profile: UserProfile):
        safe_uid = _safe_path_segment(profile.user_id, 'user_id')
        path = _resolve_within(Path(self.cfg.user_profile_dir), f'{safe_uid}.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(profile.to_dict(), f, ensure_ascii=False, indent=2)
        logger.info(f"  💾 Saved profile: {path}")

    def _load_profile(self, user_id: str) -> UserProfile:
        safe_uid = _safe_path_segment(user_id, 'user_id')
        path = _resolve_within(Path(self.cfg.user_profile_dir), f'{safe_uid}.json')
        if not path.exists():
            raise FileNotFoundError(f"Profile không thấy: {path}")
        with open(path, encoding='utf-8') as f:
            return UserProfile.from_dict(json.load(f))

    def list_enrolled_users(self) -> List[str]:
        """Danh sách user đã enroll."""
        return [p.stem for p in
                Path(self.cfg.user_profile_dir).glob('*.json')]
