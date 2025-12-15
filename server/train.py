"""
Training Script - Train sign language recognition model
IMPROVEMENTS:
- Fixed stratification bug
- Better model architecture
- Proper callbacks
- Comprehensive metrics
- Support for different architectures
"""
import os
import yaml
import json
import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers
from sklearn.model_selection import train_test_split
import glob
from pathlib import Path
import logging
from datetime import datetime
import sys

from augmentation import create_augmentation_fn

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_config(config_path: str = 'config/config.yaml') -> dict:
    """Load configuration"""
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


def get_label_from_path(file_path: str, label_map: dict) -> int:
    """
    FIXED: Get label from file path correctly
    """
    # Get action name from parent directory
    action_name = Path(file_path).parent.name
    return label_map.get(action_name, -1)


def load_dataset_files(data_path: str, label_map: dict, min_samples_per_class: int = 4):
    """
    Load all .npz files and filter out classes with too few samples

    IMPORTANT: min_samples_per_class should be at least 3-4 to ensure
    enough samples for stratified train/val/test split
    """
    from collections import Counter

    # Find all NPZ files
    file_pattern = os.path.join(data_path, '**', '*.npz')
    all_files = glob.glob(file_pattern, recursive=True)

    logger.info(f"Found {len(all_files)} samples")

    if len(all_files) == 0:
        raise ValueError(f"No .npz files found in {data_path}")

    # Get labels for stratification
    labels_for_split = [get_label_from_path(f, label_map) for f in all_files]

    # Check for invalid labels
    if -1 in labels_for_split:
        invalid_count = labels_for_split.count(-1)
        logger.warning(f"Found {invalid_count} files with invalid labels")
        valid_indices = [i for i, lbl in enumerate(labels_for_split) if lbl != -1]
        all_files = [all_files[i] for i in valid_indices]
        labels_for_split = [labels_for_split[i] for i in valid_indices]

    # Count samples per class
    label_counts = Counter(labels_for_split)

    # Find classes with too few samples
    rare_labels = {label for label, count in label_counts.items()
                   if count < min_samples_per_class}

    if rare_labels:
        logger.warning(f"⚠️  Found {len(rare_labels)} classes with < {min_samples_per_class} samples")
        logger.warning(f"Removing {sum(label_counts[l] for l in rare_labels)} samples from rare classes")

        # Filter out files from rare classes
        valid_indices = [i for i, lbl in enumerate(labels_for_split)
                         if lbl not in rare_labels]
        all_files = [all_files[i] for i in valid_indices]
        labels_for_split = [labels_for_split[i] for i in valid_indices]

        # Recount after filtering
        label_counts_after = Counter(labels_for_split)

        logger.info(f"✓ After filtering:")
        logger.info(f"  Samples: {len(all_files)}")
        logger.info(f"  Classes: {len(label_counts_after)}")
        logger.info(f"  Min samples/class: {min(label_counts_after.values())}")
        logger.info(f"  Max samples/class: {max(label_counts_after.values())}")
        logger.info(f"  Avg samples/class: {np.mean(list(label_counts_after.values())):.1f}")

    # Verify we have enough data for split
    n_classes = len(set(labels_for_split))
    n_samples = len(all_files)

    # With 15% test split, we need at least n_classes samples in test set for stratification
    # So total samples should be: n_classes / 0.15 ≈ 6.67 * n_classes
    min_required_samples = int(n_classes / 0.15) + n_classes  # Add buffer

    if n_samples < min_required_samples:
        logger.error(f"❌ Not enough samples for stratified split!")
        logger.error(f"   Have: {n_samples} samples, {n_classes} classes")
        logger.error(f"   Need: at least {min_required_samples} samples")
        logger.error(f"   Suggestion: Increase min_samples_per_class to {min_samples_per_class + 1} or higher")
        raise ValueError(
            f"Insufficient data: {n_samples} samples for {n_classes} classes. "
            f"Need at least {min_required_samples} samples for stratified split."
        )

    return all_files, labels_for_split

