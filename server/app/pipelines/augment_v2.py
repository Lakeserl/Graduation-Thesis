"""
augment_v2.py — Enhanced Data Augmentation for VSL
===================================================
Adapted from Vietnamese-Sign-Language-Recognition project.

Key improvements over v1 augmentation:
  - Random combination of 1-5 augmentation techniques per sample
  - IK-based inter-hand distance augmentation
  - scale_keypoints with normalize_to_01
  - Much more augmented samples per video (200+)

Usage in data_processer.py:
    from app.pipelines.augment_v2 import generate_augmented_samples, AUGMENTATION_FUNCTIONS
    augmented_list = generate_augmented_samples(raw_sequence, AUGMENTATION_FUNCTIONS, 200, 3)
"""

import numpy as np
import random
import math

N_UPPER_BODY_POSE = 25
N_HAND_LANDMARKS  = 21
N_TOTAL_LANDMARKS = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2  # 67

POSE_LM_LEFT_SHOULDER  = 11
POSE_LM_RIGHT_SHOULDER = 12
POSE_LM_LEFT_ELBOW     = 13
POSE_LM_RIGHT_ELBOW    = 14
POSE_LM_LEFT_WRIST     = 15
POSE_LM_RIGHT_WRIST    = 16


# ══════════════════════════════════════════════════════════════════════════════
# Core augmentation functions (adapted from Vietnamese-SLR)
# ══════════════════════════════════════════════════════════════════════════════

def scale_keypoints_sequence(sequence: np.ndarray,
                              scale_range=(0.8, 1.2)) -> np.ndarray:
    """Scale keypoints around body center with random factor."""
    factor = random.uniform(*scale_range)
    if abs(factor - 1.0) < 1e-5:
        return sequence.copy()

    result = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        valid = np.any(frame != 0, axis=1)
        if not valid.any():
            result.append(frame_flat.copy())
            continue
        cx = np.median(frame[valid, 0])
        cy = np.median(frame[valid, 1])
        frame[valid, 0] = (frame[valid, 0] - cx) * factor + cx
        frame[valid, 1] = (frame[valid, 1] - cy) * factor + cy
        result.append(frame.flatten())
    return np.array(result, dtype=np.float32)


def rotate_keypoints_sequence(sequence: np.ndarray,
                               angle_range=(-15, 15)) -> np.ndarray:
    """Rotate keypoints around body center."""
    angle_deg = random.uniform(*angle_range)
    angle_rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)

    result = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        valid = np.any(frame != 0, axis=1)
        if not valid.any():
            result.append(frame_flat.copy())
            continue
        cx = np.median(frame[valid, 0])
        cy = np.median(frame[valid, 1])
        x, y = frame[valid, 0] - cx, frame[valid, 1] - cy
        frame[valid, 0] = x * cos_a - y * sin_a + cx
        frame[valid, 1] = x * sin_a + y * cos_a + cy
        result.append(frame.flatten())
    return np.array(result, dtype=np.float32)


def translate_keypoints_sequence(sequence: np.ndarray,
                                  tx_range=(-0.05, 0.05),
                                  ty_range=(-0.05, 0.05)) -> np.ndarray:
    """Translate keypoints by random offsets."""
    dx = random.uniform(*tx_range)
    dy = random.uniform(*ty_range)
    result = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        valid = np.any(frame != 0, axis=1)
        frame[valid, 0] += dx
        frame[valid, 1] += dy
        result.append(frame.flatten())
    return np.array(result, dtype=np.float32)


def time_stretch_sequence(sequence: np.ndarray,
                          speed_range=(0.8, 1.2)) -> np.ndarray:
    """Change playback speed by resampling frames."""
    speed = random.uniform(*speed_range)
    if abs(speed - 1.0) < 1e-5:
        return sequence.copy()
    n_orig = len(sequence)
    n_new  = max(5, int(round(n_orig / speed)))
    indices = np.round(np.linspace(0, n_orig - 1, n_new)).astype(int)
    indices = np.clip(indices, 0, n_orig - 1)
    return sequence[indices].copy()


def mirror_sequence(sequence: np.ndarray) -> np.ndarray:
    """Mirror (horizontal flip) — swap left/right hands and negate x."""
    mirrored = sequence.copy()
    frames = mirrored.reshape(len(mirrored), -1, 3)
    frames[:, :, 0] = -frames[:, :, 0]
    ls = N_UPPER_BODY_POSE
    le = ls + N_HAND_LANDMARKS
    rs = le
    re = rs + N_HAND_LANDMARKS
    left_copy  = frames[:, ls:le, :].copy()
    right_copy = frames[:, rs:re, :].copy()
    frames[:, ls:le, :] = right_copy
    frames[:, rs:re, :] = left_copy
    return frames.reshape(len(mirrored), -1).astype(np.float32)


