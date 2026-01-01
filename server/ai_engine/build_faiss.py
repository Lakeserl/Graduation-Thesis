import torch
import numpy as np
import faiss
import os
from tqdm import tqdm
import pickle
import sys
from collections import Counter

# Add model import
sys.path.append('.')
from train_model import SignLanguageEncoder


def build_faiss_index(
        model_path='data/sign_encoder_best.pth',
        data_dir='data/Dataset_Processed',
        output_index='data/sign_vector_store.index',
        output_metadata='data/metadata.pkl',
        label_map_path=None
):


    print("=" * 60)
    print("BUILDING FAISS INDEX FOR SIGN LANGUAGE RECOGNITION")
    print("=" * 60)

    print("\n📦 Loading model...")
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    model = SignLanguageEncoder(
        input_dim=201,
        hidden_dim=256,
        embedding_dim=128
    )

    checkpoint = torch.load(model_path, map_location=device)

    if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
        model.load_state_dict(checkpoint['model_state_dict'])
        print(f"✅ Loaded checkpoint from epoch {checkpoint.get('epoch', 'unknown')}")
        if 'val_acc' in checkpoint:
            print(f"   Training accuracy: {checkpoint['val_acc']:.2f}%")
    else:
        model.load_state_dict(checkpoint)
        print("✅ Loaded model state_dict")

    model = model.to(device)
    model.eval()
    print(f"✅ Model ready on {device}")

    print("\n📂 Scanning dataset...")
    all_samples = []
    all_labels = []
    all_metadata = []

    if not os.path.exists(data_dir):
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    try:
        class_ids = sorted(
            [d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d))],
            key=lambda x: int(x)
        )
    except ValueError:
        class_ids = sorted(
            [d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d))]
        )

    print(f"   Found {len(class_ids)} class directories")

    samples_per_class = Counter()

    for class_id_str in tqdm(class_ids, desc="Scanning classes"):
        class_dir = os.path.join(data_dir, class_id_str)

        files = [f for f in os.listdir(class_dir) if f.endswith(('.npy', '.npz'))]

        for file_name in files:
            file_path = os.path.join(class_dir, file_name)
            all_samples.append(file_path)
            all_labels.append(int(class_id_str))
            all_metadata.append({
                'class_id': int(class_id_str),
                'filename': file_name,
                'path': file_path
            })
            samples_per_class[int(class_id_str)] += 1

    print(f"✅ Found {len(all_samples)} samples from {len(set(all_labels))} classes")
    print(f"   Samples per class: min={min(samples_per_class.values())}, max={max(samples_per_class.values())}")

    # ==========================================
    # 3. GENERATE EMBEDDINGS
    # ==========================================
    print("\n🔮 Generating embeddings...")
    all_embeddings = []
    failed_samples = []

    with torch.no_grad():
        for idx, sample_path in enumerate(tqdm(all_samples, desc="Encoding")):
            try:
                # Load landmarks
                if sample_path.endswith('.npz'):
                    data = np.load(sample_path)
                    landmarks = data['sequence']
                else:
                    landmarks = np.load(sample_path)

                # Validate shape
                if landmarks.shape != (60, 201):
                    raise ValueError(f"Invalid shape: {landmarks.shape}")

                # Convert to tensor
                x = torch.FloatTensor(landmarks).unsqueeze(0).to(device)  # (1, 60, 201)

                # Get embedding
                embedding = model(x).cpu().numpy()[0]  # (128,)
                all_embeddings.append(embedding)

            except Exception as e:
                print(f"\n⚠️  Error encoding {sample_path}: {e}")
                failed_samples.append((idx, sample_path, str(e)))
                # Use zero vector as fallback
                all_embeddings.append(np.zeros(128, dtype=np.float32))

    if failed_samples:
        print(f"\n⚠️  Failed to encode {len(failed_samples)} samples")

    # Convert to numpy array
    embeddings_matrix = np.array(all_embeddings).astype('float32')
    print(f"\n✅ Embeddings shape: {embeddings_matrix.shape}")

    # Verify embeddings are normalized (from model)
    norms = np.linalg.norm(embeddings_matrix, axis=1)
    print(f"   Embedding norms: min={norms.min():.4f}, max={norms.max():.4f}, mean={norms.mean():.4f}")

    # ==========================================
    # 4. BUILD FAISS INDEX
    # ==========================================
    print("\n🔨 Building FAISS index...")
    dimension = embeddings_matrix.shape[1]  # 128

    # Use Inner Product index (equivalent to cosine similarity when vectors are normalized)
    index = faiss.IndexFlatIP(dimension)

    # Normalize embeddings (L2 normalization) - Critical for cosine similarity!
    faiss.normalize_L2(embeddings_matrix)

    # Add vectors to index
    index.add(embeddings_matrix)

    print(f"✅ FAISS index created: {index.ntotal} vectors")

    # ==========================================
    # 5. SAVE INDEX & METADATA
    # ==========================================
    print(f"\n💾 Saving FAISS index to {output_index}...")
    faiss.write_index(index, output_index)

    print(f"💾 Preparing metadata...")
    metadata = {
        'labels': all_labels,
        'metadata': all_metadata,
        'num_samples': len(all_samples),
        'num_classes': len(set(all_labels)),
        'embedding_dim': dimension,
        'failed_samples': failed_samples
    }

    # ==========================================
    # 6. LOAD LABEL MAP (NPY ONLY)
    # ==========================================
    print("\n🏷️  Loading label map...")

    # Auto-detect label_map.npy in data directory
    if label_map_path is None:
        label_map_path = os.path.join(data_dir, 'label_map.npy')

    label_map = None

    if os.path.exists(label_map_path):
        try:
            # Load .npy file
            label_map_raw = np.load(label_map_path, allow_pickle=True).item()

            # Convert numpy int64 → Python int (for pickle compatibility)
            label_map = {str(k): int(v) for k, v in label_map_raw.items()}

            print(f"✅ Loaded label map from: {label_map_path}")
            print(f"   Total labels: {len(label_map)}")

            # Preview sample labels
            print("   Sample labels:")
            sample_items = list(label_map.items())[:5]
            for label_text, label_id in sample_items:
                print(f"      {label_id}: {label_text}")

            # Add to metadata
            metadata['label_map'] = label_map

        except Exception as e:
            print(f"⚠️  Error loading label map: {e}")
            label_map = None
    else:
        print(f"⚠️  Label map not found at: {label_map_path}")
        print("   Will use class IDs instead")

    # Save metadata
    print(f"💾 Saving metadata to {output_metadata}...")
    with open(output_metadata, 'wb') as f:
        pickle.dump(metadata, f)

    if label_map is None:
        print("⚠️  Running without label map - predictions will show class IDs")

    # ==========================================
    # 7. STATISTICS & VERIFICATION
    # ==========================================
    print("\n" + "=" * 60)
    print("📊 INDEX STATISTICS")
    print("=" * 60)
    print(f"Total vectors: {index.ntotal:,}")
    print(f"Vector dimension: {dimension}")
    print(f"Number of classes: {len(set(all_labels)):,}")
    print(f"Index type: IndexFlatIP (Inner Product / Cosine Similarity)")
    print(f"Index file size: {os.path.getsize(output_index) / (1024 ** 2):.2f} MB")
    print(f"Metadata file size: {os.path.getsize(output_metadata) / (1024 ** 2):.2f} MB")
    if label_map:
        print(f"Label map entries: {len(label_map)}")
    print("=" * 60)

    # ==========================================
    # 8. TEST INDEX WITH RANDOM QUERIES
    # ==========================================
    print("\n🧪 Testing index with random queries...")

    for test_num in range(3):
        test_idx = np.random.randint(0, len(embeddings_matrix))
        test_embedding = embeddings_matrix[test_idx:test_idx + 1]

        distances, indices = index.search(test_embedding, k=5)

        print(f"\n🔍 Query {test_num + 1}: Sample {test_idx} (Class {all_labels[test_idx]})")
        if label_map:
            # Find label text for this class
            class_label = None
            for text, cid in label_map.items():
                if cid == all_labels[test_idx]:
                    class_label = text
                    break
            if class_label:
                print(f"   Label: {class_label}")

        print("   Top 5 matches:")
        for i, (dist, idx) in enumerate(zip(distances[0], indices[0])):
            same_class = "✓" if all_labels[idx] == all_labels[test_idx] else "✗"
            print(f"      {i + 1}. Sample {idx} (Class {all_labels[idx]}) {same_class} - Similarity: {dist:.4f}")

    # ==========================================
    # 9. COMPUTE ACCURACY
    # ==========================================
    print("\n🎯 Computing index accuracy (Top-1 and Top-5)...")

    # Sample random queries for speed
    test_size = min(1000, len(embeddings_matrix))
    test_indices = np.random.choice(len(embeddings_matrix), test_size, replace=False)

    correct_top1 = 0
    correct_top5 = 0

    for test_idx in tqdm(test_indices, desc="Testing accuracy"):
        query = embeddings_matrix[test_idx:test_idx + 1]
        true_label = all_labels[test_idx]

        # Search for top 6 (first one is the query itself)
        distances, indices = index.search(query, k=6)

        # Get top 5 labels (skip first which is itself)
        top_labels = [all_labels[idx] for idx in indices[0][1:]]

        # Check top-1
        if top_labels[0] == true_label:
            correct_top1 += 1

        # Check top-5
        if true_label in top_labels[:5]:
            correct_top5 += 1

    top1_acc = correct_top1 / test_size * 100
    top5_acc = correct_top5 / test_size * 100

    print(f"\n📊 Index Accuracy (on {test_size} random samples):")
    print(f"   Top-1 Accuracy: {top1_acc:.2f}%")
    print(f"   Top-5 Accuracy: {top5_acc:.2f}%")

    print("\n✅ FAISS INDEX BUILD COMPLETE!")
    print("=" * 60)

    return index, metadata


if __name__ == "__main__":
    try:
        print("\n🚀 Starting FAISS index building process...\n")
        index, metadata = build_faiss_index()

        print("\n" + "=" * 60)
        print("✨ SUCCESS! Index is ready for inference.")
        print("=" * 60)
        print("\nGenerated files:")
        print("  📁 sign_vector_store.index - FAISS index")
        print("  📁 metadata.pkl - Labels and metadata")
        print("\nYou can now use these files with inference_engine.py")
        print("=" * 60)

    except FileNotFoundError as e:
        print(f"\n❌ File not found: {e}")
        print("\nMake sure you have:")
        print("  1. Trained model: sign_encoder_best.pth")
        print("  2. Processed dataset: data/Dataset_Processed/")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback

        traceback.print_exc()