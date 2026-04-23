import os
import sys
import json
import time
import random
import logging
import math
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict, Counter

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Constants
# ══════════════════════════════════════════════════════════════════════════════

N_UPPER_BODY_POSE  = 25
N_HAND_LANDMARKS   = 21
N_TOTAL_LANDMARKS  = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2   # 67
LANDMARKS_DIM      = N_TOTAL_LANDMARKS * 3                       # 201

TARGET_FRAMES           = 60
MIN_FRAMES_PER_VIDEO    = 5
RANDOM_SEED             = 42

# Quality thresholds
MAX_ZERO_FRAME_RATIO         = 0.30
MAX_BOTH_HANDS_MISSING_RATIO = 0.85
MAX_OUTLIER_FRAME_RATIO      = 0.25
OUTLIER_CLIP_THRESHOLD       = 5.0
MAX_SHORT_GAP_FRAMES         = 2
SMOOTHING_WINDOW             = 3

LEFT_SHOULDER_IDX  = 11
RIGHT_SHOULDER_IDX = 12

POSE_LM_LEFT_SHOULDER  = 11
POSE_LM_RIGHT_SHOULDER = 12
POSE_LM_LEFT_ELBOW     = 13
POSE_LM_RIGHT_ELBOW    = 14
POSE_LM_LEFT_WRIST     = 15
POSE_LM_RIGHT_WRIST    = 16


# ══════════════════════════════════════════════════════════════════════════════
# Preprocessing functions (match inference.py EXACTLY)
# ══════════════════════════════════════════════════════════════════════════════

def _fill_short_gaps_1d(values, missing_mask, max_gap):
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


def repair_missing_hand_landmarks(sequence, max_gap=MAX_SHORT_GAP_FRAMES):
    if len(sequence) < 3:
        return sequence
    repaired = sequence.copy()
    frames   = repaired.reshape(len(repaired), -1, 3)
    ls, le = N_UPPER_BODY_POSE, N_UPPER_BODY_POSE + N_HAND_LANDMARKS
    rs, re = le, le + N_HAND_LANDMARKS
    left_hand   = frames[:, ls:le, :]
    right_hand  = frames[:, rs:re, :]
    left_miss   = (left_hand  == 0).all(axis=2)
    right_miss  = (right_hand == 0).all(axis=2)
    for lm_idx in range(N_HAND_LANDMARKS):
        lm = left_miss[:, lm_idx]
        if lm.any() and not lm.all():
            for d in range(3):
                left_hand[:, lm_idx, d] = _fill_short_gaps_1d(left_hand[:, lm_idx, d], lm, max_gap)
        rm = right_miss[:, lm_idx]
        if rm.any() and not rm.all():
            for d in range(3):
                right_hand[:, lm_idx, d] = _fill_short_gaps_1d(right_hand[:, lm_idx, d], rm, max_gap)
    return frames.reshape(len(repaired), -1).astype(np.float32)


def normalize_landmarks(sequence):
    normalized = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)
        ls = frame[LEFT_SHOULDER_IDX, :3]
        rs = frame[RIGHT_SHOULDER_IDX, :3]
        center = (ls + rs) / 2.0
        sw = np.linalg.norm(ls - rs)
        if sw < 1e-6:
            sw = 1.0
        normalized.append(((frame - center) / sw).flatten())
    return np.array(normalized, dtype=np.float32)


def temporal_smooth(sequence, window_size=SMOOTHING_WINDOW):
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


def clean_sequence(sequence):
    cleaned = np.clip(sequence, -OUTLIER_CLIP_THRESHOLD, OUTLIER_CLIP_THRESHOLD)
    return temporal_smooth(cleaned, window_size=SMOOTHING_WINDOW).astype(np.float32)


def interpolate_to_target_frames(sequence, target_len=TARGET_FRAMES):
    from scipy.interpolate import interp1d
    if len(sequence) < 2:
        return np.zeros((target_len, sequence.shape[1]), dtype=np.float32)
    if len(sequence) == target_len:
        return sequence.astype(np.float32)
    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)
    f = interp1d(x_old, sequence, axis=0, kind='cubic')
    return f(x_new).astype(np.float32)


def compute_quality_metrics(sequence):
    if sequence.size == 0:
        return {k: 1.0 for k in [
            'zero_frame_ratio', 'outlier_frame_ratio',
            'both_hands_missing_ratio']}
    hs = N_UPPER_BODY_POSE * 3
    le = hs + N_HAND_LANDMARKS * 3
    re = le + N_HAND_LANDMARKS * 3
    left_miss  = (sequence[:, hs:le] == 0).all(axis=1)
    right_miss = (sequence[:, le:re] == 0).all(axis=1)
    return {
        'zero_frame_ratio':         float((sequence == 0).all(axis=1).mean()),
        'outlier_frame_ratio':      float((np.abs(sequence) > OUTLIER_CLIP_THRESHOLD).any(axis=1).mean()),
        'both_hands_missing_ratio': float((left_miss & right_miss).mean()),
    }


def is_quality_ok(metrics):
    if metrics['zero_frame_ratio'] > MAX_ZERO_FRAME_RATIO:
        return False
    if metrics['both_hands_missing_ratio'] > MAX_BOTH_HANDS_MISSING_RATIO:
        return False
    if metrics['outlier_frame_ratio'] > MAX_OUTLIER_FRAME_RATIO:
        return False
    return True


# ══════════════════════════════════════════════════════════════════════════════
# Online Augmentation (from augment_v2.py — IK solver included)
# ══════════════════════════════════════════════════════════════════════════════

def _normalize_xy_to_01(frame_3d):
    valid_xy_mask = np.any(frame_3d[:, :2] != 0, axis=1)
    if not np.any(valid_xy_mask):
        return frame_3d
    x_c = frame_3d[valid_xy_mask, 0]
    y_c = frame_3d[valid_xy_mask, 1]
    min_x, max_x = np.min(x_c), np.max(x_c)
    min_y, max_y = np.min(y_c), np.max(y_c)
    if (max_x - min_x) > 1e-7:
        frame_3d[valid_xy_mask, 0] = (x_c - min_x) / (max_x - min_x)
    elif x_c.size > 0:
        frame_3d[valid_xy_mask, 0] = 0.5
    if (max_y - min_y) > 1e-7:
        frame_3d[valid_xy_mask, 1] = (y_c - min_y) / (max_y - min_y)
    elif y_c.size > 0:
        frame_3d[valid_xy_mask, 1] = 0.5
    return frame_3d