def gaussian_noise_sequence(sequence: np.ndarray,
                             std=0.008) -> np.ndarray:
    """Add Gaussian noise to keypoints."""
    noise = np.random.normal(0, std, sequence.shape).astype(np.float32)
    return (sequence + noise).astype(np.float32)


def landmark_dropout_sequence(sequence: np.ndarray,
                                dropout_prob=0.04) -> np.ndarray:
    """Randomly zero out hand landmarks to simulate detection failures."""
    aug = sequence.copy()
    frames = aug.reshape(len(aug), -1, 3)
    hs = N_UPPER_BODY_POSE
    he = N_TOTAL_LANDMARKS
    mask = np.random.random((len(frames), he - hs)) < dropout_prob
    frames[:, hs:he, :][mask] = 0.0
    return frames.reshape(len(aug), -1).astype(np.float32)


def inter_hand_distance_augment(sequence: np.ndarray,
                                 dx_range=(-0.08, 0.08)) -> np.ndarray:
    """Modify inter-hand distance — simplified IK approximation."""
    dx_total = random.uniform(*dx_range)
    if abs(dx_total) < 1e-5:
        return sequence.copy()

    result = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        wl = frame[POSE_LM_LEFT_WRIST, :2]
        wr = frame[POSE_LM_RIGHT_WRIST, :2]
        if np.all(wl == 0) or np.all(wr == 0):
            result.append(frame.flatten())
            continue

        # Shift left hand left, right hand right (or vice versa)
        half_dx = dx_total / 2.0

        # Move wrists
        frame[POSE_LM_LEFT_WRIST, 0]  -= half_dx
        frame[POSE_LM_RIGHT_WRIST, 0] += half_dx

        # Move hand landmarks along with wrist
        lh_start = N_UPPER_BODY_POSE
        lh_end   = lh_start + N_HAND_LANDMARKS
        rh_start = lh_end
        rh_end   = rh_start + N_HAND_LANDMARKS

        lh_valid = np.any(frame[lh_start:lh_end, :2] != 0, axis=1)
        rh_valid = np.any(frame[rh_start:rh_end, :2] != 0, axis=1)
        frame[lh_start:lh_end][lh_valid, 0] -= half_dx
        frame[rh_start:rh_end][rh_valid, 0] += half_dx

        result.append(frame.flatten())
    return np.array(result, dtype=np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Augmentation list and generator
# ══════════════════════════════════════════════════════════════════════════════

AUGMENTATION_FUNCTIONS = [
    scale_keypoints_sequence,
    rotate_keypoints_sequence,
    translate_keypoints_sequence,
    time_stretch_sequence,
    mirror_sequence,
    gaussian_noise_sequence,
    landmark_dropout_sequence,
    inter_hand_distance_augment,
]


def generate_augmented_samples(original_sequence: np.ndarray,
                                augmentation_functions=None,
                                num_samples: int = 200,
                                max_augs_per_sample: int = 3) -> list:
    """
    Generate multiple augmented samples by random combination of techniques.

    Adapted from Vietnamese-SLR's approach:
    Each sample applies 1-max_augs_per_sample random augmentation functions.

    Args:
        original_sequence: (N_frames, 201) numpy array
        augmentation_functions: list of aug functions
        num_samples: number of augmented samples to generate
        max_augs_per_sample: max augmentations per sample

    Returns:
        list of (N_frames', 201) numpy arrays (frame count may vary)
    """
    if augmentation_functions is None:
        augmentation_functions = AUGMENTATION_FUNCTIONS

    generated = []
    n_funcs = len(augmentation_functions)

    for _ in range(num_samples):
        seq = original_sequence.copy()
        n_augs = random.randint(1, min(max_augs_per_sample, n_funcs))
        selected = random.sample(augmentation_functions, n_augs)
        random.shuffle(selected)

        valid = True
        for aug_fn in selected:
            try:
                seq = aug_fn(seq)
                if seq is None or len(seq) < 3:
                    valid = False
                    break
                if np.isnan(seq).any() or np.isinf(seq).any():
                    valid = False
                    break
            except Exception:
                valid = False
                break

        if valid and seq is not None and len(seq) >= 3:
            generated.append(seq)

    return generated
