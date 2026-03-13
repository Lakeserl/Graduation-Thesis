"""
data_processor_v2.py
====================
VSL Data Processor - Version 2

Thay đổi so với v1:
  - TARGET_FRAMES        : 60  → 120  (giữ đủ temporal info)
  - NUM_AUGMENTATIONS    : 9   → 15   (thêm mirror, noise, dropout, combos)
  - MIN_VIDEOS_PER_CLASS : 1   → 3    (chỉ giữ class có >= 3 videos gốc)
  - Fix bug augment_translate  (dùng .copy() tránh mutate in-place)
  - Fix thứ tự: repair trước → quality check sau
  - Fix interpolate_to_target_frames dùng vectorized interp1d (nhanh ~10x)
  - Thêm augmentation: mirror, gaussian_noise, landmark_dropout
"""

import cv2
import numpy as np
import os
import mediapipe as mp
import pandas as pd
from tqdm import tqdm
import json
from scipy.interpolate import interp1d
import random
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import logging
from collections import defaultdict, Counter
from sklearn.model_selection import train_test_split

mp_holistic = mp.solutions.holistic

# ── Landmark dimensions ───────────────────────────────────────────────────────
N_UPPER_BODY_POSE  = 25
N_HAND_LANDMARKS   = 21
N_TOTAL_LANDMARKS  = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2   # 67
LANDMARKS_DIM      = N_TOTAL_LANDMARKS * 3                       # 201

# ── Processing config (v2 changes) ────────────────────────────────────────────
TARGET_FRAMES           = 120   # v1=60  → giữ đủ temporal info
NUM_AUGMENTATIONS       = 15    # v1=9   → thêm mirror + noise + dropout combos
MIN_VIDEOS_PER_CLASS    = 3     # v1=1   → chỉ giữ class có >= 3 videos gốc
RANDOM_SEED             = 42

# ── Quality filter thresholds ─────────────────────────────────────────────────
MIN_FRAMES_PER_VIDEO        = 5
MAX_ZERO_FRAME_RATIO        = 0.30
MAX_BOTH_HANDS_MISSING_RATIO= 0.85
MAX_OUTLIER_FRAME_RATIO     = 0.25
OUTLIER_CLIP_THRESHOLD      = 5.0
MAX_SHORT_GAP_FRAMES        = 2
SMOOTHING_WINDOW            = 3

# ── Paths ─────────────────────────────────────────────────────────────────────
DATASET_PATH = 'data/Dataset'
OUTPUT_PATH  = 'data/Dataset_Processed_v2'

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Label helpers
# ══════════════════════════════════════════════════════════════════════════════

def normalize_text(text: str) -> str:
    return text.replace(" ", "")


def parse_filename_region(filename: str) -> str:
    name = filename.replace(".mp4", "").replace(".avi", "")
    if name.endswith('B'):
        return 'B'
    elif name.endswith('N'):
        return 'N'
    elif name.endswith('T'):
        return 'T'
    else:
        return 'All'


def create_combined_label(word: str, region: str) -> str:
    region_map = {'B': 'Bac', 'N': 'Nam', 'T': 'Trung', 'All': 'All'}
    return f"{normalize_text(word)}_{region_map.get(region, 'All')}"


# ══════════════════════════════════════════════════════════════════════════════
# MediaPipe extraction
# ══════════════════════════════════════════════════════════════════════════════

def mediapipe_detection(image: np.ndarray, model) -> object:
    image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    image_rgb.flags.writeable = False
    results = model.process(image_rgb)
    image_rgb.flags.writeable = True
    return results


