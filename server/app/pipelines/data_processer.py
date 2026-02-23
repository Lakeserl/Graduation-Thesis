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

N_UPPER_BODY_POSE = 25 
N_HAND_LANDMARKS = 21
N_TOTAL_LANDMARKS = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2  
LANDMARKS_DIM = N_TOTAL_LANDMARKS * 3 

TARGET_FRAMES = 60
NUM_AUGMENTATIONS = 9
RANDOM_SEED = 42

# Preprocessing quality thresholds
MIN_FRAMES_PER_VIDEO = 5
MAX_ZERO_FRAME_RATIO = 0.30
MAX_BOTH_HANDS_MISSING_RATIO = 0.85
MAX_OUTLIER_FRAME_RATIO = 0.25
OUTLIER_CLIP_THRESHOLD = 5.0
MAX_SHORT_GAP_FRAMES = 2
SMOOTHING_WINDOW = 3

# Paths
DATASET_PATH = 'data/Dataset'
OUTPUT_PATH = 'data/Dataset_Processed'

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)



def normalize_text(text: str) -> str:
    text = text.replace(" ", "")
    
    return text


def parse_filename_region(filename: str) -> str:
    name = filename.replace(".mp4", "").replace(".avi", "")
    
    # Check if ends with B/N/T
    if name.endswith('B'):
        return 'B'
    elif name.endswith('N'):
        return 'N'
    elif name.endswith('T'):
        return 'T'
    else:
        return 'All'


def create_combined_label(word: str, region: str) -> str:

    word_normalized = normalize_text(word)
    
    # Map region code to full name
    region_map = {
        'B': 'Bac',
        'N': 'Nam',
        'T': 'Trung',
        'All': 'All'
    }
    
    region_name = region_map.get(region, 'All')
    
    return f"{word_normalized}_{region_name}"



def mediapipe_detection(image: np.ndarray, model) -> object:
    """Run MediaPipe Holistic detection on a single frame."""
    image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    image_rgb.flags.writeable = False
    results = model.process(image_rgb)
    image_rgb.flags.writeable = True
    return results


def extract_keypoints(results) -> np.ndarray:

    pose_kps = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
    left_hand_kps = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)
    right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)

    # Extract pose landmarks (upper body only)
    if results.pose_landmarks:
        for i in range(N_UPPER_BODY_POSE):
            if i < len(results.pose_landmarks.landmark):
                lm = results.pose_landmarks.landmark[i]
                pose_kps[i] = [lm.x, lm.y, lm.z]

    if results.left_hand_landmarks:
        left_hand_kps = np.array([
            [lm.x, lm.y, lm.z] 
            for lm in results.left_hand_landmarks.landmark
        ], dtype=np.float32)

    if results.right_hand_landmarks:
        right_hand_kps = np.array([
            [lm.x, lm.y, lm.z] 
            for lm in results.right_hand_landmarks.landmark
        ], dtype=np.float32)

    keypoints = np.concatenate([pose_kps, left_hand_kps, right_hand_kps])
    return keypoints.flatten().astype(np.float32, copy=False)


def _fill_short_gaps_1d(values: np.ndarray, missing_mask: np.ndarray, max_gap: int) -> np.ndarray:
    """Fill only short missing runs with linear interpolation."""
    if max_gap < 1 or len(values) < 3:
        return values

    output = values.copy()
    i = 0
    n = len(output)

    while i < n:
        if not missing_mask[i]:
            i += 1
            continue

        start = i
        while i < n and missing_mask[i]:
            i += 1
        end = i - 1

        gap_len = end - start + 1
        left = start - 1
        right = end + 1

        # Only fill short internal gaps to avoid fabricating long missing segments.
        if (
            gap_len <= max_gap
            and left >= 0
            and right < n
            and not missing_mask[left]
            and not missing_mask[right]
        ):
            output[start:end + 1] = np.linspace(
                output[left],
                output[right],
                gap_len + 2,
                dtype=np.float32,
            )[1:-1]

    return output


def repair_missing_hand_landmarks(
    sequence: np.ndarray,
    max_gap: int = MAX_SHORT_GAP_FRAMES,
) -> np.ndarray:
    """
    Repair short hand-landmark dropouts (0-runs) while preserving long missing spans.
    Input/Output shape: (T, LANDMARKS_DIM)
    """
    if len(sequence) < 3:
        return sequence

    repaired = sequence.copy()
    frames = repaired.reshape(len(repaired), -1, 3)

    left_start = N_UPPER_BODY_POSE
    left_end = left_start + N_HAND_LANDMARKS
    right_start = left_end
    right_end = right_start + N_HAND_LANDMARKS

    left_hand = frames[:, left_start:left_end, :]
    right_hand = frames[:, right_start:right_end, :]

    left_missing_mask = (left_hand == 0).all(axis=2)   # (T, 21)
    right_missing_mask = (right_hand == 0).all(axis=2)  # (T, 21)

    for lm_idx in range(N_HAND_LANDMARKS):
        left_lm_missing = left_missing_mask[:, lm_idx]
        if left_lm_missing.any() and not left_lm_missing.all():
            for dim in range(3):
                left_hand[:, lm_idx, dim] = _fill_short_gaps_1d(
                    left_hand[:, lm_idx, dim],
                    left_lm_missing,
                    max_gap=max_gap,
                )

        right_lm_missing = right_missing_mask[:, lm_idx]
        if right_lm_missing.any() and not right_lm_missing.all():
            for dim in range(3):
                right_hand[:, lm_idx, dim] = _fill_short_gaps_1d(
                    right_hand[:, lm_idx, dim],
                    right_lm_missing,
                    max_gap=max_gap,
                )

    return frames.reshape(len(repaired), -1).astype(np.float32, copy=False)


def temporal_smooth(sequence: np.ndarray, window_size: int = SMOOTHING_WINDOW) -> np.ndarray:
    """Apply light temporal smoothing to reduce frame-level jitter."""
    if window_size <= 1 or len(sequence) < window_size:
        return sequence

    if window_size % 2 == 0:
        window_size += 1

    kernel = np.ones(window_size, dtype=np.float32) / float(window_size)
    pad = window_size // 2

    padded = np.pad(sequence, ((pad, pad), (0, 0)), mode='edge')
    smoothed = np.empty_like(sequence)

    for feature_idx in range(sequence.shape[1]):
        smoothed[:, feature_idx] = np.convolve(
            padded[:, feature_idx],
            kernel,
            mode='valid',
        )

    return smoothed.astype(np.float32, copy=False)


def compute_sequence_quality_metrics(
    sequence: np.ndarray,
    outlier_threshold: float = OUTLIER_CLIP_THRESHOLD,
) -> Dict[str, float]:
    """Compute quality signals used for filtering noisy samples."""
    if sequence.size == 0:
        return {
            'zero_frame_ratio': 1.0,
            'outlier_frame_ratio': 1.0,
            'left_hand_missing_ratio': 1.0,
            'right_hand_missing_ratio': 1.0,
            'both_hands_missing_ratio': 1.0,
        }

    hand_start = N_UPPER_BODY_POSE * 3
    left_hand_end = hand_start + N_HAND_LANDMARKS * 3
    right_hand_end = left_hand_end + N_HAND_LANDMARKS * 3

    zero_frame_ratio = float((sequence == 0).all(axis=1).mean())
    outlier_frame_ratio = float((np.abs(sequence) > outlier_threshold).any(axis=1).mean())

    left_missing = (sequence[:, hand_start:left_hand_end] == 0).all(axis=1)
    right_missing = (sequence[:, left_hand_end:right_hand_end] == 0).all(axis=1)

    return {
        'zero_frame_ratio': zero_frame_ratio,
        'outlier_frame_ratio': outlier_frame_ratio,
        'left_hand_missing_ratio': float(left_missing.mean()),
        'right_hand_missing_ratio': float(right_missing.mean()),
        'both_hands_missing_ratio': float((left_missing & right_missing).mean()),
    }


