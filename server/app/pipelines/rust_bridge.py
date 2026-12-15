"""
Python FFI bridge for `vsl_core_rs` (GIL-free Rust core via ctypes) with exact pure-NumPy fallback.

Public API:
- `is_rust_available() -> bool`
- `repair_missing_hand_landmarks(seq, max_gap=2, pose_dims=None, *, use_rust=None)`
- `normalize_landmarks(seq, pose_stride=None, *, use_rust=None)`
- `clean_sequence(seq, clip_threshold=5.0, smooth_window=3, pose_stride=None, *, use_rust=None)`
- `interpolate_linear(seq, target_frames=60, *, use_rust=None)`
- `preprocess_window(seq, target_frames=60, pose_stride=None, max_gap=2, clip_threshold=5.0, smooth_window=3, *, use_rust=None)`
- `RustMotionSegmenter(...)`

All C calls via `ctypes` automatically release the Python GIL.
If the compiled shared library is unavailable on the host machine, every function and
`RustMotionSegmenter` transparently falls back to an exact pure-NumPy implementation
(or pure-Python stdlib if NumPy is not installed) with numerical parity `< 1e-5`.
"""

from __future__ import annotations

import collections
import ctypes
import logging
import math
import os
import sys
import time
from array import array
from pathlib import Path
from typing import Any, Deque, List, Optional, Sequence, Tuple

try:
    import numpy as np

    _HAS_NUMPY = True
except ImportError:  # pragma: no cover - stdlib-only environments
    np = None  # type: ignore[assignment]
    _HAS_NUMPY = False

logger = logging.getLogger(__name__)

# ── Shared constants (must match server/rust_core/src/preprocess.rs) ─────────

N_UPPER_BODY_POSE = 25
N_HAND_LANDMARKS = 21
HAND_FLOATS = N_HAND_LANDMARKS * 3  # 63
BOTH_HANDS_FLOATS = HAND_FLOATS * 2  # 126

LEFT_SHOULDER_IDX = 11
RIGHT_SHOULDER_IDX = 12
LEFT_WRIST_IDX = 15
RIGHT_WRIST_IDX = 16

DIM_V1_201 = 201
DIM_V1_226 = 226
DIM_V1_280 = 280

DEFAULT_TARGET_FRAMES = 60
DEFAULT_MAX_GAP = 2
DEFAULT_CLIP_THRESHOLD = 5.0
DEFAULT_SMOOTH_WINDOW = 3

DT_MIN_S = 1.0 / 60.0
DT_MAX_S = 0.5
DT_FALLBACK_S = 1.0 / 15.0
HAND_PRESENCE_EPS = 1e-4
MOTION_SMOOTH_WINDOW = 3

_C_FLOAT_P = ctypes.POINTER(ctypes.c_float)
_C_VOID_P = ctypes.c_void_p


# ── Shared library loader ────────────────────────────────────────────────────

def _platform_lib_name() -> str:
    if sys.platform.startswith("linux"):
        return "libvsl_core_rs.so"
    if sys.platform == "darwin":
        return "libvsl_core_rs.dylib"
    if sys.platform in ("win32", "cygwin"):
        return "vsl_core_rs.dll"
    return "libvsl_core_rs.so"


def _candidate_lib_paths() -> List[Path]:
    lib_name = _platform_lib_name()
    candidates: List[Path] = []

    env_path = os.environ.get("VSL_CORE_RS_LIB")
    if env_path:
        candidates.append(Path(env_path))

    # This file lives at server/app/pipelines/rust_bridge.py -> server/ is parents[2]
    server_root = Path(__file__).resolve().parents[2]
    candidates.append(server_root / "rust_core" / "target" / "release" / lib_name)
    candidates.append(server_root / "rust_core" / "target" / "debug" / lib_name)
    return candidates


