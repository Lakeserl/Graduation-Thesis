"""
background_generator.py
=======================
Tạo class "background" (class_id = 489) cho VSL dataset.

Nguồn data:
  1. HaGRID  — extract "no_gesture" videos qua MediaPipe
  2. Jester  — extract "Doing other things" videos qua MediaPipe
  3. Static  — generate từ VSL data: pose bình thường, tay = 0
  4. Transition — generate epenthesis giữa 2 từ ngẫu nhiên

Output:
  Dataset_Processed_v2/sequences/489/*.npy
  Cập nhật metadata.json + label_map.json
"""

import cv2
import numpy as np
import os
import json
import random
import logging
from pathlib import Path
from typing import List, Optional, Dict
from tqdm import tqdm
from scipy.interpolate import interp1d

try:
    import mediapipe as mp
    mp_holistic = mp.solutions.holistic
    MEDIAPIPE_AVAILABLE = True
except ImportError:
    MEDIAPIPE_AVAILABLE = False
    print("⚠️  MediaPipe not available — HaGRID/Jester extraction disabled")

# ── Config ────────────────────────────────────────────────────────────────────
OUTPUT_PATH             = 'data/Dataset_Processed_v2'
BACKGROUND_CLASS_ID     = 489
BACKGROUND_LABEL        = 'background'

TARGET_FRAMES           = 120
LANDMARKS_DIM           = 201

N_UPPER_BODY_POSE       = 25
N_HAND_LANDMARKS        = 21
N_TOTAL_LANDMARKS       = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2  # 67

# Số samples mỗi nguồn
N_STATIC_SAMPLES        = 500   # tay nghỉ hoàn toàn
N_TRANSITION_SAMPLES    = 500   # epenthesis giữa 2 từ
N_HAGRID_SAMPLES        = 1500  # HaGRID no_gesture (nếu có)
N_JESTER_SAMPLES        = 1000  # Jester other things (nếu có)

# Paths dataset ngoài (chỉnh lại nếu khác)
HAGRID_PATH             = 'data/hagrid/no_gesture/hagrid-classification-512p-no-gesture/no_gesture'
JESTER_PATH             = 'data/jester/doing_other_things'

RANDOM_SEED             = 42
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers (copy từ data_processor_v2 để độc lập)
# ══════════════════════════════════════════════════════════════════════════════

def interpolate_to_target(sequence: np.ndarray, target_len: int = TARGET_FRAMES) -> np.ndarray:
    if len(sequence) < 2:
        return np.zeros((target_len, sequence.shape[1] if sequence.ndim > 1 else LANDMARKS_DIM),
                        dtype=np.float32)
    if len(sequence) == target_len:
        return sequence.astype(np.float32)
    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)
    f = interp1d(x_old, sequence, axis=0, kind='linear')
    return f(x_new).astype(np.float32)


def normalize_landmarks(sequence: np.ndarray) -> np.ndarray:
    LEFT_SHOULDER_IDX  = 11
    RIGHT_SHOULDER_IDX = 12
    normalized = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)
        ls = frame[LEFT_SHOULDER_IDX, :3]
        rs = frame[RIGHT_SHOULDER_IDX, :3]
        center = (ls + rs) / 2
        sw = np.linalg.norm(ls - rs)
        if sw < 1e-6:
            sw = 1.0
        normalized.append(((frame - center) / sw).flatten())
    return np.array(normalized, dtype=np.float32)