def is_sequence_quality_acceptable(metrics: Dict[str, float]) -> Tuple[bool, str]:
    """Hard filters to keep only usable and stable samples."""
    if metrics['zero_frame_ratio'] > MAX_ZERO_FRAME_RATIO:
        return False, "too_many_all_zero_frames"
    if metrics['both_hands_missing_ratio'] > MAX_BOTH_HANDS_MISSING_RATIO:
        return False, "both_hands_missing_most_frames"
    if metrics['outlier_frame_ratio'] > MAX_OUTLIER_FRAME_RATIO:
        return False, "too_many_outlier_frames"
    return True, "ok"


def clean_sequence(sequence: np.ndarray) -> np.ndarray:
    """Post-normalization cleanup for stability."""
    cleaned = sequence.copy()
    cleaned = np.clip(cleaned, -OUTLIER_CLIP_THRESHOLD, OUTLIER_CLIP_THRESHOLD)
    cleaned = temporal_smooth(cleaned, window_size=SMOOTHING_WINDOW)
    return cleaned.astype(np.float32, copy=False)


def normalize_landmarks(sequence: np.ndarray) -> np.ndarray:
    LEFT_SHOULDER_IDX = 11
    RIGHT_SHOULDER_IDX = 12

    normalized_sequence = []

    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)  # (67, 3)

        ls = frame[LEFT_SHOULDER_IDX, :3]
        rs = frame[RIGHT_SHOULDER_IDX, :3]

        center = (ls + rs) / 2
        shoulder_width = np.linalg.norm(ls - rs)

        # Prevent division by zero
        if shoulder_width < 1e-6:
            shoulder_width = 1.0

        # Normalize: translate to origin + scale by shoulder width
        normalized_frame = (frame - center) / shoulder_width

        normalized_sequence.append(normalized_frame.flatten())

    return np.array(normalized_sequence, dtype=np.float32)


def interpolate_to_target_frames(
    sequence: np.ndarray, 
    target_len: int = TARGET_FRAMES
) -> np.ndarray:

    if len(sequence) < 2:
        logger.warning("Sequence too short, returning zeros")
        return np.zeros((target_len, sequence.shape[1]), dtype=np.float32)

    if len(sequence) == target_len:
        return sequence.astype(np.float32, copy=False)

    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)

    interpolated = np.zeros((target_len, sequence.shape[1]), dtype=np.float32)

    for feature_idx in range(sequence.shape[1]):
        f = interp1d(x_old, sequence[:, feature_idx], kind='linear')
        interpolated[:, feature_idx] = f(x_new)

    return interpolated.astype(np.float32, copy=False)

def augment_rotate(sequence: np.ndarray, angle_range: Tuple[float, float] = (-10, 10)) -> np.ndarray:
    angle = np.radians(random.uniform(*angle_range))
    cos_a, sin_a = np.cos(angle), np.sin(angle)

    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)

        x, y, z = frame[:, 0], frame[:, 1], frame[:, 2]
        x_new = x * cos_a - y * sin_a
        y_new = x * sin_a + y * cos_a

        frame_new = np.column_stack([x_new, y_new, z])
        augmented.append(frame_new.flatten())

    return np.array(augmented, dtype=np.float32)


def augment_scale(sequence: np.ndarray, scale_range: Tuple[float, float] = (0.85, 1.15)) -> np.ndarray:
    scale = random.uniform(*scale_range)
    return (sequence * scale).astype(np.float32, copy=False)


def augment_translate(sequence: np.ndarray, shift_range: Tuple[float, float] = (-0.05, 0.05)) -> np.ndarray:
    dx = random.uniform(*shift_range)
    dy = random.uniform(*shift_range)

    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)
        frame[:, 0] += dx
        frame[:, 1] += dy
        augmented.append(frame.flatten())

    return np.array(augmented, dtype=np.float32)


def augment_time_warp(
    sequence: np.ndarray, 
    warp_range: Tuple[float, float] = (0.8, 1.2),
    target_len: int = TARGET_FRAMES
) -> np.ndarray:
    warp_factor = random.uniform(*warp_range)
    temp_len = int(len(sequence) * warp_factor)
    temp_len = max(10, min(temp_len, 120))

    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, temp_len)

    warped = np.zeros((temp_len, sequence.shape[1]), dtype=np.float32)
    for i in range(sequence.shape[1]):
        f = interp1d(x_old, sequence[:, i], kind='linear')
        warped[:, i] = f(x_new)

    return interpolate_to_target_frames(warped, target_len).astype(np.float32, copy=False)


def apply_augmentation_strategy(sequence: np.ndarray, aug_id: int) -> np.ndarray:

    strategies = {
        0: lambda s: augment_rotate(s, angle_range=(-5, -2)),
        1: lambda s: augment_rotate(s, angle_range=(2, 5)),
        2: lambda s: augment_scale(s, scale_range=(0.85, 0.95)),
        3: lambda s: augment_scale(s, scale_range=(1.05, 1.15)),
        4: lambda s: augment_translate(s, shift_range=(-0.05, -0.02)),
        5: lambda s: augment_translate(s, shift_range=(0.02, 0.05)),
        6: lambda s: augment_time_warp(s, warp_range=(0.8, 0.9)),
        7: lambda s: augment_time_warp(s, warp_range=(1.1, 1.2)),
        8: lambda s: augment_scale(augment_rotate(s, angle_range=(-5, 5)), scale_range=(0.9, 1.1)),
    }
    
    return strategies.get(aug_id, lambda s: s)(sequence)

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

        results = mediapipe_detection(frame, holistic)
        keypoints = extract_keypoints(results)
        raw_sequence.append(keypoints)

    cap.release()
    
    if len(raw_sequence) == 0:
        logger.error(f"No frames extracted from {video_path}")
        return None
        
    return np.array(raw_sequence, dtype=np.float32)

