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

TARGET_FRAMES           = 120
NUM_AUGMENTATIONS       = 200
MIN_VIDEOS_PER_CLASS    = 1      
RANDOM_SEED             = 42

MIN_FRAMES_PER_VIDEO         = 5
MAX_ZERO_FRAME_RATIO         = 0.30
MAX_BOTH_HANDS_MISSING_RATIO = 0.85
MAX_OUTLIER_FRAME_RATIO      = 0.25
OUTLIER_CLIP_THRESHOLD       = 5.0
MAX_SHORT_GAP_FRAMES         = 2
SMOOTHING_WINDOW             = 3

HF_REPO_ID   = 'Lakeserl/SignConnect'
DATASET_PATH = 'data/Dataset'
OUTPUT_PATH  = 'data/Dataset_Processed_v3'

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def download_from_huggingface(repo_id: str = HF_REPO_ID,
                               local_dir: str = DATASET_PATH,
                               token: str = None):

    from huggingface_hub import snapshot_download

    videos_dir = Path(local_dir) / 'Videos'
    text_dir   = Path(local_dir) / 'Text'
    csv_path   = text_dir / 'label.csv'

    # Check xem đã download chưa
    if videos_dir.exists() and csv_path.exists():
        n_videos = len(list(videos_dir.glob('*.mp4')))
        if n_videos > 4000:
            logger.info(f"✅ Dataset đã có local: {n_videos} videos tại {local_dir}")
            return local_dir

    logger.info(f"📥 Downloading dataset từ HuggingFace: {repo_id}")
    logger.info(f"   Destination: {local_dir}")
    logger.info(f"   Dung lượng ước tính: ~5-10GB, có thể mất 30-60 phút...")

    Path(local_dir).mkdir(parents=True, exist_ok=True)

    downloaded = snapshot_download(
        repo_id   = repo_id,
        repo_type = 'dataset',
        local_dir = local_dir,
        token     = token,
        ignore_patterns=['*.gitattributes', 'README.md', '*.parquet'],
    )

    n_videos = len(list(Path(downloaded, 'Videos').glob('*.mp4')))
    logger.info(f"✅ Download xong: {n_videos} videos tại {downloaded}")
    return downloaded


# ══════════════════════════════════════════════════════════════════════════════
# Label helpers
# ══════════════════════════════════════════════════════════════════════════════

def normalize_text(text: str) -> str:
    return text.strip().replace(" ", "")


def parse_filename_region(filename: str) -> str:
    """
    Detect vùng miền từ tên file:
      bạnB.mp4  → 'B'  (Bắc)
      bạnN.mp4  → 'N'  (Nam)
      bạnT.mp4  → 'T'  (Trung)
      bạn.mp4   → 'All' (neutral)
    """
    name = filename.replace('.mp4', '').replace('.avi', '')
    if name.endswith('B'):
        return 'B'
    elif name.endswith('N'):
        return 'N'
    elif name.endswith('T'):
        return 'T'
    else:
        return 'All'


def create_combined_label(word: str, region: str) -> str:
    """
    'bạn' + 'B'   → 'bạn_Bac'
    'bạn' + 'All' → 'bạn_All'
    """
    region_map = {'B': 'Bac', 'N': 'Nam', 'T': 'Trung', 'All': 'All'}
    return f"{normalize_text(word)}_{region_map.get(region, 'All')}"


def strip_region_suffix(combined_label: str) -> str:
    """
    'bạn_All'  → 'bạn'
    'bạn_Bac'  → 'bạn'
    'chảcá_Nam'→ 'chảcá'
    """
    for suffix in ('_All', '_Bac', '_Nam', '_Trung'):
        if combined_label.endswith(suffix):
            return combined_label[:-len(suffix)]
    return combined_label

def mediapipe_detection(image: np.ndarray, model):
    image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    image_rgb.flags.writeable = False
    results = model.process(image_rgb)
    image_rgb.flags.writeable = True
    return results

def extract_keypoints(results) -> np.ndarray:
    pose_kps       = np.zeros((N_UPPER_BODY_POSE, 3),  dtype=np.float32)
    left_hand_kps  = np.zeros((N_HAND_LANDMARKS, 3),   dtype=np.float32)
    right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3),   dtype=np.float32)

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

