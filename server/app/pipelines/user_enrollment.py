import json
import time
import logging
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
from torch.optim import AdamW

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
    finetune_epochs       : int   = 50   # tăng từ 10 vì dataset rất nhỏ
    finetune_lr           : float = 1e-3  # tăng từ 1e-4 vì chỉ fine-tune classifier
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
    region              : str           # 'bac' | 'nam' | 'trung'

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


# ══════════════════════════════════════════════════════════════════════════════
# Body Calibrator
# ══════════════════════════════════════════════════════════════════════════════

class BodyCalibrator:
    """
    Đo các thông số body từ ~30s video.
    User chỉ cần đứng tự nhiên trước camera.
    """

    N_UPPER_BODY_POSE  = 25
    N_HAND_LANDMARKS   = 21
    LEFT_SHOULDER_IDX  = 11
    RIGHT_SHOULDER_IDX = 12
    LEFT_WRIST_IDX     = 15
    RIGHT_WRIST_IDX    = 16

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
        except ImportError:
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

            # Lấy tọa độ các điểm quan trọng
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

        logger.info(f"✅ Calibration xong:")
        logger.info(f"   shoulder_width = {measurements['shoulder_width_mean']:.4f} "
                    f"± {measurements['shoulder_width_std']:.4f}")
        logger.info(f"   arm_length     = {measurements['arm_length_mean']:.4f}")
        logger.info(f"   valid frames   = {valid_frames}/{len(frames_bgr)}")

        return measurements

    def close(self):
        if self.available:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Sample Collector
# ══════════════════════════════════════════════════════════════════════════════

class SampleCollector:
    """
    Thu thập sequences từ user ký từng từ mẫu.
    Dùng sign-triggered recording: bắt đầu ghi khi phát hiện tay chuyển động.
    """

    TARGET_FRAMES = 120   # PHẢI match training pipeline (data_processer.py TARGET_FRAMES=120)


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
                min_detection_confidence = 0.5,     # ← PHẢI match training
                min_tracking_confidence  = 0.5,     # ← PHẢI match training
            )
            self.available = True
        except ImportError:
            self.available = False

    def extract_sequence_from_frames(
        self, frames_bgr: List[np.ndarray]
    ) -> Optional[np.ndarray]:
        """
        Extract và normalize sequence từ list frames.
        Trả về (TARGET_FRAMES, 201) numpy array.
        """
        if not self.available:
            return None

        import cv2
        from scipy.interpolate import interp1d

        N_UPPER = 25
        N_HAND  = 21
        LS_IDX  = 11
        RS_IDX  = 12

        raw_sequence = []

        for frame in frames_bgr:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results   = self.holistic.process(frame_rgb)

            if not results.pose_landmarks:
                continue

            # Extract keypoints
            pose  = np.zeros((N_UPPER, 3), dtype=np.float32)
            left  = np.zeros((N_HAND,  3), dtype=np.float32)
            right = np.zeros((N_HAND,  3), dtype=np.float32)

            for i in range(N_UPPER):
                lm = results.pose_landmarks.landmark[i]
                pose[i] = [lm.x, lm.y, lm.z]

            if results.left_hand_landmarks:
                left = np.array([[lm.x, lm.y, lm.z]
                                 for lm in results.left_hand_landmarks.landmark])
            if results.right_hand_landmarks:
                right = np.array([[lm.x, lm.y, lm.z]
                                  for lm in results.right_hand_landmarks.landmark])

            frame_data = np.concatenate([pose, left, right], axis=0)  # (67, 3)

            # Normalize per-frame: center về vai, chia shoulder_width của FRAME ĐÓ
            # PHẢI giống hệt normalize_landmarks() trong kaggle_train.py
            ls     = frame_data[LS_IDX, :3]
            rs     = frame_data[RS_IDX, :3]
            center = (ls + rs) / 2.0
            sw     = np.linalg.norm(ls - rs)
            if sw < 1e-6:
                sw = 1.0

            frame_data = (frame_data - center) / sw
            raw_sequence.append(frame_data.flatten())

        if len(raw_sequence) < 5:
            return None

        sequence = np.array(raw_sequence, dtype=np.float32)

        # Interpolate về TARGET_FRAMES bằng linear (match data_processer.py)
        if len(sequence) != self.TARGET_FRAMES:
            x_old = np.linspace(0, 1, len(sequence))
            x_new = np.linspace(0, 1, self.TARGET_FRAMES)
            f     = interp1d(x_old, sequence, axis=0, kind='linear')
            sequence = f(x_new).astype(np.float32)

        return sequence  # (120, 201)

    def close(self):
        if self.available:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Fine-tune Dataset
