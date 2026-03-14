"""
inference.py
============
VSL Real-time Inference Engine
- Load Bi-LSTM + Attention model
- Sliding window (120 frames, stride=10)
- Voting queue (5 predictions)
- Debounce (cooldown 2s)

Dùng cho:
  1. Standalone test: python inference.py --video test.mp4
  2. FastAPI WebSocket: import VSLInferenceEngine
"""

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
# Model (copy từ train.py — phải giống hệt)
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
# Inference Config
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class InferenceConfig:
    # Model
    model_path      : str   = 'app/models/vsl_bilstm_best.pth'
    label_map_path  : str   = 'data/Dataset_Processed_v2/label_map.json'

    # Sliding window
    window_size     : int   = 120       # frames per window
    stride          : int   = 10        # frames to slide per step (~0.33s @ 30fps)

    # Prediction filter
    confidence_threshold : float = 0.6  # min softmax prob để accept prediction
    background_class_id  : int   = 489  # class id của background

    # Voting / debounce
    vote_window     : int   = 5         # số predictions giữ trong queue
    vote_threshold  : int   = 3         # cần ≥ N/vote_window giống nhau để emit
    cooldown_s      : float = 2.0       # không emit cùng 1 từ trong N giây

    # MediaPipe
    landmark_dim    : int   = 201       # 33*3 pose + 21*3 left + 21*3 right


# ══════════════════════════════════════════════════════════════════════════════
# MediaPipe Landmark Extractor
# ══════════════════════════════════════════════════════════════════════════════

class LandmarkExtractor:
    """
    Extract 201-dim landmark vector từ 1 frame ảnh.
    Giống hệt cách data_processor_v2.py extract.
    """
    POSE_DIM     = 33 * 3   # 99
    HAND_DIM     = 21 * 3   # 63
    TOTAL_DIM    = POSE_DIM + HAND_DIM * 2  # 225... nhưng chúng ta dùng 201

    # Note: data_processor_v2 dùng 201 = pose(33*3=99) + left(21*3=63) + right(21*3=63) = 225
    # Kiểm tra lại — nếu 201 thì có thể chỉ dùng một phần pose
    # Xem statistics.json hoặc check shape của .npy file để confirm

    def __init__(self):
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.mp_holistic  = mp.solutions.holistic
            self.holistic = self.mp_holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,       # tăng từ 1 → 2
                smooth_landmarks         = True,
                min_detection_confidence = 0.3,     # giảm từ 0.5 → 0.3
                min_tracking_confidence  = 0.3,     # giảm từ 0.5 → 0.3
            )
            self.available = True
            logger.info("✅ MediaPipe Holistic initialized")
        except ImportError:
            logger.warning("⚠️  MediaPipe not available")
            self.available = False

    def extract(self, frame_bgr) -> Optional[np.ndarray]:
        """
        Args:
            frame_bgr: numpy array (H, W, 3) BGR từ OpenCV
        Returns:
            landmarks: (201,) float32 hoặc None nếu không detect được
        """
        if not self.available:
            return None

        import cv2
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results   = self.holistic.process(frame_rgb)

        return self._pack_landmarks(results)

    def extract_from_rgb(self, frame_rgb) -> Optional[np.ndarray]:
        """Dùng khi frame đã là RGB (từ WebSocket/browser)."""
        if not self.available:
            return None
        results = self.holistic.process(frame_rgb)
        return self._pack_landmarks(results)

    # Giống data_processor_v2.py
    N_UPPER_BODY_POSE = 25   # chỉ lấy 25 pose landmarks đầu tiên
    N_HAND_LANDMARKS  = 21
    LEFT_SHOULDER_IDX = 11
    RIGHT_SHOULDER_IDX= 12

    def _pack_landmarks(self, results) -> np.ndarray:
        """
        Pack landmarks thành vector 201-dim.
        Giống hệt extract_keypoints() + normalize_landmarks() trong data_processor_v2.py:
          - Pose: chỉ lấy 25 landmarks đầu (N_UPPER_BODY_POSE=25) → 75 dims
          - Left hand: 21*3 = 63 dims
          - Right hand: 21*3 = 63 dims
          - Tổng: 75 + 63 + 63 = 201 ✅
          - Normalize: center về vai, chia cho shoulder_width
        """
        # Pose: chỉ 25 landmarks đầu x 3 = 75 dims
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

        # Concat → (67, 3) → flatten → (201,)
        frame = np.concatenate([pose, left, right], axis=0)  # (67, 3)

        # Normalize giống data_processor_v2.normalize_landmarks()
        ls    = frame[self.LEFT_SHOULDER_IDX,  :3]
        rs    = frame[self.RIGHT_SHOULDER_IDX, :3]
        center          = (ls + rs) / 2.0
        shoulder_width  = np.linalg.norm(ls - rs)
        if shoulder_width < 1e-6:
            shoulder_width = 1.0
        frame = (frame - center) / shoulder_width

        return frame.flatten().astype(np.float32)  # (201,)

    def close(self):
        if self.available:
            self.holistic.close()