def compute_sequence_quality_metrics(sequence: np.ndarray) -> Dict:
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
    outlier_frame_ratio = float((np.abs(sequence) > OUTLIER_CLIP_THRESHOLD).any(axis=1).mean())
    left_missing  = (sequence[:, hand_start:left_hand_end]  == 0).all(axis=1)
    right_missing = (sequence[:, left_hand_end:right_hand_end] == 0).all(axis=1)
    return {
        'zero_frame_ratio':         zero_frame_ratio,
        'outlier_frame_ratio':      outlier_frame_ratio,
        'left_hand_missing_ratio':  float(left_missing.mean()),
        'right_hand_missing_ratio': float(right_missing.mean()),
        'both_hands_missing_ratio': float((left_missing & right_missing).mean()),
    }


def is_sequence_quality_acceptable(metrics: Dict) -> Tuple[bool, str]:
    if metrics['zero_frame_ratio']        > MAX_ZERO_FRAME_RATIO:
        return False, 'too_many_all_zero_frames'
    if metrics['both_hands_missing_ratio']> MAX_BOTH_HANDS_MISSING_RATIO:
        return False, 'both_hands_missing_most_frames'
    if metrics['outlier_frame_ratio']     > MAX_OUTLIER_FRAME_RATIO:
        return False, 'too_many_outlier_frames'
    return True, 'ok'

LEFT_SHOULDER_IDX  = 11
RIGHT_SHOULDER_IDX = 12

def normalize_landmarks(sequence: np.ndarray) -> np.ndarray:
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


def clean_sequence(sequence: np.ndarray) -> np.ndarray:
    cleaned = np.clip(sequence, -OUTLIER_CLIP_THRESHOLD, OUTLIER_CLIP_THRESHOLD)
    return temporal_smooth(cleaned, window_size=SMOOTHING_WINDOW).astype(np.float32)


def interpolate_to_target_frames(sequence: np.ndarray,
                                  target_len: int = TARGET_FRAMES) -> np.ndarray:
    if len(sequence) < 2:
        return np.zeros((target_len, sequence.shape[1]), dtype=np.float32)
    if len(sequence) == target_len:
        return sequence.astype(np.float32)
    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)
    f = interp1d(x_old, sequence, axis=0, kind='linear')
    return f(x_new).astype(np.float32)

def augment_rotate(sequence, angle_range=(-10, 10)):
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


def augment_scale(sequence, scale_range=(0.85, 1.15)):
    return (sequence * random.uniform(*scale_range)).astype(np.float32)


def augment_translate(sequence, shift_range=(-0.05, 0.05)):
    dx, dy = random.uniform(*shift_range), random.uniform(*shift_range)
    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3).copy()
        frame[:, 0] += dx
        frame[:, 1] += dy
        augmented.append(frame.flatten())
    return np.array(augmented, dtype=np.float32)


def augment_time_warp(sequence, warp_range=(0.8, 1.2), target_len=TARGET_FRAMES):
    warp_factor = random.uniform(*warp_range)
    temp_len    = max(10, min(int(len(sequence) * warp_factor), 200))
    x_old       = np.linspace(0, 1, len(sequence))
    x_new       = np.linspace(0, 1, temp_len)
    f           = interp1d(x_old, sequence, axis=0, kind='linear')
    return interpolate_to_target_frames(f(x_new).astype(np.float32), target_len)


def augment_mirror(sequence):
    mirrored = sequence.copy()
    frames   = mirrored.reshape(len(mirrored), -1, 3)
    frames[:, :, 0] = -frames[:, :, 0]
    ls, le = N_UPPER_BODY_POSE, N_UPPER_BODY_POSE + N_HAND_LANDMARKS
    rs, re = le, le + N_HAND_LANDMARKS
    left_copy  = frames[:, ls:le, :].copy()
    right_copy = frames[:, rs:re, :].copy()
    frames[:, ls:le, :] = right_copy
    frames[:, rs:re, :] = left_copy
    return frames.reshape(len(mirrored), -1).astype(np.float32)


def augment_gaussian_noise(sequence, std=0.008):
    return (sequence + np.random.normal(0, std, sequence.shape)).astype(np.float32)