def extract_keypoints(results) -> np.ndarray:
    pose_kps       = np.zeros((N_UPPER_BODY_POSE,  3), dtype=np.float32)
    left_hand_kps  = np.zeros((N_HAND_LANDMARKS,   3), dtype=np.float32)
    right_hand_kps = np.zeros((N_HAND_LANDMARKS,   3), dtype=np.float32)

    if results.pose_landmarks:
        for i in range(N_UPPER_BODY_POSE):
            if i < len(results.pose_landmarks.landmark):
                lm = results.pose_landmarks.landmark[i]
                pose_kps[i] = [lm.x, lm.y, lm.z]

    if results.left_hand_landmarks:
        left_hand_kps = np.array(
            [[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark],
            dtype=np.float32
        )

    if results.right_hand_landmarks:
        right_hand_kps = np.array(
            [[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark],
            dtype=np.float32
        )

    return np.concatenate([pose_kps, left_hand_kps, right_hand_kps]).flatten().astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Gap filling & smoothing
# ══════════════════════════════════════════════════════════════════════════════

def _fill_short_gaps_1d(values: np.ndarray, missing_mask: np.ndarray, max_gap: int) -> np.ndarray:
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
        end   = i - 1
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
    if len(sequence) < 3:
        return sequence

    repaired = sequence.copy()
    frames   = repaired.reshape(len(repaired), -1, 3)

    left_start  = N_UPPER_BODY_POSE
    left_end    = left_start + N_HAND_LANDMARKS
    right_start = left_end
    right_end   = right_start + N_HAND_LANDMARKS

    left_hand  = frames[:, left_start:left_end,   :]
    right_hand = frames[:, right_start:right_end, :]

    left_missing_mask  = (left_hand  == 0).all(axis=2)
    right_missing_mask = (right_hand == 0).all(axis=2)

    for lm_idx in range(N_HAND_LANDMARKS):
        lm = left_missing_mask[:, lm_idx]
        if lm.any() and not lm.all():
            for d in range(3):
                left_hand[:, lm_idx, d] = _fill_short_gaps_1d(left_hand[:, lm_idx, d], lm, max_gap)

        rm = right_missing_mask[:, lm_idx]
        if rm.any() and not rm.all():
            for d in range(3):
                right_hand[:, lm_idx, d] = _fill_short_gaps_1d(right_hand[:, lm_idx, d], rm, max_gap)

    return frames.reshape(len(repaired), -1).astype(np.float32)


def temporal_smooth(sequence: np.ndarray, window_size: int = SMOOTHING_WINDOW) -> np.ndarray:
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


# ══════════════════════════════════════════════════════════════════════════════
# Quality metrics
# ══════════════════════════════════════════════════════════════════════════════

def compute_sequence_quality_metrics(sequence: np.ndarray,
                                      outlier_threshold: float = OUTLIER_CLIP_THRESHOLD
                                      ) -> Dict[str, float]:
    if sequence.size == 0:
        return {k: 1.0 for k in [
            'zero_frame_ratio', 'outlier_frame_ratio',
            'left_hand_missing_ratio', 'right_hand_missing_ratio',
            'both_hands_missing_ratio'
        ]}

    hand_start    = N_UPPER_BODY_POSE * 3
    left_hand_end = hand_start + N_HAND_LANDMARKS * 3
    right_hand_end= left_hand_end + N_HAND_LANDMARKS * 3

    zero_frame_ratio    = float((sequence == 0).all(axis=1).mean())
    outlier_frame_ratio = float((np.abs(sequence) > outlier_threshold).any(axis=1).mean())

    left_missing  = (sequence[:, hand_start:left_hand_end]  == 0).all(axis=1)
    right_missing = (sequence[:, left_hand_end:right_hand_end] == 0).all(axis=1)

    return {
        'zero_frame_ratio':         zero_frame_ratio,
        'outlier_frame_ratio':      outlier_frame_ratio,
        'left_hand_missing_ratio':  float(left_missing.mean()),
        'right_hand_missing_ratio': float(right_missing.mean()),
        'both_hands_missing_ratio': float((left_missing & right_missing).mean()),
    }


def is_sequence_quality_acceptable(metrics: Dict[str, float]) -> Tuple[bool, str]:
    if metrics['zero_frame_ratio']        > MAX_ZERO_FRAME_RATIO:
        return False, "too_many_all_zero_frames"
    if metrics['both_hands_missing_ratio']> MAX_BOTH_HANDS_MISSING_RATIO:
        return False, "both_hands_missing_most_frames"
    if metrics['outlier_frame_ratio']     > MAX_OUTLIER_FRAME_RATIO:
        return False, "too_many_outlier_frames"
    return True, "ok"


# ══════════════════════════════════════════════════════════════════════════════
# Normalization & cleaning
# ══════════════════════════════════════════════════════════════════════════════

def normalize_landmarks(sequence: np.ndarray) -> np.ndarray:
    LEFT_SHOULDER_IDX  = 11
    RIGHT_SHOULDER_IDX = 12
    normalized = []

    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)          # (67, 3)
        ls    = frame[LEFT_SHOULDER_IDX,  :3]
        rs    = frame[RIGHT_SHOULDER_IDX, :3]
        center         = (ls + rs) / 2
        shoulder_width = np.linalg.norm(ls - rs)
        if shoulder_width < 1e-6:
            shoulder_width = 1.0
        normalized.append(((frame - center) / shoulder_width).flatten())

    return np.array(normalized, dtype=np.float32)


def clean_sequence(sequence: np.ndarray) -> np.ndarray:
    cleaned = np.clip(sequence, -OUTLIER_CLIP_THRESHOLD, OUTLIER_CLIP_THRESHOLD)
    return temporal_smooth(cleaned, window_size=SMOOTHING_WINDOW).astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Interpolation  (v2: vectorized — ~10x faster than v1 loop)
# ══════════════════════════════════════════════════════════════════════════════

def interpolate_to_target_frames(sequence: np.ndarray,
                                  target_len: int = TARGET_FRAMES) -> np.ndarray:
    if len(sequence) < 2:
        logger.warning("Sequence too short, returning zeros")
        return np.zeros((target_len, sequence.shape[1]), dtype=np.float32)

    if len(sequence) == target_len:
        return sequence.astype(np.float32)

    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)

    # Vectorized: interpolate all features at once (v1 did feature-by-feature loop)
    f = interp1d(x_old, sequence, axis=0, kind='linear')
    return f(x_new).astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Augmentation  (v2: 15 strategies, mirror + noise + dropout added)
# ══════════════════════════════════════════════════════════════════════════════

def augment_rotate(sequence: np.ndarray,
                   angle_range: Tuple[float, float] = (-10, 10)) -> np.ndarray:
    angle = np.radians(random.uniform(*angle_range))
    cos_a, sin_a = np.cos(angle), np.sin(angle)
    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        x, y  = frame[:, 0], frame[:, 1]
        frame[:, 0] = x * cos_a - y * sin_a
        frame[:, 1] = x * sin_a + y * cos_a
        augmented.append(frame.flatten())
    return np.array(augmented, dtype=np.float32)


def augment_scale(sequence: np.ndarray,
                  scale_range: Tuple[float, float] = (0.85, 1.15)) -> np.ndarray:
    scale = random.uniform(*scale_range)
    return (sequence * scale).astype(np.float32)


def augment_translate(sequence: np.ndarray,
                      shift_range: Tuple[float, float] = (-0.05, 0.05)) -> np.ndarray:
    dx = random.uniform(*shift_range)
    dy = random.uniform(*shift_range)
    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()   # FIX v1 bug: .copy() prevents mutation
        frame[:, 0] += dx
        frame[:, 1] += dy
        augmented.append(frame.flatten())
    return np.array(augmented, dtype=np.float32)


def augment_time_warp(sequence: np.ndarray,
                      warp_range: Tuple[float, float] = (0.8, 1.2),
                      target_len: int = TARGET_FRAMES) -> np.ndarray:
    warp_factor = random.uniform(*warp_range)
    temp_len    = max(10, min(int(len(sequence) * warp_factor), 200))
    x_old       = np.linspace(0, 1, len(sequence))
    x_new       = np.linspace(0, 1, temp_len)
    f           = interp1d(x_old, sequence, axis=0, kind='linear')
    warped      = f(x_new).astype(np.float32)
    return interpolate_to_target_frames(warped, target_len)


def augment_mirror(sequence: np.ndarray) -> np.ndarray:
    """
    Lật ngang toàn bộ sequence và swap left/right hand.
    Quan trọng cho sign language vì nhiều ký hiệu có tính đối xứng.
    """
    mirrored = sequence.copy()
    frames   = mirrored.reshape(len(mirrored), -1, 3)

    # Flip x coordinate
    frames[:, :, 0] = -frames[:, :, 0]

    # Swap left ↔ right hand landmarks
    left_start  = N_UPPER_BODY_POSE                      # idx 25
    left_end    = left_start + N_HAND_LANDMARKS          # idx 46
    right_start = left_end                               # idx 46
    right_end   = right_start + N_HAND_LANDMARKS         # idx 67

    left_copy  = frames[:, left_start:left_end,   :].copy()
    right_copy = frames[:, right_start:right_end, :].copy()
    frames[:, left_start:left_end,   :] = right_copy
    frames[:, right_start:right_end, :] = left_copy

    return frames.reshape(len(mirrored), -1).astype(np.float32)


def augment_gaussian_noise(sequence: np.ndarray, std: float = 0.008) -> np.ndarray:
    """
    Thêm Gaussian noise nhỏ để tăng robustness với jitter của MediaPipe.
    std=0.008 ≈ 0.8% shoulder_width — đủ nhỏ để không làm mất ký hiệu.
    """
    noise = np.random.normal(0, std, sequence.shape).astype(np.float32)
    return (sequence + noise).astype(np.float32)


