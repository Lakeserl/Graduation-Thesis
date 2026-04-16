import json
import time
import logging
import collections
import numpy as np
from pathlib import Path
from typing import Optional, Tuple, List, Dict
from dataclasses import dataclass, field

import torch
import torch.nn as nn
import torch.nn.functional as F

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Training pipeline constants — MUST match data_processer.py
# ══════════════════════════════════════════════════════════════════════════════

N_UPPER_BODY_POSE     = 25
N_HAND_LANDMARKS      = 21
N_TOTAL_LANDMARKS     = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2   # 67
LANDMARKS_DIM         = N_TOTAL_LANDMARKS * 3                       # 201
TARGET_FRAMES         = 60
LEFT_SHOULDER_IDX     = 11
RIGHT_SHOULDER_IDX    = 12
OUTLIER_CLIP_THRESHOLD = 5.0
SMOOTHING_WINDOW      = 3
MAX_SHORT_GAP_FRAMES  = 2


# ══════════════════════════════════════════════════════════════════════════════
# Model architecture — MUST match train_v3.py
# ══════════════════════════════════════════════════════════════════════════════

class AttentionLayer(nn.Module):
    def __init__(self, hidden_dim, attention_dim):
        super().__init__()
        self.W = nn.Linear(hidden_dim * 2, attention_dim, bias=False)
        self.v = nn.Linear(attention_dim, 1, bias=False)

    def forward(self, lstm_out):
        score   = self.v(torch.tanh(self.W(lstm_out)))
        weights = torch.softmax(score, dim=1)
        context = (weights * lstm_out).sum(dim=1)
        return context, weights.squeeze(-1)


class VSLBiLSTM(nn.Module):
    def __init__(self, input_dim=201, hidden_dim=256, num_layers=3,
                 num_classes=490, dropout=0.3, attention_dim=128):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
        )
        self.lstm = nn.LSTM(
            input_size=hidden_dim, hidden_size=hidden_dim,
            num_layers=num_layers, batch_first=True,
            bidirectional=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.attention  = AttentionLayer(hidden_dim, attention_dim)
        self.classifier = nn.Sequential(
            nn.LayerNorm(hidden_dim * 2),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim * 2, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout * 0.5),
            nn.Linear(hidden_dim, num_classes),
        )

    def forward(self, x):
        x               = self.input_proj(x)
        lstm_out, _     = self.lstm(x)
        context, attn_w = self.attention(lstm_out)
        return self.classifier(context), attn_w


# ══════════════════════════════════════════════════════════════════════════════
# Training-matched preprocessing functions
# COPIED from data_processer.py to ensure EXACT match with training pipeline.
# DO NOT modify these without also modifying data_processer.py!
# ══════════════════════════════════════════════════════════════════════════════

def _fill_short_gaps_1d(values: np.ndarray, missing_mask: np.ndarray,
                        max_gap: int) -> np.ndarray:
    """Fill short gaps (≤max_gap frames) via linear interpolation."""
    if max_gap < 1 or len(values) < 3:
        return values
    output = values.copy()
    i, n = 0, len(output)
    while i < n:
        if not missing_mask[i]:
            i += 1
            continue
        start = i
        while i < n and missing_mask[i]:
            i += 1
        end     = i - 1
        gap_len = end - start + 1
        left, right = start - 1, end + 1
        if (gap_len <= max_gap and left >= 0 and right < n
                and not missing_mask[left] and not missing_mask[right]):
            output[start:end + 1] = np.linspace(
                output[left], output[right], gap_len + 2, dtype=np.float32
            )[1:-1]
    return output