def augment_landmark_dropout(sequence, dropout_prob=0.04):
    augmented = sequence.copy()
    frames    = augmented.reshape(len(augmented), -1, 3)
    hs, he    = N_UPPER_BODY_POSE, N_TOTAL_LANDMARKS
    mask = np.random.random((len(frames), he - hs)) < dropout_prob
    frames[:, hs:he, :][mask] = 0.0
    return frames.reshape(len(augmented), -1).astype(np.float32)


def apply_augmentation_strategy(sequence: np.ndarray, aug_id: int) -> np.ndarray:
    strategies = {
        0:  lambda s: augment_rotate(s,     angle_range=(-5, -2)),
        1:  lambda s: augment_rotate(s,     angle_range=(2, 5)),
        2:  lambda s: augment_scale(s,      scale_range=(0.85, 0.95)),
        3:  lambda s: augment_scale(s,      scale_range=(1.05, 1.15)),
        4:  lambda s: augment_translate(s,  shift_range=(-0.05, -0.02)),
        5:  lambda s: augment_translate(s,  shift_range=(0.02, 0.05)),
        6:  lambda s: augment_time_warp(s,  warp_range=(0.8, 0.9)),
        7:  lambda s: augment_time_warp(s,  warp_range=(1.1, 1.2)),
        8:  lambda s: augment_scale(augment_rotate(s, angle_range=(-5, 5)), scale_range=(0.9, 1.1)),
        9:  lambda s: augment_mirror(s),
        10: lambda s: augment_gaussian_noise(s, std=0.008),
        11: lambda s: augment_landmark_dropout(s, dropout_prob=0.04),
        12: lambda s: augment_rotate(augment_mirror(s), angle_range=(-5, 5)),
        13: lambda s: augment_scale(augment_mirror(s),  scale_range=(0.9, 1.1)),
        14: lambda s: augment_time_warp(augment_gaussian_noise(s, std=0.006), warp_range=(0.85, 1.15)),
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
        return None
    return np.array(raw_sequence, dtype=np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Main Processor v3
# ══════════════════════════════════════════════════════════════════════════════

class VSLDataProcessorV3:
    """
    Process toàn bộ 4,362 videos từ HuggingFace dataset.
    include_region=True → giữ B/N/T label.
    MIN_VIDEOS_PER_CLASS=1 → không filter bỏ class nào.

    Dùng model_complexity=2 để match với inference.py!
    """

    def __init__(self,
                 dataset_path: str = DATASET_PATH,
                 output_path:  str = OUTPUT_PATH):
        self.dataset_path  = Path(dataset_path)
        self.output_path   = Path(output_path)
        self.videos_dir    = self.dataset_path / 'Videos'
        self.label_csv_path= self.dataset_path / 'Text' / 'label.csv'
        self.sequences_dir = self.output_path / 'sequences'
        self.sequences_dir.mkdir(parents=True, exist_ok=True)

        self.metadata   = []
        self.label_map  = {}   # combined_label → id (dùng khi lưu sequence)
        self.statistics = {
            'total_videos': 0, 'total_samples': 0,
            'failed_videos': [], 'filtered_videos': [],
            'region_distribution': {},
            'quality_filter_summary': {'accepted': 0, 'rejected': 0},
            'v3_config': {
                'TARGET_FRAMES':       TARGET_FRAMES,
                'NUM_AUGMENTATIONS':   NUM_AUGMENTATIONS,
                'MIN_VIDEOS_PER_CLASS': MIN_VIDEOS_PER_CLASS,
                'model_complexity':    2,
                'include_region':      True,
            }
        }

    # ── Load CSV + tạo label map ───────────────────────────────────────────────

    def load_labels(self) -> pd.DataFrame:
        if not self.label_csv_path.exists():
            raise FileNotFoundError(f"label.csv không thấy: {self.label_csv_path}")

        df = pd.read_csv(self.label_csv_path)
        logger.info(f"📋 Loaded {len(df)} rows từ label.csv")

        df['region']        = df['VIDEO'].apply(parse_filename_region)
        df['combined_label']= df.apply(
            lambda r: create_combined_label(r['LABEL'], r['region']), axis=1
        )
        df['word_clean']    = df['LABEL'].apply(normalize_text)

        # Thống kê vùng
        region_counts = df['region'].value_counts().to_dict()
        logger.info(f"   Region distribution: {region_counts}")

        # Label map (dùng combined_label vì cần phân biệt khi lưu)
        unique_labels  = sorted(df['combined_label'].unique())
        self.label_map = {label: idx for idx, label in enumerate(unique_labels)}

        lm_path = self.output_path / 'label_map_all.json'
        with open(lm_path, 'w', encoding='utf-8') as f:
            json.dump(self.label_map, f, ensure_ascii=False, indent=2)

        logger.info(f"✅ {len(self.label_map)} combined labels (word + region)")
        logger.info(f"   Unique words: {df['word_clean'].nunique()}")

        self.statistics['region_distribution'] = region_counts
        return df

    # ── Process toàn bộ dataset ────────────────────────────────────────────────

    def process_dataset(self):
        random.seed(RANDOM_SEED)
        np.random.seed(RANDOM_SEED)

        df = self.load_labels()
        self.statistics['total_videos'] = len(df)

        # Tạo thư mục sequences cho từng label_id
        for label_id in self.label_map.values():
            (self.sequences_dir / str(label_id)).mkdir(exist_ok=True)

        total_samples = 0

        logger.info(f"\n{'='*60}")
        logger.info("🚀 Starting video processing (v3)...")
        logger.info(f"   Videos to process : {len(df)}")
        logger.info(f"   TARGET_FRAMES     : {TARGET_FRAMES}")
        logger.info(f"   NUM_AUGMENTATIONS : {NUM_AUGMENTATIONS}")
        logger.info(f"   model_complexity  : 2  (match với inference.py)")
        logger.info(f"{'='*60}\n")

        # ⚠️ Dùng model_complexity=2 để MATCH với inference.py
        with mp_holistic.Holistic(
            static_image_mode        = False,
            model_complexity         = 2,     # ← v3 fix: dùng 2 thay vì 1
            smooth_landmarks         = True,
            min_detection_confidence = 0.5,
            min_tracking_confidence  = 0.5,
        ) as holistic:

            for row in tqdm(df.itertuples(index=False), total=len(df),
                            desc='Processing Videos'):
                video_name     = row.VIDEO
                label_text     = row.LABEL
                region         = row.region
                combined_label = row.combined_label
                word_clean     = row.word_clean
                label_id       = self.label_map[combined_label]
                video_path     = self.videos_dir / video_name

                if not video_path.exists():
                    logger.warning(f"⚠️  Video không tìm thấy: {video_name}")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                raw_sequence = process_single_video(str(video_path), holistic)

                if raw_sequence is None or len(raw_sequence) < MIN_FRAMES_PER_VIDEO:
                    logger.warning(f"⚠️  Skipped {video_name}: quá ít frames")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                # Repair → quality check
                repaired = repair_missing_hand_landmarks(raw_sequence, MAX_SHORT_GAP_FRAMES)
                metrics  = compute_sequence_quality_metrics(repaired)
                ok, reason = is_sequence_quality_acceptable(metrics)

                if not ok:
                    self.statistics['filtered_videos'].append({
                        'video': video_name, 'reason': reason
                    })
                    self.statistics['quality_filter_summary']['rejected'] += 1
                    continue

                # Normalize → clean → interpolate
                try:
                    normalized = normalize_landmarks(repaired)
                except Exception as e:
                    logger.error(f"❌ Normalize failed {video_name}: {e}")
                    self.statistics['failed_videos'].append(video_name)
                    continue

                cleaned    = clean_sequence(normalized)
                seq_120    = interpolate_to_target_frames(cleaned, TARGET_FRAMES)

                self.statistics['quality_filter_summary']['accepted'] += 1

                # Lưu original
                video_stem = video_name.replace('.mp4', '').replace('.avi', '')
                save_dir   = self.sequences_dir / str(label_id)
                orig_path  = save_dir / f'{video_stem}_orig.npy'
                np.save(orig_path, seq_120)

                self.metadata.append(self._make_meta(
                    video_stem, video_name, label_text, word_clean,
                    region, combined_label, label_id, orig_path,
                    seq_120.shape, False, None, len(raw_sequence), metrics
                ))
                total_samples += 1

                # Augmentations — v2: random combination approach (adapted from Vietnamese-SLR)
                try:
                    from app.pipelines.augment_v2 import generate_augmented_samples, AUGMENTATION_FUNCTIONS
                    augmented_list = generate_augmented_samples(
                        repaired,  # augment on raw-repaired data (before normalize)
                        AUGMENTATION_FUNCTIONS,
                        num_samples=NUM_AUGMENTATIONS,
                        max_augs_per_sample=3,
                    )
                except ImportError:
                    # Fallback to v1 augmentation if augment_v2 not available
                    augmented_list = []
                    for aug_id in range(min(NUM_AUGMENTATIONS, 15)):
                        try:
                            augmented_list.append(apply_augmentation_strategy(cleaned, aug_id))
                        except Exception:
                            pass

                for aug_idx, aug_raw in enumerate(augmented_list):
                    try:
                        # Apply same preprocessing: normalize → clean → interpolate
                        aug_norm = normalize_landmarks(aug_raw)
                        aug_clean = clean_sequence(aug_norm)
                        aug_120  = interpolate_to_target_frames(aug_clean, TARGET_FRAMES)
                        aug_path = save_dir / f'{video_stem}_aug_{aug_idx}.npy'
                        np.save(aug_path, aug_120)
                        self.metadata.append(self._make_meta(
                            video_stem, video_name, label_text, word_clean,
                            region, combined_label, label_id, aug_path,
                            aug_120.shape, True, aug_idx, len(raw_sequence), metrics
                        ))
                        total_samples += 1
                    except Exception as e:
                        logger.error(f"❌ Aug {aug_idx} failed {video_name}: {e}")

        self.statistics['total_samples'] = total_samples
        self._save_outputs()
        self._print_summary()

    def _make_meta(self, video_stem, video_name, label_text, word_clean,
                   region, combined_label, label_id, path,
                   shape, is_aug, aug_id, orig_frames, quality_metrics) -> Dict:
        return {
            'video_id':          video_stem,
            'original_filename': video_name,
            'word':              label_text,
            'word_clean':        word_clean,
            'region':            region,            # 'All', 'B', 'N', 'T'
            'combined_label':    combined_label,    # 'bạn_All', 'bạn_Bac', ...
            'label_id':          label_id,          # label_id theo combined_label
            'sequence_path':     str(Path(path).relative_to(self.output_path)),
            'shape':             list(shape),
            'is_augmented':      is_aug,
            'augmentation_id':   aug_id,
            'original_frames':   orig_frames,
            'quality_metrics':   quality_metrics,
        }

    def _save_outputs(self):
        meta_path = self.output_path / 'metadata_all.json'
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(self.metadata, f, ensure_ascii=False, indent=2)
        stats_path = self.output_path / 'statistics.json'
        with open(stats_path, 'w', encoding='utf-8') as f:
            json.dump(self.statistics, f, ensure_ascii=False, indent=2)
        logger.info(f"💾 Saved metadata_all.json ({len(self.metadata)} samples)")

    def _print_summary(self):
        acc = self.statistics['quality_filter_summary']['accepted']
        rej = self.statistics['quality_filter_summary']['rejected']
        orig= len([m for m in self.metadata if not m['is_augmented']])
        logger.info(f"\n{'='*60}")
        logger.info("✅ PROCESSING COMPLETE (v3)")
        logger.info(f"{'='*60}")
        logger.info(f"   Total videos     : {self.statistics['total_videos']}")
        logger.info(f"   Accepted         : {acc}")
        logger.info(f"   Rejected         : {rej}")
        logger.info(f"   Failed           : {len(self.statistics['failed_videos'])}")
        logger.info(f"   Original samples : {orig}")
        logger.info(f"   Total w/ aug     : {self.statistics['total_samples']}")
        logger.info(f"   Region dist      : {self.statistics['region_distribution']}")
        logger.info(f"\n📁 Output: {self.output_path}")


# ══════════════════════════════════════════════════════════════════════════════
# Regional Splitter
# ══════════════════════════════════════════════════════════════════════════════

class RegionalSplitter:
    """
    Tạo 3 training sets từ 1 bộ processed data:

    Train Bắc   = neutral (All) + Bắc (B)
    Train Nam   = neutral (All) + Nam (N)
    Train Trung = neutral (All) + Trung (T)

    Với mỗi split:
    - Merge label: "bạn_All" + "bạn_Bac" → đều thành class "bạn"
    - Tạo label_map riêng (class IDs từ 0 đến N-1)
    - Background class luôn là class_id = N-1
    - Train/Val/Test split không leakage (split theo video_id gốc)
    """

    REGION_CONFIG = {
        'bac'  : ('B',   'Bắc'),
        'nam'  : ('N',   'Nam'),
        'trung': ('T',   'Trung'),
    }

    def __init__(self, output_path: str = OUTPUT_PATH,
                 train_ratio: float = 0.70,
                 val_ratio:   float = 0.15,
                 test_ratio:  float = 0.15):
        self.output_path = Path(output_path)
        self.train_ratio = train_ratio
        self.val_ratio   = val_ratio
        self.test_ratio  = test_ratio
        assert abs(train_ratio + val_ratio + test_ratio - 1.0) < 1e-6

    def run(self):
        meta_path = self.output_path / 'metadata_all.json'
        if not meta_path.exists():
            raise FileNotFoundError(f"metadata_all.json không thấy. Chạy processor trước!")

        with open(meta_path, encoding='utf-8') as f:
            all_meta = json.load(f)

        logger.info(f"\n{'='*60}")
        logger.info("🔀 Regional Splitter v3")
        logger.info(f"{'='*60}")
        logger.info(f"   Total samples: {len(all_meta)}")

        # Phân loại theo region
        by_region = {
            'All': [m for m in all_meta if m['region'] == 'All'],
            'B':   [m for m in all_meta if m['region'] == 'B'],
            'N':   [m for m in all_meta if m['region'] == 'N'],
            'T':   [m for m in all_meta if m['region'] == 'T'],
        }

        for region_key, (region_code, region_name) in self.REGION_CONFIG.items():
            neutral  = by_region['All']
            regional = by_region[region_code]

            logger.info(f"\n--- {region_name} ---")
            logger.info(f"   Neutral (All) : {len(neutral)} samples")
            logger.info(f"   Regional ({region_code})  : {len(regional)} samples")

            self._create_split(region_key, region_name, neutral, regional)

        logger.info(f"\n✅ Regional splitting complete!")
        logger.info(f"   Files tạo ra:")
        for rk in self.REGION_CONFIG:
            for split in ('train', 'val', 'test'):
                logger.info(f"     metadata_{split}_{rk}.json")
            logger.info(f"     label_map_{rk}.json")

    def _create_split(self, region_key: str, region_name: str,
                      neutral: List[Dict], regional: List[Dict]):

        # 1. Merge neutral + regional
        combined = []
        for m in neutral + regional:
            mc = m.copy()
            mc['word_normalized'] = strip_region_suffix(m['combined_label'])
            combined.append(mc)

        # 2. Tạo label_map mới (dùng word_normalized, thêm background)
        originals    = [m for m in combined if not m['is_augmented']]
        unique_words = sorted(set(m['word_normalized'] for m in originals))

        # Background là class cuối
        bg_word = 'background'
        if bg_word not in unique_words:
            unique_words.append(bg_word)

        label_map     = {word: idx for idx, word in enumerate(unique_words)}
        bg_class_id   = label_map[bg_word]

        logger.info(f"   Classes: {len(label_map)} "
                    f"(background id = {bg_class_id})")

        # Gán label_id_regional vào mỗi sample
        for m in combined:
            word = m['word_normalized']
            m['label_id_regional'] = label_map.get(word, bg_class_id)

        # 3. Lưu label_map
        lm_path = self.output_path / f'label_map_{region_key}.json'
        with open(lm_path, 'w', encoding='utf-8') as f:
            json.dump(label_map, f, ensure_ascii=False, indent=2)
        logger.info(f"   Saved: label_map_{region_key}.json")

        # 4. Split train/val/test — đảm bảo MỌI từ xuất hiện ở cả 3 splits
        # Nhóm samples theo word_normalized
        word_to_videos = defaultdict(lambda: defaultdict(list))
        for m in combined:
            word = m['word_normalized']
            vid  = m['video_id']
            word_to_videos[word][vid].append(m)

        # Phân loại: multi-video words vs single-video words
        multi_video_words  = {}  # word → {vid: [samples]}
        single_video_words = {}  # word → {vid: [samples]}
        for word, vid_dict in word_to_videos.items():
            if len(vid_dict) >= 2:
                multi_video_words[word] = vid_dict
            else:
                single_video_words[word] = vid_dict

        logger.info(f"   Multi-video words : {len(multi_video_words)} "
                    f"(split theo video_id)")
        logger.info(f"   Single-video words: {len(single_video_words)} "
                    f"(split augmented samples)")

        split_data = {'train': [], 'val': [], 'test': []}

        # ── A. Multi-video words: split theo video_id (stratified) ────────
        if multi_video_words:
            multi_video_to_word = {}
            for word, vid_dict in multi_video_words.items():
                for vid in vid_dict:
                    multi_video_to_word[vid] = word

            mv_ids   = list(multi_video_to_word.keys())
            mv_words = [multi_video_to_word[v] for v in mv_ids]
            mv_counts = Counter(mv_words)
            mv_min    = min(mv_counts.values())

            try:
                train_vids, temp_vids, _, temp_words = train_test_split(
                    mv_ids, mv_words,
                    test_size    = self.val_ratio + self.test_ratio,
                    stratify     = mv_words if mv_min >= 2 else None,
                    random_state = RANDOM_SEED,
                )
                val_test_size = self.test_ratio / (self.val_ratio + self.test_ratio)
                val_vids, test_vids = train_test_split(
                    temp_vids,
                    test_size    = val_test_size,
                    stratify     = temp_words if mv_min >= 2 else None,
                    random_state = RANDOM_SEED,
                )
            except ValueError:
                train_vids, temp_vids = train_test_split(
                    mv_ids, test_size=0.30, random_state=RANDOM_SEED)
                val_vids, test_vids = train_test_split(
                    temp_vids, test_size=0.50, random_state=RANDOM_SEED)

            train_set = set(train_vids)
            val_set   = set(val_vids)
            test_set  = set(test_vids)

            for word, vid_dict in multi_video_words.items():
                for vid, samples in vid_dict.items():
                    if   vid in train_set:
                        split_data['train'].extend(samples)
                    elif vid in val_set:
                        split_data['val'].extend(samples)
                    elif vid in test_set:
                        split_data['test'].extend(samples)

        # ── B. Single-video words: TẤT CẢ vào train ────────────────────
        # ⚠️  FIX DATA LEAKAGE: augmented samples từ CÙNG 1 video
        # KHÔNG ĐƯỢC dùng cho val/test vì model sẽ "ghi nhớ" video cụ thể
        # thay vì học pattern ký hiệu tổng quát.
        # Metrics val/test sẽ thấp hơn nhưng CHÍNH XÁC hơn.

        for word, vid_dict in single_video_words.items():
            vid, samples = next(iter(vid_dict.items()))
            # Tất cả samples (orig + augmented) vào train
            split_data['train'].extend(samples)

        # Log thống kê overlap
        train_words = set(m['word_normalized'] for m in split_data['train'])
        val_words   = set(m['word_normalized'] for m in split_data['val'])
        test_words  = set(m['word_normalized'] for m in split_data['test'])
        logger.info(f"   Word overlap: train∩val={len(train_words & val_words)}, "
                    f"train∩test={len(train_words & test_words)}, "
                    f"val∩test={len(val_words & test_words)}")

        # 5. Lưu từng split
        for split_name, samples in split_data.items():
            orig_count = len([m for m in samples if not m['is_augmented']])
            out_path   = self.output_path / f'metadata_{split_name}_{region_key}.json'

            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'region'     : region_name,
                    'region_key' : region_key,
                    'label_map'  : label_map,
                    'background_class_id': bg_class_id,
                    'statistics' : {
                        'total'    : len(samples),
                        'originals': orig_count,
                        'augmented': len(samples) - orig_count,
                        'classes'  : len(label_map),
                        'videos'   : len(set(m['video_id'] for m in samples)),
                    },
                    'samples': samples,
                }, f, ensure_ascii=False, indent=2)

            logger.info(f"   {split_name:5s}: {len(samples):6d} samples "
                        f"({orig_count} originals, "
                        f"{len(samples)-orig_count} augmented)")


