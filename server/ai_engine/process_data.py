import cv2
import numpy as np
import os
import mediapipe as mp
import pandas as pd
from tqdm import tqdm
import json
from scipy.interpolate import interp1d
import random
import math

mp_holistic = mp.solutions.holistic
N_UPPER_BODY_POSE = 25
N_HAND_LANDMARKS = 21
N_TOTAL_LANDMARKS = N_UPPER_BODY_POSE + N_HAND_LANDMARKS + N_HAND_LANDMARKS

DATASET_PATH = 'data/Dataset'
OUTPUT_PATH = 'data/Dataset_Processed'
TARGET_FRAMES = 60
NUM_AUGMENTATIONS = 9

os.makedirs(OUTPUT_PATH, exist_ok=True)

def mediapipe_detection(image, model):
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    image.flags.writeable = False
    results = model.process(image)
    image.flags.writeable = True
    return results


def extract_keypoints(results):
    pose_kps = np.zeros((N_UPPER_BODY_POSE, 3))
    left_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))
    right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))

    if results.pose_landmarks:
        for i in range(N_UPPER_BODY_POSE):
            if i < len(results.pose_landmarks.landmark):
                lm = results.pose_landmarks.landmark[i]
                pose_kps[i] = [lm.x, lm.y, lm.z]

    if results.left_hand_landmarks:
        left_hand_kps = np.array([[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark])

    if results.right_hand_landmarks:
        right_hand_kps = np.array([[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark])

    keypoints = np.concatenate([pose_kps, left_hand_kps, right_hand_kps])
    return keypoints.flatten()


def normalize_landmarks(sequence):

    LEFT_SHOULDER_IDX = 11
    RIGHT_SHOULDER_IDX = 12

    normalized_sequence = []

    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)

        ls = frame[LEFT_SHOULDER_IDX, :3]
        rs = frame[RIGHT_SHOULDER_IDX, :3]

        center = (ls + rs) / 2
        shoulder_width = np.linalg.norm(ls - rs)

        if shoulder_width < 1e-6:
            shoulder_width = 1.0

        normalized_frame = (frame - center) / shoulder_width

        normalized_sequence.append(normalized_frame.flatten())

    return np.array(normalized_sequence)


def interpolate_to_60_frames(sequence, target_len=60):
    if len(sequence) < 2:
        return np.zeros((target_len, sequence.shape[1]))

    if len(sequence) == target_len:
        return sequence

    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, target_len)

    interpolated = np.zeros((target_len, sequence.shape[1]))

    for feature_idx in range(sequence.shape[1]):
        f = interp1d(x_old, sequence[:, feature_idx], kind='linear')
        interpolated[:, feature_idx] = f(x_new)

    return interpolated


def augment_rotate(sequence, angle_range=(-10, 10)):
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

    return np.array(augmented)


def augment_scale(sequence, scale_range=(0.85, 1.15)):
    scale = random.uniform(*scale_range)
    return sequence * scale


def augment_translate(sequence, shift_range=(-0.05, 0.05)):
    dx = random.uniform(*shift_range)
    dy = random.uniform(*shift_range)

    augmented = []
    for frame_flat in sequence:
        frame = frame_flat.reshape(-1, 3)
        frame[:, 0] += dx
        frame[:, 1] += dy
        augmented.append(frame.flatten())

    return np.array(augmented)


def augment_time_warp(sequence, warp_range=(0.8, 1.2), target_len=60):
    warp_factor = random.uniform(*warp_range)
    temp_len = int(len(sequence) * warp_factor)
    temp_len = max(10, min(temp_len, 120))

    x_old = np.linspace(0, 1, len(sequence))
    x_new = np.linspace(0, 1, temp_len)

    warped = np.zeros((temp_len, sequence.shape[1]))
    for i in range(sequence.shape[1]):
        f = interp1d(x_old, sequence[:, i], kind='linear')
        warped[:, i] = f(x_new)

    return interpolate_to_60_frames(warped, target_len)