def solve_2_link_ik_2d(p_shoulder, p_wrist_target, l_upper, l_fore,
                       orig_elbow=None, orig_wrist=None, prefer_bend=True):
    d  = np.linalg.norm(p_wrist_target - p_shoulder)
    l1 = max(1e-5, l_upper)
    l2 = max(1e-5, l_fore)
    if d > l1 + l2 - 1e-5:
        if d < 1e-9:
            return orig_elbow.copy() if orig_elbow is not None else p_shoulder + np.array([l1, 0.0])
        return p_shoulder + (p_wrist_target - p_shoulder) / d * l1
    if d < abs(l1 - l2) + 1e-5:
        if orig_elbow is not None:
            return orig_elbow.copy()
        if d < 1e-9:
            return p_shoulder + np.array([l1, 0.0])
        return p_shoulder + (p_wrist_target - p_shoulder) / d * l1
    if d < 1e-9:
        d = 1e-9
    a = (l1**2 - l2**2 + d**2) / (2 * d)
    h_sq = l1**2 - a**2
    if h_sq < -1e-9:
        return p_shoulder + (p_wrist_target - p_shoulder) / d * l1
    h = np.sqrt(max(0, h_sq))
    dx, dy = p_wrist_target[0] - p_shoulder[0], p_wrist_target[1] - p_shoulder[1]
    p2 = np.array([p_shoulder[0] + a * dx / d, p_shoulder[1] + a * dy / d])
    px, py = -dy / d, dx / d
    sol1 = np.array([p2[0] + h * px, p2[1] + h * py])
    sol2 = np.array([p2[0] - h * px, p2[1] - h * py])
    if not prefer_bend or orig_elbow is None or orig_wrist is None:
        if orig_elbow is not None:
            return sol1 if np.linalg.norm(sol1 - orig_elbow) <= np.linalg.norm(sol2 - orig_elbow) else sol2
        return sol1
    vec_sw = orig_wrist - p_shoulder
    if np.linalg.norm(vec_sw) < 1e-5:
        return sol1 if np.linalg.norm(sol1 - orig_elbow) <= np.linalg.norm(sol2 - orig_elbow) else sol2
    orig_side = vec_sw[0] * (orig_elbow[1] - p_shoulder[1]) - vec_sw[1] * (orig_elbow[0] - p_shoulder[0])
    if abs(orig_side) < 1e-3:
        return sol1 if np.linalg.norm(sol1 - orig_elbow) <= np.linalg.norm(sol2 - orig_elbow) else sol2
    s1 = dx * (sol1[1] - p_shoulder[1]) - dy * (sol1[0] - p_shoulder[0])
    s2 = dx * (sol2[1] - p_shoulder[1]) - dy * (sol2[0] - p_shoulder[0])
    if np.sign(s1) == np.sign(orig_side):
        return sol1
    if np.sign(s2) == np.sign(orig_side):
        return sol2
    return sol1 if np.linalg.norm(sol1 - orig_elbow) <= np.linalg.norm(sol2 - orig_elbow) else sol2


def aug_scale(seq, scale_range=(0.7, 1.26), normalize_to_01=True):
    """Scale keypoints around centroid.
    normalize_to_01=True (default): re-normalize xy to [0,1] after scaling so
    that large scale factors don't push keypoints outside the raw MediaPipe
    range and create distribution shift relative to non-augmented data.
    """
    factor = random.uniform(*scale_range)
    result = []
    for ff in seq:
        f = ff.reshape(-1, 3).copy()
        v = np.any(f != 0, axis=1)
        if not v.any():
            result.append(ff.copy()); continue
        cx, cy = np.median(f[v, 0]), np.median(f[v, 1])
        if abs(factor - 1.0) >= 1e-5:
            f[v, 0] = (f[v, 0] - cx) * factor + cx
            f[v, 1] = (f[v, 1] - cy) * factor + cy
        if normalize_to_01:
            f = _normalize_xy_to_01(f)
        out = f.flatten()
        result.append(ff.copy() if np.isnan(out).any() or np.isinf(out).any() else out)
    return np.array(result, dtype=np.float32)


def aug_rotate(seq, angle_range=(-15, 15)):
    a = math.radians(random.uniform(*angle_range))
    ca, sa = math.cos(a), math.sin(a)
    result = []
    for ff in seq:
        f = ff.reshape(-1, 3).copy()
        v = np.any(f != 0, axis=1)
        if not v.any():
            result.append(ff.copy()); continue
        cx, cy = np.median(f[v, 0]), np.median(f[v, 1])
        x, y = f[v, 0] - cx, f[v, 1] - cy
        f[v, 0] = x * ca - y * sa + cx
        f[v, 1] = x * sa + y * ca + cy
        result.append(f.flatten())
    return np.array(result, dtype=np.float32)


def aug_translate(seq, tx=(-0.05, 0.05), ty=(-0.05, 0.05)):
    dx, dy = random.uniform(*tx), random.uniform(*ty)
    result = []
    for ff in seq:
        f = ff.reshape(-1, 3).copy()
        v = np.any(f != 0, axis=1)
        f[v, 0] += dx  # No clip — clipping destroys data after mirror/scale
        f[v, 1] += dy
        result.append(f.flatten())
    return np.array(result, dtype=np.float32)


def aug_time_stretch(seq, speed_range=(0.8, 1.2)):
    s = random.uniform(*speed_range)
    if abs(s - 1.0) < 1e-5:
        return seq.copy()
    n = max(5, int(round(len(seq) / s)))
    idx = np.clip(np.round(np.linspace(0, len(seq)-1, n)).astype(int), 0, len(seq)-1)
    return seq[idx].copy()


