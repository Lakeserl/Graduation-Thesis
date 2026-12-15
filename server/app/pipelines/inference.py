"""
VSL Inference Pipeline — Separated Read-Only ModelRegistry + Per-Session VSLSession
====================================================================================
Architecture (aligned with `docs/revival/01-ai-vsl-architecture.md` Section 2.1):
- `ModelBundle` + `ModelRegistry`: loads `.pth` weights and `label_map` ONCE per
  region, reads `target_frames` from checkpoint config (default 60), and NEVER
  holds mutable stream state. Safe to share across concurrent connections.
- `VSLSession`: per-connection stateful object owning its own `MotionSegmenter`,
  `PredictionFilter`, and lazy-loaded `LandmarkExtractor` (only created if JPEG/BGR
  frames are pushed). Completely eliminates multi-user state corruption.
- `VSLInferenceEngine`: clean backward-compatible wrapper delegating to
  `ModelBundle` + `VSLSession` for existing scripts and tests.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    _TORCH_AVAILABLE = True
except ImportError:  # pragma: no cover - allows pure-NumPy unit tests without torch
    torch = None  # type: ignore
    nn = None  # type: ignore
    F = None  # type: ignore
    _TORCH_AVAILABLE = False

from app.pipelines.preprocess import (
    FEATURE_SCHEMA_V1_201,
    FEATURE_SCHEMA_V1_226,
    INTERP_KIND,
    LANDMARKS_DIM,
    LANDMARKS_DIM_201,
    LANDMARKS_DIM_226,
    LEFT_SHOULDER_IDX,
    LEFT_WRIST_IDX,
    MAX_SHORT_GAP_FRAMES,
    N_HAND_LANDMARKS,
    N_TOTAL_LANDMARKS,
    N_UPPER_BODY_POSE,
    OUTLIER_CLIP_THRESHOLD,
    RIGHT_SHOULDER_IDX,
    RIGHT_WRIST_IDX,
    SMOOTHING_WINDOW,
    TARGET_FPS,
    TARGET_FRAMES,
    MotionSegmenter,
    clean_sequence,
    interpolate_linear,
    interpolate_to_target_frames,
    is_rust_available,
    normalize_landmarks,
    preprocess_window,
    repair_missing_hand_landmarks,
    schema_to_dim,
    schema_to_pose_stride,
    temporal_smooth,
    unmirror_frame,
    v1_226_to_v1_201,
)

logger = logging.getLogger(__name__)

_SERVER_ROOT = Path(__file__).resolve().parents[2]


# ══════════════════════════════════════════════════════════════════════════════
# Model Architecture — MUST match train_v3.py
# ══════════════════════════════════════════════════════════════════════════════

_BaseModule = nn.Module if (_TORCH_AVAILABLE and nn is not None and hasattr(nn, "Module")) else object


class AttentionLayer(_BaseModule):
    def __init__(self, hidden_dim, attention_dim):
        super().__init__()
        self.W = nn.Linear(hidden_dim * 2, attention_dim, bias=False)
        self.v = nn.Linear(attention_dim, 1, bias=False)

    def forward(self, lstm_out):
        score   = self.v(torch.tanh(self.W(lstm_out)))
        weights = torch.softmax(score, dim=1)
        context = (weights * lstm_out).sum(dim=1)
        return context, weights.squeeze(-1)


class VSLBiLSTM(_BaseModule):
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
# Config & Result Data Structures
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class InferenceConfig:
    # Region ('all' | 'bac' | 'nam' | 'trung')
    region          : str   = 'bac'

    # Model path (None = auto-resolve by region)
    model_path      : Optional[str] = None

    # Unified window settings (60 frames @ 15 FPS, linear)
    target_frames   : int   = TARGET_FRAMES
    window_size     : int   = TARGET_FRAMES
    stride          : int   = 6
    fps             : float = float(TARGET_FPS)

    # Prediction filter
    confidence_threshold : float = 0.65
    margin_threshold     : float = 0.20
    background_class_id  : Optional[int] = None
    top_k                : int   = 3

    # Voting / debounce
    vote_window     : int   = 3
    vote_threshold  : int   = 1
    cooldown_s      : float = 0.5

    # Motion-gated segmentation (shoulder-width & dt normalized units: SW/sec)
    motion_start_threshold : float = 0.65
    motion_stop_threshold  : float = 0.25
    idle_timeout_s         : float = 0.45
    max_sign_duration_s    : float = 8.0
    min_sign_frames        : int   = 8
    pre_roll_frames        : int   = 5
    refractory_s           : float = 0.3

    # Feature schema
    feature_schema  : str   = FEATURE_SCHEMA_V1_201
    landmark_dim    : int   = LANDMARKS_DIM_201

    def get_model_path(self) -> str:
        if self.model_path:
            return self.model_path
        return resolve_model_path(self.region)


def resolve_model_path(region: str) -> str:
    """Locate `.pth` checkpoint for region (with `'all'` falling back to `'bac'` if absent)."""
    search_regions = [region] if region != "all" else ["all", "bac"]
    for reg in search_regions:
        candidates = [
            Path(f"app/models/vsl_bilstm_{reg}_best.pth"),
            _SERVER_ROOT / "app" / "models" / f"vsl_bilstm_{reg}_best.pth",
            Path(f"models/vsl_bilstm_{reg}_best.pth"),
            Path(f"vsl_bilstm_{reg}_best.pth"),
        ]
        for p in candidates:
            if p.exists():
                return str(p)
    raise FileNotFoundError(
        f"Không tìm thấy model cho region '{region}'. "
        f"Đặt file tại: app/models/vsl_bilstm_{region}_best.pth"
    )


def _word_to_gloss(word: str) -> str:
    """Fallback gloss formatter when a checkpoint only embeds Vietnamese strings."""
    return "_".join(word.strip().upper().split()) if word else ""


@dataclass
class PredictionResult:
    word        : str
    class_id    : int
    confidence  : float
    margin      : float
    region      : str
    timestamp   : float = field(default_factory=time.time)
    top_k       : List[Dict] = field(default_factory=list)
    gloss       : str = ""
    is_signing  : bool = False
    latency_ms  : float = 0.0


# ══════════════════════════════════════════════════════════════════════════════
# LandmarkExtractor (owned per-session only when JPEG/BGR frames are used)
# ══════════════════════════════════════════════════════════════════════════════

class LandmarkExtractor:
    """
    Extract RAW 201-dim landmark vector from BGR frame via MediaPipe Holistic.
    Normalization is NEVER performed here — it is performed at window level
    in unified `preprocess_window()`.
    """

    def __init__(self):
        self.holistic = None
        self.available = False
        self._init_mediapipe()

    def _init_mediapipe(self):
        try:
            import mediapipe as mp
            self.mp_holistic = mp.solutions.holistic
            self.holistic = self.mp_holistic.Holistic(
                static_image_mode        = False,
                model_complexity         = 2,
                smooth_landmarks         = True,
                min_detection_confidence = 0.5,
                min_tracking_confidence  = 0.5,
            )
            self.available = True
            logger.info("✅ MediaPipe Holistic initialized (model_complexity=2)")
        except Exception:
            logger.warning("⚠️  MediaPipe not available")
            self.available = False

    def extract(self, frame_bgr) -> Optional[np.ndarray]:
        """Extract RAW keypoints from BGR frame (201-dim float32, or None if no pose)."""
        if not self.available or self.holistic is None:
            return None
        import cv2
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        frame_rgb.flags.writeable = False
        results   = self.holistic.process(frame_rgb)
        frame_rgb.flags.writeable = True
        return self._pack_landmarks(results)

    def _pack_landmarks(self, results) -> Optional[np.ndarray]:
        pose_kps       = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
        left_hand_kps  = np.zeros((N_HAND_LANDMARKS, 3),  dtype=np.float32)
        right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3),  dtype=np.float32)

        if not results.pose_landmarks:
            return None

        for i in range(N_UPPER_BODY_POSE):
            if i < len(results.pose_landmarks.landmark):
                lm = results.pose_landmarks.landmark[i]
                pose_kps[i] = [lm.x, lm.y, lm.z]

        if results.left_hand_landmarks:
            left_hand_kps = np.array(
                [[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark],
                dtype=np.float32,
            )

        if results.right_hand_landmarks:
            right_hand_kps = np.array(
                [[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark],
                dtype=np.float32,
            )

        return np.concatenate(
            [pose_kps, left_hand_kps, right_hand_kps]
        ).flatten().astype(np.float32)

    def close(self):
        if self.available and self.holistic is not None:
            try:
                self.holistic.close()
            finally:
                self.holistic = None
                self.available = False


# ══════════════════════════════════════════════════════════════════════════════
# Backward-Compatible SlidingWindowBuffer (backed by Rust MotionSegmenter)
# ══════════════════════════════════════════════════════════════════════════════

class SlidingWindowBuffer:
    """
    Motion-gated sign segmentation backed by `MotionSegmenter` (`vsl_core_rs`
    with exact pure-NumPy fallback).

    Preserves the historical `SlidingWindowBuffer` constructor & `push()`/`reset()`
    interface while fixing:
    - shoulder-width + dt velocity normalization
    - idle-tail trimming before window emission
    - unified `TARGET_FRAMES = 60` + linear interpolation
    """

    def __init__(
        self,
        window_size: int = TARGET_FRAMES,
        stride: int = 6,
        landmark_dim: int = LANDMARKS_DIM_201,
        motion_start_threshold: float = 0.65,
        motion_stop_threshold: float = 0.25,
        idle_timeout_s: float = 0.45,
        max_sign_duration_s: float = 8.0,
        min_sign_frames: int = 8,
        pre_roll_frames: int = 5,
        refractory_s: float = 0.3,
        target_frames: Optional[int] = None,
        pose_stride: Optional[int] = None,
        use_rust: Optional[bool] = None,
        **kwargs,
    ):
        self.landmark_dim           = int(landmark_dim)
        self.target_frames          = int(target_frames if target_frames is not None else window_size)
        self.stride                 = int(stride)
        self.motion_start_threshold = float(motion_start_threshold)
        self.motion_stop_threshold  = float(motion_stop_threshold)
        self.idle_timeout_s         = float(idle_timeout_s)
        self.max_sign_duration_s    = float(max_sign_duration_s)
        self.min_sign_frames        = int(min_sign_frames)
        self.pre_roll_frames        = int(pre_roll_frames)
        self.refractory_s           = float(refractory_s)
        self._segmenter = MotionSegmenter(
            dim=self.landmark_dim,
            pose_stride=pose_stride,
            target_frames=self.target_frames,
            motion_start_threshold=self.motion_start_threshold,
            motion_stop_threshold=self.motion_stop_threshold,
            idle_timeout_s=self.idle_timeout_s,
            max_sign_duration_s=self.max_sign_duration_s,
            min_sign_frames=self.min_sign_frames,
            pre_roll_frames=self.pre_roll_frames,
            refractory_s=self.refractory_s,
            use_rust=use_rust,
        )

    @property
    def is_signing(self) -> bool:
        return self._segmenter.is_signing

    @property
    def _is_signing(self) -> bool:
        return self._segmenter.is_signing

    @property
    def last_motion(self) -> float:
        return self._segmenter.last_motion

    @property
    def active_frames(self) -> int:
        return self._segmenter.active_frames

    @property
    def last_trimmed_frames(self) -> int:
        return self._segmenter.last_trimmed_frames

    @property
    def last_emitted_raw_frames(self) -> int:
        return self._segmenter.last_emitted_raw_frames

    def push(
        self,
        landmark: np.ndarray,
        is_background: bool = False,
        ts_s: Optional[float] = None,
    ) -> Optional[np.ndarray]:
        return self._segmenter.push(landmark, ts_s=ts_s)

    def reset(self) -> None:
        self._segmenter.reset()

    def close(self) -> None:
        self._segmenter.close()


# ══════════════════════════════════════════════════════════════════════════════
# Voting + Debounce (per-session mutable state)
# ══════════════════════════════════════════════════════════════════════════════

class PredictionFilter:
    """Per-session voting and adaptive cooldown filter."""

    def __init__(self, vote_window: int = 3, vote_threshold: int = 1, cooldown_s: float = 0.5):
        self.vote_window    = int(vote_window)
        self.vote_threshold = int(vote_threshold)
        self.cooldown_s     = float(cooldown_s)
        self.queue          = collections.deque(maxlen=self.vote_window)
        self.last_emit      : Dict[int, float] = {}

    def push(self, class_id: int, confidence: float, now: Optional[float] = None) -> Optional[int]:
        self.queue.append(class_id)

        counter = collections.Counter(self.queue)
        top_class, top_count = counter.most_common(1)[0]

        if top_count < self.vote_threshold:
            return None

        ts = time.time() if now is None else float(now)
        last_time = self.last_emit.get(top_class, -1e9)
        cd = self.cooldown_s * (0.5 if confidence > 0.7 else 1.0)
        if ts - last_time < cd:
            return None

        self.last_emit[top_class] = ts
        self.queue.clear()
        return top_class

    def reset(self) -> None:
        self.queue.clear()
        self.last_emit.clear()


# ══════════════════════════════════════════════════════════════════════════════
# Read-Only Shared ModelBundle & ModelRegistry
# ══════════════════════════════════════════════════════════════════════════════

class ModelBundle:
    """
    Immutable, thread-safe model container loaded ONCE per region/checkpoint.
    NEVER holds mutable per-connection stream buffers, filters, or MediaPipe state.
    """

    def __init__(
        self,
        region: str,
        model: object,
        label_map: Dict[str, int],
        bg_class_id: int,
        target_frames: int = TARGET_FRAMES,
        input_dim: int = LANDMARKS_DIM_201,
        device: object = "cpu",
        model_path: str = "",
        model_version: str = "v1.0.0",
        epoch: object = "?",
        val_f1: object = "?",
        predict_fn: Optional[Callable[[np.ndarray, int], Tuple[int, float, float, List[Dict]]]] = None,
    ):
        self.region        = region
        self.model         = model
        self.label_map     = dict(label_map)
        self.id_to_word    = {v: k for k, v in self.label_map.items()}
        self.bg_class_id   = int(bg_class_id)
        self.target_frames = int(target_frames)
        self.input_dim     = int(input_dim)
        self.device        = device
        self.model_path    = model_path
        self.model_version = model_version
        self.epoch         = epoch
        self.val_f1        = val_f1
        self._predict_fn   = predict_fn

    @classmethod
    def from_checkpoint(
        cls,
        region: str,
        model_path: Optional[str] = None,
        device: Optional[object] = None,
    ) -> "ModelBundle":
        if not _TORCH_AVAILABLE or torch is None:
            raise RuntimeError("PyTorch is required to load .pth model checkpoints")

        path = model_path or resolve_model_path(region)
        dev = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
        ckpt = torch.load(path, map_location=dev, weights_only=False)

        if "label_map" not in ckpt:
            raise ValueError("Checkpoint không có label_map. Dùng model train từ train_v3.py!")

        label_map = ckpt["label_map"]
        bg_class_id = int(
            ckpt.get("background_class_id", label_map.get("background", len(label_map) - 1))
        )
        config = ckpt.get("config", {}) or {}

        # Read target_frames from checkpoint config, defaulting to unified TARGET_FRAMES (60)
        target_frames = TARGET_FRAMES
        for k in ("target_frames", "max_frames", "seq_len"):
            v = config.get(k)
            if isinstance(v, (int, float)) and int(v) > 0:
                target_frames = int(v)
                break

        input_dim = int(config.get("input_dim", LANDMARKS_DIM_201))

        model = VSLBiLSTM(
            input_dim     = input_dim,
            hidden_dim    = int(config.get("hidden_dim",    256)),
            num_layers    = int(config.get("num_layers",    3)),
            num_classes   = int(config.get("num_classes",   len(label_map))),
            dropout       = float(config.get("dropout",     0.3)),
            attention_dim = int(config.get("attention_dim", 128)),
        )
        model.load_state_dict(ckpt["model_state"])
        model.to(dev)
        model.eval()
        for p in model.parameters():
            p.requires_grad_(False)

        epoch = ckpt.get("epoch", "?")
        val_f1 = ckpt.get("val_f1", "?")
        model_version = str(ckpt.get("model_version", f"bilstm-{region}-e{epoch}"))

        logger.info(
            f"✅ ModelBundle loaded (read-only) | region={region} path={path} "
            f"classes={len(label_map)} target_frames={target_frames} input_dim={input_dim} "
            f"epoch={epoch} val_f1={val_f1} device={dev}"
        )

        return cls(
            region=region,
            model=model,
            label_map=label_map,
            bg_class_id=bg_class_id,
            target_frames=target_frames,
            input_dim=input_dim,
            device=dev,
            model_path=str(path),
            model_version=model_version,
            epoch=epoch,
            val_f1=val_f1,
        )

    def _adapt_window(self, window: np.ndarray) -> np.ndarray:
        """Ensure `(target_frames, input_dim)` shape, transparently adapting `v1_226 -> v1_201` if needed."""
        w = np.asarray(window, dtype=np.float32)
        if w.ndim != 2:
            raise ValueError(f"Expected 2D window, got shape {w.shape}")
        if w.shape[1] == LANDMARKS_DIM_226 and self.input_dim == LANDMARKS_DIM_201:
            w = v1_226_to_v1_201(w)
        elif w.shape[1] != self.input_dim:
            if w.shape[1] > self.input_dim:
                w = w[:, : self.input_dim]
            else:
                pad = np.zeros((w.shape[0], self.input_dim - w.shape[1]), dtype=np.float32)
                w = np.concatenate([w, pad], axis=1)
        if w.shape[0] != self.target_frames:
            w = interpolate_linear(w, target_frames=self.target_frames)
        return np.ascontiguousarray(w, dtype=np.float32)

    def predict_window(
        self,
        window: np.ndarray,
        top_k: int = 3,
    ) -> Tuple[int, float, float, List[Dict]]:
        """
        Thread-safe forward pass on a preprocessed window.
        Returns `(class_id, confidence, margin, top_k_candidates)`.
        """
        w = self._adapt_window(window)

        if self._predict_fn is not None:
            return self._predict_fn(w, top_k)

        if not _TORCH_AVAILABLE or torch is None:
            raise RuntimeError("PyTorch is required for model inference")

        with torch.no_grad():
            x = torch.from_numpy(w).unsqueeze(0).to(self.device)
            logits, _ = self.model(x)
            probs = F.softmax(logits, dim=-1)[0]
            k = min(max(2, int(top_k)), int(probs.shape[-1]))
            top_probs, top_ids = probs.topk(k)

        ids_list = [int(i.item()) for i in top_ids]
        probs_list = [float(p.item()) for p in top_probs]

        class_id = ids_list[0]
        confidence = probs_list[0]
        margin = probs_list[0] - (probs_list[1] if len(probs_list) > 1 else 0.0)

        candidates = [
            {
                "word": self.id_to_word.get(cid, f"class_{cid}"),
                "gloss": _word_to_gloss(self.id_to_word.get(cid, f"class_{cid}")),
                "class_id": cid,
                "confidence": round(prob, 4),
            }
            for cid, prob in zip(ids_list[: max(1, int(top_k))], probs_list[: max(1, int(top_k))])
        ]
        return class_id, confidence, margin, candidates


class ModelRegistry:
    """Thread-safe cache of read-only `ModelBundle` instances."""

    def __init__(self):
        self._lock = threading.Lock()
        self._bundles: Dict[str, ModelBundle] = {}

    def _cache_key(self, region: str, model_path: Optional[str]) -> str:
        return f"{region}::{model_path}" if model_path else region

    def get_or_load(self, region: str, model_path: Optional[str] = None) -> ModelBundle:
        key = self._cache_key(region, model_path)
        with self._lock:
            existing = self._bundles.get(key)
            if existing is not None:
                return existing

        # Load outside lock to avoid blocking concurrent status checks
        bundle = ModelBundle.from_checkpoint(region=region, model_path=model_path)
        with self._lock:
            self._bundles.setdefault(key, bundle)
            return self._bundles[key]

    def register(self, key: str, bundle: ModelBundle) -> None:
        """Manually register a ModelBundle (useful for tests or preloaded ONNX/custom models)."""
        with self._lock:
            self._bundles[key] = bundle

    def is_loaded(self, region: str) -> bool:
        with self._lock:
            return region in self._bundles

    def loaded_keys(self) -> List[str]:
        with self._lock:
            return list(self._bundles.keys())

    def status(self) -> Dict[str, Dict]:
        with self._lock:
            loaded_snapshot = dict(self._bundles)
        result: Dict[str, Dict] = {}
        for region in ("all", "bac", "nam", "trung"):
            p = _SERVER_ROOT / "app" / "models" / f"vsl_bilstm_{region}_best.pth"
            bundle = loaded_snapshot.get(region)
            result[region] = {
                "model_exists": p.exists(),
                "loaded": bundle is not None,
                "target_frames": bundle.target_frames if bundle is not None else TARGET_FRAMES,
                "input_dim": bundle.input_dim if bundle is not None else LANDMARKS_DIM_201,
                "num_classes": len(bundle.label_map) if bundle is not None else 0,
                "model_version": bundle.model_version if bundle is not None else None,
            }
        return result

    def clear(self) -> None:
        with self._lock:
            self._bundles.clear()


_GLOBAL_MODEL_REGISTRY = ModelRegistry()


def get_model_registry() -> ModelRegistry:
    return _GLOBAL_MODEL_REGISTRY


# ══════════════════════════════════════════════════════════════════════════════
# Per-Connection Stateful VSLSession (100% Isolated Per User/Stream)
# ══════════════════════════════════════════════════════════════════════════════

class VSLSession:
    """
    Per-connection stateful VSL recognition session.

    Owns its own isolated `MotionSegmenter`, `PredictionFilter`, and lazy
    `LandmarkExtractor` (only instantiated if `push_frame` is called).
    References a shared, read-only `ModelBundle`.
    """

    def __init__(
        self,
        bundle: ModelBundle,
        config: Optional[InferenceConfig] = None,
        *,
        region: Optional[str] = None,
        fps: Optional[float] = None,
        mirrored: bool = False,
        top_k: Optional[int] = None,
        feature_schema: Optional[str] = None,
        session_id: Optional[str] = None,
        extractor_factory: Optional[Callable[[], LandmarkExtractor]] = None,
        use_rust: Optional[bool] = None,
    ):
        self.bundle = bundle
        self.cfg = config or InferenceConfig(region=region or bundle.region)
        self.session_id = session_id or f"sess_{uuid.uuid4().hex[:16]}"
        self.region = region or self.cfg.region
        self.fps = float(fps if fps is not None else self.cfg.fps)
        self.mirrored = bool(mirrored)
        self.top_k = int(top_k if top_k is not None else self.cfg.top_k)
        self.feature_schema = feature_schema or self.cfg.feature_schema
        self.dim = schema_to_dim(self.feature_schema)
        self.pose_stride = schema_to_pose_stride(self.feature_schema)
        self.target_frames = bundle.target_frames
        self._extractor_factory = extractor_factory or LandmarkExtractor
        self.extractor: Optional[LandmarkExtractor] = None
        self._user_profile: Optional[Dict] = None

        self.segmenter = MotionSegmenter(
            dim=self.dim,
            pose_stride=self.pose_stride,
            target_frames=self.target_frames,
            motion_start_threshold=self.cfg.motion_start_threshold,
            motion_stop_threshold=self.cfg.motion_stop_threshold,
            idle_timeout_s=self.cfg.idle_timeout_s,
            max_sign_duration_s=self.cfg.max_sign_duration_s,
            min_sign_frames=self.cfg.min_sign_frames,
            pre_roll_frames=self.cfg.pre_roll_frames,
            refractory_s=self.cfg.refractory_s,
            use_rust=use_rust,
        )
        self.pred_filter = PredictionFilter(
            vote_window=self.cfg.vote_window,
            vote_threshold=self.cfg.vote_threshold,
            cooldown_s=self.cfg.cooldown_s,
        )

    @property
    def is_signing(self) -> bool:
        return self.segmenter.is_signing

    @property
    def last_motion(self) -> float:
        return self.segmenter.last_motion

    def set_user_profile(self, user_profile: Dict) -> None:
        self._user_profile = dict(user_profile)

    def _ensure_extractor(self) -> LandmarkExtractor:
        if self.extractor is None:
            self.extractor = self._extractor_factory()
        return self.extractor

    def push_frame(
        self,
        frame_bgr: np.ndarray,
        ts_s: Optional[float] = None,
    ) -> Optional[PredictionResult]:
        """Extract raw landmarks from a BGR frame and push into this session's segmenter."""
        extractor = self._ensure_extractor()
        landmark = extractor.extract(frame_bgr)
        if landmark is None:
            return None
        return self.push_landmark(landmark, ts_s=ts_s)

    def push_landmark(
        self,
        landmark: np.ndarray,
        ts_s: Optional[float] = None,
    ) -> Optional[PredictionResult]:
        """Push one RAW landmark vector (`v1_226` or `v1_201`) into this isolated session."""
        lm = np.asarray(landmark, dtype=np.float32).reshape(-1)
        if lm.shape[0] == LANDMARKS_DIM_226 and self.dim == LANDMARKS_DIM_201:
            lm = v1_226_to_v1_201(lm)

        if self.mirrored:
            lm = unmirror_frame(lm, pose_stride=self.pose_stride)

        t0 = time.perf_counter()
        window = self.segmenter.push(lm, ts_s=ts_s)
        if window is None:
            return None

        return self._classify_window(window, t0=t0, now=ts_s)

    def _classify_window(
        self,
        window: np.ndarray,
        t0: Optional[float] = None,
        now: Optional[float] = None,
    ) -> Optional[PredictionResult]:
        class_id, confidence, margin, top_k = self.bundle.predict_window(window, top_k=self.top_k)
        latency_ms = (time.perf_counter() - t0) * 1000.0 if t0 is not None else 0.0

        word = self.bundle.id_to_word.get(class_id, f"class_{class_id}")
        logger.debug(
            f"[PRED sess={self.session_id}] {word} conf={confidence:.3f} margin={margin:.3f}"
        )

        # Filter background class
        if class_id == self.bundle.bg_class_id:
            return None

        # Filter low confidence / small margin
        if confidence < self.cfg.confidence_threshold:
            return None
        if margin < self.cfg.margin_threshold:
            return None

        # Per-session voting + debounce
        emitted = self.pred_filter.push(class_id, confidence, now=now)
        if emitted is None:
            return None

        emitted_word = self.bundle.id_to_word.get(emitted, f"class_{emitted}")
        logger.info(f"✅ [sess={self.session_id}] '{emitted_word}' conf={confidence:.3f}")
        return PredictionResult(
            word=emitted_word,
            class_id=emitted,
            confidence=confidence,
            margin=margin,
            region=self.region,
            top_k=top_k,
            gloss=_word_to_gloss(emitted_word),
            is_signing=self.is_signing,
            latency_ms=latency_ms,
        )

    def reset(self) -> None:
        self.segmenter.reset()
        self.pred_filter.reset()

    def close(self) -> None:
        self.segmenter.close()
        if self.extractor is not None:
            self.extractor.close()
            self.extractor = None

    def __enter__(self) -> "VSLSession":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