def apply_augmentation_strategy(sequence, aug_id):

    if aug_id == 0:  # Rotate left
        return augment_rotate(sequence, angle_range=(-5, -2))
    elif aug_id == 1:  # Rotate right
        return augment_rotate(sequence, angle_range=(2, 5))
    elif aug_id == 2:  # Scale down
        return augment_scale(sequence, scale_range=(0.85, 0.95))
    elif aug_id == 3:  # Scale up
        return augment_scale(sequence, scale_range=(1.05, 1.15))
    elif aug_id == 4:  # Translate left
        return augment_translate(sequence, shift_range=(-0.05, -0.02))
    elif aug_id == 5:  # Translate right
        return augment_translate(sequence, shift_range=(0.02, 0.05))
    elif aug_id == 6:  # Time warp slow
        return augment_time_warp(sequence, warp_range=(0.8, 0.9))
    elif aug_id == 7:  # Time warp fast
        return augment_time_warp(sequence, warp_range=(1.1, 1.2))
    elif aug_id == 8:  # Combo: rotate + scale
        seq = augment_rotate(sequence, angle_range=(-5, 5))
        return augment_scale(seq, scale_range=(0.9, 1.1))
    else:
        return sequence


def process_single_video(video_path, holistic):
    cap = cv2.VideoCapture(video_path)
    raw_sequence = []

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        results = mediapipe_detection(frame, holistic)
        keypoints = extract_keypoints(results)
        raw_sequence.append(keypoints)

    cap.release()
    return raw_sequence


def main():
    label_csv = os.path.join(DATASET_PATH, 'Text', 'label.csv')
    df = pd.read_csv(label_csv)

    unique_labels = sorted(df['LABEL'].unique())
    label_map = {label: idx for idx, label in enumerate(unique_labels)}

    np.save(os.path.join(OUTPUT_PATH, 'label_map.npy'), label_map)
    print(f"📋 Label map saved: {len(label_map)} classes")

    with mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
    ) as holistic:

        total_samples = 0

        for idx, row in tqdm(df.iterrows(), total=len(df), desc="Processing Videos"):
            video_name = row['VIDEO']
            label_text = row['LABEL']
            label_id = label_map[label_text]

            video_path = os.path.join(DATASET_PATH, 'Videos', video_name)

            if not os.path.exists(video_path):
                print(f"⚠️  Video not found: {video_name}")
                continue

            raw_sequence = process_single_video(video_path, holistic)

            if len(raw_sequence) < 5:
                print(f"⚠️  Too few frames in {video_name}")
                continue

            raw_sequence = np.array(raw_sequence)

            # CRITICAL: Normalize first!
            normalized_sequence = normalize_landmarks(raw_sequence)

            # Create output directory
            save_dir = os.path.join(OUTPUT_PATH, str(label_id))
            os.makedirs(save_dir, exist_ok=True)

            # Save original (interpolated to 60 frames)
            original_60 = interpolate_to_60_frames(normalized_sequence, TARGET_FRAMES)
            np.save(os.path.join(save_dir, f"{video_name}_orig.npy"), original_60)
            total_samples += 1

            # Generate 9 augmented versions
            for aug_id in range(NUM_AUGMENTATIONS):
                augmented = apply_augmentation_strategy(normalized_sequence, aug_id)

                # Ensure 60 frames
                augmented_60 = interpolate_to_60_frames(augmented, TARGET_FRAMES)

                np.save(os.path.join(save_dir, f"{video_name}_aug_{aug_id}.npy"), augmented_60)
                total_samples += 1

    print(f"\n✅ DONE!")
    print(f"📊 Total samples created: {total_samples}")
    print(f"📁 Output directory: {OUTPUT_PATH}")
    print(f"🎯 Expected: {len(df) * 10} samples")


if __name__ == "__main__":
    main()