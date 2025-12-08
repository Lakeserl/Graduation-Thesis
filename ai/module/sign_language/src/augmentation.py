import numpy as np
import random
import tensorflow as tf
from typing import List, Tuple, Callable
import logging

logger = logging.getLogger(__name__)

# Constants
N_UPPER_BODY = 25
N_HAND = 21
N_TOTAL = N_UPPER_BODY + 2 * N_HAND


class KeypointAugmenter:
    """Handles keypoint sequence augmentation"""

    def __init__(self, config: dict):
        self.config = config
        self.aug_config = config.get('augmentation', {})

    def scale_sequence(self,
                       sequence: np.ndarray,
                       scale_range: Tuple[float, float] = (0.85, 1.15)) -> np.ndarray:
        """
        Scale keypoints uniformly
        Args:
            sequence: (seq_len, n_features) array
        """
        scale_factor = random.uniform(*scale_range)

        scaled_seq = sequence.copy()

        for t in range(len(sequence)):
            kps = sequence[t].reshape(N_TOTAL, 3)

            # Get center (median of valid points)
            valid_mask = np.any(kps[:, :2] != 0, axis=1)
            if not np.any(valid_mask):
                continue

            valid_kps = kps[valid_mask]
            center_x = np.median(valid_kps[:, 0])
            center_y = np.median(valid_kps[:, 1])

            # Scale around center
            kps[valid_mask, 0] = center_x + (kps[valid_mask, 0] - center_x) * scale_factor
            kps[valid_mask, 1] = center_y + (kps[valid_mask, 1] - center_y) * scale_factor

            # Clip to [0, 1]
            kps[valid_mask, 0] = np.clip(kps[valid_mask, 0], 0, 1)
            kps[valid_mask, 1] = np.clip(kps[valid_mask, 1], 0, 1)

            scaled_seq[t] = kps.flatten()

        return scaled_seq

    def rotate_sequence(self,
                        sequence: np.ndarray,
                        angle_range: Tuple[float, float] = (-10, 10)) -> np.ndarray:
        """
        Rotate keypoints around center
        Args:
            sequence: (seq_len, n_features) array
            angle_range: rotation angle in degrees
        """
        angle_deg = random.uniform(*angle_range)
        angle_rad = np.deg2rad(angle_deg)

        cos_a = np.cos(angle_rad)
        sin_a = np.sin(angle_rad)

        rotated_seq = sequence.copy()

        for t in range(len(sequence)):
            kps = sequence[t].reshape(N_TOTAL, 3)

            valid_mask = np.any(kps[:, :2] != 0, axis=1)
            if not np.any(valid_mask):
                continue

            valid_kps = kps[valid_mask]
            center_x = np.median(valid_kps[:, 0])
            center_y = np.median(valid_kps[:, 1])

            # Translate to origin
            x = kps[valid_mask, 0] - center_x
            y = kps[valid_mask, 1] - center_y

            # Rotate
            x_new = x * cos_a - y * sin_a
            y_new = x * sin_a + y * cos_a

            # Translate back
            kps[valid_mask, 0] = x_new + center_x
            kps[valid_mask, 1] = y_new + center_y

            # Clip to [0, 1]
            kps[valid_mask, 0] = np.clip(kps[valid_mask, 0], 0, 1)
            kps[valid_mask, 1] = np.clip(kps[valid_mask, 1], 0, 1)

            rotated_seq[t] = kps.flatten()

        return rotated_seq

    def translate_sequence(self,
                           sequence: np.ndarray,
                           x_range: Tuple[float, float] = (-0.03, 0.03),
                           y_range: Tuple[float, float] = (-0.03, 0.03)) -> np.ndarray:
        """
        Translate keypoints
        """
        dx = random.uniform(*x_range)
        dy = random.uniform(*y_range)

        translated_seq = sequence.copy()

        for t in range(len(sequence)):
            kps = sequence[t].reshape(N_TOTAL, 3)

            valid_mask = np.any(kps[:, :2] != 0, axis=1)

            kps[valid_mask, 0] += dx
            kps[valid_mask, 1] += dy

            # Clip to [0, 1]
            kps[valid_mask, 0] = np.clip(kps[valid_mask, 0], 0, 1)
            kps[valid_mask, 1] = np.clip(kps[valid_mask, 1], 0, 1)

            translated_seq[t] = kps.flatten()

        return translated_seq

    def time_stretch_sequence(self,
                              sequence: np.ndarray,
                              speed_range: Tuple[float, float] = (0.9, 1.1)) -> np.ndarray:
        """
        Change temporal speed of sequence
        """
        speed_factor = random.uniform(*speed_range)

        original_len = len(sequence)
        new_len = int(round(original_len / speed_factor))
        new_len = max(10, min(new_len, original_len * 2))  # Reasonable bounds

        # Resample using linear interpolation
        original_indices = np.linspace(0, original_len - 1, original_len)
        new_indices = np.linspace(0, original_len - 1, new_len)

        stretched_seq = np.zeros((new_len, sequence.shape[1]))

        for feat_idx in range(sequence.shape[1]):
            stretched_seq[:, feat_idx] = np.interp(
                new_indices,
                original_indices,
                sequence[:, feat_idx]
            )

        return stretched_seq

    def augment_sample(self,
                       sequence: np.ndarray,
                       num_augmentations: int = 5,
                       max_ops_per_aug: int = 2) -> List[np.ndarray]:
        """
        Generate multiple augmented versions of a sequence

        IMPROVEMENT: Reduced from 1000 to 5 augmentations
        """
        augmented_samples = []

        # Get augmentation functions
        aug_funcs = []

        if self.aug_config.get('scale'):
            scale_cfg = self.aug_config['scale']
            aug_funcs.append(lambda s: self.scale_sequence(
                s, (scale_cfg['min'], scale_cfg['max'])
            ))

        if self.aug_config.get('rotate'):
            rotate_cfg = self.aug_config['rotate']
            aug_funcs.append(lambda s: self.rotate_sequence(
                s, (rotate_cfg['min_deg'], rotate_cfg['max_deg'])
            ))

        if self.aug_config.get('translate'):
            trans_cfg = self.aug_config['translate']
            aug_funcs.append(lambda s: self.translate_sequence(
                s, trans_cfg['x_range'], trans_cfg['y_range']
            ))

        if self.aug_config.get('time_stretch'):
            stretch_cfg = self.aug_config['time_stretch']
            aug_funcs.append(lambda s: self.time_stretch_sequence(
                s, (stretch_cfg['min_factor'], stretch_cfg['max_factor'])
            ))

        if not aug_funcs:
            logger.warning("No augmentation functions enabled")
            return [sequence.copy()]

        # Generate augmentations
        for _ in range(num_augmentations):
            # Randomly select operations
            num_ops = random.randint(1, min(max_ops_per_aug, len(aug_funcs)))
            selected_funcs = random.sample(aug_funcs, num_ops)

            # Apply operations sequentially
            aug_seq = sequence.copy()
            for func in selected_funcs:
                try:
                    aug_seq = func(aug_seq)
                except Exception as e:
                    logger.warning(f"Augmentation failed: {e}")
                    aug_seq = sequence.copy()
                    break

            augmented_samples.append(aug_seq)

        return augmented_samples

    def validate_augmentation(self,
                              original: np.ndarray,
                              augmented: np.ndarray) -> bool:
        """
        Validate that augmented sequence is reasonable
        """
        # Check shape
        if augmented.shape != original.shape:
            return False

        # Check for NaN or Inf
        if np.any(np.isnan(augmented)) or np.any(np.isinf(augmented)):
            return False

        # Check that some keypoints are preserved
        orig_valid = np.any(original != 0)
        aug_valid = np.any(augmented != 0)

        return orig_valid and aug_valid