class VSLDataProcessor:
    
    def __init__(self, dataset_path: str = DATASET_PATH, output_path: str = OUTPUT_PATH, include_region: bool = False):
        self.dataset_path = Path(dataset_path)
        self.output_path = Path(output_path)
        self.include_region = include_region
        self.videos_dir = self.dataset_path / "Videos"
        self.text_dir = self.dataset_path / "Text"
        self.label_csv_path = self.text_dir / "label.csv"
        

        self.sequences_dir = self.output_path / "sequences"
        self.sequences_dir.mkdir(parents=True, exist_ok=True)
        
        self.metadata = []
        self.label_map = {}
        self.statistics = {
            'total_videos': 0,
            'total_samples': 0,
            'failed_videos': [],
            'filtered_videos': [],
            'label_distribution': {},
            'region_distribution': {},
            'word_distribution': {},
            'quality_filter_summary': {
                'accepted_videos': 0,
                'rejected_videos': 0,
            },
        }
        
    def load_and_create_labels(self) -> pd.DataFrame:
        if not self.label_csv_path.exists():
            raise FileNotFoundError(f"Label CSV not found: {self.label_csv_path}")
            
        df = pd.read_csv(self.label_csv_path)
        logger.info(f"📋 Loaded {len(df)} videos from CSV")
        
        df['region'] = df['VIDEO'].apply(parse_filename_region)
        
        if self.include_region:
            df['combined_label'] = df.apply(
                lambda row: create_combined_label(row['LABEL'], row['region']),
                axis=1
            )
            logger.info("🏷️  Using Word+Region labels")
        else:
            df['combined_label'] = df['LABEL'].apply(normalize_text)
            logger.info("🏷️  Using Word-only labels (region ignored)")
        
        unique_labels = sorted(df['combined_label'].unique())
        self.label_map = {label: idx for idx, label in enumerate(unique_labels)}
        
        label_map_path = self.output_path / 'label_map.json'
        with open(label_map_path, 'w', encoding='utf-8') as f:
            json.dump(self.label_map, f, ensure_ascii=False, indent=2)
        
        logger.info(f"✅ Created {len(self.label_map)} unique labels")
        logger.info(f"📊 Label breakdown:")
        logger.info(f"   - Unique words: {df['LABEL'].nunique()}")
        logger.info(f"   - Regions: {df['region'].value_counts().to_dict()}")
        
        logger.info(f"\n📊 Region distribution per word:")
        word_region_stats = df.groupby('LABEL')['region'].value_counts().unstack(fill_value=0)
        logger.info(f"   Words with all 3 regions: {(word_region_stats > 0).all(axis=1).sum()}")
        logger.info(f"   Words with 2 regions: {((word_region_stats > 0).sum(axis=1) == 2).sum()}")
        logger.info(f"   Words with 1 region: {((word_region_stats > 0).sum(axis=1) == 1).sum()}")
        
        return df
        
    def process_dataset(self):

        random.seed(RANDOM_SEED)
        np.random.seed(RANDOM_SEED)

        df = self.load_and_create_labels()
        self.statistics['total_videos'] = len(df)
        
        for label_id in self.label_map.values():
            (self.sequences_dir / str(label_id)).mkdir(exist_ok=True)
        
        total_samples = 0
        
        logger.info(f"\n{'='*60}")
        logger.info(f"🚀 Starting video processing...")
        logger.info(f"{'='*60}\n")
        
        with mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
        ) as holistic:
            
            for row in tqdm(df.itertuples(index=False), total=len(df), desc="Processing Videos"):
                video_name = row.VIDEO
                label_text = row.LABEL
                region = row.region
                combined_label = row.combined_label
                label_id = self.label_map[combined_label]
                
                video_path = self.videos_dir / video_name
                
                raw_sequence = process_single_video(str(video_path), holistic)
                
                if raw_sequence is None or len(raw_sequence) < MIN_FRAMES_PER_VIDEO:
                    logger.warning(f"⚠️  Skipped {video_name}: Too few frames or extraction failed")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                raw_quality_metrics = compute_sequence_quality_metrics(raw_sequence)
                quality_ok, quality_reason = is_sequence_quality_acceptable(raw_quality_metrics)
                if not quality_ok:
                    self.statistics['filtered_videos'].append({
                        'video_name': video_name,
                        'reason': quality_reason,
                        'quality_metrics': raw_quality_metrics,
                    })
                    self.statistics['quality_filter_summary']['rejected_videos'] += 1
                    logger.warning(
                        f"⚠️  Filtered {video_name}: {quality_reason} "
                        f"(both_hands_missing={raw_quality_metrics['both_hands_missing_ratio']:.2f}, "
                        f"zero_frames={raw_quality_metrics['zero_frame_ratio']:.2f})"
                    )
                    continue

                repaired_raw_sequence = repair_missing_hand_landmarks(
                    raw_sequence,
                    max_gap=MAX_SHORT_GAP_FRAMES,
                )
                
                try:
                    normalized_sequence = normalize_landmarks(repaired_raw_sequence)
                except Exception as e:
                    logger.error(f"❌ Normalization failed for {video_name}: {e}")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                cleaned_sequence = clean_sequence(normalized_sequence)
                repaired_quality_metrics = compute_sequence_quality_metrics(repaired_raw_sequence)
                self.statistics['quality_filter_summary']['accepted_videos'] += 1
                
                sequence_60 = interpolate_to_target_frames(cleaned_sequence, TARGET_FRAMES)
                
                video_stem = video_name.replace('.mp4', '').replace('.avi', '')
                save_dir = self.sequences_dir / str(label_id)
                
                orig_path = save_dir / f"{video_stem}_orig.npy"
                np.save(orig_path, sequence_60.astype(np.float32, copy=False))
                
                self.metadata.append({
                    'video_id': video_stem,
                    'original_filename': video_name,
                    'word': label_text,
                    'region': region,
                    'combined_label': combined_label,
                    'label_id': label_id,
                    'sequence_path': str(orig_path.relative_to(self.output_path)),
                    'shape': list(sequence_60.shape),
                    'is_augmented': False,
                    'augmentation_id': None,
                    'original_frames': len(raw_sequence),
                    'quality_metrics_raw': raw_quality_metrics,
                    'quality_metrics_repaired': repaired_quality_metrics,
                })
                total_samples += 1
                
                for aug_id in range(NUM_AUGMENTATIONS):
                    try:
                        augmented = apply_augmentation_strategy(cleaned_sequence, aug_id)
                        augmented_60 = interpolate_to_target_frames(augmented, TARGET_FRAMES)
                        
                        aug_path = save_dir / f"{video_stem}_aug_{aug_id}.npy"
                        np.save(aug_path, augmented_60.astype(np.float32, copy=False))
                        
                        self.metadata.append({
                            'video_id': video_stem,
                            'original_filename': video_name,
                            'word': label_text,
                            'region': region,
                            'combined_label': combined_label,
                            'label_id': label_id,
                            'sequence_path': str(aug_path.relative_to(self.output_path)),
                            'shape': list(augmented_60.shape),
                            'is_augmented': True,
                            'augmentation_id': aug_id,
                            'original_frames': len(raw_sequence),
                            'quality_metrics_raw': raw_quality_metrics,
                            'quality_metrics_repaired': repaired_quality_metrics,
                        })
                        total_samples += 1
                        
                    except Exception as e:
                        logger.error(f"❌ Augmentation {aug_id} failed for {video_name}: {e}")
                        continue
        
        self.statistics['total_samples'] = total_samples
        self._calculate_statistics()
        
        metadata_path = self.output_path / 'metadata.json'
        with open(metadata_path, 'w', encoding='utf-8') as f:
            json.dump(self.metadata, f, ensure_ascii=False, indent=2)
        
        stats_path = self.output_path / 'statistics.json'
        with open(stats_path, 'w', encoding='utf-8') as f:
            json.dump(self.statistics, f, ensure_ascii=False, indent=2)
        
        self._print_summary()
        
    def _calculate_statistics(self):
        
        label_counter = Counter()
        region_counter = Counter()
        word_counter = Counter()
        
        for item in self.metadata:
            if not item['is_augmented']: 
                label_counter[item['combined_label']] += 1
                region_counter[item['region']] += 1
                word_counter[item['word']] += 1
        
        self.statistics['label_distribution'] = dict(label_counter)
        self.statistics['region_distribution'] = dict(region_counter)
        self.statistics['word_distribution'] = dict(word_counter)
    
    def validate_dataset(self):
        logger.info("\n🔍 Validating dataset...")
        
        valid_count = 0
        for item in tqdm(self.metadata, desc="Validating sequences"):
            seq_path = self.output_path / item['sequence_path']
            if seq_path.exists():
                try:
                    seq = np.load(seq_path)
                    assert seq.shape == (TARGET_FRAMES, LANDMARKS_DIM), \
                        f"Wrong shape: {seq.shape}"
                    assert not np.isnan(seq).any(), "Contains NaN"
                    valid_count += 1
                except Exception as e:
                    logger.error(f"Invalid sequence {seq_path}: {e}")
            else:
                logger.error(f"Missing file: {seq_path}")
        
        logger.info(f"✅ Valid sequences: {valid_count}/{len(self.metadata)}")
        
        logger.info("\n📊 Label distribution:")
        label_counts = Counter([item['combined_label'] for item in self.metadata 
                            if not item['is_augmented']])

        if not label_counts:
            logger.warning("   No original labels found in metadata.")
            return

        logger.info(f"   Total unique labels: {len(label_counts)}")
        logger.info(f"   Min samples per label: {min(label_counts.values())}")
        logger.info(f"   Max samples per label: {max(label_counts.values())}")
        logger.info(f"   Mean samples per label: {np.mean(list(label_counts.values())):.1f}")
        
        min_samples_threshold = 3
        low_sample_classes = {k: v for k, v in label_counts.items() 
                            if v < min_samples_threshold}
        if low_sample_classes:
            logger.warning(f"\n⚠️  {len(low_sample_classes)} classes have < {min_samples_threshold} samples:")
            for label, count in sorted(low_sample_classes.items(), key=lambda x: x[1])[:10]:
                logger.warning(f"   - {label}: {count} samples")
        
    def _print_summary(self):
        logger.info(f"\n{'='*60}")
        logger.info(f"✅ PROCESSING COMPLETE!")
        logger.info(f"{'='*60}")
        successful_originals = len([m for m in self.metadata if not m['is_augmented']])
        logger.info(f"📊 Summary:")
        logger.info(f"   - Total videos processed: {self.statistics['total_videos']}")
        logger.info(f"   - Total samples created: {self.statistics['total_samples']}")
        logger.info(f"   - Expected samples from accepted videos: {successful_originals * (1 + NUM_AUGMENTATIONS)}")
        logger.info(f"   - Failed videos: {len(self.statistics['failed_videos'])}")
        logger.info(f"   - Filtered low-quality videos: {len(self.statistics['filtered_videos'])}")
        logger.info(
            f"   - Quality filter (accepted/rejected): "
            f"{self.statistics['quality_filter_summary']['accepted_videos']}/"
            f"{self.statistics['quality_filter_summary']['rejected_videos']}"
        )
        logger.info(f"   - Unique combined labels: {len(self.label_map)}")
        logger.info(f"\n📁 Output files:")
        logger.info(f"   - Sequences: {self.sequences_dir}")
        logger.info(f"   - Label map: {self.output_path / 'label_map.json'}")
        logger.info(f"   - Metadata: {self.output_path / 'metadata.json'}")
        logger.info(f"   - Statistics: {self.output_path / 'statistics.json'}")
        
        if self.statistics['failed_videos']:
            logger.info(f"\n⚠️  Failed videos ({len(self.statistics['failed_videos'])}):")
            for vid in self.statistics['failed_videos'][:10]:
                logger.info(f"   - {vid}")
            if len(self.statistics['failed_videos']) > 10:
                logger.info(f"   ... and {len(self.statistics['failed_videos']) - 10} more")

        if self.statistics['filtered_videos']:
            logger.info(f"\n⚠️  Filtered videos ({len(self.statistics['filtered_videos'])}):")
            for item in self.statistics['filtered_videos'][:10]:
                logger.info(f"   - {item['video_name']} ({item['reason']})")
            if len(self.statistics['filtered_videos']) > 10:
                logger.info(f"   ... and {len(self.statistics['filtered_videos']) - 10} more")
        
        logger.info(f"\n📊 Region distribution:")
        for region, count in self.statistics['region_distribution'].items():
            logger.info(f"   - {region}: {count} videos")
        
        logger.info(f"\n🎯 Ready for Metric Learning training!")
        logger.info(f"{'='*60}\n")