# ══════════════════════════════════════════════════════════════════════════════
# Sliding Window Buffer
# ══════════════════════════════════════════════════════════════════════════════

class SlidingWindowBuffer:
    """
    Buffer landmarks theo sliding window.
    Khi đủ window_size frames → emit window → slide stride frames.
    """
    def __init__(self, window_size: int = 120, stride: int = 10, landmark_dim: int = 201):
        self.window_size  = window_size
        self.stride       = stride
        self.landmark_dim = landmark_dim
        self.buffer       = collections.deque(maxlen=window_size)
        self.frame_count  = 0

    def push(self, landmark: np.ndarray) -> Optional[np.ndarray]:
        """
        Push 1 frame landmark vào buffer.
        Returns: window (120, 201) nếu đủ frames VÀ đến stride step, else None
        """
        # Đảm bảo đúng dim
        if len(landmark) > self.landmark_dim:
            landmark = landmark[:self.landmark_dim]
        elif len(landmark) < self.landmark_dim:
            landmark = np.pad(landmark, (0, self.landmark_dim - len(landmark)))

        self.buffer.append(landmark.astype(np.float32))
        self.frame_count += 1

        # Emit khi: buffer đầy VÀ đúng stride step
        if (len(self.buffer) == self.window_size and
                self.frame_count % self.stride == 0):
            window = np.array(self.buffer, dtype=np.float32)  # (120, 201)
            return window
        return None

    def reset(self):
        self.buffer.clear()
        self.frame_count = 0


# ══════════════════════════════════════════════════════════════════════════════
# Voting + Debounce
# ══════════════════════════════════════════════════════════════════════════════

class PredictionFilter:
    """
    Voting: giữ queue 5 predictions, emit nếu ≥3 giống nhau.
    Debounce: không emit cùng 1 từ trong 2 giây.
    """
    def __init__(self, vote_window=5, vote_threshold=3, cooldown_s=2.0):
        self.vote_window   = vote_window
        self.vote_threshold= vote_threshold
        self.cooldown_s    = cooldown_s
        self.queue         = collections.deque(maxlen=vote_window)
        self.last_emit     : Dict[int, float] = {}  # class_id → timestamp

    def push(self, class_id: int, confidence: float) -> Optional[int]:
        """
        Returns: class_id nếu nên emit, else None
        """
        self.queue.append(class_id)

        if len(self.queue) < self.vote_window:
            return None

        # Đếm vote
        counter    = collections.Counter(self.queue)
        top_class, top_count = counter.most_common(1)[0]

        if top_count < self.vote_threshold:
            return None

        # Debounce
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
# Main Inference Engine
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class PredictionResult:
    word        : str
    class_id    : int
    confidence  : float
    timestamp   : float = field(default_factory=time.time)