def augment_landmark_dropout(sequence: np.ndarray,
                              dropout_prob: float = 0.04) -> np.ndarray:
    """
    Randomly zero-out một số landmarks để simulate
    MediaPipe detection failure nhỏ lẻ.
    dropout_prob=0.04 → khoảng 4% landmarks bị drop mỗi frame.
    """
    augmented = sequence.copy()
    frames    = augmented.reshape(len(augmented), -1, 3)

    # Chỉ dropout hand landmarks, không dropout pose
    hand_start = N_UPPER_BODY_POSE   # idx 25
    hand_end   = N_TOTAL_LANDMARKS   # idx 67

    mask = np.random.random((len(frames), hand_end - hand_start)) < dropout_prob
    frames[:, hand_start:hand_end, :][mask] = 0.0

    return frames.reshape(len(augmented), -1).astype(np.float32)


def apply_augmentation_strategy(sequence: np.ndarray, aug_id: int) -> np.ndarray:
    """
    15 augmentation strategies (v2):
      0-1  : rotate nhỏ
      2-3  : scale
      4-5  : translate
      6-7  : time warp
      8    : rotate + scale combo
      9    : mirror (NEW)
      10   : gaussian noise (NEW)
      11   : landmark dropout (NEW)
      12   : mirror + rotate combo (NEW)
      13   : mirror + scale combo (NEW)
      14   : noise + time warp combo (NEW)
    """
    strategies = {
        0:  lambda s: augment_rotate(s,     angle_range=(-5, -2)),
        1:  lambda s: augment_rotate(s,     angle_range=(2, 5)),
        2:  lambda s: augment_scale(s,      scale_range=(0.85, 0.95)),
        3:  lambda s: augment_scale(s,      scale_range=(1.05, 1.15)),
        4:  lambda s: augment_translate(s,  shift_range=(-0.05, -0.02)),
        5:  lambda s: augment_translate(s,  shift_range=(0.02, 0.05)),
        6:  lambda s: augment_time_warp(s,  warp_range=(0.8, 0.9)),
        7:  lambda s: augment_time_warp(s,  warp_range=(1.1, 1.2)),
        8:  lambda s: augment_scale(augment_rotate(s, angle_range=(-5, 5)),
                                    scale_range=(0.9, 1.1)),
        # ── v2 new ────────────────────────────────────────────────────────────
        9:  lambda s: augment_mirror(s),
        10: lambda s: augment_gaussian_noise(s, std=0.008),
        11: lambda s: augment_landmark_dropout(s, dropout_prob=0.04),
        12: lambda s: augment_rotate(augment_mirror(s), angle_range=(-5, 5)),
        13: lambda s: augment_scale(augment_mirror(s),  scale_range=(0.9, 1.1)),
        14: lambda s: augment_time_warp(augment_gaussian_noise(s, std=0.006),
                                        warp_range=(0.85, 1.15)),
    }
    return strategies.get(aug_id, lambda s: s)(sequence)


# ══════════════════════════════════════════════════════════════════════════════
# Video processing
# ══════════════════════════════════════════════════════════════════════════════