def repair_missing_hand_landmarks(sequence: np.ndarray,
                                   max_gap: int = MAX_SHORT_GAP_FRAMES) -> np.ndarray:
    """Repair short gaps in hand landmark detection via interpolation."""
    if len(sequence) < 3:
        return sequence
    repaired = sequence.copy()
    frames   = repaired.reshape(len(repaired), -1, 3)
    left_start  = N_UPPER_BODY_POSE
    left_end    = left_start + N_HAND_LANDMARKS
    right_start = left_end
    right_end   = right_start + N_HAND_LANDMARKS
    left_hand   = frames[:, left_start:left_end,   :]
    right_hand  = frames[:, right_start:right_end, :]
    left_missing_mask  = (left_hand  == 0).all(axis=2)
    right_missing_mask = (right_hand == 0).all(axis=2)
    for lm_idx in range(N_HAND_LANDMARKS):
        lm = left_missing_mask[:, lm_idx]
        if lm.any() and not lm.all():
            for d in range(3):
                left_hand[:, lm_idx, d] = _fill_short_gaps_1d(
                    left_hand[:, lm_idx, d], lm, max_gap)
        rm = right_missing_mask[:, lm_idx]
        if rm.any() and not rm.all():
            for d in range(3):
                right_hand[:, lm_idx, d] = _fill_short_gaps_1d(
                    right_hand[:, lm_idx, d], rm, max_gap)
    return frames.reshape(len(repaired), -1).astype(np.float32)


def normalize_landmarks(sequence: np.ndarray) -> np.ndarray:
    """
    Per-frame shoulder-based normalization.
    EXACTLY matches data_processer.py normalize_landmarks.
    Uses RAW per-frame shoulder width — NO EMA, NO user profile.
    """
    normalized = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)
        ls    = frame[LEFT_SHOULDER_IDX,  :3]
        rs    = frame[RIGHT_SHOULDER_IDX, :3]
        center         = (ls + rs) / 2.0
        shoulder_width = np.linalg.norm(ls - rs)
        if shoulder_width < 1e-6:
            shoulder_width = 1.0
        normalized.append(((frame - center) / shoulder_width).flatten())
    return np.array(normalized, dtype=np.float32)


def temporal_smooth(sequence: np.ndarray,
                    window_size: int = SMOOTHING_WINDOW) -> np.ndarray:
    """Moving average temporal smoothing."""
    if window_size <= 1 or len(sequence) < window_size:
        return sequence
    if window_size % 2 == 0:
        window_size += 1
    kernel = np.ones(window_size, dtype=np.float32) / float(window_size)
    pad    = window_size // 2
    padded = np.pad(sequence, ((pad, pad), (0, 0)), mode='edge')
    smoothed = np.empty_like(sequence)
    for i in range(sequence.shape[1]):
        smoothed[:, i] = np.convolve(padded[:, i], kernel, mode='valid')
    return smoothed.astype(np.float32)


def clean_sequence(sequence: np.ndarray) -> np.ndarray:
    """Clip outliers + temporal smooth. Matches data_processer.py."""
    cleaned = np.clip(sequence, -OUTLIER_CLIP_THRESHOLD, OUTLIER_CLIP_THRESHOLD)
    return temporal_smooth(cleaned, window_size=SMOOTHING_WINDOW).astype(np.float32)


def interpolate_to_target_frames(sequence: np.ndarray,
                                  target_len: int = TARGET_FRAMES) -> np.ndarray:
    """Cubic interpolation to target frame count. Matches kaggle_train.py."""
    from scipy.interpolate import interp1d
    if len(sequence) < 2:
        return np.zeros((target_len, sequence.shape[1]), dtype=np.float32)
    if len(sequence) == target_len:
        return sequence.astype(np.float32)
    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)
    f = interp1d(x_old, sequence, axis=0, kind='cubic')
    return f(x_new).astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Config
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class InferenceConfig:
    # Region
    region          : str   = 'bac'     # 'bac' | 'nam' | 'trung'

    # Model path (None = tự tìm theo region)
    model_path      : str   = None

    # Sliding window
    window_size     : int   = 120
    stride          : int   = 6

    # Prediction filter
    confidence_threshold : float = 0.15
    margin_threshold     : float = 0.01
    background_class_id  : int   = None

    # Voting / debounce
    vote_window     : int   = 3
    vote_threshold  : int   = 1
    cooldown_s      : float = 0.5

    # Motion detection (v5)
    motion_threshold    : float = 0.003
    idle_timeout_s      : float = 0.6
    max_sign_duration_s : float = 8.0

    # MediaPipe — model_complexity=2 to match data_processer.py
    landmark_dim    : int   = 201

    def get_model_path(self) -> str:
        if self.model_path:
            return self.model_path
        candidates = [
            f'app/models/vsl_bilstm_{self.region}_best.pth',
            f'models/vsl_bilstm_{self.region}_best.pth',
            f'vsl_bilstm_{self.region}_best.pth',
        ]
        for p in candidates:
            if Path(p).exists():
                return p
        raise FileNotFoundError(
            f"Không tìm thấy model cho region '{self.region}'. "
            f"Đặt file tại: app/models/vsl_bilstm_{self.region}_best.pth"
        )


