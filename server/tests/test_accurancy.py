"""
test_accuracy.py
================
Test accuracy của model v3 trên video thật từ dataset MOET.

Dùng chính video gốc để verify model nhận đúng từ không.

Usage:
    # Test model Trung với 50 từ ngẫu nhiên
    python test_accuracy.py --region trung --n_samples 50

    # Test 1 từ cụ thể
    python test_accuracy.py --region trung --word "địa chỉ"

    # Test toàn bộ (chậm ~vài giờ)
    python test_accuracy.py --region trung --all
"""

import cv2
import json
import time
import random
import argparse
import numpy as np
import pandas as pd
from pathlib import Path
from collections import defaultdict, Counter

import torch
import torch.nn.functional as F


# ══════════════════════════════════════════════════════════════════════════════
# Config
# ══════════════════════════════════════════════════════════════════════════════

DATASET_PATH = 'data/Dataset'
MODEL_DIR    = 'app/models'

REGION_CODE = {
    'bac'  : 'B',
    'nam'  : 'N',
    'trung': 'T',
}


# ══════════════════════════════════════════════════════════════════════════════
# Load model
# ══════════════════════════════════════════════════════════════════════════════

def load_model(region: str, device):
    """Load checkpoint và trả về (model, label_map, bg_id)."""
    ckpt_path = Path(MODEL_DIR) / f'vsl_bilstm_{region}_best.pth'
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model không thấy: {ckpt_path}")

    ckpt = torch.load(ckpt_path, map_location=device)

    # Import model
    import sys
    sys.path.insert(0, 'app/pipelines')
    from app.pipelines.inference import VSLBiLSTM

    cfg = ckpt.get('config', {})
    model = VSLBiLSTM(
        input_dim     = cfg.get('input_dim',     201),
        hidden_dim    = cfg.get('hidden_dim',    256),
        num_layers    = cfg.get('num_layers',    3),
        num_classes   = cfg.get('num_classes',   len(ckpt['label_map'])),
        dropout       = cfg.get('dropout',       0.3),
        attention_dim = cfg.get('attention_dim', 128),
    )
    model.load_state_dict(ckpt['model_state'])
    model.to(device)
    model.eval()

    label_map = ckpt['label_map']           # word → id
    id_to_word= {v: k for k, v in label_map.items()}
    bg_id     = ckpt.get('background_class_id', len(label_map) - 1)

    print(f"✅ Loaded model: {ckpt_path}")
    print(f"   Classes: {len(label_map)} | BG id: {bg_id} | Val F1: {ckpt.get('val_f1', '?'):.4f}")
    return model, label_map, id_to_word, bg_id


# ══════════════════════════════════════════════════════════════════════════════
# Extract + Predict từ video
# ══════════════════════════════════════════════════════════════════════════════

def extract_sequence_from_video(video_path: str, holistic) -> np.ndarray:
    """
    Extract RAW landmark sequence từ video.
    Returns (N_frames, 201) numpy array — RAW, NOT normalized.
    """
    N_UPPER = 25
    N_HAND  = 21

    cap = cv2.VideoCapture(video_path)
    raw = []

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results   = holistic.process(frame_rgb)

        if not results.pose_landmarks:
            continue

        # Extract RAW keypoints (NO normalization here — matches inference.py v5)
        pose  = np.zeros((N_UPPER, 3), dtype=np.float32)
        left  = np.zeros((N_HAND,  3), dtype=np.float32)
        right = np.zeros((N_HAND,  3), dtype=np.float32)

        for i in range(N_UPPER):
            lm = results.pose_landmarks.landmark[i]
            pose[i] = [lm.x, lm.y, lm.z]

        if results.left_hand_landmarks:
            left = np.array([[lm.x, lm.y, lm.z]
                             for lm in results.left_hand_landmarks.landmark],
                            dtype=np.float32)
        if results.right_hand_landmarks:
            right = np.array([[lm.x, lm.y, lm.z]
                              for lm in results.right_hand_landmarks.landmark],
                             dtype=np.float32)

        frame_data = np.concatenate([pose, left, right], axis=0)  # (67, 3)
        raw.append(frame_data.flatten())

    cap.release()

    if len(raw) < 5:
        return None

    return np.array(raw, dtype=np.float32)