def process_single_video(video_path: str, holistic) -> Optional[np.ndarray]:
    if not os.path.exists(video_path):
        logger.error(f"Video not found: {video_path}")
        return None

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        logger.error(f"Cannot open video: {video_path}")
        return None

    raw_sequence = []
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        results   = mediapipe_detection(frame, holistic)
        keypoints = extract_keypoints(results)
        raw_sequence.append(keypoints)

    cap.release()

    if len(raw_sequence) == 0:
        logger.error(f"No frames extracted: {video_path}")
        return None

    return np.array(raw_sequence, dtype=np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Main processor class
# ══════════════════════════════════════════════════════════════════════════════

class VSLDataProcessorV2:

    def __init__(self,
                 dataset_path: str           = DATASET_PATH,
                 output_path:  str           = OUTPUT_PATH,
                 include_region: bool        = False,
                 min_videos_per_class: int   = MIN_VIDEOS_PER_CLASS):
        self.dataset_path        = Path(dataset_path)
        self.output_path         = Path(output_path)
        self.include_region      = include_region
        self.min_videos_per_class= min_videos_per_class
        self.videos_dir          = self.dataset_path / "Videos"
        self.text_dir            = self.dataset_path / "Text"
        self.label_csv_path      = self.text_dir / "label.csv"
        self.sequences_dir       = self.output_path / "sequences"
        self.sequences_dir.mkdir(parents=True, exist_ok=True)

        self.metadata  = []
        self.label_map = {}
        self.statistics = {
            'total_videos': 0,
            'total_samples': 0,
            'failed_videos': [],
            'filtered_videos': [],
            'label_distribution': {},
            'region_distribution': {},
            'word_distribution': {},
            'quality_filter_summary': {'accepted_videos': 0, 'rejected_videos': 0},
            'v2_config': {
                'TARGET_FRAMES':          TARGET_FRAMES,
                'NUM_AUGMENTATIONS':      NUM_AUGMENTATIONS,
                'MIN_VIDEOS_PER_CLASS':   min_videos_per_class,
            }
        }

    # ── Label loading ──────────────────────────────────────────────────────────

    def load_and_create_labels(self) -> pd.DataFrame:
        if not self.label_csv_path.exists():
            raise FileNotFoundError(f"Label CSV not found: {self.label_csv_path}")

        df = pd.read_csv(self.label_csv_path)
        logger.info(f"📋 Loaded {len(df)} videos from CSV")

        df['region'] = df['VIDEO'].apply(parse_filename_region)

        if self.include_region:
            df['combined_label'] = df.apply(
                lambda r: create_combined_label(r['LABEL'], r['region']), axis=1)
            logger.info("🏷️  Using Word+Region labels")
        else:
            df['combined_label'] = df['LABEL'].apply(normalize_text)
            logger.info("🏷️  Using Word-only labels")

        # ── v2: filter classes with too few videos ─────────────────────────────
        if self.min_videos_per_class > 1:
            label_counts  = df['combined_label'].value_counts()
            valid_labels  = label_counts[label_counts >= self.min_videos_per_class].index
            before        = len(df)
            df            = df[df['combined_label'].isin(valid_labels)].reset_index(drop=True)
            removed_classes = len(label_counts) - len(valid_labels)
            logger.info(
                f"🔍 Class filter (>= {self.min_videos_per_class} videos): "
                f"kept {len(df)}/{before} videos, "
                f"{len(valid_labels)} classes "
                f"(removed {removed_classes} sparse classes)"
            )

        unique_labels  = sorted(df['combined_label'].unique())
        self.label_map = {label: idx for idx, label in enumerate(unique_labels)}

        label_map_path = self.output_path / 'label_map.json'
        with open(label_map_path, 'w', encoding='utf-8') as f:
            json.dump(self.label_map, f, ensure_ascii=False, indent=2)

        logger.info(f"✅ Created {len(self.label_map)} unique labels")
        logger.info(f"   - Unique words  : {df['LABEL'].nunique()}")
        logger.info(f"   - Region counts : {df['region'].value_counts().to_dict()}")

        return df

    # ── Main processing loop ───────────────────────────────────────────────────

    def process_dataset(self):
        random.seed(RANDOM_SEED)
        np.random.seed(RANDOM_SEED)

        df = self.load_and_create_labels()
        self.statistics['total_videos'] = len(df)

        for label_id in self.label_map.values():
            (self.sequences_dir / str(label_id)).mkdir(exist_ok=True)

        total_samples = 0

        logger.info(f"\n{'='*60}")
        logger.info("🚀 Starting video processing (v2)...")
        logger.info(f"   TARGET_FRAMES      = {TARGET_FRAMES}")
        logger.info(f"   NUM_AUGMENTATIONS  = {NUM_AUGMENTATIONS}")
        logger.info(f"   Classes to process = {len(self.label_map)}")
        logger.info(f"{'='*60}\n")

        with mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
        ) as holistic:

            for row in tqdm(df.itertuples(index=False), total=len(df),
                            desc="Processing Videos"):
                video_name     = row.VIDEO
                label_text     = row.LABEL
                region         = row.region
                combined_label = row.combined_label
                label_id       = self.label_map[combined_label]
                video_path     = self.videos_dir / video_name

                raw_sequence = process_single_video(str(video_path), holistic)

                if raw_sequence is None or len(raw_sequence) < MIN_FRAMES_PER_VIDEO:
                    logger.warning(f"⚠️  Skipped {video_name}: too few frames / extraction failed")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                # ── v2 fix: repair FIRST, then quality check ──────────────────
                repaired_sequence = repair_missing_hand_landmarks(
                    raw_sequence, max_gap=MAX_SHORT_GAP_FRAMES)

                quality_metrics = compute_sequence_quality_metrics(repaired_sequence)
                quality_ok, quality_reason = is_sequence_quality_acceptable(quality_metrics)

                if not quality_ok:
                    self.statistics['filtered_videos'].append({
                        'video_name':    video_name,
                        'reason':        quality_reason,
                        'quality_metrics': quality_metrics,
                    })
                    self.statistics['quality_filter_summary']['rejected_videos'] += 1
                    logger.warning(
                        f"⚠️  Filtered {video_name}: {quality_reason} "
                        f"(both_hands_missing={quality_metrics['both_hands_missing_ratio']:.2f}, "
                        f"zero_frames={quality_metrics['zero_frame_ratio']:.2f})"
                    )
                    continue

                # ── Normalize → clean → interpolate ───────────────────────────
                try:
                    normalized_sequence = normalize_landmarks(repaired_sequence)
                except Exception as e:
                    logger.error(f"❌ Normalization failed for {video_name}: {e}")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                cleaned_sequence = clean_sequence(normalized_sequence)
                sequence_120     = interpolate_to_target_frames(cleaned_sequence, TARGET_FRAMES)

                self.statistics['quality_filter_summary']['accepted_videos'] += 1

                # ── Save original ──────────────────────────────────────────────
                video_stem = video_name.replace('.mp4', '').replace('.avi', '')
                save_dir   = self.sequences_dir / str(label_id)
                orig_path  = save_dir / f"{video_stem}_orig.npy"
                np.save(orig_path, sequence_120)

                self.metadata.append(self._make_meta(
                    video_stem, video_name, label_text, region,
                    combined_label, label_id, orig_path,
                    sequence_120.shape, False, None,
                    len(raw_sequence), quality_metrics
                ))
                total_samples += 1

                # ── Augmentations ──────────────────────────────────────────────
                for aug_id in range(NUM_AUGMENTATIONS):
                    try:
                        augmented    = apply_augmentation_strategy(cleaned_sequence, aug_id)
                        augmented_120= interpolate_to_target_frames(augmented, TARGET_FRAMES)
                        aug_path     = save_dir / f"{video_stem}_aug_{aug_id}.npy"
                        np.save(aug_path, augmented_120)

                        self.metadata.append(self._make_meta(
                            video_stem, video_name, label_text, region,
                            combined_label, label_id, aug_path,
                            augmented_120.shape, True, aug_id,
                            len(raw_sequence), quality_metrics
                        ))
                        total_samples += 1

                    except Exception as e:
                        logger.error(f"❌ Augmentation {aug_id} failed for {video_name}: {e}")

        self.statistics['total_samples'] = total_samples
        self._calculate_statistics()
        self._save_outputs()
        self._print_summary()

    def _make_meta(self, video_stem, video_name, label_text, region,
                   combined_label, label_id, path, shape,
                   is_aug, aug_id, orig_frames, quality_metrics) -> Dict:
        return {
            'video_id':          video_stem,
            'original_filename': video_name,
            'word':              label_text,
            'region':            region,
            'combined_label':    combined_label,
            'label_id':          label_id,
            'sequence_path':     str(Path(path).relative_to(self.output_path)),
            'shape':             list(shape),
            'is_augmented':      is_aug,
            'augmentation_id':   aug_id,
            'original_frames':   orig_frames,
            'quality_metrics':   quality_metrics,
        }

    def _calculate_statistics(self):
        label_counter  = Counter()
        region_counter = Counter()
        word_counter   = Counter()
        for item in self.metadata:
            if not item['is_augmented']:
                label_counter [item['combined_label']] += 1
                region_counter[item['region']]          += 1
                word_counter  [item['word']]             += 1
        self.statistics['label_distribution']  = dict(label_counter)
        self.statistics['region_distribution'] = dict(region_counter)
        self.statistics['word_distribution']   = dict(word_counter)

    def _save_outputs(self):
        with open(self.output_path / 'metadata.json', 'w', encoding='utf-8') as f:
            json.dump(self.metadata, f, ensure_ascii=False, indent=2)
        with open(self.output_path / 'statistics.json', 'w', encoding='utf-8') as f:
            json.dump(self.statistics, f, ensure_ascii=False, indent=2)

    def validate_dataset(self):
        logger.info("\n🔍 Validating dataset...")
        valid_count = 0
        for item in tqdm(self.metadata, desc="Validating sequences"):
            seq_path = self.output_path / item['sequence_path']
            if seq_path.exists():
                try:
                    seq = np.load(seq_path)
                    assert seq.shape == (TARGET_FRAMES, LANDMARKS_DIM), \
                        f"Wrong shape: {seq.shape}, expected ({TARGET_FRAMES}, {LANDMARKS_DIM})"
                    assert not np.isnan(seq).any(), "Contains NaN"
                    valid_count += 1
                except Exception as e:
                    logger.error(f"Invalid sequence {seq_path}: {e}")
            else:
                logger.error(f"Missing file: {seq_path}")

        logger.info(f"✅ Valid sequences: {valid_count}/{len(self.metadata)}")

        originals     = [m for m in self.metadata if not m['is_augmented']]
        label_counts  = Counter(m['combined_label'] for m in originals)
        if label_counts:
            logger.info(f"   Unique labels     : {len(label_counts)}")
            logger.info(f"   Min / Max samples : {min(label_counts.values())} / {max(label_counts.values())}")
            logger.info(f"   Mean samples      : {np.mean(list(label_counts.values())):.1f}")

    def _print_summary(self):
        originals = len([m for m in self.metadata if not m['is_augmented']])
        logger.info(f"\n{'='*60}")
        logger.info("✅ PROCESSING COMPLETE (v2)")
        logger.info(f"{'='*60}")
        logger.info(f"   Total videos processed : {self.statistics['total_videos']}")
        logger.info(f"   Accepted videos        : {self.statistics['quality_filter_summary']['accepted_videos']}")
        logger.info(f"   Rejected videos        : {self.statistics['quality_filter_summary']['rejected_videos']}")
        logger.info(f"   Original samples       : {originals}")
        logger.info(f"   Total samples (w/ aug) : {self.statistics['total_samples']}")
        logger.info(f"   Expected total         : {originals * (1 + NUM_AUGMENTATIONS)}")
        logger.info(f"   Unique classes         : {len(self.label_map)}")
        logger.info(f"   TARGET_FRAMES          : {TARGET_FRAMES}")
        logger.info(f"   NUM_AUGMENTATIONS      : {NUM_AUGMENTATIONS}")
        logger.info(f"\n📁 Output: {self.output_path}")
        logger.info(f"{'='*60}\n")


