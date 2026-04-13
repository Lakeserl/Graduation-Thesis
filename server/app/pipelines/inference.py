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
    stride          : int   = 10

    # Prediction filter
    confidence_threshold : float = 0.25   # giảm từ 0.5 vì 3271 classes
    margin_threshold     : float = 0.02   # giảm từ 0.08
    background_class_id  : int   = None # lấy từ checkpoint

    # Voting / debounce
    vote_window     : int   = 5
    vote_threshold  : int   = 2      # giảm từ 3 → phản hồi nhanh hơn
    cooldown_s      : float = 1.5    # giảm từ 2.0

    # MediaPipe — model_complexity=2 để match data_processor_v3
    landmark_dim    : int   = 201
    motion_bg_threshold: float = 0.015

    def get_model_path(self) -> str:
        if self.model_path:
            return self.model_path
        # Tự tìm theo region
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

class LandmarkExtractor:
    """
    Extract 201-dim landmark vector từ frame.
    model_complexity=2 để match data_processor_v3.py
    """
    N_UPPER_BODY_POSE  = 25
    N_HAND_LANDMARKS   = 21
    LEFT_SHOULDER_IDX  = 11
    RIGHT_SHOULDER_IDX = 12

    def __init__(self, user_profile: Dict = None):
        """
        user_profile: dict từ UserEnrollment (optional)
            {
              'shoulder_width_mean': float,
              'region': str,
            }
        """
        self.user_profile = user_profile
        self._shoulder_width_ema = None  # EMA smoothing cho shoulder_width
        self._ema_alpha = 0.3            # EMA factor (0=smooth, 1=raw)
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.mp_holistic = mp.solutions.holistic
            self.holistic = self.mp_holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,       # ← match v3 processor
                smooth_landmarks         = True,
                min_detection_confidence = 0.5,     # ← PHẢI match data_processer.py
                min_tracking_confidence  = 0.5,     # ← PHẢI match data_processer.py
            )
            self.available = True
            logger.info("✅ MediaPipe Holistic initialized (model_complexity=2)")
        except ImportError:
            logger.warning("⚠️  MediaPipe not available")
            self.available = False

    def extract(self, frame_bgr) -> Optional[np.ndarray]:
        if not self.available:
            return None
        import cv2
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results   = self.holistic.process(frame_rgb)
        return self._pack_landmarks(results)

    def _pack_landmarks(self, results) -> Optional[np.ndarray]:
        # Pose: 25 landmarks x 3 = 75 dims
        pose = np.zeros((self.N_UPPER_BODY_POSE, 3), dtype=np.float32)
        if results.pose_landmarks:
            for i in range(self.N_UPPER_BODY_POSE):
                if i < len(results.pose_landmarks.landmark):
                    lm = results.pose_landmarks.landmark[i]
                    pose[i] = [lm.x, lm.y, lm.z]

        # Left hand: 21 x 3 = 63 dims
        left = np.zeros((self.N_HAND_LANDMARKS, 3), dtype=np.float32)
        if results.left_hand_landmarks:
            left = np.array([[lm.x, lm.y, lm.z]
                             for lm in results.left_hand_landmarks.landmark],
                            dtype=np.float32)

        # Right hand: 21 x 3 = 63 dims
        right = np.zeros((self.N_HAND_LANDMARKS, 3), dtype=np.float32)
        if results.right_hand_landmarks:
            right = np.array([[lm.x, lm.y, lm.z]
                              for lm in results.right_hand_landmarks.landmark],
                             dtype=np.float32)

        # Nếu không detect được pose → return None (skip frame)
        if not results.pose_landmarks:
            return None

        frame = np.concatenate([pose, left, right], axis=0)  # (67, 3)

        # Normalize theo user_profile nếu có, không thì normalize thường
        ls    = frame[self.LEFT_SHOULDER_IDX,  :3]
        rs    = frame[self.RIGHT_SHOULDER_IDX, :3]
        center = (ls + rs) / 2.0

        if self.user_profile and 'shoulder_width_mean' in self.user_profile:
            # Dùng shoulder_width trung bình của user → stable hơn
            shoulder_width = self.user_profile['shoulder_width_mean']
        else:
            raw_sw = np.linalg.norm(ls - rs)
            if raw_sw < 1e-6:
                raw_sw = 1.0
            # EMA smoothing: tránh shoulder_width nhảy lung tung mỗi frame
            # do camera angle, khoảng cách thay đổi liên tục
            if self._shoulder_width_ema is None:
                self._shoulder_width_ema = raw_sw
            else:
                self._shoulder_width_ema = (
                    self._ema_alpha * raw_sw +
                    (1 - self._ema_alpha) * self._shoulder_width_ema
                )
            shoulder_width = self._shoulder_width_ema

        if shoulder_width < 1e-6:
            shoulder_width = 1.0

        frame = (frame - center) / shoulder_width
        return frame.flatten().astype(np.float32)

    def close(self):
        if self.available:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Sliding Window Buffer — v3: Sign-triggered