# ══════════════════════════════════════════════════════════════════════════════
# LandmarkExtractor — v4 FIXED
# ══════════════════════════════════════════════════════════════════════════════

class LandmarkExtractor:
    """
    Extract RAW 201-dim landmark vector from frame.

    v4 FIX: NO normalization here.
    Normalization is applied at window level in SlidingWindowBuffer._prepare_window(),
    matching the training pipeline EXACTLY (data_processer.py processes entire sequences).
    """

    def __init__(self):
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.mp_holistic = mp.solutions.holistic
            self.holistic = self.mp_holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,       # match data_processer.py
                smooth_landmarks         = True,
                min_detection_confidence = 0.5,     # match data_processer.py
                min_tracking_confidence  = 0.5,     # match data_processer.py
            )
            self.available = True
            logger.info("✅ MediaPipe Holistic initialized (model_complexity=2)")
        except ImportError:
            logger.warning("⚠️  MediaPipe not available")
            self.available = False

    def extract(self, frame_bgr) -> Optional[np.ndarray]:
        """
        Extract RAW keypoints from BGR frame.
        Returns: 201-dim flat array, or None if pose not detected.
        """
        if not self.available:
            return None
        import cv2
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        frame_rgb.flags.writeable = False
        results   = self.holistic.process(frame_rgb)
        frame_rgb.flags.writeable = True
        return self._pack_landmarks(results)

    def _pack_landmarks(self, results) -> Optional[np.ndarray]:
        """
        Extract RAW keypoints — matches data_processer.py extract_keypoints() EXACTLY.
        Returns raw MediaPipe coordinates (0~1 range), NOT normalized.
        """
        pose_kps       = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
        left_hand_kps  = np.zeros((N_HAND_LANDMARKS, 3),  dtype=np.float32)
        right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3),  dtype=np.float32)

        if results.pose_landmarks:
            for i in range(N_UPPER_BODY_POSE):
                if i < len(results.pose_landmarks.landmark):
                    lm = results.pose_landmarks.landmark[i]
                    pose_kps[i] = [lm.x, lm.y, lm.z]

        if results.left_hand_landmarks:
            left_hand_kps = np.array(
                [[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark],
                dtype=np.float32)

        if results.right_hand_landmarks:
            right_hand_kps = np.array(
                [[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark],
                dtype=np.float32)

        # Skip frame if pose is not detected at all
        # (normalization needs shoulder landmarks)
        if not results.pose_landmarks:
            return None

        return np.concatenate(
            [pose_kps, left_hand_kps, right_hand_kps]
        ).flatten().astype(np.float32)

    def close(self):
        if self.available:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Sliding Window Buffer — v5 (Motion-based sign detection)
# ══════════════════════════════════════════════════════════════════════════════

class SlidingWindowBuffer:
    """
    v5: Motion-based sign boundary detection.

    Instead of relying on "both hands zero" background check,
    uses motion detection to automatically segment signs:
      1. Detect sign start: hand/arm movement begins
      2. Collect frames during sign
      3. Detect sign end: motion stops for idle_timeout
      4. Emit the complete sign segment → preprocessed to (TARGET_FRAMES, 201)

    This dramatically improves accuracy because the model sees COMPLETE signs
    instead of random window snippets from stride-based emission.
    """

    def __init__(self, window_size: int = 120, stride: int = 6,
                 landmark_dim: int = 201, min_sign_frames: int = 12,
                 motion_threshold: float = 0.003, idle_timeout_s: float = 0.6,
                 max_sign_duration_s: float = 8.0):
        self.window_size         = window_size
        self.stride              = stride
        self.landmark_dim        = landmark_dim
        self.min_sign_frames     = min_sign_frames
        self.motion_threshold    = motion_threshold
        self.idle_timeout_s      = idle_timeout_s
        self.max_sign_duration_s = max_sign_duration_s

        self.buffer      = collections.deque(maxlen=window_size * 2)
        self.frame_count = 0
        self.signing     = False
        self.sign_frames = 0

        # Motion detection state
        self._prev_lm          = None
        self._last_motion_time = 0.0
        self._sign_start_time  = 0.0
        self._last_emit_time   = 0.0

    def push(self, landmark: np.ndarray,
             is_background: bool = False) -> Optional[np.ndarray]:
        """
        Push 1 frame of RAW landmarks.
        Uses motion detection for sign boundary detection.
        Returns: preprocessed window if sign segment ready, else None.
        """
        if len(landmark) != self.landmark_dim:
            landmark = landmark[:self.landmark_dim] if len(landmark) > self.landmark_dim \
                else np.pad(landmark, (0, self.landmark_dim - len(landmark)))
        landmark = landmark.astype(np.float32)

        now    = time.time()
        motion = self._compute_motion(landmark)
        self._prev_lm = landmark.copy()

        has_motion = motion > self.motion_threshold

        # Check hand presence
        hand_data  = landmark[N_UPPER_BODY_POSE * 3:]
        left_hand  = hand_data[:N_HAND_LANDMARKS * 3]
        right_hand = hand_data[N_HAND_LANDMARKS * 3:]
        has_hand   = (np.abs(left_hand).max() > 1e-4) or \
                     (np.abs(right_hand).max() > 1e-4)

        if has_motion:
            self._last_motion_time = now

        # --- Sign start detection ---
        if not self.signing and has_motion and has_hand:
            self.signing          = True
            self._sign_start_time = now
            self._last_motion_time = now
            self.sign_frames      = 0
            logger.debug("Sign started")

        # --- Collect frames ---
        if self.signing:
            self.buffer.append(landmark)
            self.frame_count += 1
            if has_motion:
                self.sign_frames += 1

        # --- Sign end / emit logic ---
        if self.signing:
            time_idle    = now - self._last_motion_time
            sign_dur     = now - self._sign_start_time

            # Case 1: Motion stopped → sign ended
            if time_idle > self.idle_timeout_s and \
                    self.sign_frames >= self.min_sign_frames:
                return self._emit_sign_segment()

            # Case 2: Sign too long → force emit
            if sign_dur > self.max_sign_duration_s and \
                    self.sign_frames >= self.min_sign_frames:
                return self._emit_sign_segment()

            # Case 3: Periodic emit during very long continuous signing
            if (self.sign_frames >= self.min_sign_frames * 3 and
                    self.frame_count % self.stride == 0 and
                    now - self._last_emit_time > 1.5):
                self._last_emit_time = now
                n = min(len(self.buffer), self.window_size)
                window = np.array(list(self.buffer)[-n:], dtype=np.float32)
                return self._prepare_window(window)

            # Case 4: Too few motion frames & idle too long → discard
            if time_idle > self.idle_timeout_s * 2 and \
                    self.sign_frames < self.min_sign_frames:
                self._reset_sign_state()

        return None

    # ── helpers ────────────────────────────────────────────────────────────

    def _emit_sign_segment(self) -> np.ndarray:
        """Trim idle tail, preprocess, emit."""
        frames = list(self.buffer)
        # Trim trailing idle frames (keep 2 for context)
        if len(frames) > self.min_sign_frames + 5:
            trim = 0
            for i in range(len(frames) - 1, max(self.min_sign_frames, len(frames) - 20), -1):
                if i > 0:
                    diff = float(np.mean(np.abs(frames[i] - frames[i - 1])))
                    if diff > self.motion_threshold * 0.5:
                        break
                    trim += 1
            if trim > 3:
                frames = frames[:-(trim - 2)]
        window = np.array(frames, dtype=np.float32)
        result = self._prepare_window(window)
        self._last_emit_time = time.time()
        self._reset_sign_state()
        return result

    def _compute_motion(self, landmark: np.ndarray) -> float:
        """Motion between consecutive frames, focused on arms+hands."""
        if self._prev_lm is None:
            return 0.0
        arm_s  = 11 * 3            # shoulder landmarks start
        arm_e  = 17 * 3            # through wrist landmarks
        hand_s = N_UPPER_BODY_POSE * 3
        curr = np.concatenate([landmark[arm_s:arm_e], landmark[hand_s:]])
        prev = np.concatenate([self._prev_lm[arm_s:arm_e], self._prev_lm[hand_s:]])
        valid = (np.abs(curr) > 1e-4) & (np.abs(prev) > 1e-4)
        if valid.sum() < 6:
            return 0.0
        return float(np.mean(np.abs(curr[valid] - prev[valid])))

    def _prepare_window(self, window: np.ndarray) -> np.ndarray:
        """EXACT same preprocessing as training pipeline."""
        repaired     = repair_missing_hand_landmarks(window, MAX_SHORT_GAP_FRAMES)
        normalized   = normalize_landmarks(repaired)
        cleaned      = clean_sequence(normalized)
        interpolated = interpolate_to_target_frames(cleaned, TARGET_FRAMES)
        return interpolated

    def _reset_sign_state(self):
        self.signing     = False
        self.sign_frames = 0
        self.buffer.clear()
        self.frame_count = 0

    def reset(self):
        self._reset_sign_state()
        self._prev_lm          = None
        self._last_motion_time = 0.0
        self._sign_start_time  = 0.0
        self._last_emit_time   = 0.0


# ══════════════════════════════════════════════════════════════════════════════
# Voting + Debounce
# ══════════════════════════════════════════════════════════════════════════════

class PredictionFilter:
    """
    v5: Simplified — emit faster, adaptive cooldown for high-confidence predictions.
    """
    def __init__(self, vote_window=3, vote_threshold=1, cooldown_s=0.5):
        self.vote_window    = vote_window
        self.vote_threshold = vote_threshold
        self.cooldown_s     = cooldown_s
        self.queue          = collections.deque(maxlen=vote_window)
        self.last_emit      : Dict[int, float] = {}

    def push(self, class_id: int, confidence: float) -> Optional[int]:
        self.queue.append(class_id)

        counter = collections.Counter(self.queue)
        top_class, top_count = counter.most_common(1)[0]

        if top_count < self.vote_threshold:
            return None

        now       = time.time()
        last_time = self.last_emit.get(top_class, 0)
        # Adaptive cooldown: high confidence → shorter cooldown
        cd = self.cooldown_s * (0.5 if confidence > 0.7 else 1.0)
        if now - last_time < cd:
            return None

        self.last_emit[top_class] = now
        self.queue.clear()          # reset after emit
        return top_class

    def reset(self):
        self.queue.clear()
        self.last_emit.clear()


# ══════════════════════════════════════════════════════════════════════════════
# Prediction Result
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class PredictionResult:
    word        : str
    class_id    : int
    confidence  : float
    margin      : float
    region      : str
    timestamp   : float = field(default_factory=time.time)


# ══════════════════════════════════════════════════════════════════════════════
# Main Inference Engine — v5
# ══════════════════════════════════════════════════════════════════════════════

class VSLInferenceEngine:
    """
    Main engine — v5.

    v5: Motion-based sign boundary detection + simplified voting.
    Preprocessing matches data_processer.py EXACTLY.

    Usage:
        engine = VSLInferenceEngine(InferenceConfig(region='bac'))
        engine.load()
        result = engine.push_frame(frame_bgr)
        if result:
            print(f"{result.word} ({result.confidence:.2f})")
    """

    def __init__(self, config: InferenceConfig = None):
        self.cfg         = config or InferenceConfig()
        self.model       = None
        self.label_map   = {}    # word → id
        self.id_to_word  = {}    # id → word
        self.device      = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        self.extractor   = None
        self.buffer      = SlidingWindowBuffer(
            window_size         = self.cfg.window_size,
            stride              = self.cfg.stride,
            landmark_dim        = self.cfg.landmark_dim,
            motion_threshold    = self.cfg.motion_threshold,
            idle_timeout_s      = self.cfg.idle_timeout_s,
            max_sign_duration_s = self.cfg.max_sign_duration_s,
        )
        self.pred_filter = PredictionFilter(
            vote_window   = self.cfg.vote_window,
            vote_threshold= self.cfg.vote_threshold,
            cooldown_s    = self.cfg.cooldown_s,
        )
        self._loaded     = False
        self._bg_class_id= None
        self._prev_landmark: Optional[np.ndarray] = None

    # ── Load ──────────────────────────────────────────────────────────────────

    def load(self):
        """Load model + label map. Gọi 1 lần khi start."""
        self._load_model()
        self.extractor = LandmarkExtractor()
        self._loaded   = True
        logger.info(
            f"✅ VSLInferenceEngine v5 ready | "
            f"region={self.cfg.region} | "
            f"classes={len(self.id_to_word)} | "
            f"bg_id={self._bg_class_id} | "
            f"window={self.cfg.window_size} | "
            f"device={self.device}"
        )

    def _load_model(self):
        path = self.cfg.get_model_path()
        ckpt = torch.load(path, map_location=self.device)

        # Label map nhúng trong checkpoint (v3)
        if 'label_map' in ckpt:
            self.label_map  = ckpt['label_map']
            self.id_to_word = {v: k for k, v in self.label_map.items()}
        else:
            raise ValueError("Checkpoint không có label_map. Dùng model train từ train_v3.py!")

        # Background class id
        self._bg_class_id = ckpt.get(
            'background_class_id',
            self.label_map.get('background', len(self.label_map) - 1)
        )
        self.cfg.background_class_id = self._bg_class_id

        # Build model
        config = ckpt.get('config', {})
        self.model = VSLBiLSTM(
            input_dim     = config.get('input_dim',     201),
            hidden_dim    = config.get('hidden_dim',    256),
            num_layers    = config.get('num_layers',    3),
            num_classes   = config.get('num_classes',   len(self.label_map)),
            dropout       = config.get('dropout',       0.3),
            attention_dim = config.get('attention_dim', 128),
        )
        self.model.load_state_dict(ckpt['model_state'])
        self.model.to(self.device)
        self.model.eval()

        epoch = ckpt.get('epoch', '?')
        val_f1= ckpt.get('val_f1', '?')
        logger.info(f"  Loaded: {path} (epoch={epoch}, val_f1={val_f1})")

    # ── User profile (enrollment) ──────────────────────────────────────────────

    def set_user_profile(self, user_profile: Dict):
        """
        Store user profile for future use (fine-tuning, etc.).
        NOTE: v4 does NOT use user_profile for normalization anymore.
              Normalization is per-frame shoulder-based, matching training exactly.
        """
        self._user_profile = user_profile
        logger.info(f"📋 User profile stored: "
                    f"shoulder_width={user_profile.get('shoulder_width_mean', 'N/A')}")

    # ── Push frame ─────────────────────────────────────────────────────────────

    def push_frame(self, frame_bgr) -> Optional[PredictionResult]:
        """
        Push 1 BGR frame.
        v5: Motion detection in SlidingWindowBuffer handles sign boundaries.
        """
        assert self._loaded, "Gọi engine.load() trước!"

        # 1. Extract RAW landmarks
        landmark = self.extractor.extract(frame_bgr)
        if landmark is None:
            return None

        # 2. Push to buffer (motion detection handles sign start/end)
        window = self.buffer.push(landmark)
        if window is None:
            return None

        # 3. Process window through model + filters
        return self._process_window(window)

    def push_landmark(self, landmark: np.ndarray) -> Optional[PredictionResult]:
        """
        Push RAW landmark 201-dim (e.g. from client-side MediaPipe).
        """
        assert self._loaded

        window = self.buffer.push(landmark)
        if window is None:
            return None

        return self._process_window(window)

    def _process_window(self, window: np.ndarray) -> Optional[PredictionResult]:
        """Run model inference + filtering on a preprocessed window."""
        class_id, confidence, margin = self._predict(window)
        word = self.id_to_word.get(class_id, f'class_{class_id}')
        logger.debug(f"[PRED] {word} conf={confidence:.3f} margin={margin:.3f}")

        # Filter background class
        if class_id == self._bg_class_id:
            return None

        # Filter low confidence
        if confidence < self.cfg.confidence_threshold:
            return None
        if margin < self.cfg.margin_threshold:
            return None

        # Voting + debounce
        emitted = self.pred_filter.push(class_id, confidence)
        if emitted is None:
            return None

        word = self.id_to_word.get(emitted, f'class_{emitted}')
        logger.info(f"✅ '{word}' conf={confidence:.3f}")
        return PredictionResult(
            word       = word,
            class_id   = emitted,
            confidence = confidence,
            margin     = margin,
            region     = self.cfg.region,
        )

    @torch.no_grad()
    def _predict(self, window: np.ndarray) -> Tuple[int, float, float]:
        """Run model inference on preprocessed window."""
        x      = torch.from_numpy(window).unsqueeze(0).to(self.device)
        logits, _ = self.model(x)
        probs  = F.softmax(logits, dim=-1)[0]
        top_probs, top_ids = probs.topk(2)
        class_id   = top_ids[0].item()
        confidence = top_probs[0].item()
        margin     = (top_probs[0] - top_probs[1]).item()
        return class_id, confidence, margin

    def get_top_k(self, window: np.ndarray, k: int = 5) -> List[Dict]:
        x = torch.from_numpy(window).unsqueeze(0).to(self.device)
        with torch.no_grad():
            logits, _ = self.model(x)
        probs = F.softmax(logits, dim=-1)[0]
        top_probs, top_ids = probs.topk(k)
        return [
            {
                'word'      : self.id_to_word.get(idx.item(), f'class_{idx.item()}'),
                'class_id'  : idx.item(),
                'confidence': prob.item(),
            }
            for prob, idx in zip(top_probs, top_ids)
        ]

    def reset(self):
        """Reset all state for a new session."""
        self.buffer.reset()
        self.pred_filter.reset()
        self._prev_landmark = None


# ══════════════════════════════════════════════════════════════════════════════
# Test utilities
# ══════════════════════════════════════════════════════════════════════════════

def test_with_webcam(engine: VSLInferenceEngine):
    try:
        import cv2
    except ImportError:
        print("pip install opencv-python")
        return

    cap = cv2.VideoCapture(0)
    print(f"Webcam test | Region: {engine.cfg.region} | 'q'=thoát 'r'=reset")
    print("=" * 50)

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        result = engine.push_frame(frame)
        if result:
            print(f"  → '{result.word}' (conf={result.confidence:.3f})")

        cv2.imshow(f'VSL Inference v4 [{engine.cfg.region}]', frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('r'):
            engine.reset()
            print("  [Reset]")

    cap.release()
    cv2.destroyAllWindows()


def test_with_video(video_path: str, engine: VSLInferenceEngine):
    try:
        import cv2
    except ImportError:
        print("pip install opencv-python")
        return

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Không mở được: {video_path}")
        return

    fps   = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"Video: {video_path} | FPS={fps:.1f} | Frames={total}")
    print("=" * 50)

    predictions = []
    frame_idx   = 0
    t_start     = time.time()

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        result = engine.push_frame(frame)
        if result:
            elapsed = time.time() - t_start
            print(f"  [{elapsed:6.2f}s] Frame {frame_idx:4d} → "
                  f"'{result.word}' (conf={result.confidence:.3f})")
            predictions.append(result)
        frame_idx += 1

    cap.release()
    elapsed = time.time() - t_start
    print("=" * 50)
    print(f"Tổng: {frame_idx} frames | {elapsed:.2f}s")
    print(f"Predicted {len(predictions)} words: {[r.word for r in predictions]}")


if __name__ == '__main__':
    import argparse
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description='VSL Inference Engine v4')
    parser.add_argument('--region',     type=str, default='bac',
                        choices=['bac', 'nam', 'trung'])
    parser.add_argument('--model',      type=str, default=None,
                        help='Path tới .pth file (mặc định tự tìm theo region)')
    parser.add_argument('--webcam',     action='store_true')
    parser.add_argument('--video',      type=str, default=None)
    parser.add_argument('--confidence', type=float, default=0.25)
    parser.add_argument('--margin',     type=float, default=0.02)
    parser.add_argument('--window',     type=int,   default=120)
    parser.add_argument('--cooldown',   type=float, default=1.5)
    args = parser.parse_args()

    cfg = InferenceConfig(
        region               = args.region,
        model_path           = args.model,
        window_size          = args.window,
        confidence_threshold = args.confidence,
        margin_threshold     = args.margin,
        cooldown_s           = args.cooldown,
    )

    engine = VSLInferenceEngine(cfg)
    engine.load()

    if args.video:
        test_with_video(args.video, engine)
    elif args.webcam:
        test_with_webcam(engine)
    else:
        print("Dùng: python inference.py --webcam --region bac")
        print("      python inference.py --video test.mp4 --region nam")