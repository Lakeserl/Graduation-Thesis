"""
Analyze dataset to find optimal number of classes for target accuracy
"""
import os
import glob
import json
from collections import Counter
import numpy as np
import matplotlib.pyplot as plt


def analyze_dataset(processed_dir='Data/Processed'):
    """Comprehensive dataset analysis"""

    print("=" * 70)
    print("DATASET ANALYSIS FOR HIGH ACCURACY TRAINING")
    print("=" * 70)

    # Count samples per class
    class_counts = Counter()
    for class_name in os.listdir(processed_dir):
        class_dir = os.path.join(processed_dir, class_name)
        if os.path.isdir(class_dir):
            n_samples = len(glob.glob(os.path.join(class_dir, '*.npz')))
            class_counts[class_name] = n_samples

    total_classes = len(class_counts)
    total_samples = sum(class_counts.values())

    print(f"\n📊 OVERALL STATISTICS:")
    print(f"   Total classes: {total_classes}")
    print(f"   Total samples: {total_samples}")
    print(f"   Average samples/class: {total_samples / total_classes:.1f}")
    print(f"   Median samples/class: {np.median(list(class_counts.values())):.0f}")

    # Distribution analysis
    counts_array = np.array(list(class_counts.values()))

    print(f"\n📈 DISTRIBUTION:")
    print(f"   Min: {counts_array.min()}")
    print(f"   Max: {counts_array.max()}")
    print(f"   Std: {counts_array.std():.1f}")

    # Analyze different thresholds
    print(f"\n🎯 CLASSES BY MINIMUM SAMPLES:")
    print(f"{'Min Samples':<15} {'# Classes':<12} {'Total Samples':<15} {'% of Total':<12} {'Expected Acc'}")
    print("-" * 70)

    thresholds = [1, 2, 3, 5, 8, 10, 15, 20, 25, 30, 40, 50]
    recommendations = []

    for threshold in thresholds:
        classes_above = [cls for cls, cnt in class_counts.items() if cnt >= threshold]
        n_classes = len(classes_above)
        n_samples = sum(class_counts[cls] for cls in classes_above)
        pct = (n_samples / total_samples) * 100

        # Estimate accuracy based on samples per class
        if threshold >= 50:
            est_acc = "95-98%"
            quality = "🌟 EXCELLENT"
        elif threshold >= 30:
            est_acc = "90-95%"
            quality = "✅ VERY GOOD"
        elif threshold >= 15:
            est_acc = "85-92%"
            quality = "✅ GOOD"
        elif threshold >= 10:
            est_acc = "75-85%"
            quality = "⚠️  FAIR"
        elif threshold >= 5:
            est_acc = "60-75%"
            quality = "⚠️  MODERATE"
        else:
            est_acc = "30-60%"
            quality = "❌ POOR"

        print(f"≥ {threshold:<13} {n_classes:<12} {n_samples:<15} {pct:<11.1f}% {est_acc:<12} {quality}")

        # Store recommendations
        if threshold >= 15 and n_classes >= 50:
            recommendations.append({
                'threshold': threshold,
                'classes': n_classes,
                'samples': n_samples,
                'accuracy': est_acc,
                'quality': quality
            })

    # Best recommendations
    print(f"\n💡 RECOMMENDATIONS FOR 95%+ ACCURACY:")
    print("-" * 70)

    best_50 = [cls for cls, cnt in class_counts.most_common() if cnt >= 50]
    best_30 = [cls for cls, cnt in class_counts.most_common() if cnt >= 30]
    best_20 = [cls for cls, cnt in class_counts.most_common() if cnt >= 20]
    best_15 = [cls for cls, cnt in class_counts.most_common() if cnt >= 15]

    if best_50:
        samples_50 = sum(class_counts[cls] for cls in best_50)
        print(f"\n🌟 OPTION 1: Use {len(best_50)} classes with ≥50 samples each")
        print(f"   → Total samples: {samples_50}")
        print(f"   → Expected accuracy: 95-98%")
        print(f"   → Quality: EXCELLENT - Best for production")

    if best_30:
        samples_30 = sum(class_counts[cls] for cls in best_30)
        print(f"\n✅ OPTION 2: Use {len(best_30)} classes with ≥30 samples each")
        print(f"   → Total samples: {samples_30}")
        print(f"   → Expected accuracy: 90-95%")
        print(f"   → Quality: VERY GOOD - Good balance")

    if best_20:
        samples_20 = sum(class_counts[cls] for cls in best_20)
        print(f"\n✅ OPTION 3: Use {len(best_20)} classes with ≥20 samples each")
        print(f"   → Total samples: {samples_20}")
        print(f"   → Expected accuracy: 85-92%")
        print(f"   → Quality: GOOD - Acceptable")

    if best_15:
        samples_15 = sum(class_counts[cls] for cls in best_15)
        print(f"\n⚠️  OPTION 4: Use {len(best_15)} classes with ≥15 samples each")
        print(f"   → Total samples: {samples_15}")
        print(f"   → Expected accuracy: 80-88%")
        print(f"   → Quality: FAIR - Risky")

    # Top classes
    print(f"\n📋 TOP 20 CLASSES BY SAMPLE COUNT:")
    for i, (cls, cnt) in enumerate(class_counts.most_common(20), 1):
        print(f"   {i:2}. {cls:<40} {cnt:>3} samples")

    # Bottom classes
    print(f"\n📋 BOTTOM 10 CLASSES BY SAMPLE COUNT:")
    for i, (cls, cnt) in enumerate(class_counts.most_common()[-10:], 1):
        print(f"   {i:2}. {cls:<40} {cnt:>3} samples")

    # Final recommendation
    print(f"\n" + "=" * 70)
    print("🎯 FINAL RECOMMENDATION:")
    print("=" * 70)

    if best_50:
        print(f"✅ Use OPTION 1: {len(best_50)} classes (≥50 samples)")
        print(f"   This gives you the BEST CHANCE at 95%+ accuracy")
    elif best_30:
        print(f"✅ Use OPTION 2: {len(best_30)} classes (≥30 samples)")
        print(f"   You can achieve 90-95% accuracy")
    elif best_20:
        print(f"⚠️  Use OPTION 3: {len(best_20)} classes (≥20 samples)")
        print(f"   You may achieve 85-92% accuracy")
    else:
        print(f"❌ Your dataset CANNOT achieve 95% accuracy")
        print(f"   You need to collect MORE DATA for each class")

    print(f"\n💡 To improve accuracy:")
    print(f"   1. Collect more videos for top classes (target: 50-100 per class)")
    print(f"   2. Use data augmentation aggressively")
    print(f"   3. Use Transformer model instead of LSTM")
    print(f"   4. Increase training epochs (50-100)")
    print(f"   5. Use ensemble models")

    # Save analysis
    analysis = {
        'total_classes': total_classes,
        'total_samples': total_samples,
        'distribution': {
            'min': int(counts_array.min()),
            'max': int(counts_array.max()),
            'mean': float(counts_array.mean()),
            'median': float(np.median(counts_array)),
            'std': float(counts_array.std())
        },
        'thresholds': {
            f'min_{t}': {
                'classes': len([c for c, cnt in class_counts.items() if cnt >= t]),
                'samples': sum(cnt for c, cnt in class_counts.items() if cnt >= t)
            }
            for t in thresholds
        },
        'top_classes': [
            {'class': cls, 'samples': cnt}
            for cls, cnt in class_counts.most_common(100)
        ]
    }

    with open('Logs/dataset_analysis.json', 'w') as f:
        json.dump(analysis, f, indent=2)

    print(f"\n📄 Detailed analysis saved to: Logs/dataset_analysis.json")
    print("=" * 70)


if __name__ == "__main__":
    analyze_dataset()