def preprocess_sequence(seq: np.ndarray, target=120) -> np.ndarray:
    """
    Full preprocessing pipeline matching inference.py v5 / data_processer.py:
      repair → normalize → clean → interpolate
    """
    from app.pipelines.inference import (
        repair_missing_hand_landmarks,
        normalize_landmarks,
        clean_sequence,
        interpolate_to_target_frames,
    )
    repaired     = repair_missing_hand_landmarks(seq, max_gap=2)
    normalized   = normalize_landmarks(repaired)
    cleaned      = clean_sequence(normalized)
    interpolated = interpolate_to_target_frames(cleaned, target)
    return interpolated


@torch.no_grad()
def predict_sequence(model, seq: np.ndarray, device) -> tuple:
    """Predict từ sequence (120, 201). Trả về (word_id, confidence, top5)."""
    x = torch.from_numpy(seq).unsqueeze(0).to(device)
    logits, _ = model(x)
    probs = F.softmax(logits, dim=-1)[0]
    top5_probs, top5_ids = probs.topk(5)
    pred_id   = top5_ids[0].item()
    pred_conf = top5_probs[0].item()
    top5 = [(top5_ids[i].item(), top5_probs[i].item()) for i in range(5)]
    return pred_id, pred_conf, top5


# ══════════════════════════════════════════════════════════════════════════════
# Load CSV và lọc video theo region
# ══════════════════════════════════════════════════════════════════════════════

def load_video_list(region: str, word_filter: str = None) -> list:
    """
    Load danh sách video từ label.csv.
    Lọc theo region code (B/N/T) và neutral (All).
    """
    csv_path = Path(DATASET_PATH) / 'Text' / 'label.csv'
    df = pd.read_csv(csv_path)

    region_code = REGION_CODE[region]

    # Lọc: video của vùng đó HOẶC neutral (không có B/N/T ở cuối)
    def get_region(filename):
        name = filename.replace('.mp4', '')
        if name.endswith('B'): return 'B'
        if name.endswith('N'): return 'N'
        if name.endswith('T'): return 'T'
        return 'All'

    df['region'] = df['VIDEO'].apply(get_region)
    df = df[df['region'].isin([region_code, 'All'])].copy()

    if word_filter:
        df = df[df['LABEL'] == word_filter]

    videos = []
    for _, row in df.iterrows():
        video_path = Path(DATASET_PATH) / 'Videos' / row['VIDEO']
        if video_path.exists():
            videos.append({
                'video'  : str(video_path),
                'label'  : row['LABEL'],
                'region' : row['region'],
                'filename': row['VIDEO'],
            })

    return videos


# ══════════════════════════════════════════════════════════════════════════════
# Main test
# ══════════════════════════════════════════════════════════════════════════════