def _configure_ffi_signatures(lib: ctypes.CDLL) -> None:
    lib.vsl_core_version.argtypes = []
    lib.vsl_core_version.restype = ctypes.c_uint32

    lib.vsl_repair_missing_hand_landmarks.argtypes = [
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    lib.vsl_repair_missing_hand_landmarks.restype = ctypes.c_int32

    lib.vsl_normalize_landmarks.argtypes = [
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    lib.vsl_normalize_landmarks.restype = ctypes.c_int32

    lib.vsl_clean_sequence.argtypes = [
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_float,
        ctypes.c_size_t,
    ]
    lib.vsl_clean_sequence.restype = ctypes.c_int32

    lib.vsl_interpolate_linear.argtypes = [
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        _C_FLOAT_P,
    ]
    lib.vsl_interpolate_linear.restype = ctypes.c_int32

    lib.vsl_preprocess_window.argtypes = [
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_float,
        ctypes.c_size_t,
        _C_FLOAT_P,
    ]
    lib.vsl_preprocess_window.restype = ctypes.c_int32

    lib.vsl_segmenter_new.argtypes = [
        ctypes.c_size_t,  # dim
        ctypes.c_size_t,  # pose_stride
        ctypes.c_size_t,  # target_frames
        ctypes.c_float,   # motion_start_threshold
        ctypes.c_float,   # motion_stop_threshold
        ctypes.c_double,  # idle_timeout_s
        ctypes.c_double,  # max_sign_duration_s
        ctypes.c_size_t,  # min_sign_frames
        ctypes.c_size_t,  # pre_roll_frames
        ctypes.c_double,  # refractory_s
        ctypes.c_size_t,  # max_gap
        ctypes.c_float,   # clip_threshold
        ctypes.c_size_t,  # smooth_window
    ]
    lib.vsl_segmenter_new.restype = _C_VOID_P

    lib.vsl_segmenter_push.argtypes = [
        _C_VOID_P,
        _C_FLOAT_P,
        ctypes.c_size_t,
        ctypes.c_double,
        _C_FLOAT_P,
        ctypes.c_size_t,
    ]
    lib.vsl_segmenter_push.restype = ctypes.c_int32

    lib.vsl_segmenter_is_signing.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_is_signing.restype = ctypes.c_bool

    lib.vsl_segmenter_last_motion.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_last_motion.restype = ctypes.c_float

    lib.vsl_segmenter_active_frames.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_active_frames.restype = ctypes.c_size_t

    lib.vsl_segmenter_last_emitted_raw_frames.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_last_emitted_raw_frames.restype = ctypes.c_size_t

    lib.vsl_segmenter_last_trimmed_frames.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_last_trimmed_frames.restype = ctypes.c_size_t

    lib.vsl_segmenter_reset.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_reset.restype = None

    lib.vsl_segmenter_free.argtypes = [_C_VOID_P]
    lib.vsl_segmenter_free.restype = None


def _load_rust_lib() -> Tuple[Optional[ctypes.CDLL], Optional[Path]]:
    for path in _candidate_lib_paths():
        if not path.is_file():
            continue
        try:
            lib = ctypes.CDLL(str(path))
            _configure_ffi_signatures(lib)
            version = int(lib.vsl_core_version())
            logger.info("Loaded vsl_core_rs native library (%s, abi=0x%06x)", path, version)
            return lib, path
        except OSError as exc:
            logger.warning("Failed to load vsl_core_rs from %s: %s", path, exc)
    logger.info("vsl_core_rs shared library not found; using pure-NumPy fallback")
    return None, None


_RUST_LIB, _RUST_LIB_PATH = _load_rust_lib()


def is_rust_available() -> bool:
    """Return True if the compiled `vsl_core_rs` shared library is loaded and active."""
    return _RUST_LIB is not None


def get_rust_lib_path() -> Optional[Path]:
    """Return the loaded `libvsl_core_rs` path, or None if running in fallback mode."""
    return _RUST_LIB_PATH


# ── Helpers ──────────────────────────────────────────────────────────────────

def _sanitize_f32(v: float) -> float:
    return float(v) if math.isfinite(v) else 0.0


def _resolve_pose_stride(dim: int, pose_stride: Optional[int]) -> int:
    stride = (4 if dim in (DIM_V1_226, DIM_V1_280) else 3) if (not pose_stride) else int(pose_stride)
    if stride not in (3, 4):
        raise ValueError(f"Unsupported pose_stride={stride}; expected 3 or 4")
    pose_dims = N_UPPER_BODY_POSE * stride
    if dim < pose_dims or (dim - pose_dims) % 3 != 0:
        raise ValueError(f"Invalid dim={dim} for pose_stride={stride}")
    return stride


def _resolve_pose_dims(dim: int, pose_dims: Optional[int]) -> int:
    if pose_dims is None or pose_dims == 0:
        return N_UPPER_BODY_POSE * _resolve_pose_stride(dim, None)
    if pose_dims < 0 or pose_dims > dim:
        raise ValueError(f"Invalid pose_dims={pose_dims} for dim={dim}")
    return int(pose_dims)


def _should_use_rust(use_rust: Optional[bool]) -> bool:
    if use_rust is False:
        return False
    if use_rust is True:
        if _RUST_LIB is None:
            raise RuntimeError(
                "Rust core requested (use_rust=True) but libvsl_core_rs is not loaded. "
                "Build with `cargo build --release --manifest-path server/rust_core/Cargo.toml`."
            )
        return True
    return _RUST_LIB is not None


def _as_2d_shape_and_flat_f32(seq: Any) -> Tuple[int, int, Any]:
    """Convert input 2D sequence to `(n_frames, dim, contiguous_buffer)`."""
    if _HAS_NUMPY:
        arr = np.ascontiguousarray(seq, dtype=np.float32)
        if arr.ndim != 2:
            raise ValueError(f"Expected 2D sequence (n_frames, dim), got shape {arr.shape}")
        return int(arr.shape[0]), int(arr.shape[1]), arr

    rows = [list(row) for row in seq]
    n_frames = len(rows)
    dim = len(rows[0]) if n_frames > 0 else 0
    flat = array("f")
    for row in rows:
        if len(row) != dim:
            raise ValueError("Inconsistent feature dimension across frames")
        flat.extend(float(x) for x in row)
    return n_frames, dim, flat


def _flat_to_2d(flat: array, n_frames: int, dim: int) -> List[List[float]]:
    return [list(flat[i * dim : (i + 1) * dim]) for i in range(n_frames)]


def _ptr_from_buf(buf: Any, length: int) -> Any:
    if length == 0:
        return ctypes.cast(0, _C_FLOAT_P)
    if _HAS_NUMPY:
        return buf.ctypes.data_as(_C_FLOAT_P)
    c_arr = (ctypes.c_float * length).from_buffer(buf)
    return ctypes.cast(c_arr, _C_FLOAT_P)


def _check_rc(rc: int, fn_name: str) -> None:
    if rc != 0:
        raise RuntimeError(f"{fn_name} failed with error code {rc}")


# ── Pure-NumPy fallback implementations ──────────────────────────────────────

def _np_repair_missing_hand_landmarks(
    seq: Any,
    max_gap: int = DEFAULT_MAX_GAP,
    pose_dims: Optional[int] = None,
) -> Any:
    arr = np.array(seq, dtype=np.float32, copy=True)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D sequence, got shape {arr.shape}")
    n_frames, dim = arr.shape
    if n_frames == 0 or dim == 0:
        return arr

    pdims = _resolve_pose_dims(dim, pose_dims)
    if n_frames < 3 or max_gap < 1:
        hand_end = min(pdims + BOTH_HANDS_FLOATS, dim)
        sub = arr[:, pdims:hand_end]
        np.nan_to_num(sub, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
        return arr

    for hand_off in (pdims, pdims + HAND_FLOATS):
        if hand_off + HAND_FLOATS > dim:
            continue
        hand = arr[:, hand_off : hand_off + HAND_FLOATS].reshape(n_frames, N_HAND_LANDMARKS, 3)
        nonfinite = ~np.isfinite(hand).all(axis=2)
        all_zero = (hand == 0.0).all(axis=2)
        missing = nonfinite | all_zero

        for lm_idx in range(N_HAND_LANDMARKS):
            m = missing[:, lm_idx]
            if not m.any():
                continue
            t = 0
            while t < n_frames:
                if not m[t]:
                    t += 1
                    continue
                start = t
                while t < n_frames and m[t]:
                    t += 1
                end = t - 1
                gap_len = end - start + 1
                if gap_len <= max_gap and start > 0 and t < n_frames:
                    left_val = hand[start - 1, lm_idx]
                    right_val = hand[t, lm_idx]
                    alphas = (
                        np.arange(1, gap_len + 1, dtype=np.float32) / np.float32(gap_len + 1)
                    )[:, None]
                    hand[start : end + 1, lm_idx] = left_val + alphas * (right_val - left_val)
                else:
                    seg = hand[start : end + 1, lm_idx]
                    np.nan_to_num(seg, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
        arr[:, hand_off : hand_off + HAND_FLOATS] = hand.reshape(n_frames, HAND_FLOATS)
    return arr


def _np_normalize_landmarks(seq: Any, pose_stride: Optional[int] = None) -> Any:
    arr = np.array(seq, dtype=np.float32, copy=True)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D sequence, got shape {arr.shape}")
    n_frames, dim = arr.shape
    if n_frames == 0 or dim == 0:
        return arr

    stride = _resolve_pose_stride(dim, pose_stride)
    pose_dims = N_UPPER_BODY_POSE * stride
    np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)

    pose = arr[:, :pose_dims].reshape(n_frames, N_UPPER_BODY_POSE, stride)
    ls = pose[:, LEFT_SHOULDER_IDX, :3]
    rs = pose[:, RIGHT_SHOULDER_IDX, :3]
    center = (ls + rs) * np.float32(0.5)
    diff = ls - rs
    sw = np.sqrt(np.sum(diff * diff, axis=1, keepdims=True)).astype(np.float32)
    sw = np.where((~np.isfinite(sw)) | (sw < np.float32(1e-6)), np.float32(1.0), sw)

    # Normalize pose (x, y, z) only — visibility channel (index 3) is preserved untouched.
    pose[:, :, :3] = (pose[:, :, :3] - center[:, None, :]) / sw[:, None, :]
    arr[:, :pose_dims] = pose.reshape(n_frames, pose_dims)

    if dim > pose_dims:
        extra = arr[:, pose_dims:].reshape(n_frames, -1, 3)
        extra[:, :, :] = (extra - center[:, None, :]) / sw[:, None, :]
        arr[:, pose_dims:] = extra.reshape(n_frames, dim - pose_dims)

    return arr


def _np_clean_sequence(
    seq: Any,
    clip_threshold: float = DEFAULT_CLIP_THRESHOLD,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    pose_stride: Optional[int] = None,
) -> Any:
    arr = np.array(seq, dtype=np.float32, copy=True)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D sequence, got shape {arr.shape}")
    n_frames, dim = arr.shape
    if n_frames == 0 or dim == 0:
        return arr

    stride = (4 if dim in (DIM_V1_226, DIM_V1_280) else 3) if (not pose_stride) else int(pose_stride)
    if stride not in (3, 4):
        raise ValueError(f"Unsupported pose_stride={stride}")

    thresh = np.float32(
        clip_threshold if (math.isfinite(clip_threshold) and clip_threshold > 0.0) else DEFAULT_CLIP_THRESHOLD
    )
    np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)

    vis_cols = np.arange(3, min(N_UPPER_BODY_POSE * 4, dim), 4) if stride == 4 else None
    saved_vis = np.clip(arr[:, vis_cols], np.float32(0.0), np.float32(1.0)) if vis_cols is not None else None

    np.clip(arr, -thresh, thresh, out=arr)
    if vis_cols is not None and saved_vis is not None:
        arr[:, vis_cols] = saved_vis

    if smooth_window > 1:
        win = smooth_window + 1 if smooth_window % 2 == 0 else smooth_window
        if n_frames >= win:
            pad = win // 2
            padded = np.pad(arr, ((pad, pad), (0, 0)), mode="edge")
            smoothed = np.zeros_like(arr, dtype=np.float32)
            for k in range(win):
                smoothed += padded[k : k + n_frames]
            smoothed *= np.float32(1.0 / win)
            if vis_cols is not None and saved_vis is not None:
                smoothed[:, vis_cols] = saved_vis
            arr = smoothed

    return arr


def _np_interpolate_linear(seq: Any, target_frames: int = DEFAULT_TARGET_FRAMES) -> Any:
    arr = np.asarray(seq, dtype=np.float32)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D sequence, got shape {arr.shape}")
    n_frames, dim = arr.shape
    if target_frames == 0 or dim == 0:
        return np.empty((target_frames, dim), dtype=np.float32)
    if n_frames < 2:
        return np.zeros((target_frames, dim), dtype=np.float32)

    arr = np.nan_to_num(arr, copy=True, nan=0.0, posinf=0.0, neginf=0.0)
    if n_frames == target_frames:
        return arr.astype(np.float32, copy=False)
    if target_frames == 1:
        return arr[0:1].copy()

    pos = np.arange(target_frames, dtype=np.float64) * ((n_frames - 1) / (target_frames - 1))
    idx0 = np.minimum(np.floor(pos).astype(np.int64), n_frames - 1)
    idx1 = np.minimum(idx0 + 1, n_frames - 1)
    alpha = (pos - idx0).astype(np.float32)[:, None]
    out = arr[idx0] + alpha * (arr[idx1] - arr[idx0])
    return out.astype(np.float32, copy=False)


# ── Pure-Python stdlib fallback (only used if NumPy is not installed) ────────

def _py_repair_missing_hand_landmarks(
    seq: Sequence[Sequence[float]],
    max_gap: int = DEFAULT_MAX_GAP,
    pose_dims: Optional[int] = None,
) -> List[List[float]]:
    out = [[float(v) for v in row] for row in seq]
    n_frames = len(out)
    if n_frames == 0:
        return out
    dim = len(out[0])
    pdims = _resolve_pose_dims(dim, pose_dims)

    if n_frames < 3 or max_gap < 1:
        hand_end = min(pdims + BOTH_HANDS_FLOATS, dim)
        for f in range(n_frames):
            for c in range(pdims, hand_end):
                out[f][c] = _sanitize_f32(out[f][c])
        return out

    def _is_missing(row: List[float], col: int) -> bool:
        x, y, z = row[col], row[col + 1], row[col + 2]
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            return True
        return x == 0.0 and y == 0.0 and z == 0.0

    for hand_off in (pdims, pdims + HAND_FLOATS):
        if hand_off + HAND_FLOATS > dim:
            continue
        for lm_idx in range(N_HAND_LANDMARKS):
            col = hand_off + lm_idx * 3
            t = 0
            while t < n_frames:
                if not _is_missing(out[t], col):
                    t += 1
                    continue
                start = t
                while t < n_frames and _is_missing(out[t], col):
                    t += 1
                end = t - 1
                gap_len = end - start + 1
                if gap_len <= max_gap and start > 0 and t < n_frames:
                    lx, ly, lz = out[start - 1][col : col + 3]
                    rx, ry, rz = out[t][col : col + 3]
                    denom = float(gap_len + 1)
                    for k in range(gap_len):
                        alpha = (k + 1) / denom
                        out[start + k][col] = lx + alpha * (rx - lx)
                        out[start + k][col + 1] = ly + alpha * (ry - ly)
                        out[start + k][col + 2] = lz + alpha * (rz - lz)
                else:
                    for k in range(start, end + 1):
                        out[k][col] = _sanitize_f32(out[k][col])
                        out[k][col + 1] = _sanitize_f32(out[k][col + 1])
                        out[k][col + 2] = _sanitize_f32(out[k][col + 2])
    return out


def _py_normalize_landmarks(
    seq: Sequence[Sequence[float]],
    pose_stride: Optional[int] = None,
) -> List[List[float]]:
    out = [[_sanitize_f32(v) for v in row] for row in seq]
    n_frames = len(out)
    if n_frames == 0:
        return out
    dim = len(out[0])
    stride = _resolve_pose_stride(dim, pose_stride)
    pose_dims = N_UPPER_BODY_POSE * stride
    ls_off = LEFT_SHOULDER_IDX * stride
    rs_off = RIGHT_SHOULDER_IDX * stride
    extra = (dim - pose_dims) // 3

    for f in range(n_frames):
        row = out[f]
        ls = row[ls_off : ls_off + 3]
        rs = row[rs_off : rs_off + 3]
        cx = (ls[0] + rs[0]) * 0.5
        cy = (ls[1] + rs[1]) * 0.5
        cz = (ls[2] + rs[2]) * 0.5
        dx, dy, dz = ls[0] - rs[0], ls[1] - rs[1], ls[2] - rs[2]
        sw = math.sqrt(dx * dx + dy * dy + dz * dz)
        if not math.isfinite(sw) or sw < 1e-6:
            sw = 1.0
        for p in range(N_UPPER_BODY_POSE):
            off = p * stride
            row[off] = (row[off] - cx) / sw
            row[off + 1] = (row[off + 1] - cy) / sw
            row[off + 2] = (row[off + 2] - cz) / sw
        for h in range(extra):
            off = pose_dims + h * 3
            row[off] = (row[off] - cx) / sw
            row[off + 1] = (row[off + 1] - cy) / sw
            row[off + 2] = (row[off + 2] - cz) / sw
    return out


def _py_clean_sequence(
    seq: Sequence[Sequence[float]],
    clip_threshold: float = DEFAULT_CLIP_THRESHOLD,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    pose_stride: Optional[int] = None,
) -> List[List[float]]:
    n_frames = len(seq)
    if n_frames == 0:
        return []
    dim = len(seq[0])
    stride = (4 if dim in (DIM_V1_226, DIM_V1_280) else 3) if (not pose_stride) else int(pose_stride)
    thresh = clip_threshold if (math.isfinite(clip_threshold) and clip_threshold > 0.0) else DEFAULT_CLIP_THRESHOLD

    def _is_vis(c: int) -> bool:
        return stride == 4 and c < N_UPPER_BODY_POSE * 4 and c % 4 == 3

    clipped: List[List[float]] = []
    for f in range(n_frames):
        row = []
        for c in range(dim):
            v = _sanitize_f32(seq[f][c])
            if _is_vis(c):
                row.append(min(1.0, max(0.0, v)))
            else:
                row.append(min(thresh, max(-thresh, v)))
        clipped.append(row)

    if smooth_window <= 1:
        return clipped
    win = smooth_window + 1 if smooth_window % 2 == 0 else smooth_window
    if n_frames < win:
        return clipped

    pad = win // 2
    inv_win = 1.0 / win
    out: List[List[float]] = []
    for f in range(n_frames):
        row = [0.0] * dim
        for c in range(dim):
            if _is_vis(c):
                row[c] = clipped[f][c]
                continue
            s = 0.0
            for k in range(-pad, pad + 1):
                sf = min(n_frames - 1, max(0, f + k))
                s += clipped[sf][c]
            row[c] = s * inv_win
        out.append(row)
    return out


def _py_interpolate_linear(
    seq: Sequence[Sequence[float]],
    target_frames: int = DEFAULT_TARGET_FRAMES,
) -> List[List[float]]:
    n_frames = len(seq)
    dim = len(seq[0]) if n_frames > 0 else 0
    if target_frames == 0 or dim == 0:
        return []
    if n_frames < 2:
        return [[0.0] * dim for _ in range(target_frames)]
    if n_frames == target_frames:
        return [[_sanitize_f32(v) for v in row] for row in seq]
    if target_frames == 1:
        return [[_sanitize_f32(v) for v in seq[0]]]

    scale = (n_frames - 1) / (target_frames - 1)
    out: List[List[float]] = []
    for i in range(target_frames):
        pos = i * scale
        idx0 = min(int(math.floor(pos)), n_frames - 1)
        idx1 = min(idx0 + 1, n_frames - 1)
        alpha = pos - idx0
        r0 = seq[idx0]
        r1 = seq[idx1]
        row = []
        for c in range(dim):
            v0 = _sanitize_f32(r0[c])
            v1 = _sanitize_f32(r1[c])
            row.append(v0 + alpha * (v1 - v0))
        out.append(row)
    return out


# ── Public Preprocessing API ─────────────────────────────────────────────────

def repair_missing_hand_landmarks(
    seq: Any,
    max_gap: int = DEFAULT_MAX_GAP,
    pose_dims: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> Any:
    """Linearly interpolate short missing hand gaps (`<= max_gap`) on left & right hands."""
    if _should_use_rust(use_rust):
        n_frames, dim, buf = _as_2d_shape_and_flat_f32(seq)
        if _HAS_NUMPY:
            buf = buf.copy()
        pdims = 0 if pose_dims is None else int(pose_dims)
        rc = _RUST_LIB.vsl_repair_missing_hand_landmarks(  # type: ignore[union-attr]
            _ptr_from_buf(buf, n_frames * dim), n_frames, dim, pdims, int(max_gap)
        )
        _check_rc(rc, "vsl_repair_missing_hand_landmarks")
        return buf if _HAS_NUMPY else _flat_to_2d(buf, n_frames, dim)

    if _HAS_NUMPY:
        return _np_repair_missing_hand_landmarks(seq, max_gap=max_gap, pose_dims=pose_dims)
    return _py_repair_missing_hand_landmarks(seq, max_gap=max_gap, pose_dims=pose_dims)


def normalize_landmarks(
    seq: Any,
    pose_stride: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> Any:
    """Per-frame shoulder-centered & shoulder-width-scaled normalization (preserving visibility)."""
    if _should_use_rust(use_rust):
        n_frames, dim, buf = _as_2d_shape_and_flat_f32(seq)
        if _HAS_NUMPY:
            buf = buf.copy()
        stride = 0 if pose_stride is None else int(pose_stride)
        rc = _RUST_LIB.vsl_normalize_landmarks(  # type: ignore[union-attr]
            _ptr_from_buf(buf, n_frames * dim), n_frames, dim, stride
        )
        _check_rc(rc, "vsl_normalize_landmarks")
        return buf if _HAS_NUMPY else _flat_to_2d(buf, n_frames, dim)

    if _HAS_NUMPY:
        return _np_normalize_landmarks(seq, pose_stride=pose_stride)
    return _py_normalize_landmarks(seq, pose_stride=pose_stride)


def clean_sequence(
    seq: Any,
    clip_threshold: float = DEFAULT_CLIP_THRESHOLD,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    pose_stride: Optional[int] = None,
    *,
    use_rust: Optional[bool] = None,
) -> Any:
    """Clip outliers to `[-clip_threshold, clip_threshold]` + edge-padded moving average smoothing."""
    if _should_use_rust(use_rust):
        n_frames, dim, buf = _as_2d_shape_and_flat_f32(seq)
        if _HAS_NUMPY:
            buf = buf.copy()
        stride = 0 if pose_stride is None else int(pose_stride)
        rc = _RUST_LIB.vsl_clean_sequence(  # type: ignore[union-attr]
            _ptr_from_buf(buf, n_frames * dim),
            n_frames,
            dim,
            stride,
            float(clip_threshold),
            int(smooth_window),
        )
        _check_rc(rc, "vsl_clean_sequence")
        return buf if _HAS_NUMPY else _flat_to_2d(buf, n_frames, dim)

    if _HAS_NUMPY:
        return _np_clean_sequence(
            seq,
            clip_threshold=clip_threshold,
            smooth_window=smooth_window,
            pose_stride=pose_stride,
        )
    return _py_clean_sequence(
        seq,
        clip_threshold=clip_threshold,
        smooth_window=smooth_window,
        pose_stride=pose_stride,
    )


def interpolate_linear(
    seq: Any,
    target_frames: int = DEFAULT_TARGET_FRAMES,
    *,
    use_rust: Optional[bool] = None,
) -> Any:
    """Linearly resample `(n_frames, dim)` to `(target_frames, dim)`."""
    if _should_use_rust(use_rust):
        n_frames, dim, in_buf = _as_2d_shape_and_flat_f32(seq)
        if _HAS_NUMPY:
            out_buf = np.empty((target_frames, dim), dtype=np.float32)
        else:
            out_buf = array("f", [0.0]) * (target_frames * dim)
        rc = _RUST_LIB.vsl_interpolate_linear(  # type: ignore[union-attr]
            _ptr_from_buf(in_buf, n_frames * dim),
            n_frames,
            dim,
            int(target_frames),
            _ptr_from_buf(out_buf, target_frames * dim),
        )
        _check_rc(rc, "vsl_interpolate_linear")
        return out_buf if _HAS_NUMPY else _flat_to_2d(out_buf, target_frames, dim)

    if _HAS_NUMPY:
        return _np_interpolate_linear(seq, target_frames=target_frames)
    return _py_interpolate_linear(seq, target_frames=target_frames)


def preprocess_window(
    seq: Any,
    target_frames: int = DEFAULT_TARGET_FRAMES,
    pose_stride: Optional[int] = None,
    max_gap: int = DEFAULT_MAX_GAP,
    clip_threshold: float = DEFAULT_CLIP_THRESHOLD,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    *,
    use_rust: Optional[bool] = None,
) -> Any:
    """
    Fused single-call preprocessing pipeline:
    `repair_missing_hand_landmarks -> normalize_landmarks -> clean_sequence -> interpolate_linear`.

    Returns a float32 `(target_frames, dim)` array (or nested list when NumPy is absent).
    """
    if _should_use_rust(use_rust):
        n_frames, dim, in_buf = _as_2d_shape_and_flat_f32(seq)
        stride = 0 if pose_stride is None else int(pose_stride)
        if _HAS_NUMPY:
            out_buf = np.empty((target_frames, dim), dtype=np.float32)
        else:
            out_buf = array("f", [0.0]) * (target_frames * dim)
        rc = _RUST_LIB.vsl_preprocess_window(  # type: ignore[union-attr]
            _ptr_from_buf(in_buf, n_frames * dim),
            n_frames,
            dim,
            stride,
            int(target_frames),
            int(max_gap),
            float(clip_threshold),
            int(smooth_window),
            _ptr_from_buf(out_buf, target_frames * dim),
        )
        _check_rc(rc, "vsl_preprocess_window")
        return out_buf if _HAS_NUMPY else _flat_to_2d(out_buf, target_frames, dim)

    pdims = None if not pose_stride else N_UPPER_BODY_POSE * int(pose_stride)
    repaired = repair_missing_hand_landmarks(seq, max_gap=max_gap, pose_dims=pdims, use_rust=False)
    normalized = normalize_landmarks(repaired, pose_stride=pose_stride, use_rust=False)
    cleaned = clean_sequence(
        normalized,
        clip_threshold=clip_threshold,
        smooth_window=smooth_window,
        pose_stride=pose_stride,
        use_rust=False,
    )
    return interpolate_linear(cleaned, target_frames=target_frames, use_rust=False)


# ── MotionSegmenter (Rust-backed with exact NumPy/Python fallback) ───────────

class _FallbackMotionSegmenter:
    """Exact pure-NumPy/Python fallback matching `server/rust_core/src/segmenter.rs`."""

    def __init__(
        self,
        dim: int,
        pose_stride: int,
        target_frames: int,
        motion_start_threshold: float,
        motion_stop_threshold: float,
        idle_timeout_s: float,
        max_sign_duration_s: float,
        min_sign_frames: int,
        pre_roll_frames: int,
        refractory_s: float,
        max_gap: int,
        clip_threshold: float,
        smooth_window: int,
    ) -> None:
        self.dim = dim
        self.pose_stride = pose_stride
        self.pose_dims = N_UPPER_BODY_POSE * pose_stride
        self.target_frames = target_frames
        self.motion_start_threshold = float(motion_start_threshold)
        self.motion_stop_threshold = float(motion_stop_threshold)
        self.idle_timeout_s = float(idle_timeout_s)
        self.max_sign_duration_s = float(max_sign_duration_s)
        self.min_sign_frames = int(min_sign_frames)
        self.pre_roll_frames = int(pre_roll_frames)
        self.refractory_s = float(refractory_s)
        self.max_gap = int(max_gap)
        self.clip_threshold = float(clip_threshold)
        self.smooth_window = int(smooth_window)
        self.reset()

    def reset(self) -> None:
        self.is_signing: bool = False
        self._active: List[Any] = []
        self._idle_since: Optional[float] = None
        self._idle_tail_count: int = 0
        self._sign_start: float = 0.0
        self._last_emit_time: Optional[float] = None
        self._prev_wrist: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
        self._prev_ts: Optional[float] = None
        self._pre_roll: Deque[Any] = collections.deque(maxlen=max(1, self.pre_roll_frames))
        self._motion_hist: Deque[float] = collections.deque(maxlen=MOTION_SMOOTH_WINDOW)
        self.last_motion: float = 0.0
        self.last_emitted_raw_frames: int = 0
        self.last_trimmed_frames: int = 0

    @property
    def active_frames(self) -> int:
        return len(self._active)

    def _prepare_frame(self, raw_frame: Any) -> Any:
        if _HAS_NUMPY:
            arr = np.asarray(raw_frame, dtype=np.float32).reshape(-1)
            if arr.shape[0] < self.dim:
                padded = np.zeros(self.dim, dtype=np.float32)
                padded[: arr.shape[0]] = arr
                arr = padded
            elif arr.shape[0] > self.dim:
                arr = arr[: self.dim].copy()
            else:
                arr = arr.copy()
            np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
            return arr

        out = [0.0] * self.dim
        n = min(len(raw_frame), self.dim)
        for i in range(n):
            out[i] = _sanitize_f32(raw_frame[i])
        return out

    def _wrist_velocity(self, frame: Any, ts: float) -> float:
        s = self.pose_stride
        lw_off = LEFT_WRIST_IDX * s
        rw_off = RIGHT_WRIST_IDX * s
        ls_off = LEFT_SHOULDER_IDX * s
        rs_off = RIGHT_SHOULDER_IDX * s

        lw = (float(frame[lw_off]), float(frame[lw_off + 1]))
        rw = (float(frame[rw_off]), float(frame[rw_off + 1]))

        vel = 0.0
        if self._prev_wrist is not None and self._prev_ts is not None:
            pl, pr = self._prev_wrist
            disp_l = math.hypot(lw[0] - pl[0], lw[1] - pl[1])
            disp_r = math.hypot(rw[0] - pr[0], rw[1] - pr[1])
            disp = max(disp_l, disp_r)

            sw = math.hypot(
                float(frame[ls_off]) - float(frame[rs_off]),
                float(frame[ls_off + 1]) - float(frame[rs_off + 1]),
            )
            if not math.isfinite(sw) or sw < 1e-6:
                sw = 1.0

            raw_dt = ts - self._prev_ts
            dt = min(DT_MAX_S, max(DT_MIN_S, raw_dt)) if math.isfinite(raw_dt) else DT_FALLBACK_S
            v = disp / (sw * dt)
            vel = float(v) if math.isfinite(v) else 0.0

        self._prev_wrist = (lw, rw)
        self._prev_ts = ts
        return vel

    def _has_hand(self, frame: Any) -> bool:
        start = self.pose_dims
        end = min(start + BOTH_HANDS_FLOATS, self.dim)
        if _HAS_NUMPY:
            return bool(np.abs(frame[start:end]).max() > HAND_PRESENCE_EPS) if end > start else False
        return any(abs(frame[i]) > HAND_PRESENCE_EPS for i in range(start, end))

    def push(self, raw_frame: Any, timestamp_s: float) -> Optional[Any]:
        ts = (
            float(timestamp_s)
            if math.isfinite(timestamp_s)
            else ((self._prev_ts + DT_FALLBACK_S) if self._prev_ts is not None else 0.0)
        )
        frame = self._prepare_frame(raw_frame)

        inst_v = self._wrist_velocity(frame, ts)
        self._motion_hist.append(inst_v)
        motion = sum(self._motion_hist) / len(self._motion_hist)
        self.last_motion = float(motion)

        if self.pre_roll_frames > 0:
            self._pre_roll.append(frame)

        if not self.is_signing:
            past_refractory = (
                True
                if self._last_emit_time is None
                else (ts - self._last_emit_time) > self.refractory_s
            )
            if self._has_hand(frame) and motion > self.motion_start_threshold and past_refractory:
                self.is_signing = True
                self._sign_start = ts
                self._idle_since = None
                self._idle_tail_count = 0
                self._active = list(self._pre_roll) if self.pre_roll_frames > 0 else [frame]
            return None

        self._active.append(frame)

        if motion < self.motion_stop_threshold:
            self._idle_tail_count += 1
            if self._idle_since is None:
                self._idle_since = ts
            elif (ts - self._idle_since) >= self.idle_timeout_s:
                return self._finalize(ts)
        else:
            self._idle_since = None
            self._idle_tail_count = 0

        if (ts - self._sign_start) >= self.max_sign_duration_s:
            return self._finalize(ts)

        return None

    def _finalize(self, ts: float) -> Optional[Any]:
        trim_frames = max(0, self._idle_tail_count - 1)
        kept_frames = max(0, len(self._active) - trim_frames)

        active = self._active[:kept_frames]
        self.is_signing = False
        self._active = []
        self._idle_since = None
        self._idle_tail_count = 0
        self._last_emit_time = ts
        self.last_trimmed_frames = trim_frames

        if kept_frames < self.min_sign_frames:
            self.last_emitted_raw_frames = 0
            return None

        self.last_emitted_raw_frames = kept_frames
        seq = np.stack(active, axis=0) if _HAS_NUMPY else active
        return preprocess_window(
            seq,
            target_frames=self.target_frames,
            pose_stride=self.pose_stride,
            max_gap=self.max_gap,
            clip_threshold=self.clip_threshold,
            smooth_window=self.smooth_window,
            use_rust=False,
        )


class RustMotionSegmenter:
    """
    Per-session motion-gated sign boundary detector backed by Rust `vsl_core_rs`
    (GIL-free via ctypes) with automatic pure-NumPy fallback.

    Each WebSocket session MUST own its own `RustMotionSegmenter` instance.
    Call `.close()` (or use as a context manager) when the session ends.
    """

    def __init__(
        self,
        dim: int = DIM_V1_226,
        pose_stride: Optional[int] = None,
        target_frames: int = DEFAULT_TARGET_FRAMES,
        motion_start_threshold: float = 0.65,
        motion_stop_threshold: float = 0.25,
        idle_timeout_s: float = 0.6,
        max_sign_duration_s: float = 8.0,
        min_sign_frames: int = 8,
        pre_roll_frames: int = 5,
        refractory_s: float = 0.3,
        max_gap: int = DEFAULT_MAX_GAP,
        clip_threshold: float = DEFAULT_CLIP_THRESHOLD,
        smooth_window: int = DEFAULT_SMOOTH_WINDOW,
        *,
        use_rust: Optional[bool] = None,
    ) -> None:
        self.dim = int(dim)
        self.pose_stride = _resolve_pose_stride(self.dim, pose_stride)
        self.target_frames = int(target_frames)
        self._handle: Optional[int] = None
        self._fallback: Optional[_FallbackMotionSegmenter] = None
        self._lib = _RUST_LIB

        if _should_use_rust(use_rust):
            handle = self._lib.vsl_segmenter_new(  # type: ignore[union-attr]
                self.dim,
                self.pose_stride,
                self.target_frames,
                float(motion_start_threshold),
                float(motion_stop_threshold),
                float(idle_timeout_s),
                float(max_sign_duration_s),
                int(min_sign_frames),
                int(pre_roll_frames),
                float(refractory_s),
                int(max_gap),
                float(clip_threshold),
                int(smooth_window),
            )
            if not handle:
                raise ValueError("vsl_segmenter_new returned NULL (invalid segmenter config)")
            self._handle = int(handle)
        else:
            self._fallback = _FallbackMotionSegmenter(
                dim=self.dim,
                pose_stride=self.pose_stride,
                target_frames=self.target_frames,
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
            )

    @property
    def using_rust(self) -> bool:
        return self._handle is not None

    @property
    def is_signing(self) -> bool:
        if self._handle is not None and self._lib is not None:
            return bool(self._lib.vsl_segmenter_is_signing(self._handle))
        if self._fallback is not None:
            return self._fallback.is_signing
        return False

    @property
    def last_motion(self) -> float:
        if self._handle is not None and self._lib is not None:
            return float(self._lib.vsl_segmenter_last_motion(self._handle))
        if self._fallback is not None:
            return self._fallback.last_motion
        return 0.0

    @property
    def active_frames(self) -> int:
        if self._handle is not None and self._lib is not None:
            return int(self._lib.vsl_segmenter_active_frames(self._handle))
        if self._fallback is not None:
            return self._fallback.active_frames
        return 0

    @property
    def last_emitted_raw_frames(self) -> int:
        if self._handle is not None and self._lib is not None:
            return int(self._lib.vsl_segmenter_last_emitted_raw_frames(self._handle))
        if self._fallback is not None:
            return self._fallback.last_emitted_raw_frames
        return 0

    @property
    def last_trimmed_frames(self) -> int:
        if self._handle is not None and self._lib is not None:
            return int(self._lib.vsl_segmenter_last_trimmed_frames(self._handle))
        if self._fallback is not None:
            return self._fallback.last_trimmed_frames
        return 0

    def push(self, frame: Any, timestamp_s: Optional[float] = None) -> Optional[Any]:
        """
        Push one raw landmark frame (`dim` floats) with timestamp in seconds.

        Returns a preprocessed `(target_frames, dim)` float32 window when a sign ends,
        or `None` while idle / still accumulating.
        """
        ts = time.monotonic() if timestamp_s is None else float(timestamp_s)

        if self._fallback is not None:
            return self._fallback.push(frame, ts)

        if self._handle is None or self._lib is None:
            raise RuntimeError("RustMotionSegmenter has been closed")

        out_len = self.target_frames * self.dim
        if _HAS_NUMPY:
            in_arr = np.ascontiguousarray(frame, dtype=np.float32).reshape(-1)
            out_arr = np.empty((self.target_frames, self.dim), dtype=np.float32)
            rc = self._lib.vsl_segmenter_push(
                self._handle,
                _ptr_from_buf(in_arr, int(in_arr.shape[0])),
                int(in_arr.shape[0]),
                ts,
                _ptr_from_buf(out_arr, out_len),
                out_len,
            )
            if rc == 1:
                return out_arr
            if rc == 0:
                return None
            _check_rc(rc, "vsl_segmenter_push")
            return None

        in_buf = array("f", (float(x) for x in frame))
        out_buf = array("f", [0.0]) * out_len
        rc = self._lib.vsl_segmenter_push(
            self._handle,
            _ptr_from_buf(in_buf, len(in_buf)),
            len(in_buf),
            ts,
            _ptr_from_buf(out_buf, out_len),
            out_len,
        )
        if rc == 1:
            return _flat_to_2d(out_buf, self.target_frames, self.dim)
        if rc == 0:
            return None
        _check_rc(rc, "vsl_segmenter_push")
        return None

    def reset(self) -> None:
        if self._handle is not None and self._lib is not None:
            self._lib.vsl_segmenter_reset(self._handle)
        elif self._fallback is not None:
            self._fallback.reset()

    def close(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is not None and self._lib is not None:
            self._lib.vsl_segmenter_free(handle)

    def __enter__(self) -> "RustMotionSegmenter":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


__all__ = [
    "DIM_V1_201",
    "DIM_V1_226",
    "DIM_V1_280",
    "DEFAULT_TARGET_FRAMES",
    "DEFAULT_MAX_GAP",
    "DEFAULT_CLIP_THRESHOLD",
    "DEFAULT_SMOOTH_WINDOW",
    "is_rust_available",
    "get_rust_lib_path",
    "repair_missing_hand_landmarks",
    "normalize_landmarks",
    "clean_sequence",
    "interpolate_linear",
    "preprocess_window",
    "RustMotionSegmenter",
]