# ══════════════════════════════════════════════════════════════════════════════
# Data splitter  (giữ nguyên logic từ v1, chỉ update path)
# ══════════════════════════════════════════════════════════════════════════════

class DataSplitter:
    def __init__(self, output_path: str = OUTPUT_PATH,
                 train_ratio: float = 0.70,
                 val_ratio:   float = 0.15,
                 test_ratio:  float = 0.15,
                 random_seed: int   = 42):
        self.output_path  = Path(output_path)
        self.train_ratio  = train_ratio
        self.val_ratio    = val_ratio
        self.test_ratio   = test_ratio
        self.random_seed  = random_seed
        assert abs(train_ratio + val_ratio + test_ratio - 1.0) < 1e-6

    def run(self) -> Dict:
        logger.info("\n🔀 Starting Data Splitting...")

        with open(self.output_path / 'metadata.json', encoding='utf-8') as f:
            metadata = json.load(f)

        logger.info(f"   Total samples: {len(metadata)}")

        # Group by video_id → label
        video_to_label = {
            m['video_id']: m['combined_label']
            for m in metadata if not m['is_augmented']
        }
        video_ids    = list(video_to_label.keys())
        video_labels = [video_to_label[v] for v in video_ids]

        label_counts = Counter(video_labels)
        min_count    = min(label_counts.values())

        # First split: train vs temp
        try:
            train_vids, temp_vids, _, temp_labels = train_test_split(
                video_ids, video_labels,
                test_size=self.val_ratio + self.test_ratio,
                stratify=video_labels if min_count >= 2 else None,
                random_state=self.random_seed
            )
        except ValueError:
            train_vids, temp_vids, _, temp_labels = train_test_split(
                video_ids, video_labels,
                test_size=self.val_ratio + self.test_ratio,
                random_state=self.random_seed
            )

        # Second split: val vs test
        val_test_ratio = self.test_ratio / (self.val_ratio + self.test_ratio)
        try:
            val_vids, test_vids = train_test_split(
                temp_vids,
                test_size=val_test_ratio,
                stratify=temp_labels if min_count >= 2 else None,
                random_state=self.random_seed
            )
        except ValueError:
            val_vids, test_vids = train_test_split(
                temp_vids, test_size=val_test_ratio,
                random_state=self.random_seed
            )

        train_set, val_set, test_set = set(train_vids), set(val_vids), set(test_vids)

        train_meta, val_meta, test_meta = [], [], []
        for m in metadata:
            vid = m['video_id']
            if   vid in train_set: train_meta.append(m)
            elif vid in val_set:   val_meta.append(m)
            elif vid in test_set:  test_meta.append(m)

        # Verify no leakage
        assert not (train_set & val_set),  "Leakage: train ∩ val"
        assert not (train_set & test_set), "Leakage: train ∩ test"
        assert not (val_set   & test_set), "Leakage: val ∩ test"
        logger.info("✅ No data leakage")

        for split_name, split_data in [('train', train_meta),
                                        ('val',   val_meta),
                                        ('test',  test_meta)]:
            originals = [m for m in split_data if not m['is_augmented']]
            stats = {
                'split':            split_name,
                'total_samples':    len(split_data),
                'original_samples': len(originals),
                'augmented_samples':len(split_data) - len(originals),
                'unique_videos':    len(set(m['video_id'] for m in split_data)),
                'unique_labels':    len(set(m['combined_label'] for m in split_data)),
                'label_distribution': dict(Counter(m['combined_label'] for m in originals)),
                'region_distribution':dict(Counter(m['region'] for m in originals)),
            }
            out = self.output_path / f'metadata_{split_name}.json'
            with open(out, 'w', encoding='utf-8') as f:
                json.dump({'statistics': stats, 'samples': split_data},
                          f, ensure_ascii=False, indent=2)
            logger.info(
                f"   {split_name:5s}: {stats['total_samples']:6d} samples "
                f"({stats['unique_videos']} videos, {stats['unique_labels']} labels)"
            )

        logger.info("✅ Data Splitting Complete!\n")
        return {
            'train_samples': len(train_meta),
            'val_samples':   len(val_meta),
            'test_samples':  len(test_meta),
        }


# ══════════════════════════════════════════════════════════════════════════════
# Data Quality Analyzer  (giữ nguyên từ v1)
# ══════════════════════════════════════════════════════════════════════════════