def split_dataset(all_files, labels, val_split=0.15, test_split=0.15, random_seed=42):
    """Split dataset with proper stratification"""
    # First split: train+val vs test
    train_val_files, test_files, train_val_labels, test_labels = train_test_split(
        all_files, labels,
        test_size=test_split,
        random_state=random_seed,
        stratify=labels
    )

    # Second split: train vs val
    val_ratio = val_split / (1 - test_split)
    train_files, val_files, train_labels, val_labels = train_test_split(
        train_val_files, train_val_labels,
        test_size=val_ratio,
        random_state=random_seed,
        stratify=train_val_labels
    )

    logger.info(f"Dataset split:")
    logger.info(f"  Train: {len(train_files)} samples")
    logger.info(f"  Val:   {len(val_files)} samples")
    logger.info(f"  Test:  {len(test_files)} samples")

    return train_files, val_files, test_files


def create_tf_dataset(file_list, batch_size, shuffle=False, augment=False, config=None):
    """
    Create TensorFlow dataset from file list
    """

    def load_npz(path):
        """Load single NPZ file"""
        path_str = path.decode('utf-8') if isinstance(path, bytes) else path
        data = np.load(path_str)
        sequence = data['sequence'].astype(np.float32)
        label = np.int32(data['label'])
        return sequence, label

    def parse_fn(path):
        """Parse function for tf.data"""
        seq, lbl = tf.numpy_function(
            func=load_npz,
            inp=[path],
            Tout=[tf.float32, tf.int32]
        )
        seq.set_shape([60, 201])  # (seq_len, n_features)
        lbl.set_shape([])
        return seq, lbl

    # Create dataset
    dataset = tf.data.Dataset.from_tensor_slices(file_list)

    if shuffle:
        dataset = dataset.shuffle(len(file_list), reshuffle_each_iteration=True)

    dataset = dataset.map(parse_fn, num_parallel_calls=tf.data.AUTOTUNE)

    # Apply augmentation for training
    if augment and config:
        aug_fn = create_augmentation_fn(config)
        dataset = dataset.map(aug_fn, num_parallel_calls=tf.data.AUTOTUNE)

    dataset = dataset.batch(batch_size, drop_remainder=False)  # FIXED: don't drop remainder
    dataset = dataset.prefetch(tf.data.AUTOTUNE)

    return dataset


def build_lstm_model(input_shape, num_classes, config):
    """
    Build LSTM-based model
    """
    lstm_config = config['model']['lstm']
    dense_config = config['model']['dense']

    inputs = keras.Input(shape=input_shape, name='input')

    x = inputs

    # LSTM layers
    for i, units in enumerate(lstm_config['units']):
        return_sequences = i < len(lstm_config['units']) - 1

        if lstm_config.get('bidirectional', True):
            x = layers.Bidirectional(
                layers.LSTM(
                    units,
                    return_sequences=return_sequences,
                    dropout=lstm_config['dropout'],
                    recurrent_dropout=lstm_config.get('recurrent_dropout', 0.0),
                    name=f'lstm_{i + 1}'
                ),
                name=f'bi_lstm_{i + 1}'
            )(x)
        else:
            x = layers.LSTM(
                units,
                return_sequences=return_sequences,
                dropout=lstm_config['dropout'],
                recurrent_dropout=lstm_config.get('recurrent_dropout', 0.0),
                name=f'lstm_{i + 1}'
            )(x)

        x = layers.BatchNormalization(name=f'bn_lstm_{i + 1}')(x)

    # Dense layers
    for i, units in enumerate(dense_config['units']):
        x = layers.Dense(
            units,
            activation=dense_config['activation'],
            name=f'dense_{i + 1}'
        )(x)
        x = layers.Dropout(dense_config['dropout'], name=f'dropout_{i + 1}')(x)
        x = layers.BatchNormalization(name=f'bn_dense_{i + 1}')(x)

    # Output layer
    outputs = layers.Dense(
        num_classes,
        activation=config['model']['output_activation'],
        name='output'
    )(x)

    model = keras.Model(inputs=inputs, outputs=outputs, name='sign_language_lstm')

    return model