# ══════════════════════════════════════════════════════════════════════════════

class FineTuneDataset(Dataset):
    """
    Dataset nhỏ từ các samples user ký.
    word_samples: {'bạn': [seq1, seq2, ...], 'tôi': [...], ...}
    label_map: word → class_id (từ model checkpoint)
    """

    def __init__(self, word_samples: Dict[str, List[np.ndarray]],
                 label_map: Dict[str, int], bg_class_id: int):
        self.samples = []
        skipped = 0

        for word, seqs in word_samples.items():
            class_id = label_map.get(word)
            if class_id is None:
                logger.warning(f"  ⚠️  '{word}' không có trong label_map, bỏ qua")
                skipped += 1
                continue
            for seq in seqs:
                if seq is not None and seq.shape == (60, 201):
                    self.samples.append((seq, class_id))

        logger.info(f"  FineTuneDataset: {len(self.samples)} samples "
                    f"({skipped} words skipped)")

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        seq, label = self.samples[idx]
        return torch.from_numpy(seq), torch.tensor(label, dtype=torch.long)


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
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    def finetune(self, user_profile: UserProfile,
                 word_samples: Dict[str, List[np.ndarray]]) -> str:
        """
        Fine-tune model và lưu model riêng cho user.

        Args:
            user_profile: UserProfile đã calibrated
            word_samples: {'bạn': [seq1, seq2], 'tôi': [seq1], ...}

        Returns:
            path tới model đã fine-tune
        """
        region = user_profile.region

        # Load base model
        base_model_path = (Path(self.cfg.base_model_dir) /
                          f'vsl_bilstm_{region}_best.pth')
        if not base_model_path.exists():
            raise FileNotFoundError(
                f"Model gốc không thấy: {base_model_path}\n"
                f"Train model v3 trước!"
            )

        ckpt      = torch.load(base_model_path, map_location=self.device)
        label_map = ckpt['label_map']
        bg_id     = ckpt.get('background_class_id', len(label_map) - 1)
        config    = ckpt.get('config', {})

        # Import model class
        from app.pipelines.inference import VSLBiLSTM
        model = VSLBiLSTM(
            input_dim     = config.get('input_dim',     201),
            hidden_dim    = config.get('hidden_dim',    256),
            num_layers    = config.get('num_layers',    3),
            num_classes   = config.get('num_classes',   len(label_map)),
            dropout       = config.get('dropout',       0.3),
            attention_dim = config.get('attention_dim', 128),
        )
        model.load_state_dict(ckpt['model_state'])
        model.to(self.device)

        # ── Freeze LSTM, chỉ fine-tune classifier head ────────────────────────
        # Tránh catastrophic forgetting với dataset nhỏ
        for name, param in model.named_parameters():
            if 'classifier' in name:
                param.requires_grad = True   # fine-tune
            else:
                param.requires_grad = False  # freeze

        trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
        logger.info(f"  Fine-tune: {trainable:,} trainable params (classifier only)")

        # ── Dataset ───────────────────────────────────────────────────────────
        dataset = FineTuneDataset(word_samples, label_map, bg_id)
        if len(dataset) == 0:
            raise ValueError("Không có samples hợp lệ để fine-tune!")

        loader = DataLoader(
            dataset,
            batch_size = min(self.cfg.finetune_batch_size, len(dataset)),
            shuffle    = True,
            drop_last  = False,
        )

        # ── Optimizer ─────────────────────────────────────────────────────────
        optimizer = AdamW(
            filter(lambda p: p.requires_grad, model.parameters()),
            lr           = self.cfg.finetune_lr,
            weight_decay = 1e-4,
        )

        # ── Fine-tune loop ────────────────────────────────────────────────────
        logger.info(f"  Fine-tuning {self.cfg.finetune_epochs} epochs...")
        model.train()

        best_acc    = -1.0
        best_state  = {k: v.clone() for k, v in model.state_dict().items()}  # fallback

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

        # ── Lưu model user ────────────────────────────────────────────────────
        user_model_path = (Path(self.cfg.user_model_dir) /
                          f'vsl_bilstm_{region}_{user_profile.user_id}.pth')

        torch.save({
            'epoch'              : self.cfg.finetune_epochs,
            'model_state'        : best_state,
            'label_map'          : label_map,
            'background_class_id': bg_id,
            'config'             : config,
            'region'             : region,
            'user_id'            : user_profile.user_id,
            'finetune_accuracy'  : best_acc,
            'user_profile'       : user_profile.to_dict(),
        }, user_model_path)

        logger.info(f"  ✅ Saved user model: {user_model_path}")
        logger.info(f"     Fine-tune accuracy: {best_acc:.4f}")

        return str(user_model_path)