class DataSplitter:
    """
    Stratified data splitter for VSL dataset.
    Ensures:
    - Train: 70%, Val: 15%, Test: 15%
    - Each label has samples in each split (stratified)
    - No data leakage (same video doesn't appear in multiple splits)
    - Saves metadata for each split
    """

    def __init__(self, output_path: str = OUTPUT_PATH,
                 train_ratio: float = 0.70,
                 val_ratio: float = 0.15,
                 test_ratio: float = 0.15,
                 random_seed: int = 42):
        self.output_path = Path(output_path)
        self.train_ratio = train_ratio
        self.val_ratio = val_ratio
        self.test_ratio = test_ratio
        self.random_seed = random_seed

        assert abs(train_ratio + val_ratio + test_ratio - 1.0) < 1e-6, \
            "Ratios must sum to 1.0"

        self.metadata_path = self.output_path / 'metadata.json'
        self.label_map_path = self.output_path / 'label_map.json'

    def load_metadata(self) -> List[Dict]:
        """Load existing metadata from processed dataset."""
        if not self.metadata_path.exists():
            raise FileNotFoundError(f"Metadata not found: {self.metadata_path}")

        with open(self.metadata_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)

        logger.info(f"📋 Loaded {len(metadata)} samples from metadata")
        return metadata

    def load_label_map(self) -> Dict[str, int]:
        """Load label map."""
        if not self.label_map_path.exists():
            raise FileNotFoundError(f"Label map not found: {self.label_map_path}")

        with open(self.label_map_path, 'r', encoding='utf-8') as f:
            label_map = json.load(f)

        return label_map

    def analyze_label_distribution(self, metadata: List[Dict]) -> Dict:
        """Analyze label distribution before splitting."""
        # Only count original samples (not augmented)
        original_samples = [m for m in metadata if not m['is_augmented']]

        label_counts = Counter([m['combined_label'] for m in original_samples])
        region_counts = Counter([m['region'] for m in original_samples])
        word_counts = Counter([m['word'] for m in original_samples])

        analysis = {
            'total_original_samples': len(original_samples),
            'total_samples_with_augmentation': len(metadata),
            'num_unique_labels': len(label_counts),
            'num_unique_words': len(word_counts),
            'label_distribution': dict(label_counts),
            'region_distribution': dict(region_counts),
            'word_distribution': dict(word_counts),
            'min_samples_per_label': min(label_counts.values()) if label_counts else 0,
            'max_samples_per_label': max(label_counts.values()) if label_counts else 0,
            'mean_samples_per_label': np.mean(list(label_counts.values())) if label_counts else 0,
        }

        # Find labels with too few samples for stratified split
        min_required = 3  # Need at least 3 samples for 70/15/15 split
        low_sample_labels = {k: v for k, v in label_counts.items() if v < min_required}
        analysis['low_sample_labels'] = low_sample_labels

        logger.info(f"\n📊 Label Distribution Analysis:")
        logger.info(f"   - Total original videos: {analysis['total_original_samples']}")
        logger.info(f"   - Total with augmentation: {analysis['total_samples_with_augmentation']}")
        logger.info(f"   - Unique labels: {analysis['num_unique_labels']}")
        logger.info(f"   - Min samples/label: {analysis['min_samples_per_label']}")
        logger.info(f"   - Max samples/label: {analysis['max_samples_per_label']}")
        logger.info(f"   - Mean samples/label: {analysis['mean_samples_per_label']:.2f}")

        if low_sample_labels:
            logger.warning(f"   ⚠️  {len(low_sample_labels)} labels have < {min_required} samples")

        return analysis

    def create_stratified_split(self, metadata: List[Dict]) -> Tuple[List[Dict], List[Dict], List[Dict]]:
        """
        Create stratified train/val/test split.
        Split is done at VIDEO level to prevent data leakage.
        Augmented samples follow their original video.
        """
        # Group labels by video_id
        video_to_label = {}

        for sample in metadata:
            video_id = sample['video_id']
            if not sample['is_augmented']:
                video_to_label[video_id] = sample['combined_label']

        if not video_to_label:
            logger.warning("No original videos found for splitting.")
            return [], [], []

        # Get unique videos and their labels
        video_ids = list(video_to_label.keys())
        video_labels = [video_to_label[vid] for vid in video_ids]

        logger.info(f"\n🔀 Creating stratified split...")
        logger.info(f"   - Total unique videos: {len(video_ids)}")

        if len(video_ids) < 3:
            logger.warning("   ⚠️  Too few videos for stratified split, using fallback split")
            shuffled = video_ids[:]
            random.Random(self.random_seed).shuffle(shuffled)
            if len(shuffled) == 1:
                train_videos, val_videos, test_videos = shuffled, [], []
            else:
                train_videos, val_videos, test_videos = [shuffled[0]], [], [shuffled[1]]

            train_set = set(train_videos)
            val_set = set(val_videos)
            test_set = set(test_videos)

            train_metadata = []
            val_metadata = []
            test_metadata = []

            for sample in metadata:
                video_id = sample['video_id']
                if video_id in train_set:
                    train_metadata.append(sample)
                elif video_id in val_set:
                    val_metadata.append(sample)
                elif video_id in test_set:
                    test_metadata.append(sample)

            logger.info(f"\n📊 Split Results:")
            logger.info(f"   - Train: {len(train_metadata)} samples ({len(train_videos)} videos)")
            logger.info(f"   - Val: {len(val_metadata)} samples ({len(val_videos)} videos)")
            logger.info(f"   - Test: {len(test_metadata)} samples ({len(test_videos)} videos)")
            return train_metadata, val_metadata, test_metadata

        # Check label distribution for stratification feasibility
        label_counts = Counter(video_labels)
        if not label_counts:
            logger.warning("No labels available for splitting.")
            return [], [], []
        min_count = min(label_counts.values())

        if min_count < 2:
            logger.warning(f"   ⚠️  Some labels have only 1 sample, using approximate stratification")

        # First split: train vs (val + test)
        try:
            train_videos, temp_videos, _, temp_labels = train_test_split(
                video_ids, video_labels,
                test_size=(self.val_ratio + self.test_ratio),
                stratify=video_labels,
                random_state=self.random_seed
            )
        except ValueError as e:
            logger.warning(f"   ⚠️  Stratification failed, using random split: {e}")
            train_videos, temp_videos, _, temp_labels = train_test_split(
                video_ids, video_labels,
                test_size=(self.val_ratio + self.test_ratio),
                random_state=self.random_seed
            )

        # Second split: val vs test
        val_test_ratio = self.test_ratio / (self.val_ratio + self.test_ratio)
        if len(temp_videos) < 2:
            logger.warning("   ⚠️  Not enough videos for separate val/test split; assigning all to val")
            val_videos, test_videos = temp_videos, []
        else:
            try:
                val_videos, test_videos = train_test_split(
                    temp_videos,
                    test_size=val_test_ratio,
                    stratify=temp_labels,
                    random_state=self.random_seed
                )
            except ValueError as e:
                logger.warning(f"   ⚠️  Val/Test stratification failed, using random split: {e}")
                val_videos, test_videos = train_test_split(
                    temp_videos,
                    test_size=val_test_ratio,
                    random_state=self.random_seed
                )

        # Convert to sets for O(1) lookup
        train_set = set(train_videos)
        val_set = set(val_videos)
        test_set = set(test_videos)

        # Assign all samples (including augmented) to their split
        train_metadata = []
        val_metadata = []
        test_metadata = []

        for sample in metadata:
            video_id = sample['video_id']
            if video_id in train_set:
                train_metadata.append(sample)
            elif video_id in val_set:
                val_metadata.append(sample)
            elif video_id in test_set:
                test_metadata.append(sample)
            else:
                logger.error(f"Video {video_id} not assigned to any split!")

        logger.info(f"\n📊 Split Results:")
        logger.info(f"   - Train: {len(train_metadata)} samples ({len(train_videos)} videos)")
        logger.info(f"   - Val: {len(val_metadata)} samples ({len(val_videos)} videos)")
        logger.info(f"   - Test: {len(test_metadata)} samples ({len(test_videos)} videos)")

        return train_metadata, val_metadata, test_metadata

    def verify_no_data_leakage(self, train: List[Dict], val: List[Dict], test: List[Dict]) -> bool:
        """Verify that no video appears in multiple splits."""
        train_videos = set(m['video_id'] for m in train)
        val_videos = set(m['video_id'] for m in val)
        test_videos = set(m['video_id'] for m in test)

        train_val_overlap = train_videos & val_videos
        train_test_overlap = train_videos & test_videos
        val_test_overlap = val_videos & test_videos

        has_leakage = False

        if train_val_overlap:
            logger.error(f"❌ Data leakage: {len(train_val_overlap)} videos in both train and val")
            has_leakage = True

        if train_test_overlap:
            logger.error(f"❌ Data leakage: {len(train_test_overlap)} videos in both train and test")
            has_leakage = True

        if val_test_overlap:
            logger.error(f"❌ Data leakage: {len(val_test_overlap)} videos in both val and test")
            has_leakage = True

        if not has_leakage:
            logger.info("✅ No data leakage detected - all splits are independent")

        return not has_leakage

    def verify_label_coverage(self, train: List[Dict], val: List[Dict], test: List[Dict]) -> Dict:
        """Verify label coverage in each split."""
        train_labels = set(m['combined_label'] for m in train if not m['is_augmented'])
        val_labels = set(m['combined_label'] for m in val if not m['is_augmented'])
        test_labels = set(m['combined_label'] for m in test if not m['is_augmented'])

        all_labels = train_labels | val_labels | test_labels

        coverage = {
            'total_labels': len(all_labels),
            'train_labels': len(train_labels),
            'val_labels': len(val_labels),
            'test_labels': len(test_labels),
            'labels_missing_in_train': list(all_labels - train_labels),
            'labels_missing_in_val': list(all_labels - val_labels),
            'labels_missing_in_test': list(all_labels - test_labels),
        }

        logger.info(f"\n📊 Label Coverage:")
        logger.info(f"   - Total labels: {coverage['total_labels']}")
        logger.info(f"   - Train: {coverage['train_labels']} labels")
        logger.info(f"   - Val: {coverage['val_labels']} labels")
        logger.info(f"   - Test: {coverage['test_labels']} labels")

        if coverage['labels_missing_in_train']:
            logger.warning(f"   ⚠️  {len(coverage['labels_missing_in_train'])} labels missing in train")
        if coverage['labels_missing_in_val']:
            logger.warning(f"   ⚠️  {len(coverage['labels_missing_in_val'])} labels missing in val")
        if coverage['labels_missing_in_test']:
            logger.warning(f"   ⚠️  {len(coverage['labels_missing_in_test'])} labels missing in test")

        return coverage

    def save_split_metadata(self, train: List[Dict], val: List[Dict], test: List[Dict]):
        """Save metadata for each split."""
        splits = {
            'train': train,
            'val': val,
            'test': test
        }

        for split_name, split_data in splits.items():
            output_file = self.output_path / f'metadata_{split_name}.json'

            # Add split statistics
            split_stats = {
                'split': split_name,
                'total_samples': len(split_data),
                'original_samples': len([m for m in split_data if not m['is_augmented']]),
                'augmented_samples': len([m for m in split_data if m['is_augmented']]),
                'unique_videos': len(set(m['video_id'] for m in split_data)),
                'unique_labels': len(set(m['combined_label'] for m in split_data)),
                'label_distribution': dict(Counter(m['combined_label'] for m in split_data if not m['is_augmented'])),
                'region_distribution': dict(Counter(m['region'] for m in split_data if not m['is_augmented'])),
            }

            output_data = {
                'statistics': split_stats,
                'samples': split_data
            }

            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(output_data, f, ensure_ascii=False, indent=2)

            logger.info(f"💾 Saved {split_name} metadata: {output_file}")

    def run(self) -> Dict:
        """Run the complete splitting pipeline."""
        logger.info(f"\n{'='*60}")
        logger.info("🔀 Starting Data Splitting Pipeline")
        logger.info(f"{'='*60}")
        logger.info(f"   - Train ratio: {self.train_ratio:.0%}")
        logger.info(f"   - Val ratio: {self.val_ratio:.0%}")
        logger.info(f"   - Test ratio: {self.test_ratio:.0%}")
        logger.info(f"   - Random seed: {self.random_seed}")

        # Load data
        metadata = self.load_metadata()
        self.load_label_map()  # Validate label map exists

        # Analyze distribution
        distribution_analysis = self.analyze_label_distribution(metadata)

        # Create stratified split
        train, val, test = self.create_stratified_split(metadata)

        # Verify no data leakage
        no_leakage = self.verify_no_data_leakage(train, val, test)

        # Verify label coverage
        coverage = self.verify_label_coverage(train, val, test)

        # Save split metadata
        self.save_split_metadata(train, val, test)

        # Summary
        summary = {
            'train_samples': len(train),
            'val_samples': len(val),
            'test_samples': len(test),
            'no_data_leakage': no_leakage,
            'label_coverage': coverage,
            'distribution_analysis': distribution_analysis,
        }

        # Save split summary
        summary_path = self.output_path / 'split_summary.json'
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"\n{'='*60}")
        logger.info("✅ Data Splitting Complete!")
        logger.info(f"{'='*60}")

        return summary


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
        self.output_path = Path(output_path)
        self.sequences_dir = self.output_path / 'sequences'
        self.metadata_path = self.output_path / 'metadata.json'
        self.analysis_results = {}

    def load_metadata(self) -> List[Dict]:
        """Load metadata."""
        with open(self.metadata_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def analyze_class_imbalance(self, metadata: List[Dict]) -> Dict:
        """Analyze class imbalance in the dataset."""
        logger.info("\n📊 Analyzing Class Imbalance...")

        # Only count original samples
        original_samples = [m for m in metadata if not m['is_augmented']]
        if not original_samples:
            logger.warning("   No original samples found for class imbalance analysis.")
            return {
                'total_classes': 0,
                'total_samples': 0,
                'min_samples': 0,
                'max_samples': 0,
                'mean_samples': 0.0,
                'std_samples': 0.0,
                'median_samples': 0.0,
                'imbalance_ratio': 0.0,
                'coefficient_of_variation': 0.0,
                'underrepresented_classes': {},
                'overrepresented_classes': {},
                'critical_classes': {},
                'class_distribution': {},
                'recommendations': ['No original samples available for analysis.'],
            }
        label_counts = Counter([m['combined_label'] for m in original_samples])

        counts = list(label_counts.values())

        # Calculate imbalance metrics
        max_count = max(counts)
        min_count = min(counts)
        mean_count = np.mean(counts)
        std_count = np.std(counts)
        median_count = np.median(counts)

        # Imbalance ratio
        imbalance_ratio = max_count / min_count if min_count > 0 else float('inf')

        # Coefficient of variation
        cv = std_count / mean_count if mean_count > 0 else 0

        # Find underrepresented classes (< mean - 1 std)
        threshold_low = max(1, mean_count - std_count)
        underrepresented = {k: v for k, v in label_counts.items() if v < threshold_low}

        # Find overrepresented classes (> mean + 1 std)
        threshold_high = mean_count + std_count
        overrepresented = {k: v for k, v in label_counts.items() if v > threshold_high}

        # Classes with very few samples (potential problems)
        critical_threshold = 3
        critical_classes = {k: v for k, v in label_counts.items() if v < critical_threshold}

        analysis = {
            'total_classes': len(label_counts),
            'total_samples': len(original_samples),
            'min_samples': min_count,
            'max_samples': max_count,
            'mean_samples': float(mean_count),
            'std_samples': float(std_count),
            'median_samples': float(median_count),
            'imbalance_ratio': float(imbalance_ratio),
            'coefficient_of_variation': float(cv),
            'underrepresented_classes': underrepresented,
            'overrepresented_classes': overrepresented,
            'critical_classes': critical_classes,
            'class_distribution': dict(sorted(label_counts.items(), key=lambda x: x[1])),
        }

        # Recommendations
        recommendations = []
        if imbalance_ratio > 10:
            recommendations.append("HIGH imbalance ratio (>10x). Consider oversampling minority classes or undersampling majority classes.")
        if len(critical_classes) > 0:
            recommendations.append(f"{len(critical_classes)} classes have < {critical_threshold} samples. Consider collecting more data or removing these classes.")
        if cv > 0.5:
            recommendations.append("High variation in class sizes. Consider using weighted loss or focal loss during training.")

        analysis['recommendations'] = recommendations

        logger.info(f"   - Total classes: {analysis['total_classes']}")
        logger.info(f"   - Imbalance ratio: {imbalance_ratio:.2f}x")
        logger.info(f"   - Coefficient of variation: {cv:.2f}")
        logger.info(f"   - Underrepresented classes: {len(underrepresented)}")
        logger.info(f"   - Critical classes (<{critical_threshold} samples): {len(critical_classes)}")

        if critical_classes:
            logger.warning(f"   ⚠️  Critical classes: {list(critical_classes.keys())[:5]}...")

        for rec in recommendations:
            logger.warning(f"   💡 {rec}")

        return analysis

    def analyze_sequence_lengths(self, metadata: List[Dict]) -> Dict:
        """Analyze original sequence length distribution."""
        logger.info("\n📊 Analyzing Sequence Length Distribution...")

        # Get original frame counts
        original_samples = [m for m in metadata if not m['is_augmented']]
        if not original_samples:
            logger.warning("   No original samples found for sequence length analysis.")
            return {
                'total_sequences': 0,
                'min_frames': 0,
                'max_frames': 0,
                'mean_frames': 0.0,
                'std_frames': 0.0,
                'median_frames': 0.0,
                'percentiles': {},
                'frame_distribution': {},
                'short_sequences': [],
                'long_sequences': [],
            }
        frame_counts = [m['original_frames'] for m in original_samples]

        analysis = {
            'total_sequences': len(frame_counts),
            'min_frames': int(min(frame_counts)),
            'max_frames': int(max(frame_counts)),
            'mean_frames': float(np.mean(frame_counts)),
            'std_frames': float(np.std(frame_counts)),
            'median_frames': float(np.median(frame_counts)),
            'percentiles': {
                '5th': float(np.percentile(frame_counts, 5)),
                '25th': float(np.percentile(frame_counts, 25)),
                '50th': float(np.percentile(frame_counts, 50)),
                '75th': float(np.percentile(frame_counts, 75)),
                '95th': float(np.percentile(frame_counts, 95)),
            },
            'frame_distribution': dict(Counter(frame_counts)),
        }

        # Find very short sequences (potential quality issues)
        short_threshold = 10
        short_sequences = [m for m in original_samples if m['original_frames'] < short_threshold]
        analysis['short_sequences'] = [m['video_id'] for m in short_sequences]

        # Find very long sequences (potential outliers)
        long_threshold = np.percentile(frame_counts, 95) * 1.5
        long_sequences = [m for m in original_samples if m['original_frames'] > long_threshold]
        analysis['long_sequences'] = [m['video_id'] for m in long_sequences]

        logger.info(f"   - Total sequences: {analysis['total_sequences']}")
        logger.info(f"   - Frame range: {analysis['min_frames']} - {analysis['max_frames']}")
        logger.info(f"   - Mean frames: {analysis['mean_frames']:.1f} ± {analysis['std_frames']:.1f}")
        logger.info(f"   - Short sequences (<{short_threshold} frames): {len(short_sequences)}")
        logger.info(f"   - Long sequences (>{long_threshold:.0f} frames): {len(long_sequences)}")

        return analysis

    def analyze_landmark_quality(self, metadata: List[Dict], sample_size: int = 100) -> Dict:
        """Check landmark quality (NaN, zeros, outliers)."""
        logger.info("\n📊 Analyzing Landmark Quality...")

        # Sample sequences for analysis
        original_samples = [m for m in metadata if not m['is_augmented']]
        sample_indices = random.sample(range(len(original_samples)), min(sample_size, len(original_samples)))

        quality_issues = {
            'nan_frames': [],
            'zero_frames': [],
            'outlier_values': [],
            'missing_hands': [],
        }

        total_checked = 0
        total_nan_frames = 0
        total_zero_frames = 0
        total_outlier_frames = 0

        for idx in tqdm(sample_indices, desc="Checking landmark quality"):
            sample = original_samples[idx]
            seq_path = self.output_path / sample['sequence_path']

            if not seq_path.exists():
                continue

            try:
                sequence = np.load(seq_path)
                total_checked += 1

                # Check for NaN values
                nan_mask = np.isnan(sequence)
                if nan_mask.any():
                    nan_frame_count = nan_mask.any(axis=1).sum()
                    total_nan_frames += nan_frame_count
                    quality_issues['nan_frames'].append({
                        'video_id': sample['video_id'],
                        'nan_frame_count': int(nan_frame_count),
                        'nan_percentage': float(nan_frame_count / len(sequence) * 100)
                    })

                # Check for all-zero frames (missing detection)
                zero_mask = (sequence == 0).all(axis=1)
                if zero_mask.any():
                    zero_frame_count = zero_mask.sum()
                    total_zero_frames += zero_frame_count
                    quality_issues['zero_frames'].append({
                        'video_id': sample['video_id'],
                        'zero_frame_count': int(zero_frame_count),
                        'zero_percentage': float(zero_frame_count / len(sequence) * 100)
                    })

                outlier_threshold = OUTLIER_CLIP_THRESHOLD
                outlier_mask = np.abs(sequence) > outlier_threshold
                if outlier_mask.any():
                    outlier_frame_count = outlier_mask.any(axis=1).sum()
                    total_outlier_frames += outlier_frame_count
                    quality_issues['outlier_values'].append({
                        'video_id': sample['video_id'],
                        'outlier_frame_count': int(outlier_frame_count),
                        'max_value': float(np.abs(sequence).max())
                    })

                # Check missing-hand ratio by frame (more informative than clip-level all/none)
                hand_start = N_UPPER_BODY_POSE * 3  # 75
                left_hand_end = hand_start + N_HAND_LANDMARKS * 3  # 138
                right_hand_end = left_hand_end + N_HAND_LANDMARKS * 3  # 201

                left_hand_missing_frames = (sequence[:, hand_start:left_hand_end] == 0).all(axis=1)
                right_hand_missing_frames = (sequence[:, left_hand_end:right_hand_end] == 0).all(axis=1)

                left_missing_count = int(left_hand_missing_frames.sum())
                right_missing_count = int(right_hand_missing_frames.sum())
                if left_missing_count > 0 or right_missing_count > 0:
                    quality_issues['missing_hands'].append({
                        'video_id': sample['video_id'],
                        'left_hand_missing_frames': left_missing_count,
                        'left_hand_missing_percentage': float(left_missing_count / len(sequence) * 100),
                        'right_hand_missing_frames': right_missing_count,
                        'right_hand_missing_percentage': float(right_missing_count / len(sequence) * 100),
                        'both_hands_missing_frames': int((left_hand_missing_frames & right_hand_missing_frames).sum()),
                    })

            except Exception as e:
                logger.error(f"Error loading {seq_path}: {e}")

        analysis = {
            'total_checked': total_checked,
            'sample_size': sample_size,
            'nan_issues': {
                'count': len(quality_issues['nan_frames']),
                'total_nan_frames': total_nan_frames,
                'affected_videos': quality_issues['nan_frames'][:10]  # Top 10
            },
            'zero_issues': {
                'count': len(quality_issues['zero_frames']),
                'total_zero_frames': total_zero_frames,
                'affected_videos': quality_issues['zero_frames'][:10]
            },
            'outlier_issues': {
                'count': len(quality_issues['outlier_values']),
                'total_outlier_frames': total_outlier_frames,
                'affected_videos': quality_issues['outlier_values'][:10]
            },
            'missing_hand_issues': {
                'count': len(quality_issues['missing_hands']),
                'affected_videos': quality_issues['missing_hands'][:10]
            }
        }

        logger.info(f"   - Sequences checked: {total_checked}")
        logger.info(f"   - NaN issues: {analysis['nan_issues']['count']} videos")
        logger.info(f"   - Zero frame issues: {analysis['zero_issues']['count']} videos")
        logger.info(f"   - Outlier issues: {analysis['outlier_issues']['count']} videos")
        logger.info(f"   - Missing hand issues: {analysis['missing_hand_issues']['count']} videos")

        return analysis

    def analyze_regional_variants(self, metadata: List[Dict]) -> Dict:
        """Analyze regional variant coverage (B/N/T)."""
        logger.info("\n📊 Analyzing Regional Variant Coverage...")

        original_samples = [m for m in metadata if not m['is_augmented']]

        # Overall region distribution
        region_counts = Counter([m['region'] for m in original_samples])

        # Per-word region coverage
        word_regions = defaultdict(set)
        word_region_counts = defaultdict(lambda: defaultdict(int))

        for sample in original_samples:
            word = sample['word']
            region = sample['region']
            word_regions[word].add(region)
            word_region_counts[word][region] += 1

        # Categorize words by region coverage
        all_regions = {'B', 'N', 'T'}
        words_with_all_regions = []
        words_with_partial_regions = []
        words_with_single_region = []

        for word, regions in word_regions.items():
            actual_regions = regions - {'All'}  # Exclude 'All' from counting
            if len(actual_regions) == 3:
                words_with_all_regions.append(word)
            elif len(actual_regions) == 2:
                words_with_partial_regions.append({
                    'word': word,
                    'regions': list(actual_regions),
                    'missing': list(all_regions - actual_regions)
                })
            elif len(actual_regions) == 1:
                words_with_single_region.append({
                    'word': word,
                    'region': list(actual_regions)[0]
                })

        analysis = {
            'total_words': len(word_regions),
            'region_distribution': dict(region_counts),
            'words_with_all_3_regions': len(words_with_all_regions),
            'words_with_2_regions': len(words_with_partial_regions),
            'words_with_1_region': len(words_with_single_region),
            'partial_coverage_details': words_with_partial_regions[:20],
            'single_region_details': words_with_single_region[:20],
            'word_region_matrix': {word: dict(counts) for word, counts in word_region_counts.items()},
        }

        # Calculate coverage percentage
        total_possible = len(word_regions) * 3
        actual_coverage = sum(len(regions - {'All'}) for regions in word_regions.values())
        analysis['coverage_percentage'] = actual_coverage / total_possible * 100 if total_possible > 0 else 0

        logger.info(f"   - Total words: {analysis['total_words']}")
        logger.info(f"   - Region distribution: {dict(region_counts)}")
        logger.info(f"   - Words with all 3 regions: {analysis['words_with_all_3_regions']}")
        logger.info(f"   - Words with 2 regions: {analysis['words_with_2_regions']}")
        logger.info(f"   - Words with 1 region: {analysis['words_with_1_region']}")
        logger.info(f"   - Overall coverage: {analysis['coverage_percentage']:.1f}%")

        return analysis

    def detect_outliers(self, metadata: List[Dict], sample_size: int = 100) -> Dict:
        """Detect outlier sequences using statistical methods."""
        logger.info("\n📊 Detecting Outliers...")

        original_samples = [m for m in metadata if not m['is_augmented']]
        sample_indices = random.sample(range(len(original_samples)), min(sample_size, len(original_samples)))

        # Collect statistics for each sequence
        sequence_stats = []

        for idx in tqdm(sample_indices, desc="Computing sequence statistics"):
            sample = original_samples[idx]
            seq_path = self.output_path / sample['sequence_path']

            if not seq_path.exists():
                continue

            try:
                sequence = np.load(seq_path)

                # Compute various statistics
                stats = {
                    'video_id': sample['video_id'],
                    'label': sample['combined_label'],
                    'mean': float(np.mean(sequence)),
                    'std': float(np.std(sequence)),
                    'max': float(np.max(sequence)),
                    'min': float(np.min(sequence)),
                    'range': float(np.max(sequence) - np.min(sequence)),
                    'variance': float(np.var(sequence)),
                    'motion': float(np.mean(np.abs(np.diff(sequence, axis=0)))),  # Average frame-to-frame motion
                }
                sequence_stats.append(stats)

            except Exception as e:
                logger.error(f"Error processing {seq_path}: {e}")

        if not sequence_stats:
            return {'error': 'No sequences could be analyzed'}

        # Convert to arrays for statistical analysis
        means = np.array([s['mean'] for s in sequence_stats])
        stds = np.array([s['std'] for s in sequence_stats])
        motions = np.array([s['motion'] for s in sequence_stats])
        ranges = np.array([s['range'] for s in sequence_stats])

        # Detect outliers using IQR method
        def find_outliers_iqr(values, names, metric_name):
            q1, q3 = np.percentile(values, [25, 75])
            iqr = q3 - q1
            lower_bound = q1 - 1.5 * iqr
            upper_bound = q3 + 1.5 * iqr

            outliers = []
            for i, (val, _) in enumerate(zip(values, names)):
                if val < lower_bound or val > upper_bound:
                    outliers.append({
                        'video_id': sequence_stats[i]['video_id'],
                        'label': sequence_stats[i]['label'],
                        metric_name: float(val),
                        'bounds': [float(lower_bound), float(upper_bound)]
                    })
            return outliers

        video_ids = [s['video_id'] for s in sequence_stats]

        outliers = {
            'by_mean': find_outliers_iqr(means, video_ids, 'mean'),
            'by_std': find_outliers_iqr(stds, video_ids, 'std'),
            'by_motion': find_outliers_iqr(motions, video_ids, 'motion'),
            'by_range': find_outliers_iqr(ranges, video_ids, 'range'),
        }

        # Find sequences that are outliers in multiple metrics
        outlier_counts = Counter()
        for metric, outlier_list in outliers.items():
            for o in outlier_list:
                outlier_counts[o['video_id']] += 1

        multi_metric_outliers = {vid: count for vid, count in outlier_counts.items() if count >= 2}

        analysis = {
            'total_analyzed': len(sequence_stats),
            'outliers_by_mean': len(outliers['by_mean']),
            'outliers_by_std': len(outliers['by_std']),
            'outliers_by_motion': len(outliers['by_motion']),
            'outliers_by_range': len(outliers['by_range']),
            'multi_metric_outliers': multi_metric_outliers,
            'outlier_details': {k: v[:10] for k, v in outliers.items()},  # Top 10 each
            'statistics_summary': {
                'mean': {'mean': float(np.mean(means)), 'std': float(np.std(means))},
                'std': {'mean': float(np.mean(stds)), 'std': float(np.std(stds))},
                'motion': {'mean': float(np.mean(motions)), 'std': float(np.std(motions))},
                'range': {'mean': float(np.mean(ranges)), 'std': float(np.std(ranges))},
            }
        }

        logger.info(f"   - Sequences analyzed: {analysis['total_analyzed']}")
        logger.info(f"   - Outliers by mean: {analysis['outliers_by_mean']}")
        logger.info(f"   - Outliers by std: {analysis['outliers_by_std']}")
        logger.info(f"   - Outliers by motion: {analysis['outliers_by_motion']}")
        logger.info(f"   - Multi-metric outliers: {len(multi_metric_outliers)}")

        return analysis

    def run(self, full_landmark_check: bool = False) -> Dict:
        """Run complete data quality analysis."""
        logger.info(f"\n{'='*60}")
        logger.info("🔍 Starting Data Quality Analysis")
        logger.info(f"{'='*60}")

        metadata = self.load_metadata()

        # Run all analyses
        self.analysis_results['class_imbalance'] = self.analyze_class_imbalance(metadata)
        self.analysis_results['sequence_lengths'] = self.analyze_sequence_lengths(metadata)
        self.analysis_results['landmark_quality'] = self.analyze_landmark_quality(
            metadata,
            sample_size=len(metadata) if full_landmark_check else 100
        )
        self.analysis_results['regional_variants'] = self.analyze_regional_variants(metadata)
        self.analysis_results['outliers'] = self.detect_outliers(metadata, sample_size=100)

        # Save analysis results
        analysis_path = self.output_path / 'data_quality_analysis.json'
        with open(analysis_path, 'w', encoding='utf-8') as f:
            json.dump(self.analysis_results, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"\n💾 Analysis saved to: {analysis_path}")

        # Print summary and recommendations
        self._print_summary()

        return self.analysis_results

    def _print_summary(self):
        """Print analysis summary with recommendations."""
        logger.info(f"\n{'='*60}")
        logger.info("📋 DATA QUALITY SUMMARY")
        logger.info(f"{'='*60}")

        # Class imbalance
        ci = self.analysis_results.get('class_imbalance', {})
        logger.info(f"\n🏷️  Class Imbalance:")
        imbalance_ratio = ci.get('imbalance_ratio')
        try:
            logger.info(f"   - Imbalance ratio: {float(imbalance_ratio):.2f}x")
        except (TypeError, ValueError):
            logger.info("   - Imbalance ratio: N/A")
        logger.info(f"   - Critical classes: {len(ci.get('critical_classes', {}))}")

        # Sequence lengths
        sl = self.analysis_results.get('sequence_lengths', {})
        logger.info(f"\n📏 Sequence Lengths:")
        logger.info(f"   - Range: {sl.get('min_frames', 'N/A')} - {sl.get('max_frames', 'N/A')} frames")
        logger.info(f"   - Short sequences: {len(sl.get('short_sequences', []))}")

        # Landmark quality
        lq = self.analysis_results.get('landmark_quality', {})
        logger.info(f"\n🎯 Landmark Quality:")
        logger.info(f"   - NaN issues: {lq.get('nan_issues', {}).get('count', 'N/A')}")
        logger.info(f"   - Zero frame issues: {lq.get('zero_issues', {}).get('count', 'N/A')}")
        logger.info(f"   - Missing hands: {lq.get('missing_hand_issues', {}).get('count', 'N/A')}")

        # Regional coverage
        rv = self.analysis_results.get('regional_variants', {})
        logger.info(f"\n🌍 Regional Coverage:")
        coverage = rv.get('coverage_percentage')
        try:
            logger.info(f"   - Coverage: {float(coverage):.1f}%")
        except (TypeError, ValueError):
            logger.info("   - Coverage: N/A")
        logger.info(f"   - Words with all regions: {rv.get('words_with_all_3_regions', 'N/A')}")

        # Outliers
        ol = self.analysis_results.get('outliers', {})
        logger.info(f"\n⚠️  Outliers:")
        logger.info(f"   - Multi-metric outliers: {len(ol.get('multi_metric_outliers', {}))}")

        logger.info(f"\n{'='*60}")
        logger.info("✅ Data Quality Analysis Complete!")
        logger.info(f"{'='*60}\n")


def main():
    logger.info("🚀 Starting VSL Data Processor")
    logger.info(f"📂 Dataset path: {DATASET_PATH}")
    logger.info(f"📂 Output path: {OUTPUT_PATH}")
    logger.info(f"⚙️  Target frames: {TARGET_FRAMES}")
    logger.info(f"⚙️  Augmentations: {NUM_AUGMENTATIONS}")

    processor = VSLDataProcessor(
        dataset_path=DATASET_PATH,
        output_path=OUTPUT_PATH,
        include_region=False
    )

    processor.process_dataset()
    processor.validate_dataset()

    logger.info("\n" + "="*60)
    logger.info("🔀 Running Data Splitting...")
    logger.info("="*60)

    splitter = DataSplitter(
        output_path=OUTPUT_PATH,
        train_ratio=0.70,
        val_ratio=0.15,
        test_ratio=0.15,
        random_seed=RANDOM_SEED
    )
    splitter.run()

    logger.info("\n" + "="*60)
    logger.info("🔍 Running Data Quality Analysis...")
    logger.info("="*60)

    analyzer = DataQualityAnalyzer(output_path=OUTPUT_PATH)
    analyzer.run(full_landmark_check=False)


if __name__ == "__main__":
    main()