def aug_mirror(seq):
    """Mirror keypoints horizontally around x=0.5 (MediaPipe raw range [0,1]).

    Bug fixed: 'm[valid, 0]' is incorrect boolean-array indexing on a 3D tensor
    (shape T×N×3). It would select individual elements rather than landmark
    columns, producing wrong results. The correct approach is to flip the entire
    x-column and then zero-out x for landmarks that were already zero.
    """
    m = seq.copy().reshape(len(seq), -1, 3)   # (T, N, 3)
    # Build per-landmark validity mask: True where landmark is non-zero
    valid_lm = np.any(m != 0, axis=2)          # (T, N)  bool
    # Mirror x around 0.5 for ALL landmarks first, then restore zeros
    m[:, :, 0] = 1.0 - m[:, :, 0]
    m[~valid_lm, 0] = 0.0   # restore zero for truly missing landmarks
    # Also flip z sign for valid landmarks (depth mirrors with x in front-facing)
    # NOTE: leave z untouched — MediaPipe z is relative depth, not lateral.
    # Swap left/right hands
    ls, le = N_UPPER_BODY_POSE, N_UPPER_BODY_POSE + N_HAND_LANDMARKS
    rs, re = le, le + N_HAND_LANDMARKS
    lc, rc = m[:, ls:le, :].copy(), m[:, rs:re, :].copy()
    m[:, ls:le, :], m[:, rs:re, :] = rc, lc
    # Swap left/right pose landmarks (shoulder, elbow, wrist pairs)
    for l_idx, r_idx in [(11, 12), (13, 14), (15, 16), (17, 18), (19, 20), (21, 22), (23, 24)]:
        if l_idx < N_UPPER_BODY_POSE and r_idx < N_UPPER_BODY_POSE:
            m[:, [l_idx, r_idx], :] = m[:, [r_idx, l_idx], :]
    return m.reshape(len(seq), -1).astype(np.float32)


def aug_noise(seq, std=0.008):
    return (seq + np.random.normal(0, std, seq.shape)).astype(np.float32)


def aug_dropout(seq, prob=0.04):
    a = seq.copy().reshape(len(seq), -1, 3)
    mask = np.random.random((len(a), N_TOTAL_LANDMARKS - N_UPPER_BODY_POSE)) < prob
    a[:, N_UPPER_BODY_POSE:, :][mask] = 0.0
    return a.reshape(len(seq), -1).astype(np.float32)


def aug_inter_hand_ik(seq, dx_range=(-0.1, 0.1), dy_range=(-0.03, 0.03)):
    tdx = random.uniform(*dx_range)
    tdy = random.uniform(*dy_range)
    if abs(tdx) < 1e-5 and abs(tdy) < 1e-5:
        return seq.copy()
    result = []
    for ff in seq:
        f = ff.reshape(-1, 3).copy()
        sl, el, wl = f[POSE_LM_LEFT_SHOULDER,:2].copy(), f[POSE_LM_LEFT_ELBOW,:2].copy(), f[POSE_LM_LEFT_WRIST,:2].copy()
        sr, er, wr = f[POSE_LM_RIGHT_SHOULDER,:2].copy(), f[POSE_LM_RIGHT_ELBOW,:2].copy(), f[POSE_LM_RIGHT_WRIST,:2].copy()
        lv = np.all(sl!=0) and np.all(el!=0) and np.all(wl!=0)
        rv = np.all(sr!=0) and np.all(er!=0) and np.all(wr!=0)
        if np.all(wl[:2]!=0) and np.all(wr[:2]!=0):
            mid = (wl[0]+wr[0])/2
            cd = max(wl[0],wr[0]) - min(wl[0],wr[0])
            td = max(0.01, cd + tdx)
            if wl[0] <= wr[0]:
                wlt, wrt = mid-td/2, mid+td/2
            else:
                wrt, wlt = mid-td/2, mid+td/2
        else:
            wlt, wrt = wl[0], wr[0]
        aug = f.copy()
        if lv:
            lu, lf_ = np.linalg.norm(el-sl), np.linalg.norm(wl-el)
            wt = np.array([wlt, wl[1]])
            en = solve_2_link_ik_2d(sl, wt, lu, lf_, el, wl)
            if en is not None:
                dx_, dy_ = wt[0]-wl[0], wt[1]-wl[1]
                aug[POSE_LM_LEFT_ELBOW,:2], aug[POSE_LM_LEFT_WRIST,:2] = en, wt
                hs, he = N_UPPER_BODY_POSE, N_UPPER_BODY_POSE+N_HAND_LANDMARKS
                hv = np.any(aug[hs:he,:2]!=0, axis=1)
                if np.any(hv):
                    aug[hs:he][hv, 0] += dx_
                    aug[hs:he][hv, 1] += dy_
        if rv:
            lu, lf_ = np.linalg.norm(er-sr), np.linalg.norm(wr-er)
            wt = np.array([wrt, wr[1]])
            en = solve_2_link_ik_2d(sr, wt, lu, lf_, er, wr)
            if en is not None:
                dx_, dy_ = wt[0]-wr[0], wt[1]-wr[1]
                aug[POSE_LM_RIGHT_ELBOW,:2], aug[POSE_LM_RIGHT_WRIST,:2] = en, wt
                hs, he = N_UPPER_BODY_POSE+N_HAND_LANDMARKS, N_TOTAL_LANDMARKS
                hv = np.any(aug[hs:he,:2]!=0, axis=1)
                if np.any(hv):
                    aug[hs:he][hv, 0] += dx_
                    aug[hs:he][hv, 1] += dy_
        if abs(tdy) > 1e-5:
            for idx in range(N_UPPER_BODY_POSE, N_TOTAL_LANDMARKS):
                is_l = N_UPPER_BODY_POSE <= idx < N_UPPER_BODY_POSE+N_HAND_LANDMARKS
                is_r = N_UPPER_BODY_POSE+N_HAND_LANDMARKS <= idx < N_TOTAL_LANDMARKS
                if ((is_l and lv) or (is_r and rv)) and np.any(aug[idx,:2]!=0):
                    aug[idx, 1] += tdy
            if lv:
                for i in [POSE_LM_LEFT_ELBOW, POSE_LM_LEFT_WRIST]:
                    if np.any(aug[i,:2]!=0): aug[i,1] += tdy
            if rv:
                for i in [POSE_LM_RIGHT_ELBOW, POSE_LM_RIGHT_WRIST]:
                    if np.any(aug[i,:2]!=0): aug[i,1] += tdy
        out = aug.flatten()
        result.append(ff.copy() if np.isnan(out).any() or np.isinf(out).any() else out)
    return np.array(result, dtype=np.float32)