# ══════════════════════════════════════════════════════════════════════════════
# User Enrollment Manager
# ══════════════════════════════════════════════════════════════════════════════

class UserEnrollmentManager:
    """
    High-level manager cho toàn bộ enrollment flow.
    Dùng trong FastAPI endpoints.

    Flow:
        manager = UserEnrollmentManager()

        # Step 1: Calibrate (~30s)
        profile = manager.calibrate(user_id, region, frames_bgr)

        # Step 2: Collect + Fine-tune
        word_samples = {
            'bạn': [frames_khi_ky_ban_lan1, frames_khi_ky_ban_lan2],
            'tôi': [frames_lan1, frames_lan2],
        }
        model_path = manager.finetune(user_id, word_samples)

        # Step 3: Load inference engine với user model
        engine = manager.create_engine(user_id)
    """

    def __init__(self, cfg: EnrollmentConfig = None):
        self.cfg       = cfg or EnrollmentConfig()
        self.calibrator= BodyCalibrator()
        self.finetuner = ModelFineTuner(self.cfg)

    def calibrate(self, user_id: str, region: str,
                  frames_bgr: List[np.ndarray]) -> UserProfile:
        """
        Step 1: Calibrate body measurements từ ~30s video.
        """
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

        # Lưu profile
        self._save_profile(profile)
        return profile

    def finetune(self, user_id: str,
                 word_frames: Dict[str, List[List[np.ndarray]]]) -> str:
        """
        Step 2: Fine-tune từ samples user ký.

        Args:
            user_id: ID của user
            word_frames: {
                'bạn': [[frame1, frame2, ...], [frame1, frame2, ...]],
                         ← lần ký 1              ← lần ký 2
                'tôi': [[...], [...]],
            }

        Returns:
            path tới model đã fine-tune
        """
        profile = self._load_profile(user_id)
        if not profile.is_calibrated:
            raise ValueError("User chưa calibrate. Chạy calibrate() trước!")

        logger.info(f"\n🎯 Fine-tuning user: {user_id} | region: {profile.region}")

        # Extract sequences từ từng lần ký
        collector    = SampleCollector(profile)
        word_samples = {}

        for word, all_attempts in word_frames.items():
            sequences = []
            for attempt_frames in all_attempts:
                seq = collector.extract_sequence_from_frames(attempt_frames)
                if seq is not None:
                    sequences.append(seq)

            if len(sequences) >= self.cfg.min_samples_per_word:
                word_samples[word] = sequences
                logger.info(f"  '{word}': {len(sequences)} sequences")
            else:
                logger.warning(f"  '{word}': chỉ có {len(sequences)} sequences "
                               f"(cần {self.cfg.min_samples_per_word}), bỏ qua")

        collector.close()

        if not word_samples:
            raise ValueError("Không đủ samples hợp lệ để fine-tune!")

        # Fine-tune
        model_path = self.finetuner.finetune(profile, word_samples)

        # Update profile
        profile.is_finetuned  = True
        profile.finetuned_at  = time.strftime('%Y-%m-%d %H:%M:%S')
        profile.model_path    = model_path
        self._save_profile(profile)

        return model_path

    def create_engine(self, user_id: str):
        """
        Tạo VSLInferenceEngine với model và profile của user.
        """
        from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

        profile = self._load_profile(user_id)

        # Dùng user model nếu đã fine-tune, không thì dùng base model
        model_path = profile.model_path if profile.is_finetuned else None

        cfg    = InferenceConfig(
            region     = profile.region,
            model_path = model_path,
        )
        engine = VSLInferenceEngine(cfg)
        engine.load()

        # Apply user profile để normalize theo body của user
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

    def delete_profile(self, user_id: str):
        """Xóa profile và model của user."""
        profile_path = Path(self.cfg.user_profile_dir) / f'{user_id}.json'
        if profile_path.exists():
            profile_path.unlink()
        # Xóa personalized models nếu có
        for region in ('bac', 'nam', 'trung'):
            model_path = Path(self.cfg.user_model_dir) / f'vsl_bilstm_{region}_{user_id}.pth'
            if model_path.exists():
                model_path.unlink()
        logger.info(f"  🗑️  Deleted profile + models: {user_id}")

    def save_sample(self, user_id: str, word: str, landmarks_seq: list):
        """Lưu 1 sample landmarks cho 1 từ vào disk."""
        samples_dir = Path(self.cfg.user_profile_dir) / user_id / 'samples'
        samples_dir.mkdir(parents=True, exist_ok=True)
        word_dir = samples_dir / word
        word_dir.mkdir(exist_ok=True)
        existing = list(word_dir.glob('*.json'))
        idx = len(existing)
        sample_path = word_dir / f'attempt_{idx}.json'
        with open(sample_path, 'w', encoding='utf-8') as f:
            json.dump(landmarks_seq, f)
        logger.info(f"  💾 Saved sample {word}/attempt_{idx} for {user_id}")

    def get_collected_samples(self, user_id: str) -> List[tuple]:
        """Trả về list (word, attempt_path) của tất cả samples đã collect."""
        samples_dir = Path(self.cfg.user_profile_dir) / user_id / 'samples'
        if not samples_dir.exists():
            return []
        results = []
        for word_dir in samples_dir.iterdir():
            if word_dir.is_dir():
                for f in word_dir.glob('*.json'):
                    results.append((word_dir.name, f))
        return results

    def _save_profile(self, profile: UserProfile):
        path = Path(self.cfg.user_profile_dir) / f'{profile.user_id}.json'
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(profile.to_dict(), f, ensure_ascii=False, indent=2)
        logger.info(f"  💾 Saved profile: {path}")

    def _load_profile(self, user_id: str) -> UserProfile:
        path = Path(self.cfg.user_profile_dir) / f'{user_id}.json'
        if not path.exists():
            raise FileNotFoundError(f"Profile không thấy: {path}")
        with open(path, encoding='utf-8') as f:
            return UserProfile.from_dict(json.load(f))

    def list_enrolled_users(self) -> List[str]:
        """Danh sách user đã enroll."""
        return [p.stem for p in
                Path(self.cfg.user_profile_dir).glob('*.json')]