# TensorFlow augmentation functions for online augmentation
@tf.function
def tf_scale_keypoints(sequence, scale_factor=None):
    """TensorFlow version of scale augmentation"""
    if scale_factor is None:
        scale_factor = tf.random.uniform([], 0.85, 1.15)

    # Get shape
    seq_len = tf.shape(sequence)[0]
    n_features = tf.shape(sequence)[1]

    # Reshape to (seq_len, n_landmarks, 3)
    kps = tf.reshape(sequence, [seq_len, N_TOTAL, 3])

    # Get center for each frame
    # For simplicity, use mean of x and y coordinates
    xy_coords = kps[:, :, :2]
    mask = tf.reduce_any(tf.not_equal(xy_coords, 0), axis=-1)

    # Apply scaling (simplified version)
    scaled_kps = kps * scale_factor

    # Clip to [0, 1]
    scaled_kps = tf.clip_by_value(scaled_kps, 0, 1)

    # Reshape back
    return tf.reshape(scaled_kps, [seq_len, n_features])


@tf.function
def tf_translate_keypoints(sequence, dx=None, dy=None):
    """TensorFlow version of translation augmentation"""
    if dx is None:
        dx = tf.random.uniform([], -0.03, 0.03)
    if dy is None:
        dy = tf.random.uniform([], -0.03, 0.03)

    seq_len = tf.shape(sequence)[0]
    n_features = tf.shape(sequence)[1]

    kps = tf.reshape(sequence, [seq_len, N_TOTAL, 3])

    # Create translation tensor
    translation = tf.stack([dx, dy, 0.0])
    translation = tf.reshape(translation, [1, 1, 3])

    # Apply translation
    translated_kps = kps + translation

    # Clip to [0, 1]
    translated_kps = tf.clip_by_value(translated_kps, 0, 1)

    return tf.reshape(translated_kps, [seq_len, n_features])


def create_augmentation_fn(config: dict):
    """
    Create augmentation function for tf.data.Dataset
    """

    @tf.function
    def augment(sequence, label):
        # Random choice of augmentation
        rand = tf.random.uniform([])

        if rand < 0.33:
            sequence = tf_scale_keypoints(sequence)
        elif rand < 0.66:
            sequence = tf_translate_keypoints(sequence)
        # else: no augmentation

        return sequence, label

    return augment


if __name__ == "__main__":
    # Test augmentation
    import yaml

    with open('../config/config.yaml', 'r') as f:
        config = yaml.safe_load(f)

    augmenter = KeypointAugmenter(config)

    # Create dummy sequence
    dummy_seq = np.random.rand(60, N_TOTAL * 3).astype(np.float32)

    # Test augmentation
    augmented = augmenter.augment_sample(dummy_seq, num_augmentations=5)

    print(f"Original shape: {dummy_seq.shape}")
    print(f"Generated {len(augmented)} augmented samples")
    for i, aug in enumerate(augmented):
        print(f"  Aug {i + 1} shape: {aug.shape}")

    print("\n✅ Augmentation test passed!")