ONLINE_AUG_FUNCTIONS = [
    aug_scale, aug_rotate, aug_translate, aug_time_stretch,
    aug_mirror, aug_noise, aug_dropout, aug_inter_hand_ik,
]


def apply_online_augmentation(raw_sequence, max_augs=3):
    """
    Apply random augmentation combination to a RAW sequence.
    Then apply full preprocessing: normalize → clean → interpolate.

    This is called DURING training, not pre-saved.
    """
    seq = raw_sequence.copy()
    n_augs = random.randint(1, min(max_augs, len(ONLINE_AUG_FUNCTIONS)))
    selected = random.sample(ONLINE_AUG_FUNCTIONS, n_augs)
    random.shuffle(selected)

    for fn in selected:
        try:
            seq = fn(seq)
            if seq is None or len(seq) < 3:
                return None
            if np.isnan(seq).any() or np.isinf(seq).any():
                return None
        except Exception:
            return None

    if seq is None or len(seq) < 3:
        return None
    return seq


# ══════════════════════════════════════════════════════════════════════════════
# Video Processing (extract keypoints only, NO augmentation)
# ══════════════════════════════════════════════════════════════════════════════

def extract_keypoints_from_video(video_path, holistic):
    import cv2
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    raw = []
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = holistic.process(rgb)
        rgb.flags.writeable = True

        pose_kps       = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
        left_hand_kps  = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)
        right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)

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

        raw.append(np.concatenate([pose_kps, left_hand_kps, right_hand_kps]).flatten().astype(np.float32))

    cap.release()
    if len(raw) == 0:
        return None
    return np.array(raw, dtype=np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# Label helpers
# ══════════════════════════════════════════════════════════════════════════════

def normalize_text(text):
    return text.strip().replace(" ", "")

def parse_region(filename):
    name = filename.replace('.mp4', '').replace('.avi', '')
    if name.endswith('B'): return 'B'
    elif name.endswith('N'): return 'N'
    elif name.endswith('T'): return 'T'
    else: return 'All'

def create_combined_label(word, region):
    m = {'B': 'Bac', 'N': 'Nam', 'T': 'Trung', 'All': 'All'}
    return f"{normalize_text(word)}_{m.get(region, 'All')}"

def strip_region_suffix(combined):
    for s in ('_All', '_Bac', '_Nam', '_Trung'):
        if combined.endswith(s):
            return combined[:-len(s)]
    return combined


# ══════════════════════════════════════════════════════════════════════════════
# Model (MUST match inference.py)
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
# Dataset with ONLINE augmentation
# ══════════════════════════════════════════════════════════════════════════════

class VSLOnlineAugDataset(Dataset):
    """
    Dataset that applies augmentation ON-THE-FLY during training.

    IMPORTANT DATA FLOW:
      - When augmenting: load _raw.npy (repaired only) → augment → normalize → clean → interpolate
      - When NOT augmenting: load _orig.npy (already preprocessed) → return directly

    This avoids DOUBLE NORMALIZATION which severely corrupts the data distribution.

    Oversample factor = N means each original sample appears N times per epoch,
    each time with a DIFFERENT random augmentation. This gives ~N×epochs unique
    augmented versions total (equivalent to N×epochs pre-saved augmentations).
    """

    def __init__(self, samples, data_path, label_map, bg_class_id,
                 augment=True, aug_prob=0.90, max_augs=3, oversample=8):
        self.data_path    = Path(data_path)
        self.label_map    = label_map
        self.bg_class_id  = bg_class_id
        self.augment      = augment
        self.aug_prob     = aug_prob
        self.max_augs     = max_augs
        self.oversample   = oversample if augment else 1

        # Validate paths — need both raw_path AND sequence_path
        valid = []
        for s in samples:
            orig_p = self.data_path / s['sequence_path']
            raw_p  = self.data_path / s.get('raw_path', s['sequence_path'])
            if orig_p.exists() or raw_p.exists():
                valid.append(s)
        if len(valid) < len(samples):
            logger.warning(f"⚠️ {len(samples)-len(valid)} missing sequences")
        self.samples = valid
        logger.info(f"  VSLOnlineAugDataset: {len(self.samples)} samples × {self.oversample} oversample = {len(self)} effective")

    def __len__(self):
        return len(self.samples) * self.oversample

    def __getitem__(self, idx):
        real_idx = idx % len(self.samples)
        sample = self.samples[real_idx]

        should_augment = self.augment and random.random() < self.aug_prob

        if should_augment:
            # ── AUGMENT PATH: load RAW data → augment → preprocess ──
            raw_path = self.data_path / sample.get('raw_path', sample['sequence_path'])
            try:
                raw_seq = np.load(raw_path).astype(np.float32)
            except Exception:
                raw_seq = np.zeros((30, LANDMARKS_DIM), dtype=np.float32)

            aug_seq = apply_online_augmentation(raw_seq, self.max_augs)
            if aug_seq is not None:
                raw_seq = aug_seq

            # Preprocess: normalize → clean → interpolate (ONCE)
            try:
                normalized   = normalize_landmarks(raw_seq)
                cleaned      = clean_sequence(normalized)
                interpolated = interpolate_to_target_frames(cleaned, TARGET_FRAMES)
            except Exception:
                interpolated = np.zeros((TARGET_FRAMES, LANDMARKS_DIM), dtype=np.float32)
        else:
            # ── CLEAN PATH: load pre-processed data directly (NO re-processing) ──
            orig_path = self.data_path / sample['sequence_path']
            try:
                interpolated = np.load(orig_path).astype(np.float32)
            except Exception:
                interpolated = np.zeros((TARGET_FRAMES, LANDMARKS_DIM), dtype=np.float32)

        label = sample.get('label_id_regional')
        if label is None:
            word  = sample.get('word_normalized', '')
            label = self.label_map.get(word, self.bg_class_id)

        return (torch.from_numpy(interpolated),
                torch.tensor(label, dtype=torch.long))


class VSLEvalDataset(Dataset):
    """Eval/test dataset — NO augmentation, loads pre-processed .npy."""

    def __init__(self, samples, data_path, label_map, bg_class_id):
        self.data_path   = Path(data_path)
        self.label_map   = label_map
        self.bg_class_id = bg_class_id
        valid = []
        for s in samples:
            if (self.data_path / s['sequence_path']).exists():
                valid.append(s)
        self.samples = valid

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        sample = self.samples[idx]
        try:
            seq = np.load(self.data_path / sample['sequence_path']).astype(np.float32)
        except Exception:
            seq = np.zeros((TARGET_FRAMES, LANDMARKS_DIM), dtype=np.float32)

        # For eval: data was pre-processed (normalized+cleaned+interpolated) during processing
        label = sample.get('label_id_regional')
        if label is None:
            word  = sample.get('word_normalized', '')
            label = self.label_map.get(word, self.bg_class_id)

        return (torch.from_numpy(seq),
                torch.tensor(label, dtype=torch.long))


# ══════════════════════════════════════════════════════════════════════════════
# Loss + Metrics
# ══════════════════════════════════════════════════════════════════════════════

class LabelSmoothingCE(nn.Module):
    def __init__(self, smoothing=0.1):
        super().__init__()
        self.smoothing = smoothing

    def forward(self, logits, targets):
        nc = logits.size(-1)
        lp = F.log_softmax(logits, dim=-1)
        with torch.no_grad():
            st = torch.full_like(lp, self.smoothing / (nc - 1))
            st.scatter_(1, targets.unsqueeze(1), 1.0 - self.smoothing)
        return -(st * lp).sum(dim=-1).mean()


def compute_metrics(preds, labels, nc):
    preds, labels = np.array(preds), np.array(labels)
    acc = float((preds == labels).mean()) if len(labels) > 0 else 0.0
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    for p, l in zip(preds, labels):
        if p == l: tp[l] += 1
        else: fp[p] += 1; fn[l] += 1
    
    f1s, sups = {}, {}
    present_classes = set(labels).union(set(preds))
    for c in present_classes:
        pr = tp[c]/(tp[c]+fp[c]) if tp[c]+fp[c] > 0 else 0
        rc = tp[c]/(tp[c]+fn[c]) if tp[c]+fn[c] > 0 else 0
        f1s[c] = 2*pr*rc/(pr+rc) if pr+rc > 0 else 0
        sups[c] = int((labels == c).sum())
    
    ts = sum(sups.values())
    f1_macro = float(np.mean(list(f1s.values()))) if present_classes else 0.0
    f1_weighted = float(sum(f1s[c]*sups[c] for c in present_classes)/ts) if ts > 0 else 0.0
    
    return {
        'accuracy': acc,
        'f1_macro': f1_macro,
        'f1_weighted': f1_weighted,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Step 1: Process Videos (save ONLY originals + RAW repaired for augmentation)
# ══════════════════════════════════════════════════════════════════════════════

import multiprocessing as mp_lib

_worker_holistic = None

def _init_worker():
    global _worker_holistic
    import mediapipe as mp
    _worker_holistic = mp.solutions.holistic.Holistic(
        static_image_mode=False, model_complexity=2,
        smooth_landmarks=True,
        min_detection_confidence=0.5, min_tracking_confidence=0.5,
    )

def _process_video_task(args):
    (video_name, label_text, region, combined_label, word_clean, 
     label_id, videos_dir_str, seq_dir_str, output_path_str) = args
    
    global _worker_holistic
    if _worker_holistic is None:
        return {'status': 'failed'}
        
    videos_dir = Path(videos_dir_str)
    seq_dir = Path(seq_dir_str)
    output_path = Path(output_path_str)
    
    video_path = videos_dir / video_name
    if not video_path.exists():
        return {'status': 'failed'}
        
    # extract_keypoints_from_video uses global functions
    raw_seq = extract_keypoints_from_video(str(video_path), _worker_holistic)
    if raw_seq is None or len(raw_seq) < MIN_FRAMES_PER_VIDEO:
        return {'status': 'failed'}
        
    # Repair + quality check
    repaired = repair_missing_hand_landmarks(raw_seq)
    metrics  = compute_quality_metrics(repaired)
    if not is_quality_ok(metrics):
        return {'status': 'rejected'}
        
    stem = video_name.replace('.mp4', '').replace('.avi', '')
    save_dir = seq_dir / str(label_id)
    
    raw_path = save_dir / f'{stem}_raw.npy'
    np.save(raw_path, repaired)
    
    try:
        normalized = normalize_landmarks(repaired)
        cleaned    = clean_sequence(normalized)
        seq_120    = interpolate_to_target_frames(cleaned, TARGET_FRAMES)
        orig_path  = save_dir / f'{stem}_orig.npy'
        np.save(orig_path, seq_120)
    except Exception as e:
        return {'status': 'failed'}
        
    meta = {
        'video_id':       stem,
        'word':           label_text,
        'word_clean':     word_clean,
        'region':         region,
        'combined_label': combined_label,
        'label_id':       label_id,
        'sequence_path':  str(orig_path.relative_to(output_path)),
        'raw_path':       str(raw_path.relative_to(output_path)),
        'shape':          list(seq_120.shape),
        'is_augmented':   False,
        'original_frames': len(raw_seq),
    }
    return {'status': 'accepted', 'meta': meta}

def process_dataset(dataset_path, output_path, region_filter=None):
    import pandas as pd
    from tqdm import tqdm

    dataset_path = Path(dataset_path)
    output_path  = Path(output_path)
    videos_dir   = dataset_path / 'Videos'
    csv_path     = dataset_path / 'Text' / 'label.csv'
    seq_dir      = output_path / 'sequences'
    seq_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(csv_path)
    logger.info(f"📋 Loaded {len(df)} rows")

    df['region']         = df['VIDEO'].apply(parse_region)
    df['combined_label'] = df.apply(lambda r: create_combined_label(r['LABEL'], r['region']), axis=1)
    df['word_clean']     = df['LABEL'].apply(normalize_text)

    # Filter region if specified (skip for 'all')
    if region_filter and region_filter != 'all':
        codes = {'bac': ['All', 'B'], 'nam': ['All', 'N'], 'trung': ['All', 'T']}
        keep = codes.get(region_filter, ['All', 'B', 'N', 'T'])
        df = df[df['region'].isin(keep)].reset_index(drop=True)
        logger.info(f"🔍 Region filter '{region_filter}': {len(df)} videos")
    else:
        logger.info(f"🔍 No region filter: using ALL {len(df)} videos")

    # Label map
    unique_labels = sorted(df['combined_label'].unique())
    label_map_all = {l: i for i, l in enumerate(unique_labels)}

    with open(output_path / 'label_map_all.json', 'w', encoding='utf-8') as f:
        json.dump(label_map_all, f, ensure_ascii=False, indent=2)

    for lid in label_map_all.values():
        (seq_dir / str(lid)).mkdir(exist_ok=True)

    metadata = []
    stats = {'total': len(df), 'accepted': 0, 'rejected': 0, 'failed': 0}

    tasks = []
    for row in df.itertuples(index=False):
        video_name     = row.VIDEO
        label_text     = row.LABEL
        region         = row.region
        combined_label = row.combined_label
        word_clean     = row.word_clean
        label_id       = label_map_all[combined_label]
        tasks.append((
            video_name, label_text, region, combined_label, word_clean,
            label_id, str(videos_dir), str(seq_dir), str(output_path)
        ))

    num_workers = max(1, mp_lib.cpu_count() - 1)
    logger.info(f"🚀 Starting multiprocessing with {num_workers} workers...")
    
    with mp_lib.Pool(processes=num_workers, initializer=_init_worker) as pool:
        for res in tqdm(pool.imap_unordered(_process_video_task, tasks), total=len(tasks), desc='Processing'):
            status = res['status']
            if status == 'accepted':
                stats['accepted'] += 1
                metadata.append(res['meta'])
            elif status == 'rejected':
                stats['rejected'] += 1
            else:
                stats['failed'] += 1

    # Save metadata
    with open(output_path / 'metadata_all.json', 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    with open(output_path / 'statistics.json', 'w', encoding='utf-8') as f:
        json.dump(stats, f, indent=2)

    logger.info(f"✅ Processing done: {stats['accepted']} accepted, "
                f"{stats['rejected']} rejected, {stats['failed']} failed")
    logger.info(f"   Total original samples: {len(metadata)}")
    return metadata


# ══════════════════════════════════════════════════════════════════════════════
# Step 2: Regional Split
# ══════════════════════════════════════════════════════════════════════════════

def create_regional_split(output_path, region='nam',
                          train_r=0.70, val_r=0.15, test_r=0.15):
    """Create train/val/test split for a specific region (or 'all')."""
    from sklearn.model_selection import train_test_split

    output_path = Path(output_path)
    with open(output_path / 'metadata_all.json', encoding='utf-8') as f:
        all_meta = json.load(f)

    if region == 'all':
        # Use ALL videos, merge labels by word (ignore region suffix)
        combined = []
        for m in all_meta:
            mc = m.copy()
            mc['word_normalized'] = strip_region_suffix(m['combined_label'])
            combined.append(mc)
    else:
        region_codes = {'bac': 'B', 'nam': 'N', 'trung': 'T'}
        code = region_codes[region]
        neutral  = [m for m in all_meta if m['region'] == 'All']
        regional = [m for m in all_meta if m['region'] == code]
        combined = []
        for m in neutral + regional:
            mc = m.copy()
            mc['word_normalized'] = strip_region_suffix(m['combined_label'])
            combined.append(mc)

    # Label map
    unique_words = sorted(set(m['word_normalized'] for m in combined))
    if 'background' not in unique_words:
        unique_words.append('background')
    label_map = {w: i for i, w in enumerate(unique_words)}
    bg_id = label_map['background']

    for m in combined:
        m['label_id_regional'] = label_map.get(m['word_normalized'], bg_id)

    with open(output_path / f'label_map_{region}.json', 'w', encoding='utf-8') as f:
        json.dump(label_map, f, ensure_ascii=False, indent=2)

    # Split by video_id (no leakage)
    word_to_vids = defaultdict(lambda: defaultdict(list))
    for m in combined:
        word_to_vids[m['word_normalized']][m['video_id']].append(m)

    multi, single = {}, {}
    for w, vd in word_to_vids.items():
        (multi if len(vd) >= 2 else single)[w] = vd

    split = {'train': [], 'val': [], 'test': []}

    if multi:
        mv2w = {}
        for w, vd in multi.items():
            for v in vd: mv2w[v] = w
        ids = list(mv2w.keys())
        words = [mv2w[v] for v in ids]
        try:
            tr_ids, tmp_ids, _, tmp_w = train_test_split(
                ids, words, test_size=val_r+test_r, stratify=words, random_state=RANDOM_SEED)
            vt_size = test_r / (val_r + test_r)
            val_ids, test_ids = train_test_split(
                tmp_ids, test_size=vt_size, stratify=tmp_w, random_state=RANDOM_SEED)
        except ValueError:
            tr_ids, tmp_ids = train_test_split(ids, test_size=0.30, random_state=RANDOM_SEED)
            val_ids, test_ids = train_test_split(tmp_ids, test_size=0.50, random_state=RANDOM_SEED)

        tr_s, val_s, te_s = set(tr_ids), set(val_ids), set(test_ids)
        for w, vd in multi.items():
            for v, samples in vd.items():
                if v in tr_s: split['train'].extend(samples)
                elif v in val_s: split['val'].extend(samples)
                elif v in te_s: split['test'].extend(samples)

    # Single-video words: chia 50% vào val+test thay vì 100% vào train
    # FIX: trước đây toàn bộ single-video → train → val/test < 6 samples → F1=0 → không save ckpt
    single_items = []
    for w, vd in single.items():
        for v, samples in vd.items():
            single_items.append(samples)
    rng = random.Random(RANDOM_SEED)
    rng.shuffle(single_items)
    for i, samples in enumerate(single_items):
        if i % 4 < 2:          # 50% → train
            split['train'].extend(samples)
        elif i % 4 == 2:       # 25% → val
            split['val'].extend(samples)
        else:                  # 25% → test
            split['test'].extend(samples)

    # Safety net: nếu val/test vẫn < MIN_VAL_SAMPLES → donate từ train
    MIN_VAL_SAMPLES = 200
    for target in ('val', 'test'):
        deficit = MIN_VAL_SAMPLES - len(split[target])
        if deficit > 0 and len(split['train']) > MIN_VAL_SAMPLES * 2:
            donated = split['train'][:deficit]
            split['train'] = split['train'][deficit:]
            split[target].extend(donated)
            logger.warning(f"  ⚠️  {target} quá ít → donated {deficit} samples từ train")

    # Save splits
    for sn, samples in split.items():
        out = output_path / f'metadata_{sn}_{region}.json'
        with open(out, 'w', encoding='utf-8') as f:
            json.dump({
                'region': region,
                'label_map': label_map,
                'background_class_id': bg_id,
                'statistics': {
                    'total': len(samples),
                    'classes': len(label_map),
                },
                'samples': samples,
            }, f, ensure_ascii=False, indent=2)
        logger.info(f"  {sn}: {len(samples)} samples")

    logger.info(f"✅ Split done: {sum(len(v) for v in split.values())} total")
    return label_map, bg_id


# ══════════════════════════════════════════════════════════════════════════════
# Step 3: Train
# ══════════════════════════════════════════════════════════════════════════════

def train_model(output_path, region='nam', num_epochs=80, batch_size=64, lr=3e-4):
    output_path = Path(output_path)

    # Load split data
    label_map_path = output_path / f'label_map_{region}.json'
    with open(label_map_path, encoding='utf-8') as f:
        label_map = json.load(f)

    num_classes = len(label_map)
    bg_id = label_map.get('background', num_classes - 1)

    splits = {}
    for sn in ('train', 'val', 'test'):
        with open(output_path / f'metadata_{sn}_{region}.json', encoding='utf-8') as f:
            splits[sn] = json.load(f)['samples']

    logger.info(f"\n{'='*60}")
    logger.info(f"Training: {region.upper()}")
    logger.info(f"Classes: {num_classes} | BG: {bg_id}")
    logger.info(f"Train: {len(splits['train'])} | Val: {len(splits['val'])} | Test: {len(splits['test'])}")
    logger.info(f"{'='*60}")

    # Datasets: training uses ONLINE augmentation on RAW data
    # aug_prob=0.75 and oversample=5 strike a better balance:
    #   - Enough variety to prevent overfitting without drowning the signal in
    #     augmented noise.
    #   - max_augs=2 keeps each augmented sample closer to the real distribution.
    train_ds = VSLOnlineAugDataset(
        splits['train'], str(output_path), label_map, bg_id,
        augment=True, aug_prob=0.75, max_augs=2, oversample=5)
    val_ds   = VSLEvalDataset(splits['val'],  str(output_path), label_map, bg_id)
    test_ds  = VSLEvalDataset(splits['test'], str(output_path), label_map, bg_id)

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True,
                              num_workers=2, pin_memory=True, drop_last=True)
    val_loader   = DataLoader(val_ds,   batch_size=batch_size*2, shuffle=False,
                              num_workers=2, pin_memory=True)
    test_loader  = DataLoader(test_ds,  batch_size=batch_size*2, shuffle=False,
                              num_workers=2, pin_memory=True)

    # Model
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model = VSLBiLSTM(input_dim=201, hidden_dim=256, num_layers=3,
                      num_classes=num_classes, dropout=0.3, attention_dim=128).to(device)

    if torch.cuda.device_count() > 1:
        model = nn.DataParallel(model)

    optimizer = AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = CosineAnnealingLR(optimizer, T_max=num_epochs, eta_min=1e-6)
    criterion = LabelSmoothingCE(smoothing=0.1)

    # Training loop
    best_score, best_epoch = 0.0, 0
    ckpt_path = output_path / f'vsl_bilstm_{region}_best.pth'

    for epoch in range(1, num_epochs + 1):
        # Train
        model.train()
        total_loss = 0
        all_p, all_l = [], []
        for seqs, labels in train_loader:
            seqs, labels = seqs.to(device), labels.to(device)
            optimizer.zero_grad()
            logits, _ = model(seqs)
            loss = criterion(logits, labels)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total_loss += loss.item()
            all_p.extend(logits.argmax(-1).cpu().tolist())
            all_l.extend(labels.cpu().tolist())
        scheduler.step()

        tr_m = compute_metrics(all_p, all_l, num_classes)
        tr_m['loss'] = total_loss / len(train_loader)

        # Validate
        model.eval()
        vl, vp, vlb = 0, [], []
        with torch.no_grad():
            for seqs, labels in val_loader:
                seqs, labels = seqs.to(device), labels.to(device)
                logits, _ = model(seqs)
                vl += criterion(logits, labels).item()
                vp.extend(logits.argmax(-1).cpu().tolist())
                vlb.extend(labels.cpu().tolist())
        val_m = compute_metrics(vp, vlb, num_classes)
        val_m['loss'] = vl / max(1, len(val_loader))

        logger.info(f"E{epoch:3d}/{num_epochs} | "
                    f"TrL {tr_m['loss']:.4f} TrA {tr_m['accuracy']:.4f} | "
                    f"VL {val_m['loss']:.4f} VF1 {val_m['f1_macro']:.4f} VA {val_m['accuracy']:.4f} | "
                    f"LR {scheduler.get_last_lr()[0]:.2e}")

        if val_m['accuracy'] >= best_score:
            best_score, best_epoch = val_m['accuracy'], epoch
            ms = (model.module.state_dict() if isinstance(model, nn.DataParallel)
                  else model.state_dict())
            # IMPORTANT — region consistency:
            # The checkpoint embeds `label_map` and `region` so that inference.py
            # can verify it loaded the correct model. Always load the model whose
            # `region` field matches the inference config (e.g. 'all' model must
            # be used when inference config is also 'all'). Mismatching regions
            # causes class-ID confusion and silent wrong predictions.
            torch.save({
                'epoch': epoch, 'model_state': ms,
                'val_f1': val_m['f1_macro'], 'val_accuracy': best_score,
                'region': region, 'label_map': label_map,
                'background_class_id': bg_id,
                'config': {
                    'input_dim': 201, 'hidden_dim': 256, 'num_layers': 3,
                    'num_classes': num_classes, 'dropout': 0.3, 'attention_dim': 128,
                },
            }, ckpt_path)
            logger.info(f"  ✅ Best checkpoint (Accuracy={best_score:.4f})")

        # Early stopping
        if epoch - best_epoch >= 30:
            logger.info(f"⏹ Early stopping at epoch {epoch}")
            break

    # Test
    logger.info(f"\n🔍 Testing with best model (epoch {best_epoch})...")
    ckpt = torch.load(ckpt_path, map_location=device)
    test_model = VSLBiLSTM(input_dim=201, hidden_dim=256, num_layers=3,
                           num_classes=num_classes, dropout=0.3, attention_dim=128).to(device)
    test_model.load_state_dict(ckpt['model_state'])
    test_model.eval()

    tp, tl = [], []
    with torch.no_grad():
        for seqs, labels in test_loader:
            seqs, labels = seqs.to(device), labels.to(device)
            logits, _ = test_model(seqs)
            tp.extend(logits.argmax(-1).cpu().tolist())
            tl.extend(labels.cpu().tolist())
    test_m = compute_metrics(tp, tl, num_classes)

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST RESULTS ({region.upper()}):")
    logger.info(f"  Accuracy  : {test_m['accuracy']*100:.2f}%")
    logger.info(f"  F1 Macro  : {test_m['f1_macro']:.4f}")
    logger.info(f"  F1 Weight : {test_m['f1_weighted']:.4f}")
    logger.info(f"{'='*60}")
    logger.info(f"📦 Model saved: {ckpt_path}")

    return test_m


# ══════════════════════════════════════════════════════════════════════════════
# Main: Run full pipeline
# ══════════════════════════════════════════════════════════════════════════════

import argparse

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  NOTEBOOK MODE: Sửa NOTEBOOK_CONFIG bên dưới rồi chạy cell                ║
# ║  CLI MODE:      !python kaggle_train.py --region nam --epochs 80           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

NOTEBOOK_CONFIG = {
    'region':        'all',          
    'epochs':        80,
    'batch_size':    64,
    'lr':            3e-4,
    'hf_repo':       'Lakeserl/SignConnect',
    'dataset_path':  '/kaggle/input/datasets/aresusayhi/vsl-vietnamese-sign-languages',
    'output_path':   'data/Dataset_Processed_v3',
    'skip_download': True,
    'skip_process':  False,
    'skip_split':    False,
}


def _is_notebook():
    try:
        from IPython import get_ipython
        ipy = get_ipython()
        return ipy is not None and ipy.__class__.__name__ in ('ZMQInteractiveShell', 'Shell')
    except Exception:
        return False


def _get_config():
    if _is_notebook():
        logger.info("📓 Detected notebook — using NOTEBOOK_CONFIG")
        class Args: pass
        args = Args()
        for k, v in NOTEBOOK_CONFIG.items():
            setattr(args, k, v)
        return args

    parser = argparse.ArgumentParser(description='VSL Training Pipeline')
    parser.add_argument('--region',        type=str, default='all',
                        choices=['all', 'bac', 'nam', 'trung'])
    parser.add_argument('--epochs',        type=int, default=80)
    parser.add_argument('--batch-size',    type=int, default=64, dest='batch_size')
    parser.add_argument('--lr',            type=float, default=3e-4)
    parser.add_argument('--hf-repo',       type=str, default='Lakeserl/SignConnect', dest='hf_repo')
    parser.add_argument('--dataset-path',  type=str, default='data/Dataset', dest='dataset_path')
    parser.add_argument('--output-path',   type=str, default='data/Dataset_Processed_v3', dest='output_path')
    parser.add_argument('--skip-download', action='store_true', dest='skip_download')
    parser.add_argument('--skip-process',  action='store_true', dest='skip_process')
    parser.add_argument('--skip-split',    action='store_true', dest='skip_split')
    return parser.parse_args()


def main():
    args = _get_config()

    random.seed(RANDOM_SEED)
    np.random.seed(RANDOM_SEED)

    logger.info("🚀 VSL Kaggle Pipeline")
    logger.info(f"   Region: {args.region}")
    logger.info(f"   Epochs: {args.epochs} | Batch: {args.batch_size} | LR: {args.lr}")
    logger.info(f"   Target frames: {TARGET_FRAMES} | Interpolation: cubic")

    if not args.skip_download:
        logger.info("\n📥 Step 1: Download dataset")
        from huggingface_hub import snapshot_download
        snapshot_download(
            repo_id=args.hf_repo, repo_type='dataset',
            local_dir=args.dataset_path,
            ignore_patterns=['*.gitattributes', 'README.md', '*.parquet'],
        )
    else:
        logger.info("\n⏭ Step 1: Skipped download")

    if not args.skip_process:
        logger.info("\n⚙️ Step 2: Process videos (originals only)")
        process_dataset(args.dataset_path, args.output_path,
                        region_filter=args.region)
    else:
        logger.info("\n⏭ Step 2: Skipped processing")

    if not args.skip_split:
        logger.info(f"\n🔀 Step 3: Regional split ({args.region})")
        create_regional_split(args.output_path, region=args.region)
    else:
        logger.info("\n⏭ Step 3: Skipped split")

    logger.info(f"\n🏋️ Step 4: Train with online augmentation")
    test_metrics = train_model(
        args.output_path, region=args.region,
        num_epochs=args.epochs, batch_size=args.batch_size,
        lr=args.lr,
    )

    logger.info(f"\n🎯 DONE! Download model: {args.output_path}/vsl_bilstm_{args.region}_best.pth")
if __name__ == '__main__':
    main()