def build_transformer_model(input_shape, num_classes, config):
    """
    Build Transformer-based model (alternative architecture)
    """
    trans_config = config['model']['transformer']

    inputs = keras.Input(shape=input_shape)

    # Positional encoding
    x = inputs
    positions = tf.range(start=0, limit=input_shape[0], delta=1)
    pos_encoding = layers.Embedding(
        input_dim=input_shape[0],
        output_dim=trans_config['d_model']
    )(positions)

    # Project input to d_model dimensions
    x = layers.Dense(trans_config['d_model'])(x)
    x = x + pos_encoding

    # Transformer blocks
    for i in range(trans_config['num_layers']):
        # Multi-head attention
        attn_output = layers.MultiHeadAttention(
            num_heads=trans_config['num_heads'],
            key_dim=trans_config['d_model'] // trans_config['num_heads'],
            dropout=trans_config['dropout']
        )(x, x)

        x = layers.LayerNormalization(epsilon=1e-6)(x + attn_output)

        # Feed forward
        ff = layers.Dense(trans_config['dff'], activation='relu')(x)
        ff = layers.Dense(trans_config['d_model'])(ff)
        ff = layers.Dropout(trans_config['dropout'])(ff)

        x = layers.LayerNormalization(epsilon=1e-6)(x + ff)

    # Global pooling
    x = layers.GlobalAveragePooling1D()(x)

    # Classification head
    x = layers.Dense(512, activation='relu')(x)
    x = layers.Dropout(0.5)(x)
    outputs = layers.Dense(num_classes, activation='softmax')(x)

    model = keras.Model(inputs=inputs, outputs=outputs, name='sign_language_transformer')

    return model


def create_callbacks(config, checkpoint_dir):
    """Create training callbacks"""
    callbacks_config = config['training']['callbacks']

    callbacks = []

    # Model checkpoint
    checkpoint_path = os.path.join(checkpoint_dir, 'best_model.keras')
    callbacks.append(keras.callbacks.ModelCheckpoint(
        filepath=checkpoint_path,
        monitor=callbacks_config['model_checkpoint']['monitor'],
        mode=callbacks_config['model_checkpoint']['mode'],
        save_best_only=callbacks_config['model_checkpoint']['save_best_only'],
        verbose=1
    ))

    # Early stopping
    callbacks.append(keras.callbacks.EarlyStopping(
        monitor=callbacks_config['early_stopping']['monitor'],
        patience=callbacks_config['early_stopping']['patience'],
        restore_best_weights=callbacks_config['early_stopping']['restore_best_weights'],
        verbose=1
    ))

    # Reduce learning rate
    callbacks.append(keras.callbacks.ReduceLROnPlateau(
        monitor=callbacks_config['reduce_lr']['monitor'],
        factor=callbacks_config['reduce_lr']['factor'],
        patience=callbacks_config['reduce_lr']['patience'],
        min_lr=callbacks_config['reduce_lr']['min_lr'],
        verbose=1
    ))

    # TensorBoard
    if config['logging']['tensorboard']:
        log_dir = os.path.join(config['paths']['logs'], 'tensorboard',
                               datetime.now().strftime("%Y%m%d-%H%M%S"))
        callbacks.append(keras.callbacks.TensorBoard(
            log_dir=log_dir,
            histogram_freq=1,
            write_graph=True
        ))

    # CSV Logger
    csv_path = os.path.join(config['paths']['logs'], 'training_history.csv')
    callbacks.append(keras.callbacks.CSVLogger(csv_path))

    return callbacks


