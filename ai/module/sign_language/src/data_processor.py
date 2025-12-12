import os
import yaml
import json
import numpy as np
import pandas as pd
from tqdm import tqdm
from pathlib import Path
import logging
from datetime import datetime
from scipy.interpolate import interp1d
from typing import List, Dict, Tuple
import sys

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.mediapipe_utils import KeypointExtractor, normalize_keypoints
from utils.visualization import plot_class_distribution, plot_sequence_length_distribution

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def load_config(config_path: str = 'config/config.yaml') -> dict:
    """Load configuration from YAML file"""
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    return config


def interpolate_sequence(keypoints_sequence: List[np.ndarray],
                         target_len: int = 60) -> np.ndarray:
    """
    Interpolate keypoints sequence to target length using cubic interpolation
    """
    if len(keypoints_sequence) == 0:
        return None

    if len(keypoints_sequence) == 1:
        # If only one frame, repeat it
        return np.array([keypoints_sequence[0]] * target_len)

    original_times = np.linspace(0, 1, len(keypoints_sequence))
    target_times = np.linspace(0, 1, target_len)

    num_features = keypoints_sequence[0].shape[0]
    interpolated_sequence = np.zeros((target_len, num_features))

    for feature_idx in range(num_features):
        feature_values = [frame[feature_idx] for frame in keypoints_sequence]

        # Use linear for short sequences, cubic for longer ones
        kind = 'cubic' if len(keypoints_sequence) >= 4 else 'linear'

        interpolator = interp1d(
            original_times, feature_values,
            kind=kind,
            bounds_error=False,
            fill_value="extrapolate"
        )
        interpolated_sequence[:, feature_idx] = interpolator(target_times)

    return interpolated_sequence


def validate_label_map(label_csv_path: str) -> Tuple[Dict[str, int], pd.DataFrame]:
    """
    Validate and create label map from CSV
    Returns: (label_map, dataframe)
    """
    df = pd.read_csv(label_csv_path)

    # Check required columns
    required_cols = ['VIDEO', 'LABEL']
    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"Missing required column: {col}")

    # Get unique labels
    unique_labels = sorted(df['LABEL'].unique())
    label_map = {label: idx for idx, label in enumerate(unique_labels)}

    logger.info(f"Found {len(unique_labels)} unique labels")
    logger.info(f"Sample labels: {unique_labels[:10]}")

    # Check for data quality issues
    if len(unique_labels) > 1000:
        logger.warning(f"⚠️  WARNING: {len(unique_labels)} classes detected!")
        logger.warning("This is unusually high. Please verify:")
        logger.warning("1. Are there duplicate/similar labels?")
        logger.warning("2. Is the label format consistent?")
        logger.warning("3. Should some labels be merged?")

        # Show distribution
        label_counts = df['LABEL'].value_counts()
        logger.info(f"Top 10 most frequent labels:\n{label_counts.head(10)}")
        logger.info(f"Bottom 10 least frequent labels:\n{label_counts.tail(10)}")

    return label_map, df