# ══════════════════════════════════════════════════════════════════════════════

class SlidingWindowBuffer:
    """
    v3: Sign-triggered window.
    - Khi phát hiện sign (không phải background) → bắt đầu collect
    - Khi background trở lại sau khi đã collect đủ frames → emit ngay
    - Fallback: emit theo stride bình thường nếu sign kéo dài
    """

    def __init__(self, window_size: int = 60, stride: int = 5,
                 landmark_dim: int = 201, min_sign_frames: int = 20):
        self.window_size    = window_size
        self.stride         = stride
        self.landmark_dim   = landmark_dim
        self.min_sign_frames= min_sign_frames  # tối thiểu frames để emit

        self.buffer      = collections.deque(maxlen=window_size)
        self.frame_count = 0
        self.signing     = False    # đang trong sign hay không
        self.sign_frames = 0        # số frames đã collect khi signing

    def push(self, landmark: np.ndarray,
             is_background: bool = False) -> Optional[np.ndarray]:
        """
        Push 1 frame.
        is_background: True nếu raw model predict = background class

        Returns: window (60, 201) nếu nên emit, else None
        """
        # Đảm bảo đúng dim
        if len(landmark) != self.landmark_dim:
            landmark = landmark[:self.landmark_dim] if len(landmark) > self.landmark_dim \
                else np.pad(landmark, (0, self.landmark_dim - len(landmark)))

        landmark = landmark.astype(np.float32)

        if not is_background:
            self.signing = True

        if self.signing:
            self.buffer.append(landmark)
            self.frame_count += 1
            if not is_background:
                self.sign_frames += 1

        # Background sau khi đã ký đủ → emit ngay (sign kết thúc)
        if is_background and self.signing and self.sign_frames >= self.min_sign_frames:
            if len(self.buffer) >= self.min_sign_frames:
                window = np.array(self.buffer, dtype=np.float32)
                # Interpolate về window_size (MATCH training pipeline)
                # Training dùng interpolation, KHÔNG dùng zero-padding
                window = self._interpolate_window(window)

                # Reset
                self.signing     = False
                self.sign_frames = 0
                self.buffer.clear()
                self.frame_count = 0
                return window

        # Fallback: emit theo stride khi buffer đầy (sign kéo dài)
        if (len(self.buffer) == self.window_size and
                self.frame_count % self.stride == 0):
            return np.array(self.buffer, dtype=np.float32)

        # Trường hợp clip/ngữ điệu ngắn: vẫn cho emit định kỳ khi đã đủ frame ký,
        # dù chưa chạm window_size đầy đủ.
        if (self.signing and self.sign_frames >= self.min_sign_frames and
                self.frame_count % self.stride == 0 and len(self.buffer) >= self.min_sign_frames):
            window = np.array(self.buffer, dtype=np.float32)
            # Interpolate thay vì zero-pad (match training)
            window = self._interpolate_window(window)
            return window

        return None

    def reset(self):
        self.buffer.clear()
        self.frame_count = 0
        self.signing     = False
        self.sign_frames = 0

    def _interpolate_window(self, window: np.ndarray) -> np.ndarray:
        """
        Interpolate window to target window_size frames.
        MATCH training pipeline (data_processer.py interpolate_to_target_frames).
        Training dùng linear interpolation, KHÔNG dùng zero-padding.
        """
        n = len(window)
        if n == self.window_size:
            return window
        if n < 2:
            return np.zeros((self.window_size, self.landmark_dim), dtype=np.float32)
        if n > self.window_size:
            # Nếu dài hơn → crop lấy cuối
            return window[-self.window_size:]
        # Linear interpolation (match training)
        x_old = np.linspace(0, 1, n)
        x_new = np.linspace(0, 1, self.window_size)
        result = np.zeros((self.window_size, self.landmark_dim), dtype=np.float32)
        for d in range(self.landmark_dim):
            result[:, d] = np.interp(x_new, x_old, window[:, d])
        return result