def train_model(config):
    """Main training function"""

    # Load label map
    label_map_path = os.path.join(config['paths']['logs'], 'label_map.json')
    with open(label_map_path, 'r') as f:
        label_map = json.load(f)

    num_classes = len(label_map)
    logger.info(f"Number of classes: {num_classes}")

    # Load and split dataset
    all_files, labels = load_dataset_files(
        config['paths']['processed_data'],
        label_map
    )

    train_files, val_files, test_files = split_dataset(
        all_files, labels,
        val_split=config['data_split']['val_split'],
        test_split=config['data_split']['test_split'],
        random_seed=config['data_split']['random_seed']
    )

    # Create datasets
    batch_size = config['training']['batch_size']

    train_ds = create_tf_dataset(
        train_files, batch_size,
        shuffle=True, augment=True, config=config
    )
    val_ds = create_tf_dataset(
        val_files, batch_size,
        shuffle=False, augment=False
    )
    test_ds = create_tf_dataset(
        test_files, batch_size,
        shuffle=False, augment=False
    )

    # Build model
    input_shape = (60, 201)  # (seq_len, n_features)

    architecture = config['model']['architecture']
    logger.info(f"Building {architecture} model...")

    if architecture == 'lstm':
        model = build_lstm_model(input_shape, num_classes, config)
    elif architecture == 'transformer':
        model = build_transformer_model(input_shape, num_classes, config)
    else:
        raise ValueError(f"Unknown architecture: {architecture}")

    model.summary()

    # Compile model
    optimizer_config = config['training']['optimizer']
    loss_config = config['training']['loss']

    if loss_config.get('label_smoothing', 0) > 0:
        loss = keras.losses.CategoricalCrossentropy(
            label_smoothing=loss_config['label_smoothing'],
            from_logits=False
        )
        # Need to convert labels to one-hot
        # This would require modifying the dataset pipeline
        # For now, use sparse categorical crossentropy
        loss = keras.losses.SparseCategoricalCrossentropy()
        logger.warning("Label smoothing with sparse labels not fully implemented yet")
    else:
        loss = keras.losses.SparseCategoricalCrossentropy()

    optimizer = keras.optimizers.Adam(
        learning_rate=config['training']['learning_rate'],
        clipnorm=optimizer_config.get('clipnorm')
    )

    model.compile(
        optimizer=optimizer,
        loss=loss,
        metrics=[
            'accuracy',
            keras.metrics.TopKCategoricalAccuracy(k=5, name='top_5_accuracy')
        ]
    )

    # Create callbacks
    checkpoint_dir = config['paths']['checkpoints']
    os.makedirs(checkpoint_dir, exist_ok=True)
    callbacks = create_callbacks(config, checkpoint_dir)

    # Train model
    logger.info("Starting training...")

    history = model.fit(
        train_ds,
        epochs=config['training']['epochs'],
        validation_data=val_ds,
        callbacks=callbacks,
        verbose=1
    )

    # Evaluate on test set
    logger.info("\nEvaluating on test set...")
    test_results = model.evaluate(test_ds, verbose=1)

    logger.info(f"\nTest Results:")
    for metric_name, value in zip(model.metrics_names, test_results):
        logger.info(f"  {metric_name}: {value:.4f}")

    # Save final model
    final_model_path = os.path.join(config['paths']['models'], 'final_model.keras')
    model.save(final_model_path)
    logger.info(f"\nSaved final model to {final_model_path}")

    # Save training history
    history_path = os.path.join(config['paths']['logs'], 'history.json')
    with open(history_path, 'w') as f:
        # Convert numpy types to native Python types
        history_dict = {k: [float(v) for v in vals] for k, vals in history.history.items()}
        json.dump(history_dict, f, indent=2)

    # Save test results
    test_results_path = os.path.join(config['paths']['logs'], 'test_results.json')
    with open(test_results_path, 'w') as f:
        json.dump({
            metric_name: float(value)
            for metric_name, value in zip(model.metrics_names, test_results)
        }, f, indent=2)

    return model, history


if __name__ == "__main__":
    # Load config
    config = load_config()

    # Train model
    model, history = train_model(config)

    print("\n" + "=" * 60)
    print("TRAINING COMPLETED")
    print("=" * 60)