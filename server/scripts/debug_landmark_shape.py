import cv2
import mediapipe as mp
import numpy as np


def extract_keypoints_v1_wrong(results):
    if results.pose_landmarks:
        pose = np.array([[res.x, res.y, res.z] for res in results.pose_landmarks.landmark]).flatten()
    else:
        pose = np.zeros(33 * 3)

    if results.left_hand_landmarks:
        lh = np.array([[res.x, res.y, res.z] for res in results.left_hand_landmarks.landmark]).flatten()
    else:
        lh = np.zeros(21 * 3)

    if results.right_hand_landmarks:
        rh = np.array([[res.x, res.y, res.z] for res in results.right_hand_landmarks.landmark]).flatten()
    else:
        rh = np.zeros(21 * 3)

    return np.concatenate([pose[:75], lh, rh])


def extract_keypoints_v2_correct(results):
    """Cách MỚI (ĐÚNG) - giống preprocessing"""
    N_UPPER_BODY_POSE = 25
    N_HAND_LANDMARKS = 21

    pose_kps = np.zeros((N_UPPER_BODY_POSE, 3))
    left_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))
    right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))

    if results.pose_landmarks:
        for i in range(min(N_UPPER_BODY_POSE, len(results.pose_landmarks.landmark))):
            lm = results.pose_landmarks.landmark[i]
            pose_kps[i] = [lm.x, lm.y, lm.z]

    if results.left_hand_landmarks:
        left_hand_kps = np.array([[lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark])

    if results.right_hand_landmarks:
        right_hand_kps = np.array([[lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark])

    keypoints = np.concatenate([pose_kps, left_hand_kps, right_hand_kps])
    return keypoints.flatten()


def test_extraction():
    """Test với webcam"""
    mp_holistic = mp.solutions.holistic
    mp_drawing = mp.solutions.drawing_utils

    cap = cv2.VideoCapture(0)

    print("=" * 60)
    print("🔍 DEBUGGING LANDMARKS EXTRACTION")
    print("=" * 60)
    print("Nhấn SPACE để capture frame và test")
    print("Nhấn Q để thoát")
    print("=" * 60 + "\n")

    with mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
    ) as holistic:

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.flip(frame, 1)

            # Process
            image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image.flags.writeable = False
            results = holistic.process(image)
            image.flags.writeable = True
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

            # Draw
            mp_drawing.draw_landmarks(image, results.pose_landmarks, mp_holistic.POSE_CONNECTIONS)
            mp_drawing.draw_landmarks(image, results.left_hand_landmarks, mp_holistic.HAND_CONNECTIONS)
            mp_drawing.draw_landmarks(image, results.right_hand_landmarks, mp_holistic.HAND_CONNECTIONS)

            # Show info
            has_pose = results.pose_landmarks is not None
            has_lh = results.left_hand_landmarks is not None
            has_rh = results.right_hand_landmarks is not None

            cv2.putText(image, f"Pose: {'YES' if has_pose else 'NO'}", (20, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if has_pose else (0, 0, 255), 2)
            cv2.putText(image, f"Left Hand: {'YES' if has_lh else 'NO'}", (20, 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if has_lh else (0, 0, 255), 2)
            cv2.putText(image, f"Right Hand: {'YES' if has_rh else 'NO'}", (20, 90),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if has_rh else (0, 0, 255), 2)

            cv2.putText(image, "Press SPACE to test extraction", (20, image.shape[0] - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

            cv2.imshow('Debug Landmarks', image)

            key = cv2.waitKey(10) & 0xFF

            if key == ord(' '):  # Space
                print("\n" + "=" * 60)
                print("📸 CAPTURED FRAME - TESTING EXTRACTION")
                print("=" * 60)

                # Test both methods
                kps_v1 = extract_keypoints_v1_wrong(results)
                kps_v2 = extract_keypoints_v2_correct(results)

                print(f"\n1️⃣ Method V1 (OLD - WRONG):")
                print(f"   Shape: {kps_v1.shape}")
                print(f"   Expected: (201,)")
                print(f"   Status: {'✅ CORRECT' if kps_v1.shape[0] == 201 else '❌ WRONG'}")

                # Check how many zeros
                num_zeros_v1 = np.sum(kps_v1 == 0)
                print(f"   Zeros: {num_zeros_v1}/{kps_v1.shape[0]} ({num_zeros_v1 / kps_v1.shape[0] * 100:.1f}%)")

                print(f"\n2️⃣ Method V2 (NEW - CORRECT):")
                print(f"   Shape: {kps_v2.shape}")
                print(f"   Expected: (201,)")
                print(f"   Status: {'✅ CORRECT' if kps_v2.shape[0] == 201 else '❌ WRONG'}")

                num_zeros_v2 = np.sum(kps_v2 == 0)
                print(f"   Zeros: {num_zeros_v2}/{kps_v2.shape[0]} ({num_zeros_v2 / kps_v2.shape[0] * 100:.1f}%)")

                # Check if pose landmarks are detected
                if results.pose_landmarks:
                    print(f"\n📊 Pose Landmarks Detected:")
                    print(f"   Total landmarks: {len(results.pose_landmarks.landmark)}")
                    print(f"   Using first 25 for upper body")

                    # Show shoulder positions (index 11, 12)
                    if len(results.pose_landmarks.landmark) > 12:
                        ls = results.pose_landmarks.landmark[11]
                        rs = results.pose_landmarks.landmark[12]
                        print(f"   Left Shoulder (11): x={ls.x:.3f}, y={ls.y:.3f}, z={ls.z:.3f}")
                        print(f"   Right Shoulder (12): x={rs.x:.3f}, y={rs.y:.3f}, z={rs.z:.3f}")
                else:
                    print(f"\n⚠️ NO POSE LANDMARKS DETECTED!")
                    print(f"   Move closer to camera or improve lighting")

                # Breakdown
                print(f"\n📋 Breakdown:")
                print(f"   Pose (25x3):      {kps_v2[:75].shape[0]} features")
                print(f"   Left Hand (21x3): {kps_v2[75:138].shape[0]} features")
                print(f"   Right Hand (21x3): {kps_v2[138:].shape[0]} features")
                print(f"   Total:            {kps_v2.shape[0]} features")

                print("=" * 60 + "\n")

            elif key == ord('q'):
                break

    cap.release()
    cv2.destroyAllWindows()


def compare_with_training_data():
    """So sánh với 1 file training"""
    import os

    # Load 1 sample từ training data
    sample_path = 'data/Dataset_Processed/0/W00001.mp4_orig.npy'

    if os.path.exists(sample_path):
        training_data = np.load(sample_path)
        print("\n" + "=" * 60)
        print("📂 TRAINING DATA COMPARISON")
        print("=" * 60)
        print(f"Sample: {sample_path}")
        print(f"Shape: {training_data.shape}")
        print(f"Expected: (60, 201)")
        print(f"Status: {'✅ CORRECT' if training_data.shape == (60, 201) else '❌ WRONG'}")

        # Check frame 0
        frame_0 = training_data[0]
        print(f"\nFrame 0 shape: {frame_0.shape}")
        print(f"Pose features (0-74): {frame_0[:75].shape}")
        print(f"Left hand (75-137): {frame_0[75:138].shape}")
        print(f"Right hand (138-200): {frame_0[138:].shape}")
        print("=" * 60 + "\n")
    else:
        print(f"⚠️ Training sample not found: {sample_path}")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("🔍 LANDMARKS SHAPE DEBUGGER")
    print("=" * 60)
    print("\nThis tool helps debug landmark extraction issues")
    print("=" * 60)

    # Test với training data
    compare_with_training_data()

    # Test với webcam
    test_extraction()