# ══════════════════════════════════════════════════════════════════════════════
# Voting + Debounce
# ══════════════════════════════════════════════════════════════════════════════

class PredictionFilter:
    def __init__(self, vote_window=5, vote_threshold=3, cooldown_s=2.0):
        self.vote_window    = vote_window
        self.vote_threshold = vote_threshold
        self.cooldown_s     = cooldown_s
        self.queue          = collections.deque(maxlen=vote_window)
        self.last_emit      : Dict[int, float] = {}

    def push(self, class_id: int, confidence: float) -> Optional[int]:
        self.queue.append(class_id)
        if len(self.queue) < self.vote_window:
            return None

        counter = collections.Counter(self.queue)
        top_class, top_count = counter.most_common(1)[0]

        if top_count < self.vote_threshold:
            return None

        now       = time.time()
        last_time = self.last_emit.get(top_class, 0)
        if now - last_time < self.cooldown_s:
            return None

        self.last_emit[top_class] = now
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
# Main Inference Engine v3
# ══════════════════════════════════════════════════════════════════════════════

class VSLInferenceEngine:
    """
    Main engine — v3.

    Usage:
        engine = VSLInferenceEngine(InferenceConfig(region='bac'))
        engine.load()

        # Per-connection (WebSocket):
        result = engine.push_frame(frame_bgr)
        if result:
            print(f"{result.word} ({result.confidence:.2f})")

        # Với user đã enrollment:
        engine.set_user_profile(user_profile)
    """

    def __init__(self, config: InferenceConfig = None):
        self.cfg         = config or InferenceConfig()
        self.model       = None
        self.label_map   = {}    # word → id
        self.id_to_word  = {}    # id → word
        self.device      = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        self.extractor   = None
        self.buffer      = SlidingWindowBuffer(
            window_size  = self.cfg.window_size,
            stride       = self.cfg.stride,
            landmark_dim = self.cfg.landmark_dim,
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
            f"✅ VSLInferenceEngine v3 ready | "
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
        Set user profile từ UserEnrollment.
        Cập nhật extractor để normalize theo body của user.
        """
        if self.extractor:
            self.extractor.user_profile = user_profile
            logger.info(f"✅ User profile applied: "
                        f"shoulder_width={user_profile.get('shoulder_width_mean', 'N/A'):.4f}")

    # ── Push frame ─────────────────────────────────────────────────────────────

    def push_frame(self, frame_bgr) -> Optional[PredictionResult]:
        """
        Push 1 frame BGR.
        Returns PredictionResult nếu có từ mới, else None.
        """
        assert self._loaded, "Gọi engine.load() trước!"

        # 1. Extract landmarks
        landmark = self.extractor.extract(frame_bgr)
        if landmark is None:
            return None  # v3: skip thay vì push zeros

        # 2. Quick predict để biết có phải background không
        #    (dùng để trigger sign-detection trong buffer)
        is_bg = self._quick_background_check(landmark)

        # 3. Push vào sliding window (sign-triggered)
        window = self.buffer.push(landmark, is_background=is_bg)
        if window is None:
            return None

        # 4. Full model inference
        class_id, confidence, margin = self._predict(window)
        word = self.id_to_word.get(class_id, f'class_{class_id}')
        logger.debug(f"[RAW] {word} conf={confidence:.3f}")

        # 5. Filter background
        if class_id == self._bg_class_id:
            return None

        # 6. Filter low confidence
        if confidence < self.cfg.confidence_threshold:
            return None
        if margin < self.cfg.margin_threshold:
            return None

        # 7. Voting + debounce
        emitted = self.pred_filter.push(class_id, confidence)
        if emitted is None:
            return None

        word = self.id_to_word.get(emitted, f'class_{emitted}')
        return PredictionResult(
            word       = word,
            class_id   = emitted,
            confidence = confidence,
            margin     = margin,
            region     = self.cfg.region,
        )

    def push_landmark(self, landmark: np.ndarray) -> Optional[PredictionResult]:
        """Push landmark 201-dim đã extract sẵn (từ client-side MediaPipe)."""
        assert self._loaded

        is_bg  = self._quick_background_check(landmark)
        window = self.buffer.push(landmark, is_background=is_bg)
        if window is None:
            return None

        class_id, confidence, margin = self._predict(window)

        if class_id == self._bg_class_id:
            return None
        if confidence < self.cfg.confidence_threshold:
            return None
        if margin < self.cfg.margin_threshold:
            return None

        emitted = self.pred_filter.push(class_id, confidence)
        if emitted is None:
            return None

        word = self.id_to_word.get(emitted, f'class_{emitted}')
        return PredictionResult(
            word       = word,
            class_id   = emitted,
            confidence = confidence,
            margin     = margin,
            region     = self.cfg.region,
        )

    def _quick_background_check(self, landmark: np.ndarray) -> bool:
        """
        Quick check: CHỈ background khi CẢ HAI tay đều zeros.
        KHÔNG dùng motion check vì quá aggressive khi người ký chậm
        hoặc giữ tay ở một vị trí (ký hiệu tĩnh).
        """
        hand_landmarks = landmark[75:]
        left_hand  = hand_landmarks[:63]   # 21 landmarks * 3 coords
        right_hand = hand_landmarks[63:]   # 21 landmarks * 3 coords

        left_zero  = np.abs(left_hand).max() < 1e-4
        right_zero = np.abs(right_hand).max() < 1e-4

        self._prev_landmark = landmark

        # Chỉ background khi CẢ HAI tay đều không được detect
        return left_zero and right_zero

    @torch.no_grad()
    def _predict(self, window: np.ndarray) -> Tuple[int, float, float]:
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
        self.buffer.reset()
        self.pred_filter.reset()
        self._prev_landmark = None
        # Reset EMA shoulder smoothing cho session mới
        if self.extractor:
            self.extractor._shoulder_width_ema = None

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

        cv2.imshow(f'VSL Inference v3 [{engine.cfg.region}]', frame)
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

    parser = argparse.ArgumentParser(description='VSL Inference Engine v3')
    parser.add_argument('--region',     type=str, default='bac',
                        choices=['bac', 'nam', 'trung'])
    parser.add_argument('--model',      type=str, default=None,
                        help='Path tới .pth file (mặc định tự tìm theo region)')
    parser.add_argument('--webcam',     action='store_true')
    parser.add_argument('--video',      type=str, default=None)
    parser.add_argument('--confidence', type=float, default=0.5)
    parser.add_argument('--margin',     type=float, default=0.08)
    parser.add_argument('--window',     type=int,   default=120)
    parser.add_argument('--cooldown',   type=float, default=2.0)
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