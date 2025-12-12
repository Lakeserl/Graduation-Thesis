"""
Evaluation Script - Comprehensive model evaluation
"""
import os
import yaml
import json
import numpy as np
import tensorflow as tf
from tensorflow import keras
import sys
from sklearn.metrics import classification_report, confusion_matrix
import logging

from train import create_tf_dataset, split_dataset, load_dataset_files, load_config

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.visualization import (
    plot_confusion_matrix,
    plot_top_k_accuracy,
    plot_per_class_metrics
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def evaluate_model(config, model_path=None):
    """
    Comprehensive model evaluation
    """
    # Load config and label map
    label_map_path = os.path.join(config['paths']['logs'], 'label_map.json')
    with open(label_map_path, 'r') as f:
        label_map = json.load(f)

    # Load model
    if model_path is None:
        model_path = os.path.join(config['paths']['models'], 'final_model.keras')

    logger.info(f"Loading model from {model_path}")
    model = keras.models.load_model(model_path)

    # Load test dataset
    all_files, labels = load_dataset_files(
        config['paths']['processed_data'],
        label_map
    )

    _, _, test_files = split_dataset(
        all_files, labels,
        val_split=config['data_split']['val_split'],
        test_split=config['data_split']['test_split'],
        random_seed=config['data_split']['random_seed']
    )

    test_ds = create_tf_dataset(
        test_files,
        batch_size=config['training']['batch_size'],
        shuffle=False,
        augment=False
    )

    # Collect predictions
    logger.info("Generating predictions...")
    y_true = []
    y_pred = []
    y_pred_proba = []

    for X_batch, y_batch in test_ds:
        preds = model.predict(X_batch, verbose=0)
        y_pred_proba.extend(preds)
        y_pred.extend(np.argmax(preds, axis=1))
        y_true.extend(y_batch.numpy())

    y_true = np.array(y_true)
    y_pred = np.array(y_pred)
    y_pred_proba = np.array(y_pred_proba)

    # Overall metrics
    logger.info("\n" + "=" * 60)
    logger.info("OVERALL METRICS")
    logger.info("=" * 60)

    accuracy = np.mean(y_true == y_pred)
    logger.info(f"Accuracy: {accuracy:.4f}")

    # Top-k accuracy
    logger.info("\nTop-K Accuracy:")
    top_k_results = {}
    for k in [1, 3, 5, 10]:
        top_k_preds = np.argsort(y_pred_proba, axis=1)[:, -k:]
        top_k_correct = np.array([y_true[i] in top_k_preds[i] for i in range(len(y_true))])
        top_k_acc = np.mean(top_k_correct)
        top_k_results[k] = top_k_acc
        logger.info(f"  Top-{k}: {top_k_acc:.4f}")

    # Classification report
    logger.info("\n" + "=" * 60)
    logger.info("CLASSIFICATION REPORT")
    logger.info("=" * 60)

    # Get unique classes in test set
    unique_classes = np.unique(y_true)
    idx_to_label = {v: k for k, v in label_map.items()}
    target_names = [idx_to_label.get(i, f"Class_{i}") for i in unique_classes]

    report = classification_report(
        y_true, y_pred,
        labels=unique_classes,
        target_names=target_names,
        zero_division=0,
        output_dict=True
    )

    # Print summary
    print(classification_report(
        y_true, y_pred,
        labels=unique_classes,
        target_names=target_names,
        zero_division=0
    ))

    # Save results
    results_dir = os.path.join(config['paths']['logs'], 'evaluation')
    os.makedirs(results_dir, exist_ok=True)

    # Save classification report
    report_path = os.path.join(results_dir, 'classification_report.json')
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2)
    logger.info(f"\nSaved classification report to {report_path}")

    # Generate visualizations
    logger.info("\nGenerating visualizations...")

    # Confusion matrix
    plot_confusion_matrix(
        y_true, y_pred, label_map,
        save_path=os.path.join(results_dir, 'confusion_matrix.png'),
        top_n_classes=50
    )

    # Top-k accuracy plot
    plot_top_k_accuracy(
        y_true, y_pred_proba, label_map,
        k_values=[1, 3, 5, 10, 20],
        save_path=os.path.join(results_dir, 'top_k_accuracy.png')
    )

    # Per-class metrics
    plot_per_class_metrics(
        y_true, y_pred, label_map,
        top_n=30,
        save_path=os.path.join(results_dir, 'per_class_metrics.png')
    )

    # Error analysis
    logger.info("\n" + "=" * 60)
    logger.info("ERROR ANALYSIS")
    logger.info("=" * 60)

    # Find most confused pairs
    cm = confusion_matrix(y_true, y_pred)
    np.fill_diagonal(cm, 0)  # Ignore correct predictions

    # Get top 10 most confused pairs
    confused_pairs = []
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            if cm[i, j] > 0:
                confused_pairs.append((i, j, cm[i, j]))

    confused_pairs.sort(key=lambda x: x[2], reverse=True)

    logger.info("\nTop 10 Most Confused Class Pairs:")
    for i, (true_class, pred_class, count) in enumerate(confused_pairs[:10], 1):
        true_label = idx_to_label.get(true_class, f"C{true_class}")
        pred_label = idx_to_label.get(pred_class, f"C{pred_class}")
        logger.info(f"  {i}. '{true_label}' -> '{pred_label}': {count} errors")

    # Save error analysis
    error_analysis = {
        'most_confused_pairs': [
            {
                'true_class': int(tc),
                'true_label': idx_to_label.get(tc, f"C{tc}"),
                'pred_class': int(pc),
                'pred_label': idx_to_label.get(pc, f"C{pc}"),
                'count': int(cnt)
            }
            for tc, pc, cnt in confused_pairs[:50]
        ]
    }

    error_path = os.path.join(results_dir, 'error_analysis.json')
    with open(error_path, 'w') as f:
        json.dump(error_analysis, f, indent=2)

    # Summary
    logger.info("\n" + "=" * 60)
    logger.info("EVALUATION COMPLETED")
    logger.info("=" * 60)
    logger.info(f"Results saved to: {results_dir}")

    return {
        'accuracy': accuracy,
        'top_k_accuracy': top_k_results,
        'classification_report': report
    }


if __name__ == "__main__":
    # Load config
    config = load_config()

    # Evaluate
    results = evaluate_model(config)

    print("\n✅ Evaluation complete!")