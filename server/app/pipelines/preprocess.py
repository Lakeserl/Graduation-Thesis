"""
Unified VSL Preprocessing & Motion Segmentation Module (Single Source of Truth)
==============================================================================
Aligned with `docs/revival/01-ai-vsl-architecture.md` Section 2.1–2.2.

Constants:
- `TARGET_FRAMES = 60`
- `INTERP_KIND = 'linear'`
- `TARGET_FPS = 15`
- Supports both canonical `v1_226` (25 pose x 4 + 21 LH x 3 + 21 RH x 3)
  and legacy `v1_201` (25 pose x 3 + 21 LH x 3 + 21 RH x 3).

Hot-path preprocessing (`preprocess_window`) and sign boundary detection
(`MotionSegmenter`) delegate to `app.pipelines.rust_bridge` (GIL-free Rust
`vsl_core_rs` via ctypes with exact pure-NumPy fallback).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from app.pipelines.rust_bridge import (
    DEFAULT_CLIP_THRESHOLD,
    DEFAULT_MAX_GAP,
    DEFAULT_SMOOTH_WINDOW,
    DEFAULT_TARGET_FRAMES,
    DIM_V1_201,
    DIM_V1_226,
    DIM_V1_280,
    LEFT_SHOULDER_IDX,
    LEFT_WRIST_IDX,
    N_HAND_LANDMARKS,
    N_UPPER_BODY_POSE,
    RIGHT_SHOULDER_IDX,
    RIGHT_WRIST_IDX,
    RustMotionSegmenter,
    clean_sequence as _rb_clean_sequence,
    get_rust_lib_path,
    interpolate_linear as _rb_interpolate_linear,
    is_rust_available,
    normalize_landmarks as _rb_normalize_landmarks,
    preprocess_window as _rb_preprocess_window,
    repair_missing_hand_landmarks as _rb_repair_missing_hand_landmarks,
)

# ══════════════════════════════════════════════════════════════════════════════
# Canonical Unified Constants
# ══════════════════════════════════════════════════════════════════════════════

TARGET_FRAMES: int = DEFAULT_TARGET_FRAMES  # 60
INTERP_KIND: str = "linear"
TARGET_FPS: int = 15

FEATURE_SCHEMA_V1_226: str = "v1_226"
FEATURE_SCHEMA_V1_201: str = "v1_201"

N_TOTAL_LANDMARKS: int = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2  # 67
LANDMARKS_DIM_201: int = DIM_V1_201  # 201
LANDMARKS_DIM_226: int = DIM_V1_226  # 226
LANDMARKS_DIM_280: int = DIM_V1_280  # 280
LANDMARKS_DIM: int = LANDMARKS_DIM_201  # Legacy alias

OUTLIER_CLIP_THRESHOLD: float = DEFAULT_CLIP_THRESHOLD  # 5.0
SMOOTHING_WINDOW: int = DEFAULT_SMOOTH_WINDOW  # 3
MAX_SHORT_GAP_FRAMES: int = DEFAULT_MAX_GAP  # 2

# Symmetric MediaPipe upper-body pose pairs for anatomical un-mirroring
POSE_MIRROR_PAIRS = (
    (1, 4),
    (2, 5),
    (3, 6),
    (7, 8),
    (9, 10),
    (11, 12),
    (13, 14),
    (15, 16),
    (17, 18),
    (19, 20),
    (21, 22),
    (23, 24),
)


def schema_to_dim(feature_schema: str) -> int:
    if feature_schema == FEATURE_SCHEMA_V1_226:
        return LANDMARKS_DIM_226
    if feature_schema == FEATURE_SCHEMA_V1_201:
        return LANDMARKS_DIM_201
    raise ValueError(f"Unsupported feature_schema: {feature_schema!r}")


def schema_to_pose_stride(feature_schema: str) -> int:
    if feature_schema == FEATURE_SCHEMA_V1_226:
        return 4
    if feature_schema == FEATURE_SCHEMA_V1_201:
        return 3
    raise ValueError(f"Unsupported feature_schema: {feature_schema!r}")


# ══════════════════════════════════════════════════════════════════════════════
# Delegated Hot-Path Functions (Rust vsl_core_rs with NumPy fallback)
# ══════════════════════════════════════════════════════════════════════════════

def repair_missing_hand_landmarks(
    sequence: Any,
    max_gap: int = MAX_SHORT_GAP_FRAMES,
    pose_dims: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    return np.asarray(
        _rb_repair_missing_hand_landmarks(
            sequence, max_gap=max_gap, pose_dims=pose_dims, use_rust=use_rust
        ),
        dtype=np.float32,
    )


def normalize_landmarks(
    sequence: Any,
    pose_stride: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    return np.asarray(
        _rb_normalize_landmarks(sequence, pose_stride=pose_stride, use_rust=use_rust),
        dtype=np.float32,
    )


def clean_sequence(
    sequence: Any,
    clip_threshold: float = OUTLIER_CLIP_THRESHOLD,
    smooth_window: int = SMOOTHING_WINDOW,
    pose_stride: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    return np.asarray(
        _rb_clean_sequence(
            sequence,
            clip_threshold=clip_threshold,
            smooth_window=smooth_window,
            pose_stride=pose_stride,
            use_rust=use_rust,
        ),
        dtype=np.float32,
    )


def temporal_smooth(
    sequence: Any,
    window_size: int = SMOOTHING_WINDOW,
) -> np.ndarray:
    """Edge-padded moving average temporal smoothing (delegated to clean_sequence)."""
    arr = np.asarray(sequence, dtype=np.float32)
    if window_size <= 1 or len(arr) < window_size:
        return arr
    return clean_sequence(arr, clip_threshold=1e9, smooth_window=window_size)


def interpolate_linear(
    sequence: Any,
    target_frames: int = TARGET_FRAMES,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    return np.asarray(
        _rb_interpolate_linear(sequence, target_frames=target_frames, use_rust=use_rust),
        dtype=np.float32,
    )


def interpolate_to_target_frames(
    sequence: Any,
    target_len: int = TARGET_FRAMES,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    """Backward-compatible alias for linear resampling to `target_len` (default 60)."""
    return interpolate_linear(sequence, target_frames=target_len, use_rust=use_rust)


def preprocess_window(
    sequence: Any,
    target_frames: int = TARGET_FRAMES,
    pose_stride: Optional[int] = None,
    max_gap: int = MAX_SHORT_GAP_FRAMES,
    clip_threshold: float = OUTLIER_CLIP_THRESHOLD,
    smooth_window: int = SMOOTHING_WINDOW,
    *,
    use_rust: Optional[bool] = None,
) -> np.ndarray:
    """
    Fused single-call preprocessing pipeline:
    repair_missing_hand_landmarks -> normalize_landmarks -> clean_sequence -> interpolate_linear.
    Returns float32 array of shape `(target_frames, dim)`.
    """
    return np.asarray(
        _rb_preprocess_window(
            sequence,
            target_frames=target_frames,
            pose_stride=pose_stride,
            max_gap=max_gap,
            clip_threshold=clip_threshold,
            smooth_window=smooth_window,
            use_rust=use_rust,
        ),
        dtype=np.float32,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Per-Session MotionSegmenter (delegated to RustMotionSegmenter)
# ══════════════════════════════════════════════════════════════════════════════

class MotionSegmenter(RustMotionSegmenter):
    """
    Per-connection motion-gated sign boundary detector.
    Delegates directly to `RustMotionSegmenter` (shoulder-width & dt normalized
    wrist velocity, pre-roll, refractory gap, and idle-tail trimming).
    """

    def __init__(
        self,
        dim: int = LANDMARKS_DIM_226,
        pose_stride: Optional[int] = None,
        target_frames: int = TARGET_FRAMES,
        motion_start_threshold: float = 0.65,
        motion_stop_threshold: float = 0.25,
        idle_timeout_s: float = 0.45,
        max_sign_duration_s: float = 8.0,
        min_sign_frames: int = 8,
        pre_roll_frames: int = 5,
        refractory_s: float = 0.3,
        max_gap: int = MAX_SHORT_GAP_FRAMES,
        clip_threshold: float = OUTLIER_CLIP_THRESHOLD,
        smooth_window: int = SMOOTHING_WINDOW,
        *,
        use_rust: Optional[bool] = None,
    ) -> None:
        super().__init__(
            dim=dim,
            pose_stride=pose_stride,
            target_frames=target_frames,
            motion_start_threshold=motion_start_threshold,
            motion_stop_threshold=motion_stop_threshold,
            idle_timeout_s=idle_timeout_s,
            max_sign_duration_s=max_sign_duration_s,
            min_sign_frames=min_sign_frames,
            pre_roll_frames=pre_roll_frames,
            refractory_s=refractory_s,
            max_gap=max_gap,
            clip_threshold=clip_threshold,
            smooth_window=smooth_window,
            use_rust=use_rust,
        )

    def push(
        self,
        frame: Any,
        timestamp_s: Optional[float] = None,
        *,
        ts_s: Optional[float] = None,
    ) -> Optional[np.ndarray]:
        ts = ts_s if ts_s is not None else timestamp_s
        out = super().push(frame, timestamp_s=ts)
        if out is None:
            return None
        return np.asarray(out, dtype=np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Schema Conversion, Mirroring & Payload Parsing
# ══════════════════════════════════════════════════════════════════════════════

def v1_226_to_v1_201(arr: np.ndarray) -> np.ndarray:
    """
    Convert `v1_226` (25x4 pose + 21x3 LH + 21x3 RH) to legacy `v1_201`
    (25x3 pose + 21x3 LH + 21x3 RH) by stripping pose visibility channels.
    Supports both 1D `(226,)` frames and 2D `(T, 226)` sequences.
    """
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 1:
        if a.shape[0] != LANDMARKS_DIM_226:
            raise ValueError(f"Expected 226-dim frame, got {a.shape}")
        pose = a[: N_UPPER_BODY_POSE * 4].reshape(N_UPPER_BODY_POSE, 4)[:, :3].reshape(-1)
        hands = a[N_UPPER_BODY_POSE * 4 :]
        return np.concatenate([pose, hands], axis=0).astype(np.float32, copy=False)
    if a.ndim == 2:
        if a.shape[1] != LANDMARKS_DIM_226:
            raise ValueError(f"Expected (T, 226) sequence, got {a.shape}")
        t = a.shape[0]
        pose = a[:, : N_UPPER_BODY_POSE * 4].reshape(t, N_UPPER_BODY_POSE, 4)[:, :, :3].reshape(t, -1)
        hands = a[:, N_UPPER_BODY_POSE * 4 :]
        return np.concatenate([pose, hands], axis=1).astype(np.float32, copy=False)
    raise ValueError(f"Expected 1D or 2D array, got ndim={a.ndim}")


def unmirror_frame(frame: np.ndarray, pose_stride: Optional[int] = None) -> np.ndarray:
    """
    Anatomically correct horizontal un-mirroring for raw MediaPipe coordinates in `[0, 1]`:
    1. Flips `x -> 1.0 - x` ONLY for non-missing landmarks (missing `(0,0,0)` stays `0.0`).
    2. Swaps all symmetric upper-body pose pairs (`1<->4`, ..., `11<->12`, ..., `23<->24`).
    3. Swaps `left_hand <-> right_hand`.
    Preserves pose `visibility` channel when `pose_stride == 4` (`v1_226`).
    """
    out = np.asarray(frame, dtype=np.float32).reshape(-1).copy()
    dim = out.shape[0]
    stride = (4 if dim in (LANDMARKS_DIM_226, LANDMARKS_DIM_280) else 3) if pose_stride is None else int(pose_stride)
    pose_dims = N_UPPER_BODY_POSE * stride
    hand_floats = N_HAND_LANDMARKS * 3  # 63

    # Pose
    pose = out[:pose_dims].reshape(N_UPPER_BODY_POSE, stride)
    pose_present = np.any(pose[:, :3] != 0.0, axis=1)
    pose[pose_present, 0] = 1.0 - pose[pose_present, 0]
    for a_idx, b_idx in POSE_MIRROR_PAIRS:
        tmp = pose[a_idx].copy()
        pose[a_idx] = pose[b_idx]
        pose[b_idx] = tmp
    out[:pose_dims] = pose.reshape(-1)

    # Hands (left <-> right)
    if dim >= pose_dims + hand_floats * 2:
        lh = out[pose_dims : pose_dims + hand_floats].reshape(N_HAND_LANDMARKS, 3).copy()
        rh = out[pose_dims + hand_floats : pose_dims + hand_floats * 2].reshape(N_HAND_LANDMARKS, 3).copy()
        lh_present = np.any(lh != 0.0, axis=1)
        rh_present = np.any(rh != 0.0, axis=1)
        lh[lh_present, 0] = 1.0 - lh[lh_present, 0]
        rh[rh_present, 0] = 1.0 - rh[rh_present, 0]
        out[pose_dims : pose_dims + hand_floats] = rh.reshape(-1)
        out[pose_dims + hand_floats : pose_dims + hand_floats * 2] = lh.reshape(-1)

    return out


def parse_v1_landmark_payload(
    msg: Dict[str, Any],
    schema: str = FEATURE_SCHEMA_V1_226,
) -> Optional[np.ndarray]:
    """
    Parse a canonical v1 (`pose`/`left_hand`/`right_hand`) or legacy (`p`/`l`/`r`)
    JSON landmark message into a flat float32 vector matching `schema` (`v1_226` or `v1_201`).
    """
    # Flat list payload shortcut
    raw_list = msg.get("landmarks")
    if isinstance(raw_list, list) and len(raw_list) in (LANDMARKS_DIM_201, LANDMARKS_DIM_226):
        arr = np.asarray(raw_list, dtype=np.float32)
        if schema == FEATURE_SCHEMA_V1_201 and arr.shape[0] == LANDMARKS_DIM_226:
            return v1_226_to_v1_201(arr)
        return arr

    if isinstance(raw_list, dict):
        msg = raw_list

    pose_raw = msg.get("pose") if "pose" in msg else msg.get("p")
    lh_raw = msg.get("left_hand") if "left_hand" in msg else msg.get("l")
    rh_raw = msg.get("right_hand") if "right_hand" in msg else msg.get("r")

    if pose_raw is None and lh_raw is None and rh_raw is None:
        return None

    stride = schema_to_pose_stride(schema)
    pose = np.zeros((N_UPPER_BODY_POSE, stride), dtype=np.float32)
    lh = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)
    rh = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)

    if pose_raw:
        for i, pt in enumerate(pose_raw[:N_UPPER_BODY_POSE]):
            if pt and len(pt) >= 3:
                pose[i, 0] = float(pt[0])
                pose[i, 1] = float(pt[1])
                pose[i, 2] = float(pt[2])
                if stride == 4:
                    pose[i, 3] = float(pt[3]) if len(pt) >= 4 else 1.0

    if lh_raw:
        for i, pt in enumerate(lh_raw[:N_HAND_LANDMARKS]):
            if pt and len(pt) >= 3:
                lh[i] = [float(pt[0]), float(pt[1]), float(pt[2])]

    if rh_raw:
        for i, pt in enumerate(rh_raw[:N_HAND_LANDMARKS]):
            if pt and len(pt) >= 3:
                rh[i] = [float(pt[0]), float(pt[1]), float(pt[2])]

    return np.concatenate([pose.reshape(-1), lh.reshape(-1), rh.reshape(-1)], axis=0).astype(
        np.float32, copy=False
    )


__all__ = [
    "TARGET_FRAMES",
    "INTERP_KIND",
    "TARGET_FPS",
    "FEATURE_SCHEMA_V1_226",
    "FEATURE_SCHEMA_V1_201",
    "N_UPPER_BODY_POSE",
    "N_HAND_LANDMARKS",
    "N_TOTAL_LANDMARKS",
    "LANDMARKS_DIM",
    "LANDMARKS_DIM_201",
    "LANDMARKS_DIM_226",
    "LANDMARKS_DIM_280",
    "LEFT_SHOULDER_IDX",
    "RIGHT_SHOULDER_IDX",
    "LEFT_WRIST_IDX",
    "RIGHT_WRIST_IDX",
    "OUTLIER_CLIP_THRESHOLD",
    "SMOOTHING_WINDOW",
    "MAX_SHORT_GAP_FRAMES",
    "POSE_MIRROR_PAIRS",
    "is_rust_available",
    "get_rust_lib_path",
    "schema_to_dim",
    "schema_to_pose_stride",
    "repair_missing_hand_landmarks",
    "normalize_landmarks",
    "clean_sequence",
    "temporal_smooth",
    "interpolate_linear",
    "interpolate_to_target_frames",
    "preprocess_window",
    "MotionSegmenter",
    "v1_226_to_v1_201",
    "unmirror_frame",
    "parse_v1_landmark_payload",
]