class VSLInferenceEngine:
    """
    Main engine dùng cho FastAPI WebSocket.

    Usage:
        engine = VSLInferenceEngine()
        engine.load()

        # Với mỗi frame từ video call:
        result = engine.push_frame(frame_bgr)
        if result:
            print(f"Predicted: {result.word} ({result.confidence:.2f})")
    """

    def __init__(self, config: InferenceConfig = None):
        self.cfg        = config or InferenceConfig()
        self.model      = None
        self.label_map  = {}      # word → id
        self.id_to_word = {}      # id → word
        self.device     = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        self.extractor  = None
        self.buffer     = SlidingWindowBuffer(
            window_size  = self.cfg.window_size,
            stride       = self.cfg.stride,
            landmark_dim = self.cfg.landmark_dim,
        )
        self.pred_filter = PredictionFilter(
            vote_window  = self.cfg.vote_window,
            vote_threshold = self.cfg.vote_threshold,
            cooldown_s   = self.cfg.cooldown_s,
        )

        self._loaded = False

    def load(self):
        """Load model + label map. Gọi 1 lần khi start server."""
        self._load_label_map()
        self._load_model()
        self.extractor = LandmarkExtractor()
        self._loaded   = True
        logger.info(f"✅ VSLInferenceEngine ready ({len(self.id_to_word)} classes, device={self.device})")

    def _load_label_map(self):
        path = Path(self.cfg.label_map_path)
        if not path.exists():
            raise FileNotFoundError(f"label_map.json not found: {path}")
        with open(path, 'r', encoding='utf-8') as f:
            self.label_map  = json.load(f)
        self.id_to_word = {v: k for k, v in self.label_map.items()}
        logger.info(f"  Loaded {len(self.label_map)} classes from {path}")

    def _load_model(self):
        path = Path(self.cfg.model_path)
        if not path.exists():
            raise FileNotFoundError(f"Model checkpoint not found: {path}")

        ckpt   = torch.load(path, map_location=self.device)
        config = ckpt.get('config', {})

        self.model = VSLBiLSTM(
            input_dim     = config.get('input_dim',     201),
            hidden_dim    = config.get('hidden_dim',    256),
            num_layers    = config.get('num_layers',    3),
            num_classes   = config.get('num_classes',   490),
            dropout       = config.get('dropout',       0.3),
            attention_dim = config.get('attention_dim', 128),
        )
        self.model.load_state_dict(ckpt['model_state'])
        self.model.to(self.device)
        self.model.eval()

        epoch = ckpt.get('epoch', '?')
        logger.info(f"  Loaded model from {path} (epoch {epoch})")

    def push_frame(self, frame_bgr) -> Optional[PredictionResult]:
        """
        Push 1 frame BGR vào engine.
        Returns: PredictionResult nếu có từ mới, else None.

        Gọi trong vòng lặp video / WebSocket handler.
        """
        assert self._loaded, "Gọi engine.load() trước"

        # 1. Extract landmarks
        landmark = self.extractor.extract(frame_bgr)
        if landmark is None:
            landmark = np.zeros(self.cfg.landmark_dim, dtype=np.float32)

        # 2. Push vào sliding window buffer
        window = self.buffer.push(landmark)
        if window is None:
            return None  # Chưa đủ frames

        # 3. Model inference
        class_id, confidence = self._predict(window)
        
        word = self.id_to_word.get(class_id, f'class_{class_id}')
        print(f"[RAW] {word} conf={confidence:.3f}", flush=True)

        # 4. Bỏ qua background
        if class_id == self.cfg.background_class_id:
            return None

        # 5. Bỏ qua low confidence
        if confidence < self.cfg.confidence_threshold:
            return None

        # 6. Voting + debounce
        emitted = self.pred_filter.push(class_id, confidence)
        if emitted is None:
            return None

        word = self.id_to_word.get(emitted, f'class_{emitted}')
        return PredictionResult(
            word       = word,
            class_id   = emitted,
            confidence = confidence,
        )

    def push_landmark(self, landmark: np.ndarray) -> Optional[PredictionResult]:
        """
        Push landmark vector đã extract sẵn (201-dim).
        Dùng khi MediaPipe chạy ở client (browser) và gửi landmarks qua WebSocket.
        """
        assert self._loaded, "Gọi engine.load() trước"

        window = self.buffer.push(landmark)
        if window is None:
            return None

        class_id, confidence = self._predict(window)

        if class_id == self.cfg.background_class_id:
            return None
        if confidence < self.cfg.confidence_threshold:
            return None

        emitted = self.pred_filter.push(class_id, confidence)
        if emitted is None:
            return None

        word = self.id_to_word.get(emitted, f'class_{emitted}')
        return PredictionResult(
            word       = word,
            class_id   = emitted,
            confidence = confidence,
        )

    @torch.no_grad()
    def _predict(self, window: np.ndarray) -> Tuple[int, float]:
        """
        Args:
            window: (120, 201) float32
        Returns:
            (class_id, confidence)
        """
        x      = torch.from_numpy(window).unsqueeze(0).to(self.device)  # (1, 120, 201)
        logits, _ = self.model(x)
        probs  = F.softmax(logits, dim=-1)[0]

        class_id   = probs.argmax().item()
        confidence = probs[class_id].item()
        return class_id, confidence

    def reset(self):
        """Reset buffer và filter. Gọi khi bắt đầu session mới."""
        self.buffer.reset()
        self.pred_filter.reset()

    def get_top_k(self, window: np.ndarray, k: int = 5) -> List[Dict]:
        """
        Trả về top-k predictions với confidence.
        Dùng để debug hoặc hiển thị alternatives.
        """
        x      = torch.from_numpy(window).unsqueeze(0).to(self.device)
        with torch.no_grad():
            logits, _ = self.model(x)
        probs  = F.softmax(logits, dim=-1)[0]

        top_probs, top_ids = probs.topk(k)
        return [
            {
                'word':       self.id_to_word.get(idx.item(), f'class_{idx.item()}'),
                'class_id':   idx.item(),
                'confidence': prob.item(),
            }
            for prob, idx in zip(top_probs, top_ids)
        ]


