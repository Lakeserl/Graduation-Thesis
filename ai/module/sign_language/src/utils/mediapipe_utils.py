import cv2
import numpy as np
import mediapipe as mp
from typing import Optional, Tuple, List
import logging

logger = logging.getLogger(__name__)

mp_holistic = mp.solutions.holistic
mp_drawing = mp.solutions.drawing_utils
mp_drawing_styles = mp.solutions.drawing_styles


class KeypointExtractor:
    """Extract and process keypoints from video frames using MediaPipe Holistic"""

    def __init__(self,
                 min_detection_confidence: float = 0.5,
                 min_tracking_confidence: float = 0.5,
                 n_upper_body_landmarks: int = 25,
                 n_hand_landmarks: int = 21):
        self.min_detection_confidence = min_detection_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.n_upper_body = n_upper_body_landmarks
        self.n_hand = n_hand_landmarks
        self.n_total = n_upper_body_landmarks + 2 * n_hand_landmarks

        self.holistic = mp_holistic.Holistic(
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence
        )

    def process_frame(self, frame: np.ndarray) -> Tuple[np.ndarray, any]:
        """Process a single frame with MediaPipe"""
        # Convert BGR to RGB
        image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image.flags.writeable = False
        results = self.holistic.process(image)
        image.flags.writeable = True
        image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
        return image, results

    def extract_keypoints(self, results) -> np.ndarray:
        """
        Extract keypoints from MediaPipe results
        Returns: flattened array of shape (n_total_landmarks * 3,)
        """
        # Initialize arrays
        pose_kps = np.zeros((self.n_upper_body, 3))
        left_hand_kps = np.zeros((self.n_hand, 3))
        right_hand_kps = np.zeros((self.n_hand, 3))

        # Extract pose landmarks (upper body only)
        if results and results.pose_landmarks:
            for i in range(min(self.n_upper_body, len(results.pose_landmarks.landmark))):
                lm = results.pose_landmarks.landmark[i]
                pose_kps[i] = [lm.x, lm.y, lm.z]

        # Extract left hand landmarks
        if results and results.left_hand_landmarks:
            left_hand_kps = np.array([
                [lm.x, lm.y, lm.z]
                for lm in results.left_hand_landmarks.landmark
            ])

        # Extract right hand landmarks
        if results and results.right_hand_landmarks:
            right_hand_kps = np.array([
                [lm.x, lm.y, lm.z]
                for lm in results.right_hand_landmarks.landmark
            ])

        # Concatenate all keypoints
        keypoints = np.concatenate([pose_kps, left_hand_kps, right_hand_kps])
        return keypoints.flatten()

    def validate_keypoints(self, keypoints: np.ndarray) -> bool:
        """
        Validate if keypoints contain meaningful data
        Returns True if at least one hand is detected
        """
        # Reshape to (n_landmarks, 3)
        kps = keypoints.reshape(self.n_total, 3)

        # Check hands
        left_hand_start = self.n_upper_body
        left_hand_end = left_hand_start + self.n_hand
        right_hand_start = left_hand_end
        right_hand_end = right_hand_start + self.n_hand

        left_hand = kps[left_hand_start:left_hand_end]
        right_hand = kps[right_hand_start:right_hand_end]

        # Check if at least one hand has non-zero values
        left_detected = np.any(left_hand != 0)
        right_detected = np.any(right_hand != 0)

        return left_detected or right_detected

    def extract_from_video(self,
                           video_path: str,
                           max_frames: int = 100) -> List[np.ndarray]:
        """
        Extract keypoints from video file
        Args:
            video_path: Path to video file
            max_frames: Maximum frames to sample from video
        Returns:
            List of keypoint arrays
        """
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"Cannot open video: {video_path}")
            return []

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        step = max(1, total_frames // max_frames)

        keypoints_sequence = []
        frame_idx = 0
        valid_frames = 0

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            # Sample frames
            if frame_idx % step != 0:
                frame_idx += 1
                continue

            try:
                # Process frame
                _, results = self.process_frame(frame)
                keypoints = self.extract_keypoints(results)

                # Validate keypoints
                if self.validate_keypoints(keypoints):
                    keypoints_sequence.append(keypoints)
                    valid_frames += 1

            except Exception as e:
                logger.warning(f"Error processing frame {frame_idx}: {e}")

            frame_idx += 1

        cap.release()

        logger.info(f"Extracted {valid_frames}/{frame_idx} valid frames from {video_path}")
        return keypoints_sequence

    def __del__(self):
        """Cleanup MediaPipe resources"""
        if hasattr(self, 'holistic'):
            self.holistic.close()


def normalize_keypoints(keypoints_sequence: List[np.ndarray]) -> List[np.ndarray]:
    """
    Normalize keypoints to [0, 1] range based on bounding box
    This improves model generalization to different camera positions
    """
    if not keypoints_sequence:
        return []

    normalized_sequence = []

    for frame_kps in keypoints_sequence:
        # Reshape to (n_landmarks, 3)
        kps = frame_kps.reshape(-1, 3)

        # Find valid points (non-zero)
        valid_mask = np.any(kps[:, :2] != 0, axis=1)

        if not np.any(valid_mask):
            normalized_sequence.append(frame_kps)
            continue

        valid_kps = kps[valid_mask]

        # Get bounding box
        x_coords = valid_kps[:, 0]
        y_coords = valid_kps[:, 1]

        min_x, max_x = np.min(x_coords), np.max(x_coords)
        min_y, max_y = np.min(y_coords), np.max(y_coords)

        # Normalize
        normalized_kps = kps.copy()
        if (max_x - min_x) > 1e-6:
            normalized_kps[valid_mask, 0] = (x_coords - min_x) / (max_x - min_x)
        else:
            normalized_kps[valid_mask, 0] = 0.5

        if (max_y - min_y) > 1e-6:
            normalized_kps[valid_mask, 1] = (y_coords - min_y) / (max_y - min_y)
        else:
            normalized_kps[valid_mask, 1] = 0.5

        normalized_sequence.append(normalized_kps.flatten())

    return normalized_sequence


def draw_landmarks_on_frame(frame: np.ndarray,
                            keypoints: np.ndarray,
                            n_upper_body: int = 25,
                            n_hand: int = 21) -> np.ndarray:
    """
    Draw landmarks on frame for visualization
    """
    kps = keypoints.reshape(-1, 3)
    h, w = frame.shape[:2]

    # Draw pose landmarks
    for i in range(n_upper_body):
        if np.any(kps[i, :2] != 0):
            x, y = int(kps[i, 0] * w), int(kps[i, 1] * h)
            cv2.circle(frame, (x, y), 3, (0, 255, 0), -1)

    # Draw left hand landmarks
    left_start = n_upper_body
    for i in range(left_start, left_start + n_hand):
        if np.any(kps[i, :2] != 0):
            x, y = int(kps[i, 0] * w), int(kps[i, 1] * h)
            cv2.circle(frame, (x, y), 2, (255, 0, 0), -1)

    # Draw right hand landmarks
    right_start = left_start + n_hand
    for i in range(right_start, right_start + n_hand):
        if np.any(kps[i, :2] != 0):
            x, y = int(kps[i, 0] * w), int(kps[i, 1] * h)
            cv2.circle(frame, (x, y), 2, (0, 0, 255), -1)

    return frame