def process_videos(config: dict) -> Dict[str, any]:
    """
    Main processing function
    Returns: statistics dictionary
    """
    # Load paths
    video_folder = config['paths']['raw_videos']
    label_csv = config['paths']['raw_labels']
    output_dir = config['paths']['processed_data']
    log_dir = config['paths']['logs']

    # Create directories
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(log_dir, exist_ok=True)

    # Load and validate labels
    logger.info("Loading and validating labels...")
    label_map, df = validate_label_map(label_csv)

    # Save label map
    label_map_path = os.path.join(log_dir, 'label_map.json')
    with open(label_map_path, 'w', encoding='utf-8') as f:
        json.dump(label_map, f, ensure_ascii=False, indent=2)
    logger.info(f"Saved label map to {label_map_path}")

    # Initialize keypoint extractor
    logger.info("Initializing MediaPipe...")
    extractor = KeypointExtractor(
        min_detection_confidence=config['mediapipe']['min_detection_confidence'],
        min_tracking_confidence=config['mediapipe']['min_tracking_confidence'],
        n_upper_body_landmarks=config['mediapipe']['n_upper_body_landmarks'],
        n_hand_landmarks=config['mediapipe']['n_hand_landmarks']
    )

    # Statistics
    stats = {
        'total_videos': len(df),
        'processed': 0,
        'failed': 0,
        'sequence_lengths': [],
        'labels': []
    }

    failed_videos = []

    # Process each video
    logger.info(f"Processing {len(df)} videos...")

    for idx, row in tqdm(df.iterrows(), total=len(df), desc='Processing videos'):
        video_file = row['VIDEO']
        label_name = row['LABEL']
        label_idx = label_map[label_name]

        video_path = os.path.join(video_folder, video_file)

        # Check if video exists
        if not os.path.exists(video_path):
            logger.warning(f"Video not found: {video_path}")
            failed_videos.append({'video': video_file, 'reason': 'not_found'})
            stats['failed'] += 1
            continue

        try:
            # Extract keypoints
            keypoints_seq = extractor.extract_from_video(
                video_path,
                max_frames=config['sequence']['max_frames_sample']
            )

            if len(keypoints_seq) < 10:  # Minimum sequence length
                logger.warning(f"Too few frames extracted from {video_file}: {len(keypoints_seq)}")
                failed_videos.append({'video': video_file, 'reason': 'too_few_frames'})
                stats['failed'] += 1
                continue

            # Normalize keypoints
            keypoints_seq = normalize_keypoints(keypoints_seq)

            # Interpolate to target length
            interpolated_seq = interpolate_sequence(
                keypoints_seq,
                target_len=config['sequence']['target_length']
            )

            if interpolated_seq is None:
                logger.warning(f"Failed to interpolate {video_file}")
                failed_videos.append({'video': video_file, 'reason': 'interpolation_failed'})
                stats['failed'] += 1
                continue

            # Create action folder
            action_folder = os.path.join(output_dir, label_name)
            os.makedirs(action_folder, exist_ok=True)

            # Save as NPZ
            # Use video filename (without extension) as index
            video_id = Path(video_file).stem
            output_path = os.path.join(action_folder, f'{video_id}.npz')

            np.savez_compressed(
                output_path,
                sequence=interpolated_seq.astype(np.float32),
                label=np.int32(label_idx),
                original_length=len(keypoints_seq),
                video_file=video_file
            )

            stats['processed'] += 1
            stats['sequence_lengths'].append(len(keypoints_seq))
            stats['labels'].append(label_idx)

        except Exception as e:
            logger.error(f"Error processing {video_file}: {e}")
            failed_videos.append({'video': video_file, 'reason': str(e)})
            stats['failed'] += 1

    # Save statistics
    stats_path = os.path.join(log_dir, 'processing_stats.json')
    with open(stats_path, 'w') as f:
        json.dump({
            'total_videos': stats['total_videos'],
            'processed': stats['processed'],
            'failed': stats['failed'],
            'success_rate': stats['processed'] / stats['total_videos'] * 100,
            'avg_sequence_length': np.mean(stats['sequence_lengths']),
            'timestamp': datetime.now().isoformat()
        }, f, indent=2)

    # Save failed videos
    if failed_videos:
        failed_path = os.path.join(log_dir, 'failed_videos.json')
        with open(failed_path, 'w') as f:
            json.dump(failed_videos, f, indent=2)
        logger.warning(f"Saved {len(failed_videos)} failed videos to {failed_path}")

    # Generate visualizations
    logger.info("Generating visualizations...")

    # Class distribution
    plot_class_distribution(
        stats['labels'],
        label_map,
        save_path=os.path.join(log_dir, 'class_distribution.png')
    )

    # Sequence length distribution
    plot_sequence_length_distribution(
        stats['sequence_lengths'],
        target_length=config['sequence']['target_length'],
        save_path=os.path.join(log_dir, 'sequence_length_distribution.png')
    )

    logger.info(f"✅ Processing complete!")
    logger.info(f"   Processed: {stats['processed']}/{stats['total_videos']}")
    logger.info(f"   Failed: {stats['failed']}")
    logger.info(f"   Success rate: {stats['processed'] / stats['total_videos'] * 100:.1f}%")

    return stats


if __name__ == "__main__":
    # Load config
    config = load_config()

    # Process videos
    stats = process_videos(config)

    print("\n" + "=" * 60)
    print("DATA PROCESSING COMPLETED")
    print("=" * 60)