class DataQualityAnalyzer:
    """
    Comprehensive data quality analysis for VSL dataset.
    Analyzes:
    - Class imbalance
    - Sequence length distribution
    - Landmark quality (NaN/zeros)
    - Regional variant coverage
    - Outlier detection
    """

    def __init__(self, output_path: str = OUTPUT_PATH):
        self.output_path   = Path(output_path)
        self.sequences_dir = self.output_path / 'sequences'
        self.metadata_path = self.output_path / 'metadata.json'
        self.analysis_results = {}

    def load_metadata(self) -> List[Dict]:
        with open(self.metadata_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    # ── Class imbalance ────────────────────────────────────────────────────────

    def analyze_class_imbalance(self, metadata: List[Dict]) -> Dict:
        logger.info("\n📊 Analyzing Class Imbalance...")

        original_samples = [m for m in metadata if not m['is_augmented']]
        if not original_samples:
            logger.warning("   No original samples found.")
            return {
                'total_classes': 0, 'total_samples': 0,
                'min_samples': 0, 'max_samples': 0,
                'mean_samples': 0.0, 'std_samples': 0.0, 'median_samples': 0.0,
                'imbalance_ratio': 0.0, 'coefficient_of_variation': 0.0,
                'underrepresented_classes': {}, 'overrepresented_classes': {},
                'critical_classes': {}, 'class_distribution': {},
                'recommendations': ['No original samples available.'],
            }

        label_counts = Counter([m['combined_label'] for m in original_samples])
        counts       = list(label_counts.values())

        max_count    = max(counts)
        min_count    = min(counts)
        mean_count   = np.mean(counts)
        std_count    = np.std(counts)
        median_count = np.median(counts)

        imbalance_ratio = max_count / min_count if min_count > 0 else float('inf')
        cv = std_count / mean_count if mean_count > 0 else 0

        threshold_low  = max(1, mean_count - std_count)
        threshold_high = mean_count + std_count
        underrepresented = {k: v for k, v in label_counts.items() if v < threshold_low}
        overrepresented  = {k: v for k, v in label_counts.items() if v > threshold_high}

        critical_threshold = 3
        critical_classes   = {k: v for k, v in label_counts.items() if v < critical_threshold}

        recommendations = []
        if imbalance_ratio > 10:
            recommendations.append("HIGH imbalance ratio (>10x). Consider weighted loss or focal loss.")
        if critical_classes:
            recommendations.append(f"{len(critical_classes)} classes have < {critical_threshold} samples.")
        if cv > 0.5:
            recommendations.append("High variation in class sizes. Consider weighted loss.")

        analysis = {
            'total_classes':             len(label_counts),
            'total_samples':             len(original_samples),
            'min_samples':               min_count,
            'max_samples':               max_count,
            'mean_samples':              float(mean_count),
            'std_samples':               float(std_count),
            'median_samples':            float(median_count),
            'imbalance_ratio':           float(imbalance_ratio),
            'coefficient_of_variation':  float(cv),
            'underrepresented_classes':  underrepresented,
            'overrepresented_classes':   overrepresented,
            'critical_classes':          critical_classes,
            'class_distribution':        dict(sorted(label_counts.items(), key=lambda x: x[1])),
            'recommendations':           recommendations,
        }

        logger.info(f"   - Total classes       : {analysis['total_classes']}")
        logger.info(f"   - Imbalance ratio     : {imbalance_ratio:.2f}x")
        logger.info(f"   - Coeff of variation  : {cv:.2f}")
        logger.info(f"   - Underrepresented    : {len(underrepresented)}")
        logger.info(f"   - Critical (<{critical_threshold} samples): {len(critical_classes)}")
        for rec in recommendations:
            logger.warning(f"   💡 {rec}")

        return analysis

    # ── Sequence lengths ───────────────────────────────────────────────────────

    def analyze_sequence_lengths(self, metadata: List[Dict]) -> Dict:
        logger.info("\n📊 Analyzing Sequence Length Distribution...")

        original_samples = [m for m in metadata if not m['is_augmented']]
        if not original_samples:
            logger.warning("   No original samples found.")
            return {}

        frame_counts = [m['original_frames'] for m in original_samples]

        short_threshold = 10
        long_threshold  = np.percentile(frame_counts, 95) * 1.5
        short_sequences = [m['video_id'] for m in original_samples if m['original_frames'] < short_threshold]
        long_sequences  = [m['video_id'] for m in original_samples if m['original_frames'] > long_threshold]

        analysis = {
            'total_sequences': len(frame_counts),
            'min_frames':      int(min(frame_counts)),
            'max_frames':      int(max(frame_counts)),
            'mean_frames':     float(np.mean(frame_counts)),
            'std_frames':      float(np.std(frame_counts)),
            'median_frames':   float(np.median(frame_counts)),
            'percentiles': {
                '5th':  float(np.percentile(frame_counts, 5)),
                '25th': float(np.percentile(frame_counts, 25)),
                '50th': float(np.percentile(frame_counts, 50)),
                '75th': float(np.percentile(frame_counts, 75)),
                '95th': float(np.percentile(frame_counts, 95)),
            },
            'frame_distribution': dict(Counter(frame_counts)),
            'short_sequences':    short_sequences,
            'long_sequences':     long_sequences,
        }

        logger.info(f"   - Total sequences     : {analysis['total_sequences']}")
        logger.info(f"   - Frame range         : {analysis['min_frames']} - {analysis['max_frames']}")
        logger.info(f"   - Mean ± std          : {analysis['mean_frames']:.1f} ± {analysis['std_frames']:.1f}")
        logger.info(f"   - Short (<{short_threshold} frames) : {len(short_sequences)}")
        logger.info(f"   - Long (>{long_threshold:.0f} frames): {len(long_sequences)}")

        return analysis

    # ── Landmark quality ───────────────────────────────────────────────────────

    def analyze_landmark_quality(self, metadata: List[Dict], sample_size: int = 100) -> Dict:
        logger.info("\n📊 Analyzing Landmark Quality...")

        original_samples = [m for m in metadata if not m['is_augmented']]
        sample_indices   = random.sample(
            range(len(original_samples)), min(sample_size, len(original_samples))
        )

        quality_issues = {'nan_frames': [], 'zero_frames': [], 'outlier_values': [], 'missing_hands': []}
        total_checked = total_nan = total_zero = total_outlier = 0

        for idx in tqdm(sample_indices, desc="Checking landmark quality"):
            sample   = original_samples[idx]
            seq_path = self.output_path / sample['sequence_path']
            if not seq_path.exists():
                continue
            try:
                sequence      = np.load(seq_path)
                total_checked += 1

                # NaN
                nan_mask = np.isnan(sequence)
                if nan_mask.any():
                    n = int(nan_mask.any(axis=1).sum())
                    total_nan += n
                    quality_issues['nan_frames'].append({
                        'video_id': sample['video_id'],
                        'nan_frame_count': n,
                        'nan_percentage': float(n / len(sequence) * 100)
                    })

                # All-zero frames
                zero_mask = (sequence == 0).all(axis=1)
                if zero_mask.any():
                    n = int(zero_mask.sum())
                    total_zero += n
                    quality_issues['zero_frames'].append({
                        'video_id': sample['video_id'],
                        'zero_frame_count': n,
                        'zero_percentage': float(n / len(sequence) * 100)
                    })

                # Outliers
                outlier_mask = np.abs(sequence) > OUTLIER_CLIP_THRESHOLD
                if outlier_mask.any():
                    n = int(outlier_mask.any(axis=1).sum())
                    total_outlier += n
                    quality_issues['outlier_values'].append({
                        'video_id': sample['video_id'],
                        'outlier_frame_count': n,
                        'max_value': float(np.abs(sequence).max())
                    })

                # Missing hands
                hand_start     = N_UPPER_BODY_POSE * 3
                left_hand_end  = hand_start + N_HAND_LANDMARKS * 3
                right_hand_end = left_hand_end + N_HAND_LANDMARKS * 3

                left_miss  = (sequence[:, hand_start:left_hand_end]  == 0).all(axis=1)
                right_miss = (sequence[:, left_hand_end:right_hand_end] == 0).all(axis=1)
                lc, rc     = int(left_miss.sum()), int(right_miss.sum())

                if lc > 0 or rc > 0:
                    quality_issues['missing_hands'].append({
                        'video_id':                   sample['video_id'],
                        'left_hand_missing_frames':   lc,
                        'left_hand_missing_pct':      float(lc / len(sequence) * 100),
                        'right_hand_missing_frames':  rc,
                        'right_hand_missing_pct':     float(rc / len(sequence) * 100),
                        'both_hands_missing_frames':  int((left_miss & right_miss).sum()),
                    })

            except Exception as e:
                logger.error(f"Error loading {seq_path}: {e}")

        analysis = {
            'total_checked': total_checked,
            'sample_size':   sample_size,
            'nan_issues':     {'count': len(quality_issues['nan_frames']),    'total_nan_frames':     total_nan,     'affected_videos': quality_issues['nan_frames'][:10]},
            'zero_issues':    {'count': len(quality_issues['zero_frames']),   'total_zero_frames':    total_zero,    'affected_videos': quality_issues['zero_frames'][:10]},
            'outlier_issues': {'count': len(quality_issues['outlier_values']),'total_outlier_frames': total_outlier, 'affected_videos': quality_issues['outlier_values'][:10]},
            'missing_hand_issues': {'count': len(quality_issues['missing_hands']), 'affected_videos': quality_issues['missing_hands'][:10]},
        }

        logger.info(f"   - Sequences checked   : {total_checked}")
        logger.info(f"   - NaN issues          : {analysis['nan_issues']['count']} videos")
        logger.info(f"   - Zero frame issues   : {analysis['zero_issues']['count']} videos")
        logger.info(f"   - Outlier issues      : {analysis['outlier_issues']['count']} videos")
        logger.info(f"   - Missing hand issues : {analysis['missing_hand_issues']['count']} videos")

        return analysis

    # ── Regional variants ──────────────────────────────────────────────────────

    def analyze_regional_variants(self, metadata: List[Dict]) -> Dict:
        logger.info("\n📊 Analyzing Regional Variant Coverage...")

        original_samples    = [m for m in metadata if not m['is_augmented']]
        region_counts       = Counter([m['region'] for m in original_samples])
        word_regions        = defaultdict(set)
        word_region_counts  = defaultdict(lambda: defaultdict(int))

        for sample in original_samples:
            word_regions[sample['word']].add(sample['region'])
            word_region_counts[sample['word']][sample['region']] += 1

        all_regions = {'B', 'N', 'T'}
        words_all, words_partial, words_single = [], [], []

        for word, regions in word_regions.items():
            actual = regions - {'All'}
            if   len(actual) == 3: words_all.append(word)
            elif len(actual) == 2: words_partial.append({'word': word, 'regions': list(actual), 'missing': list(all_regions - actual)})
            elif len(actual) == 1: words_single.append({'word': word, 'region': list(actual)[0]})

        total_possible  = len(word_regions) * 3
        actual_coverage = sum(len(r - {'All'}) for r in word_regions.values())

        analysis = {
            'total_words':              len(word_regions),
            'region_distribution':      dict(region_counts),
            'words_with_all_3_regions': len(words_all),
            'words_with_2_regions':     len(words_partial),
            'words_with_1_region':      len(words_single),
            'partial_coverage_details': words_partial[:20],
            'single_region_details':    words_single[:20],
            'word_region_matrix':       {w: dict(c) for w, c in word_region_counts.items()},
            'coverage_percentage':      actual_coverage / total_possible * 100 if total_possible > 0 else 0,
        }

        logger.info(f"   - Total words         : {analysis['total_words']}")
        logger.info(f"   - Region distribution : {dict(region_counts)}")
        logger.info(f"   - All 3 regions       : {analysis['words_with_all_3_regions']}")
        logger.info(f"   - 2 regions           : {analysis['words_with_2_regions']}")
        logger.info(f"   - 1 region            : {analysis['words_with_1_region']}")
        logger.info(f"   - Coverage            : {analysis['coverage_percentage']:.1f}%")

        return analysis

    # ── Outlier detection ──────────────────────────────────────────────────────

    def detect_outliers(self, metadata: List[Dict], sample_size: int = 100) -> Dict:
        logger.info("\n📊 Detecting Outliers...")

        original_samples = [m for m in metadata if not m['is_augmented']]
        sample_indices   = random.sample(
            range(len(original_samples)), min(sample_size, len(original_samples))
        )

        sequence_stats = []
        for idx in tqdm(sample_indices, desc="Computing sequence statistics"):
            sample   = original_samples[idx]
            seq_path = self.output_path / sample['sequence_path']
            if not seq_path.exists():
                continue
            try:
                sequence = np.load(seq_path)
                sequence_stats.append({
                    'video_id': sample['video_id'],
                    'label':    sample['combined_label'],
                    'mean':     float(np.mean(sequence)),
                    'std':      float(np.std(sequence)),
                    'max':      float(np.max(sequence)),
                    'min':      float(np.min(sequence)),
                    'range':    float(np.max(sequence) - np.min(sequence)),
                    'variance': float(np.var(sequence)),
                    'motion':   float(np.mean(np.abs(np.diff(sequence, axis=0)))),
                })
            except Exception as e:
                logger.error(f"Error processing {seq_path}: {e}")

        if not sequence_stats:
            return {'error': 'No sequences could be analyzed'}

        means   = np.array([s['mean']   for s in sequence_stats])
        stds    = np.array([s['std']    for s in sequence_stats])
        motions = np.array([s['motion'] for s in sequence_stats])
        ranges  = np.array([s['range']  for s in sequence_stats])

        def find_outliers_iqr(values, metric_name):
            q1, q3  = np.percentile(values, [25, 75])
            iqr     = q3 - q1
            lo, hi  = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            return [
                {'video_id': sequence_stats[i]['video_id'],
                 'label':    sequence_stats[i]['label'],
                 metric_name: float(v),
                 'bounds':   [float(lo), float(hi)]}
                for i, v in enumerate(values) if v < lo or v > hi
            ]

        outliers = {
            'by_mean':   find_outliers_iqr(means,   'mean'),
            'by_std':    find_outliers_iqr(stds,    'std'),
            'by_motion': find_outliers_iqr(motions, 'motion'),
            'by_range':  find_outliers_iqr(ranges,  'range'),
        }

        outlier_counter = Counter()
        for lst in outliers.values():
            for o in lst:
                outlier_counter[o['video_id']] += 1
        multi_metric_outliers = {v: c for v, c in outlier_counter.items() if c >= 2}

        analysis = {
            'total_analyzed':       len(sequence_stats),
            'outliers_by_mean':     len(outliers['by_mean']),
            'outliers_by_std':      len(outliers['by_std']),
            'outliers_by_motion':   len(outliers['by_motion']),
            'outliers_by_range':    len(outliers['by_range']),
            'multi_metric_outliers':multi_metric_outliers,
            'outlier_details':      {k: v[:10] for k, v in outliers.items()},
            'statistics_summary': {
                'mean':   {'mean': float(np.mean(means)),   'std': float(np.std(means))},
                'std':    {'mean': float(np.mean(stds)),    'std': float(np.std(stds))},
                'motion': {'mean': float(np.mean(motions)), 'std': float(np.std(motions))},
                'range':  {'mean': float(np.mean(ranges)),  'std': float(np.std(ranges))},
            },
        }

        logger.info(f"   - Sequences analyzed  : {analysis['total_analyzed']}")
        logger.info(f"   - Outliers by mean    : {analysis['outliers_by_mean']}")
        logger.info(f"   - Outliers by std     : {analysis['outliers_by_std']}")
        logger.info(f"   - Outliers by motion  : {analysis['outliers_by_motion']}")
        logger.info(f"   - Multi-metric        : {len(multi_metric_outliers)}")

        return analysis

    # ── Run all analyses ───────────────────────────────────────────────────────

    def run(self, full_landmark_check: bool = False) -> Dict:
        logger.info(f"\n{'='*60}")
        logger.info("🔍 Starting Data Quality Analysis")
        logger.info(f"{'='*60}")

        metadata = self.load_metadata()

        self.analysis_results['class_imbalance']   = self.analyze_class_imbalance(metadata)
        self.analysis_results['sequence_lengths']  = self.analyze_sequence_lengths(metadata)
        self.analysis_results['landmark_quality']  = self.analyze_landmark_quality(
            metadata, sample_size=len(metadata) if full_landmark_check else 100
        )
        self.analysis_results['regional_variants'] = self.analyze_regional_variants(metadata)
        self.analysis_results['outliers']          = self.detect_outliers(metadata, sample_size=100)

        analysis_path = self.output_path / 'data_quality_analysis.json'
        with open(analysis_path, 'w', encoding='utf-8') as f:
            json.dump(self.analysis_results, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"\n💾 Analysis saved to: {analysis_path}")
        self._print_summary()
        return self.analysis_results

    def _print_summary(self):
        logger.info(f"\n{'='*60}")
        logger.info("📋 DATA QUALITY SUMMARY")
        logger.info(f"{'='*60}")

        ci = self.analysis_results.get('class_imbalance', {})
        logger.info(f"\n🏷️  Class Imbalance:")
        try:    logger.info(f"   - Imbalance ratio : {float(ci.get('imbalance_ratio')):.2f}x")
        except: logger.info( "   - Imbalance ratio : N/A")
        logger.info(f"   - Critical classes: {len(ci.get('critical_classes', {}))}")

        sl = self.analysis_results.get('sequence_lengths', {})
        logger.info(f"\n📏 Sequence Lengths:")
        logger.info(f"   - Range           : {sl.get('min_frames','N/A')} - {sl.get('max_frames','N/A')} frames")
        logger.info(f"   - Short sequences : {len(sl.get('short_sequences', []))}")

        lq = self.analysis_results.get('landmark_quality', {})
        logger.info(f"\n🎯 Landmark Quality:")
        logger.info(f"   - NaN issues      : {lq.get('nan_issues',{}).get('count','N/A')}")
        logger.info(f"   - Zero frame      : {lq.get('zero_issues',{}).get('count','N/A')}")
        logger.info(f"   - Missing hands   : {lq.get('missing_hand_issues',{}).get('count','N/A')}")

        rv = self.analysis_results.get('regional_variants', {})
        logger.info(f"\n🌍 Regional Coverage:")
        try:    logger.info(f"   - Coverage        : {float(rv.get('coverage_percentage')):.1f}%")
        except: logger.info( "   - Coverage        : N/A")
        logger.info(f"   - All 3 regions   : {rv.get('words_with_all_3_regions','N/A')}")

        ol = self.analysis_results.get('outliers', {})
        logger.info(f"\n⚠️  Outliers:")
        logger.info(f"   - Multi-metric    : {len(ol.get('multi_metric_outliers', {}))}")

        logger.info(f"\n{'='*60}")
        logger.info("✅ Data Quality Analysis Complete!")
        logger.info(f"{'='*60}\n")


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    logger.info("🚀 VSL Data Processor v2")
    logger.info(f"   Dataset       : {DATASET_PATH}")
    logger.info(f"   Output        : {OUTPUT_PATH}")
    logger.info(f"   TARGET_FRAMES : {TARGET_FRAMES}")
    logger.info(f"   NUM_AUG       : {NUM_AUGMENTATIONS}")
    logger.info(f"   MIN_VIDEOS/CLS: {MIN_VIDEOS_PER_CLASS}")

    # Step 1: Process
    processor = VSLDataProcessorV2(
        dataset_path=DATASET_PATH,
        output_path=OUTPUT_PATH,
        include_region=False,
        min_videos_per_class=MIN_VIDEOS_PER_CLASS,
    )
    processor.process_dataset()
    processor.validate_dataset()

    # Step 2: Split
    logger.info("\n" + "="*60)
    logger.info("🔀 Running Data Splitting...")
    logger.info("="*60)
    splitter = DataSplitter(
        output_path=OUTPUT_PATH,
        train_ratio=0.70,
        val_ratio=0.15,
        test_ratio=0.15,
        random_seed=RANDOM_SEED,
    )
    splitter.run()

    # Step 3: Quality Analysis
    logger.info("\n" + "="*60)
    logger.info("🔍 Running Data Quality Analysis...")
    logger.info("="*60)
    analyzer = DataQualityAnalyzer(output_path=OUTPUT_PATH)
    analyzer.run(full_landmark_check=False)

    logger.info("🎯 Done! Ready for training.")
    logger.info(f"   Output saved to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()