def test_videos(videos: list, model, label_map: dict, id_to_word: dict,
                bg_id: int, device, holistic, verbose: bool = True):
    """
    Test model trên list videos.
    Trả về dict kết quả.
    """
    correct     = 0
    top5_correct= 0
    total       = 0
    not_in_map  = 0
    results     = []

    print(f"\n{'='*70}")
    print(f"{'Video':<30} {'Label':<15} {'Predicted':<15} {'Conf':>6} {'OK':>4}")
    print(f"{'='*70}")

    for item in videos:
        label    = item['label'].strip().replace(' ', '')
        true_id  = label_map.get(label)

        if true_id is None:
            not_in_map += 1
            continue

        # Extract sequence
        seq = extract_sequence_from_video(item['video'], holistic)
        if seq is None:
            print(f"  ⚠️  {item['filename']}: không extract được landmarks")
            continue

        seq_120 = preprocess_sequence(seq, target=120)

        # Predict
        pred_id, conf, top5 = predict_sequence(model, seq_120, device)

        pred_word = id_to_word.get(pred_id, f'id_{pred_id}')
        true_word = id_to_word.get(true_id, label)

        is_correct     = (pred_id == true_id)
        top5_ids_list  = [t[0] for t in top5]
        is_top5        = (true_id in top5_ids_list)

        if is_correct:
            correct += 1
        if is_top5:
            top5_correct += 1
        total += 1

        status = '✅' if is_correct else ('🔶' if is_top5 else '❌')

        if verbose:
            fn = item['filename'][:28]
            print(f"  {fn:<30} {label:<15} {pred_word:<15} {conf:>6.3f} {status}")

        results.append({
            'filename'    : item['filename'],
            'label'       : label,
            'region'      : item['region'],
            'true_id'     : true_id,
            'pred_id'     : pred_id,
            'pred_word'   : pred_word,
            'confidence'  : conf,
            'is_correct'  : is_correct,
            'is_top5'     : is_top5,
            'top5'        : [(id_to_word.get(i, f'id_{i}'), round(c, 4))
                             for i, c in top5],
        })

    print(f"{'='*70}")
    print(f"\n📊 KẾT QUẢ:")
    print(f"   Total tested     : {total}")
    print(f"   Not in label_map : {not_in_map}")
    print(f"   Top-1 Correct    : {correct}/{total} = {correct/total*100:.2f}%" if total else "   No results")
    print(f"   Top-5 Correct    : {top5_correct}/{total} = {top5_correct/total*100:.2f}%" if total else "")

    # Phân tích sai
    wrong = [r for r in results if not r['is_correct']]
    if wrong and verbose:
        print(f"\n❌ Các từ predict sai ({len(wrong)}):")
        for r in wrong[:10]:
            top5_str = ', '.join([f"{w}({c:.2f})" for w, c in r['top5'][:3]])
            print(f"   {r['label']:15} → {r['pred_word']:15} | Top3: {top5_str}")

    return {
        'total'        : total,
        'correct'      : correct,
        'top5_correct' : top5_correct,
        'accuracy'     : correct / total if total else 0,
        'top5_accuracy': top5_correct / total if total else 0,
        'results'      : results,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description='Test model v3 trên video MOET')
    parser.add_argument('--region',    type=str, required=True,
                        choices=['bac', 'nam', 'trung'])
    parser.add_argument('--word',      type=str, default=None,
                        help='Test 1 từ cụ thể (vd: "địa chỉ")')
    parser.add_argument('--n_samples', type=int, default=50,
                        help='Số từ test ngẫu nhiên (default: 50)')
    parser.add_argument('--all',       action='store_true',
                        help='Test toàn bộ video')
    parser.add_argument('--seed',      type=int, default=42)
    parser.add_argument('--save',      type=str, default=None,
                        help='Lưu kết quả ra JSON')
    args = parser.parse_args()

    import mediapipe as mp

    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"Device: {device}")

    # Load model
    model, label_map, id_to_word, bg_id = load_model(args.region, device)

    # Load video list
    videos = load_video_list(args.region, word_filter=args.word)
    print(f"\n📁 Videos tìm thấy: {len(videos)} (region={args.region})")

    if not videos:
        print("❌ Không tìm thấy video nào!")
        return

    # Sample nếu không test all
    if not args.all and args.word is None:
        random.seed(args.seed)
        n = min(args.n_samples, len(videos))
        videos = random.sample(videos, n)
        print(f"   Sampling {n} videos để test...")

    # Init MediaPipe
    print("\n⚙️  Initializing MediaPipe...")
    with mp.solutions.holistic.Holistic(
        static_image_mode        = False,
        model_complexity         = 2,
        smooth_landmarks         = True,
        min_detection_confidence = 0.5,
        min_tracking_confidence  = 0.5,
    ) as holistic:

        print(f"\n🧪 Testing {len(videos)} videos...\n")
        t_start = time.time()

        result = test_videos(
            videos, model, label_map, id_to_word,
            bg_id, device, holistic,
            verbose=True,
        )

        elapsed = time.time() - t_start
        print(f"\n⏱️  Thời gian: {elapsed:.1f}s ({elapsed/len(videos):.1f}s/video)")

    # Lưu kết quả
    if args.save:
        with open(args.save, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\n💾 Saved: {args.save}")

    # Summary cuối
    print(f"\n{'='*50}")
    print(f"🏆 FINAL RESULTS — {args.region.upper()}")
    print(f"{'='*50}")
    print(f"   Top-1 Accuracy: {result['accuracy']*100:.2f}%")
    print(f"   Top-5 Accuracy: {result['top5_accuracy']*100:.2f}%")
    print(f"{'='*50}")


if __name__ == '__main__':
    main()