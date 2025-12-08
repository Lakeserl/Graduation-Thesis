"""
Visualization utilities for data exploration and model evaluation
"""
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
from sklearn.metrics import confusion_matrix, classification_report
import pandas as pd
from typing import List, Dict
import os

sns.set_style("whitegrid")


def plot_class_distribution(labels: List[int],
                            label_map: Dict[str, int],
                            save_path: str = None):
    """Plot distribution of classes in dataset"""
    # Reverse label map
    idx_to_label = {v: k for k, v in label_map.items()}

    # Count labels
    unique, counts = np.unique(labels, return_counts=True)

    # Create dataframe
    df = pd.DataFrame({
        'Label': [idx_to_label.get(i, f"Class_{i}") for i in unique],
        'Count': counts
    })
    df = df.sort_values('Count', ascending=False)

    # Plot
    plt.figure(figsize=(20, 8))

    # Bar plot
    plt.subplot(1, 2, 1)
    plt.bar(range(len(df)), df['Count'])
    plt.xticks(range(len(df)), df['Label'], rotation=90, fontsize=6)
    plt.xlabel('Class')
    plt.ylabel('Number of Samples')
    plt.title(f'Class Distribution ({len(unique)} classes)')
    plt.tight_layout()

    # Box plot for distribution statistics
    plt.subplot(1, 2, 2)
    plt.boxplot(counts)
    plt.ylabel('Samples per Class')
    plt.title('Distribution Statistics')

    # Add statistics text
    stats_text = f"""
    Total Classes: {len(unique)}
    Total Samples: {sum(counts)}
    Mean: {np.mean(counts):.1f}
    Median: {np.median(counts):.1f}
    Std: {np.std(counts):.1f}
    Min: {np.min(counts)}
    Max: {np.max(counts)}
    """
    plt.text(1.5, np.median(counts), stats_text, fontsize=10,
             bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))

    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved plot to {save_path}")

    plt.show()

    return df


def plot_sequence_length_distribution(sequence_lengths: List[int],
                                      target_length: int = 60,
                                      save_path: str = None):
    """Plot distribution of sequence lengths before interpolation"""
    plt.figure(figsize=(12, 5))

    # Histogram
    plt.subplot(1, 2, 1)
    plt.hist(sequence_lengths, bins=50, edgecolor='black', alpha=0.7)
    plt.axvline(target_length, color='r', linestyle='--',
                label=f'Target Length: {target_length}')
    plt.xlabel('Sequence Length (frames)')
    plt.ylabel('Frequency')
    plt.title('Distribution of Sequence Lengths')
    plt.legend()

    # Box plot
    plt.subplot(1, 2, 2)
    plt.boxplot(sequence_lengths, vert=True)
    plt.axhline(target_length, color='r', linestyle='--')
    plt.ylabel('Sequence Length (frames)')
    plt.title('Sequence Length Statistics')

    # Statistics
    stats_text = f"""
    Mean: {np.mean(sequence_lengths):.1f}
    Median: {np.median(sequence_lengths):.1f}
    Std: {np.std(sequence_lengths):.1f}
    Min: {np.min(sequence_lengths)}
    Max: {np.max(sequence_lengths)}
    """
    plt.text(1.2, np.median(sequence_lengths), stats_text, fontsize=10,
             bbox=dict(boxstyle='round', facecolor='lightblue', alpha=0.5))

    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved plot to {save_path}")

    plt.show()


def plot_confusion_matrix(y_true: np.ndarray,
                          y_pred: np.ndarray,
                          label_map: Dict[str, int],
                          save_path: str = None,
                          figsize: tuple = (20, 20),
                          top_n_classes: int = 50):
    """
    Plot confusion matrix
    Args:
        top_n_classes: Only show top N most frequent classes for readability
    """
    # Reverse label map
    idx_to_label = {v: k for k, v in label_map.items()}

    # Get unique classes in predictions
    unique_classes = np.unique(np.concatenate([y_true, y_pred]))

    # If too many classes, only show top N most frequent
    if len(unique_classes) > top_n_classes:
        # Count frequency
        class_counts = np.bincount(y_true)
        top_classes = np.argsort(class_counts)[-top_n_classes:]

        # Filter to top classes
        mask = np.isin(y_true, top_classes)
        y_true_filtered = y_true[mask]
        y_pred_filtered = y_pred[mask]

        print(f"Showing confusion matrix for top {top_n_classes} classes")
    else:
        y_true_filtered = y_true
        y_pred_filtered = y_pred
        top_classes = unique_classes

    # Compute confusion matrix
    cm = confusion_matrix(y_true_filtered, y_pred_filtered, labels=top_classes)

    # Normalize
    cm_normalized = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis]
    cm_normalized = np.nan_to_num(cm_normalized)

    # Plot
    plt.figure(figsize=figsize)

    # Use a better colormap
    sns.heatmap(cm_normalized,
                annot=False,  # Don't show numbers for large matrices
                fmt='.2f',
                cmap='Blues',
                cbar=True,
                square=True,
                xticklabels=[idx_to_label.get(i, f"C{i}")[:20] for i in top_classes],
                yticklabels=[idx_to_label.get(i, f"C{i}")[:20] for i in top_classes])

    plt.xlabel('Predicted Label')
    plt.ylabel('True Label')
    plt.title('Confusion Matrix (Normalized)')
    plt.xticks(rotation=90, fontsize=8)
    plt.yticks(rotation=0, fontsize=8)
    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved confusion matrix to {save_path}")

    plt.show()