# ══════════════════════════════════════════════════════════════════════════════
# Standalone test: python inference.py --video test.mp4
# ══════════════════════════════════════════════════════════════════════════════

def test_with_video(video_path: str, engine: VSLInferenceEngine):
    """Test inference với video file."""
    try:
        import cv2
    except ImportError:
        print("pip install opencv-python")
        return

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Không mở được video: {video_path}")
        return

    fps         = cap.get(cv2.CAP_PROP_FPS) or 30
    total_frames= int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"Video: {video_path} | FPS={fps:.1f} | Frames={total_frames}")
    print(f"{'='*50}")

    frame_idx   = 0
    predictions = []
    t_start     = time.time()

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        result = engine.push_frame(frame)
        if result:
            elapsed = time.time() - t_start
            print(f"  [{elapsed:6.2f}s] Frame {frame_idx:4d} → '{result.word}' "
                  f"(conf={result.confidence:.3f})")
            predictions.append(result)

        frame_idx += 1

    cap.release()
    elapsed = time.time() - t_start
    print(f"{'='*50}")
    print(f"Tổng: {frame_idx} frames | {elapsed:.2f}s | {frame_idx/elapsed:.1f} FPS")
    print(f"Predicted {len(predictions)} words: {[r.word for r in predictions]}")


def test_with_webcam(engine: VSLInferenceEngine):
    """Test real-time với webcam."""
    try:
        import cv2
    except ImportError:
        print("pip install opencv-python")
        return

    cap = cv2.VideoCapture(0)
    print("Webcam test — nhấn 'q' để thoát, 'r' để reset")
    print("="*50)

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        result = engine.push_frame(frame)
        if result:
            print(f"  → '{result.word}' (conf={result.confidence:.3f})")

        # Hiển thị frame
        cv2.imshow('VSL Inference', frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('r'):
            engine.reset()
            print("  [Reset buffer]")

    cap.release()
    cv2.destroyAllWindows()


if __name__ == '__main__':
    import argparse
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description='VSL Inference Engine')
    parser.add_argument('--video',      type=str, default=None, help='Path to video file')
    parser.add_argument('--webcam',     action='store_true',    help='Test với webcam')
    parser.add_argument('--model',      type=str, default='app/models/vsl_bilstm_best.pth')
    parser.add_argument('--label_map',  type=str, default='data/Dataset_Processed_v2/label_map.json')
    parser.add_argument('--confidence', type=float, default=0.6)
    parser.add_argument('--cooldown',   type=float, default=2.0)
    args = parser.parse_args()

    cfg = InferenceConfig(
        model_path           = args.model,
        label_map_path       = args.label_map,
        confidence_threshold = args.confidence,
        cooldown_s           = args.cooldown,
    )

    engine = VSLInferenceEngine(cfg)
    engine.load()

    if args.video:
        test_with_video(args.video, engine)
    elif args.webcam:
        test_with_webcam(engine)
    else:
        print("Dùng: python inference.py --video test.mp4")
        print("      python inference.py --webcam")