def mediapipe_detection(image, model):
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
            dtype=np.float32)
    if results.right_hand_landmarks:
        right_hand_kps = np.array(
            [[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark],
            dtype=np.float32)
    return np.concatenate([pose_kps, left_hand_kps, right_hand_kps]).flatten().astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Source 1: Static background (tay nghỉ)
# ══════════════════════════════════════════════════════════════════════════════

def generate_static_backgrounds(vsl_sequences: List[np.ndarray],
                                  n_samples: int = N_STATIC_SAMPLES) -> List[np.ndarray]:
    """
    Lấy pose từ VSL sequences, zero-out hand landmarks, add noise nhỏ.
    Simulate: người ngồi yên, không ký, tay để xuống.
    """
    logger.info(f"  Generating {n_samples} static background samples...")
    results = []

    for i in range(n_samples):
        # Lấy ngẫu nhiên 1 sequence VSL làm base pose
        base_seq = random.choice(vsl_sequences).copy()  # (120, 201)

        # Zero-out hand landmarks (indices 75:201 = left+right hand)
        hand_start = N_UPPER_BODY_POSE * 3  # 75
        base_seq[:, hand_start:] = 0.0

        # Add tiny noise để simulate micro-movement tự nhiên
        pose_noise = np.random.normal(0, 0.003, (TARGET_FRAMES, hand_start)).astype(np.float32)
        base_seq[:, :hand_start] += pose_noise

        # Thêm variation: đôi khi 1 tay xuất hiện thoáng qua (cầm ly, gãi đầu)
        if random.random() < 0.3:
            # Random hand flicker: 1-5 frames có 1 tay, sau đó biến mất
            flicker_start = random.randint(0, TARGET_FRAMES - 10)
            flicker_len   = random.randint(1, 5)
            hand_noise    = np.random.normal(0, 0.1, (flicker_len, N_HAND_LANDMARKS * 3))
            if random.random() < 0.5:
                base_seq[flicker_start:flicker_start+flicker_len,
                         hand_start:hand_start+N_HAND_LANDMARKS*3] = hand_noise
            else:
                base_seq[flicker_start:flicker_start+flicker_len,
                         hand_start+N_HAND_LANDMARKS*3:] = hand_noise

        results.append(base_seq)

    logger.info(f"  ✅ Generated {len(results)} static samples")
    return results


# ══════════════════════════════════════════════════════════════════════════════
# Source 2: Transition / epenthesis
# ══════════════════════════════════════════════════════════════════════════════

def generate_transition_backgrounds(vsl_sequences: List[np.ndarray],
                                     n_samples: int = N_TRANSITION_SAMPLES) -> List[np.ndarray]:
    """
    Ghép đoạn cuối của seq_A với đoạn đầu của seq_B.
    Simulate: tay đang di chuyển giữa 2 ký hiệu (epenthesis).

    Cấu trúc:
      [cuối seq_A (30f)] + [interpolate transition (60f)] + [đầu seq_B (30f)]
    """
    logger.info(f"  Generating {n_samples} transition (epenthesis) samples...")
    results = []

    for i in range(n_samples):
        seq_a = random.choice(vsl_sequences)
        seq_b = random.choice(vsl_sequences)
        while seq_b is seq_a:
            seq_b = random.choice(vsl_sequences)

        # Lấy tail của A và head của B
        tail_len = random.randint(20, 40)
        head_len = random.randint(20, 40)
        mid_len  = TARGET_FRAMES - tail_len - head_len

        tail_a = seq_a[-tail_len:]           # cuối từ A
        head_b = seq_b[:head_len]            # đầu từ B

        # Interpolate phần giữa (tay đang di chuyển)
        start_frame = tail_a[-1:].copy()     # frame cuối của A
        end_frame   = head_b[:1].copy()      # frame đầu của B

        if mid_len > 1:
            mid = np.linspace(start_frame[0], end_frame[0], mid_len).astype(np.float32)
            # Add transition noise (tay di chuyển không thẳng)
            transition_noise = np.random.normal(0, 0.02, mid.shape).astype(np.float32)
            # Fade noise (mạnh ở giữa, yếu ở đầu/cuối)
            fade = np.sin(np.linspace(0, np.pi, mid_len))[:, None]
            mid += transition_noise * fade
        else:
            mid = np.empty((0, LANDMARKS_DIM), dtype=np.float32)

        # Ghép lại
        parts = [tail_a, mid, head_b] if mid_len > 0 else [tail_a, head_b]
        combined = np.concatenate(parts, axis=0)

        # Đảm bảo đúng TARGET_FRAMES
        combined = interpolate_to_target(combined, TARGET_FRAMES)
        results.append(combined)

    logger.info(f"  ✅ Generated {len(results)} transition samples")
    return results


# ══════════════════════════════════════════════════════════════════════════════
# Source 3: HaGRID "no_gesture"
# ══════════════════════════════════════════════════════════════════════════════

def extract_hagrid_backgrounds(hagrid_path: str,
                                n_samples: int = N_HAGRID_SAMPLES) -> List[np.ndarray]:
    """
    Extract landmarks từ HaGRID no_gesture videos/images.

    HaGRID structure:
      hagrid/no_gesture/
        ├── *.jpg  (images) hoặc
        └── *.mp4  (videos)

    Download HaGRID no_gesture subset:
      https://github.com/hukenovs/hagrid
      kaggle datasets download -d innominate8/hagrid-no-gesture (unofficial mirror)
    """
    if not MEDIAPIPE_AVAILABLE:
        logger.warning("  ⚠️  MediaPipe not available, skipping HaGRID")
        return []

    hagrid_dir = Path(hagrid_path)
    if not hagrid_dir.exists():
        logger.warning(f"  ⚠️  HaGRID path not found: {hagrid_path}")
        logger.warning("      Skipping HaGRID. Download từ: https://github.com/hukenovs/hagrid")
        return []

    # Tìm tất cả files
    video_files = list(hagrid_dir.glob('*.mp4')) + list(hagrid_dir.glob('*.avi'))
    image_files = list(hagrid_dir.glob('*.jpg')) + list(hagrid_dir.glob('*.jpeg')) + list(hagrid_dir.glob('*.png'))

    logger.info(f"  Found {len(video_files)} videos, {len(image_files)} images in HaGRID")

    results = []
    random.shuffle(video_files)
    random.shuffle(image_files)

    with mp_holistic.Holistic(
        min_detection_confidence=0.3,
        min_tracking_confidence=0.3,
        model_complexity=1
    ) as holistic:

        # Extract từ videos
        for video_path in tqdm(video_files[:n_samples], desc="HaGRID videos"):
            cap = cv2.VideoCapture(str(video_path))
            frames_kps = []
            while cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    break
                results_mp = mediapipe_detection(frame, holistic)
                kps = extract_keypoints(results_mp)
                frames_kps.append(kps)
            cap.release()

            if len(frames_kps) >= 10:
                seq = np.array(frames_kps, dtype=np.float32)
                seq = normalize_landmarks(seq)
                seq = interpolate_to_target(seq, TARGET_FRAMES)
                results.append(seq)

            if len(results) >= n_samples:
                break

        # Nếu chưa đủ, dùng images (mỗi image tạo 1 static sequence)
        remaining = n_samples - len(results)
        if remaining > 0 and image_files:
            logger.info(f"  Using {min(remaining, len(image_files))} HaGRID images...")
            for img_path in tqdm(image_files[:remaining], desc="HaGRID images"):
                img = cv2.imread(str(img_path))
                if img is None:
                    continue
                results_mp = mediapipe_detection(img, holistic)
                kps = extract_keypoints(results_mp)

                # Tạo sequence từ 1 frame + noise nhỏ
                base = np.tile(kps, (TARGET_FRAMES, 1)).astype(np.float32)
                noise = np.random.normal(0, 0.003, base.shape).astype(np.float32)
                base += noise
                base = normalize_landmarks(base)
                results.append(base)

    logger.info(f"  ✅ Extracted {len(results)} HaGRID samples")
    return results


# ══════════════════════════════════════════════════════════════════════════════
# Source 4: Jester "Doing other things"
# ══════════════════════════════════════════════════════════════════════════════

def extract_jester_backgrounds(jester_path: str,
                                n_samples: int = N_JESTER_SAMPLES) -> List[np.ndarray]:
    """
    Extract landmarks từ Jester "Doing other things" videos.

    Jester structure:
      jester/doing_other_things/
        └── <video_id>/
            ├── 00001.jpg
            ├── 00002.jpg
            └── ...

    Download:
      https://20bn.com/datasets/jester
      Chỉ cần download class "Doing other things"
    """
    if not MEDIAPIPE_AVAILABLE:
        logger.warning("  ⚠️  MediaPipe not available, skipping Jester")
        return []

    jester_dir = Path(jester_path)
    if not jester_dir.exists():
        logger.warning(f"  ⚠️  Jester path not found: {jester_path}")
        logger.warning("      Skipping Jester. Download từ: https://20bn.com/datasets/jester")
        return []

    # Jester lưu theo folder (mỗi folder = 1 video clip)
    video_dirs = [d for d in jester_dir.iterdir() if d.is_dir()]
    logger.info(f"  Found {len(video_dirs)} Jester clips")
    random.shuffle(video_dirs)

    results = []

    with mp_holistic.Holistic(
        min_detection_confidence=0.3,
        min_tracking_confidence=0.3,
        model_complexity=1
    ) as holistic:

        for video_dir in tqdm(video_dirs[:n_samples], desc="Jester clips"):
            frame_files = sorted(video_dir.glob('*.jpg')) + sorted(video_dir.glob('*.png'))
            if len(frame_files) < 5:
                continue

            frames_kps = []
            for img_path in frame_files:
                img = cv2.imread(str(img_path))
                if img is None:
                    continue
                results_mp = mediapipe_detection(img, holistic)
                kps = extract_keypoints(results_mp)
                frames_kps.append(kps)

            if len(frames_kps) >= 5:
                seq = np.array(frames_kps, dtype=np.float32)
                seq = normalize_landmarks(seq)
                seq = interpolate_to_target(seq, TARGET_FRAMES)
                results.append(seq)

            if len(results) >= n_samples:
                break

    logger.info(f"  ✅ Extracted {len(results)} Jester samples")
    return results


# ══════════════════════════════════════════════════════════════════════════════
# Load existing VSL sequences (để dùng cho static + transition generation)
# ══════════════════════════════════════════════════════════════════════════════

def load_vsl_sequences(output_path: str, max_samples: int = 500) -> List[np.ndarray]:
    """Load một số VSL sequences để làm base cho static/transition generation."""
    logger.info("  Loading VSL sequences as base data...")
    output_dir  = Path(output_path)
    metadata_path = output_dir / 'metadata.json'

    if not metadata_path.exists():
        raise FileNotFoundError(f"metadata.json not found at {metadata_path}")

    with open(metadata_path, 'r', encoding='utf-8') as f:
        metadata = json.load(f)

    # Chỉ lấy original sequences (không lấy augmented)
    originals = [m for m in metadata if not m['is_augmented']]
    random.shuffle(originals)
    originals = originals[:max_samples]

    sequences = []
    for item in originals:
        seq_path = output_dir / item['sequence_path']
        if seq_path.exists():
            seq = np.load(seq_path)
            sequences.append(seq)

    logger.info(f"  ✅ Loaded {len(sequences)} VSL sequences")
    return sequences


# ══════════════════════════════════════════════════════════════════════════════
# Save + update metadata
# ══════════════════════════════════════════════════════════════════════════════

def save_background_samples(samples: List[np.ndarray],
                             output_path: str,
                             source_name: str) -> List[Dict]:
    """Lưu background samples vào sequences/489/ và trả về metadata entries."""
    output_dir   = Path(output_path)
    bg_dir       = output_dir / 'sequences' / str(BACKGROUND_CLASS_ID)
    bg_dir.mkdir(parents=True, exist_ok=True)

    metadata_entries = []
    saved_count = 0

    for i, seq in enumerate(samples):
        # Validate shape
        if seq.shape != (TARGET_FRAMES, LANDMARKS_DIM):
            logger.warning(f"  ⚠️  Wrong shape {seq.shape}, skipping")
            continue
        if np.isnan(seq).any():
            logger.warning(f"  ⚠️  NaN detected in sample {i}, skipping")
            continue

        filename  = f"bg_{source_name}_{i:04d}.npy"
        save_path = bg_dir / filename
        np.save(save_path, seq)

        metadata_entries.append({
            'video_id':          f"bg_{source_name}_{i:04d}",
            'original_filename': f"bg_{source_name}_{i:04d}.npy",
            'word':              BACKGROUND_LABEL,
            'region':            'All',
            'combined_label':    BACKGROUND_LABEL,
            'label_id':          BACKGROUND_CLASS_ID,
            'sequence_path':     str(save_path.relative_to(output_dir)),
            'shape':             list(seq.shape),
            'is_augmented':      False,
            'augmentation_id':   None,
            'original_frames':   TARGET_FRAMES,
            'quality_metrics':   {
                'zero_frame_ratio':         0.0,
                'outlier_frame_ratio':      0.0,
                'left_hand_missing_ratio':  0.0,
                'right_hand_missing_ratio': 0.0,
                'both_hands_missing_ratio': 0.0,
            },
            'background_source': source_name,
        })
        saved_count += 1

    logger.info(f"  💾 Saved {saved_count} {source_name} samples to sequences/489/")
    return metadata_entries


def update_metadata_and_labelmap(output_path: str,
                                  new_entries: List[Dict]):
    """Append background entries vào metadata.json và update label_map.json."""
    output_dir = Path(output_path)

    # Update label_map.json
    label_map_path = output_dir / 'label_map.json'
    with open(label_map_path, 'r', encoding='utf-8') as f:
        label_map = json.load(f)

    if BACKGROUND_LABEL not in label_map:
        label_map[BACKGROUND_LABEL] = BACKGROUND_CLASS_ID
        with open(label_map_path, 'w', encoding='utf-8') as f:
            json.dump(label_map, f, ensure_ascii=False, indent=2)
        logger.info(f"  ✅ Added '{BACKGROUND_LABEL}' (id={BACKGROUND_CLASS_ID}) to label_map.json")

    # Update metadata.json
    metadata_path = output_dir / 'metadata.json'
    with open(metadata_path, 'r', encoding='utf-8') as f:
        metadata = json.load(f)

    # Xóa entries background cũ nếu có (để chạy lại không bị trùng)
    metadata = [m for m in metadata if m.get('combined_label') != BACKGROUND_LABEL]
    metadata.extend(new_entries)

    with open(metadata_path, 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    logger.info(f"  ✅ Updated metadata.json: {len(metadata)} total samples")
    logger.info(f"     Background samples added: {len(new_entries)}")


# ══════════════════════════════════════════════════════════════════════════════
# Main
# ══════════════════════════════════════════════════════════════════════════════

def main():
    random.seed(RANDOM_SEED)
    np.random.seed(RANDOM_SEED)

    logger.info("="*60)
    logger.info("🎭 Background Class Generator")
    logger.info(f"   Output        : {OUTPUT_PATH}")
    logger.info(f"   Class ID      : {BACKGROUND_CLASS_ID}")
    logger.info(f"   Target frames : {TARGET_FRAMES}")
    logger.info("="*60)

    all_new_entries = []

    # ── Load VSL sequences làm base ──────────────────────────────────────────
    vsl_sequences = load_vsl_sequences(OUTPUT_PATH, max_samples=500)

    # ── Source 1: Static ──────────────────────────────────────────────────────
    logger.info("\n[1/4] Static backgrounds (tay nghỉ)...")
    static_samples = generate_static_backgrounds(vsl_sequences, N_STATIC_SAMPLES)
    entries = save_background_samples(static_samples, OUTPUT_PATH, 'static')
    all_new_entries.extend(entries)

    # ── Source 2: Transition ──────────────────────────────────────────────────
    logger.info("\n[2/4] Transition backgrounds (epenthesis)...")
    transition_samples = generate_transition_backgrounds(vsl_sequences, N_TRANSITION_SAMPLES)
    entries = save_background_samples(transition_samples, OUTPUT_PATH, 'transition')
    all_new_entries.extend(entries)

    # ── Source 3: HaGRID ──────────────────────────────────────────────────────
    logger.info("\n[3/4] HaGRID no_gesture extraction...")
    hagrid_samples = extract_hagrid_backgrounds(HAGRID_PATH, N_HAGRID_SAMPLES)
    if hagrid_samples:
        entries = save_background_samples(hagrid_samples, OUTPUT_PATH, 'hagrid')
        all_new_entries.extend(entries)
    else:
        logger.warning("  ⚠️  HaGRID skipped (no data). Bổ sung static samples thêm...")
        extra_static = generate_static_backgrounds(vsl_sequences, N_HAGRID_SAMPLES)
        entries = save_background_samples(extra_static, OUTPUT_PATH, 'static_extra')
        all_new_entries.extend(entries)

    # ── Source 4: Jester ──────────────────────────────────────────────────────
    logger.info("\n[4/4] Jester 'Doing other things' extraction...")
    jester_samples = extract_jester_backgrounds(JESTER_PATH, N_JESTER_SAMPLES)
    if jester_samples:
        entries = save_background_samples(jester_samples, OUTPUT_PATH, 'jester')
        all_new_entries.extend(entries)
    else:
        logger.warning("  ⚠️  Jester skipped (no data). Bổ sung transition samples thêm...")
        extra_transition = generate_transition_backgrounds(vsl_sequences, N_JESTER_SAMPLES)
        entries = save_background_samples(extra_transition, OUTPUT_PATH, 'transition_extra')
        all_new_entries.extend(entries)

    # ── Update metadata ────────────────────────────────────────────────────────
    logger.info("\n📝 Updating metadata...")
    update_metadata_and_labelmap(OUTPUT_PATH, all_new_entries)

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info("\n" + "="*60)
    logger.info("✅ BACKGROUND GENERATION COMPLETE")
    logger.info("="*60)

    sources = {}
    for e in all_new_entries:
        src = e.get('background_source', 'unknown')
        sources[src] = sources.get(src, 0) + 1

    logger.info(f"\n  Total background samples : {len(all_new_entries)}")
    for src, count in sources.items():
        logger.info(f"    {src:20s}: {count}")

    logger.info(f"\n  Classes now: 489 VSL + 1 background = 490 total")
    logger.info(f"  Output: {OUTPUT_PATH}/sequences/{BACKGROUND_CLASS_ID}/")
    logger.info("="*60)

    logger.info("""
⚠️  LƯU Ý QUAN TRỌNG:
   Sau khi chạy xong, cần re-run DataSplitter để update train/val/test splits:

   from data_processor_v2 import DataSplitter
   splitter = DataSplitter(output_path='data/Dataset_Processed_v2')
   splitter.run()

   Hoặc chạy:
   python -c "
   from app.pipelines.data_processor_v2 import DataSplitter
   DataSplitter('data/Dataset_Processed_v2').run()
   "
""")


if __name__ == '__main__':
    main()