# ══════════════════════════════════════════════════════════════════════════════
# Backward-Compatible Wrapper: VSLInferenceEngine
# ══════════════════════════════════════════════════════════════════════════════

class VSLInferenceEngine:
    """
    Backward-compatible facade delegating to read-only `ModelBundle` + isolated `VSLSession`.
    Preserves legacy scripts/tests (`engine.load()`, `push_frame()`, `push_landmark()`,
    `get_top_k()`, `reset()`, `set_user_profile()`).
    """

    def __init__(self, config: Optional[InferenceConfig] = None):
        self.cfg = config or InferenceConfig()
        self.bundle: Optional[ModelBundle] = None
        self.session: Optional[VSLSession] = None

        # Legacy attribute mirrors
        self.model = None
        self.label_map: Dict[str, int] = {}
        self.id_to_word: Dict[int, str] = {}
        self.device = (
            torch.device("cuda" if torch.cuda.is_available() else "cpu")
            if (_TORCH_AVAILABLE and torch is not None and hasattr(torch, "device"))
            else "cpu"
        )
        self.extractor: Optional[LandmarkExtractor] = None
        self.buffer = SlidingWindowBuffer(
            window_size=self.cfg.target_frames,
            stride=self.cfg.stride,
            landmark_dim=self.cfg.landmark_dim,
            motion_start_threshold=self.cfg.motion_start_threshold,
            motion_stop_threshold=self.cfg.motion_stop_threshold,
            idle_timeout_s=self.cfg.idle_timeout_s,
            max_sign_duration_s=self.cfg.max_sign_duration_s,
            min_sign_frames=self.cfg.min_sign_frames,
            pre_roll_frames=self.cfg.pre_roll_frames,
            refractory_s=self.cfg.refractory_s,
        )
        self.pred_filter = PredictionFilter(
            vote_window=self.cfg.vote_window,
            vote_threshold=self.cfg.vote_threshold,
            cooldown_s=self.cfg.cooldown_s,
        )
        self._loaded = False
        self._bg_class_id: Optional[int] = None
        self._user_profile: Optional[Dict] = None

    def load(self):
        """Load shared read-only ModelBundle and initialize an isolated VSLSession."""
        registry = get_model_registry()
        self.bundle = registry.get_or_load(self.cfg.region, model_path=self.cfg.model_path)
        self.model = self.bundle.model
        self.label_map = self.bundle.label_map
        self.id_to_word = self.bundle.id_to_word
        self._bg_class_id = self.bundle.bg_class_id
        self.cfg.background_class_id = self.bundle.bg_class_id
        self.cfg.target_frames = self.bundle.target_frames

        self.session = VSLSession(
            bundle=self.bundle,
            config=self.cfg,
            region=self.cfg.region,
            feature_schema=self.cfg.feature_schema,
        )
        self.extractor = self.session._ensure_extractor()
        self._loaded = True
        logger.info(
            f"✅ VSLInferenceEngine ready | region={self.cfg.region} | "
            f"classes={len(self.id_to_word)} | target_frames={self.bundle.target_frames} | "
            f"rust_core={is_rust_available()}"
        )

    def set_user_profile(self, user_profile: Dict):
        self._user_profile = user_profile
        if self.session is not None:
            self.session.set_user_profile(user_profile)

    def push_frame(self, frame_bgr, ts_s: Optional[float] = None) -> Optional[PredictionResult]:
        assert self._loaded and self.session is not None, "Gọi engine.load() trước!"
        return self.session.push_frame(frame_bgr, ts_s=ts_s)

    def push_landmark(self, landmark: np.ndarray, ts_s: Optional[float] = None) -> Optional[PredictionResult]:
        assert self._loaded and self.session is not None, "Gọi engine.load() trước!"
        return self.session.push_landmark(landmark, ts_s=ts_s)

    def get_top_k(self, window: np.ndarray, k: int = 5) -> List[Dict]:
        assert self._loaded and self.bundle is not None, "Gọi engine.load() trước!"
        _, _, _, candidates = self.bundle.predict_window(window, top_k=k)
        return candidates

    def reset(self):
        if self.session is not None:
            self.session.reset()
        self.buffer.reset()
        self.pred_filter.reset()

    def close(self):
        if self.session is not None:
            self.session.close()
        self.buffer.close()


# ══════════════════════════════════════════════════════════════════════════════
# Test utilities (preserved for manual webcam/video scripts)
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

        cv2.imshow(f'VSL Inference [{engine.cfg.region}]', frame)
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
        result = engine.push_frame(frame, ts_s=frame_idx / fps)
        if result:
            elapsed = time.time() - t_start
            print(f"  [{elapsed:6.2f}s] Frame {frame_idx:4d} → "
                  f"'{result.word}' (conf={result.confidence:.3f})")
            predictions.append(result)
        frame_idx += 1

    cap.release()
    print(f"\nTotal predictions: {len(predictions)}")
    return predictions