# ══════════════════════════════════════════════════════════════════════════════
# Training helper: load dataset cho từng region
# ══════════════════════════════════════════════════════════════════════════════

class RegionalDataset:
    """
    Helper để load data cho training.
    Dùng trong train.py:

        ds = RegionalDataset('data/Dataset_Processed_v3', region='bac')
        train_data = ds.load_split('train')
        label_map  = ds.label_map
        n_classes  = ds.num_classes
        bg_id      = ds.background_class_id
    """

    def __init__(self, output_path: str, region: str):
        assert region in ('bac', 'nam', 'trung'), \
            f"region phải là 'bac', 'nam', hoặc 'trung', got: {region}"

        self.output_path = Path(output_path)
        self.region      = region

        lm_path = self.output_path / f'label_map_{region}.json'
        if not lm_path.exists():
            raise FileNotFoundError(
                f"label_map_{region}.json không thấy. "
                f"Chạy RegionalSplitter trước!"
            )

        with open(lm_path, encoding='utf-8') as f:
            self.label_map = json.load(f)

        self.id_to_word         = {v: k for k, v in self.label_map.items()}
        self.num_classes        = len(self.label_map)
        self.background_class_id= self.label_map.get('background', self.num_classes - 1)

    def load_split(self, split: str) -> List[Dict]:
        """split: 'train', 'val', 'test'"""
        assert split in ('train', 'val', 'test')
        meta_path = self.output_path / f'metadata_{split}_{self.region}.json'
        if not meta_path.exists():
            raise FileNotFoundError(f"{meta_path} không thấy")
        with open(meta_path, encoding='utf-8') as f:
            data = json.load(f)
        return data['samples']

    def load_sequence(self, sample: Dict) -> np.ndarray:
        """Load numpy sequence từ 1 sample trong metadata."""
        seq_path = self.output_path / sample['sequence_path']
        return np.load(seq_path).astype(np.float32)

    def get_label_id(self, sample: Dict) -> int:
        """Lấy label_id_regional của 1 sample."""
        return sample.get('label_id_regional',
                          self.label_map.get(sample.get('word_normalized', ''),
                                             self.background_class_id))


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    import argparse

    parser = argparse.ArgumentParser(description='VSL Data Processor v3')
    parser.add_argument('--hf_token',   type=str, default=None,
                        help='HuggingFace token (nếu repo private)')
    parser.add_argument('--skip_download', action='store_true',
                        help='Bỏ qua download nếu data đã có local')
    parser.add_argument('--skip_process',  action='store_true',
                        help='Bỏ qua processing, chỉ chạy regional split')
    parser.add_argument('--dataset_path', type=str, default=DATASET_PATH)
    parser.add_argument('--output_path',  type=str, default=OUTPUT_PATH)
    args = parser.parse_args()

    logger.info("🚀 VSL Data Processor v3")
    logger.info(f"   HF Repo   : {HF_REPO_ID}")
    logger.info(f"   Output    : {args.output_path}")

    # ── Step 1: Download từ HuggingFace ───────────────────────────────────────
    if not args.skip_download:
        logger.info("\n📥 Step 1: Download dataset từ HuggingFace")
        download_from_huggingface(
            repo_id   = HF_REPO_ID,
            local_dir = args.dataset_path,
            token     = args.hf_token,
        )
    else:
        logger.info("\n⏭️  Step 1: Skipped download (--skip_download)")

    # ── Step 2: Process videos ─────────────────────────────────────────────────
    if not args.skip_process:
        logger.info("\n⚙️  Step 2: Process toàn bộ videos")
        processor = VSLDataProcessorV3(
            dataset_path = args.dataset_path,
            output_path  = args.output_path,
        )
        processor.process_dataset()
    else:
        logger.info("\n⏭️  Step 2: Skipped processing (--skip_process)")

    # ── Step 3: Regional split ────────────────────────────────────────────────
    logger.info("\n🔀 Step 3: Tạo 3 regional splits (Bắc/Nam/Trung)")
    splitter = RegionalSplitter(output_path=args.output_path)
    splitter.run()

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info(f"\n{'='*60}")
    logger.info("🎯 DONE! Sẵn sàng để train 3 models.")
    logger.info(f"{'='*60}")
    logger.info("Cách dùng trong train.py:")
    logger.info("""
    from data_processor_v3 import RegionalDataset

    # Train model Bắc
    ds = RegionalDataset('data/Dataset_Processed_v3', region='bac')
    train_samples = ds.load_split('train')
    val_samples   = ds.load_split('val')
    n_classes     = ds.num_classes        # số classes model Bắc
    bg_id         = ds.background_class_id

    # Train model Nam
    ds = RegionalDataset('data/Dataset_Processed_v3', region='nam')
    ...

    # Train model Trung
    ds = RegionalDataset('data/Dataset_Processed_v3', region='trung')
    ...
    """)


if __name__ == '__main__':
    main()