def plot_training_history(history: Dict[str, List[float]],
                          save_path: str = None):
    """Plot training history"""
    fig, axes = plt.subplots(1, 2, figsize=(15, 5))

    # Loss
    axes[0].plot(history['loss'], label='Train Loss')
    axes[0].plot(history['val_loss'], label='Val Loss')
    axes[0].set_xlabel('Epoch')
    axes[0].set_ylabel('Loss')
    axes[0].set_title('Training and Validation Loss')
    axes[0].legend()
    axes[0].grid(True)

    # Accuracy
    axes[1].plot(history['accuracy'], label='Train Accuracy')
    axes[1].plot(history['val_accuracy'], label='Val Accuracy')
    axes[1].set_xlabel('Epoch')
    axes[1].set_ylabel('Accuracy')
    axes[1].set_title('Training and Validation Accuracy')
    axes[1].legend()
    axes[1].grid(True)

    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved training history to {save_path}")

    plt.show()


def plot_top_k_accuracy(y_true: np.ndarray,
                        y_pred_proba: np.ndarray,
                        label_map: Dict[str, int],
                        k_values: List[int] = [1, 3, 5, 10],
                        save_path: str = None):
    """Plot top-k accuracy"""
    accuracies = []

    for k in k_values:
        # Get top k predictions
        top_k_preds = np.argsort(y_pred_proba, axis=1)[:, -k:]

        # Check if true label is in top k
        correct = np.array([y_true[i] in top_k_preds[i] for i in range(len(y_true))])
        accuracy = np.mean(correct)
        accuracies.append(accuracy * 100)

    # Plot
    plt.figure(figsize=(10, 6))
    plt.plot(k_values, accuracies, marker='o', linewidth=2, markersize=8)
    plt.xlabel('k')
    plt.ylabel('Top-k Accuracy (%)')
    plt.title('Top-k Accuracy Analysis')
    plt.grid(True, alpha=0.3)

    # Add value labels
    for k, acc in zip(k_values, accuracies):
        plt.text(k, acc + 1, f'{acc:.1f}%', ha='center')

    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved top-k accuracy to {save_path}")

    plt.show()

    return dict(zip(k_values, accuracies))


def plot_per_class_metrics(y_true: np.ndarray,
                           y_pred: np.ndarray,
                           label_map: Dict[str, int],
                           top_n: int = 30,
                           save_path: str = None):
    """Plot per-class precision, recall, and F1-score"""
    from sklearn.metrics import precision_recall_fscore_support

    # Get metrics
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, average=None, zero_division=0
    )

    # Get top N most frequent classes
    class_freq = np.bincount(y_true)
    top_classes = np.argsort(class_freq)[-top_n:][::-1]

    # Filter to top classes
    idx_to_label = {v: k for k, v in label_map.items()}
    labels = [idx_to_label.get(i, f"C{i}")[:20] for i in top_classes]

    # Create dataframe
    df = pd.DataFrame({
        'Precision': precision[top_classes],
        'Recall': recall[top_classes],
        'F1-Score': f1[top_classes],
        'Support': support[top_classes]
    }, index=labels)

    # Plot
    fig, axes = plt.subplots(2, 1, figsize=(15, 12))

    # Metrics bar plot
    df[['Precision', 'Recall', 'F1-Score']].plot(kind='bar', ax=axes[0])
    axes[0].set_ylabel('Score')
    axes[0].set_title(f'Per-Class Metrics (Top {top_n} Classes)')
    axes[0].legend(loc='lower right')
    axes[0].grid(True, alpha=0.3)
    plt.setp(axes[0].xaxis.get_majorticklabels(), rotation=45, ha='right')

    # Support bar plot
    df['Support'].plot(kind='bar', ax=axes[1], color='orange')
    axes[1].set_ylabel('Number of Samples')
    axes[1].set_xlabel('Class')
    axes[1].set_title('Support (Number of Samples)')
    axes[1].grid(True, alpha=0.3)
    plt.setp(axes[1].xaxis.get_majorticklabels(), rotation=45, ha='right')

    plt.tight_layout()

    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"Saved per-class metrics to {save_path}")

    plt.show()

    return df