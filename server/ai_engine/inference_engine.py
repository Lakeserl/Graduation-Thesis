import torch
import numpy as np
import faiss
import pickle
from collections import deque, Counter
import json
import sys
import os

sys.path.append('.')
from train_model import SignLanguageEncoder


class SignRecognitionEngine:

    def __init__(
            self,
            model_path='sign_encoder_best.pth',
            index_path='sign_vector_store.index',
            metadata_path='metadata.pkl',
            label_map_path='data/Dataset_Processed/label_map.npy'
    ):
        print("🚀 Initializing SignRecognitionEngine...")

        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        print(f"   Device: {self.device}")

        print("📦 Loading model...")
        self.model = SignLanguageEncoder(
            input_dim=201,
            hidden_dim=256,
            embedding_dim=128
        )

        checkpoint = torch.load(model_path, map_location=self.device)

        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            self.model.load_state_dict(checkpoint['model_state_dict'])
            print(f"   ✅ Loaded checkpoint from epoch {checkpoint.get('epoch', 'unknown')}")
            if 'val_acc' in checkpoint:
                print(f"   Training accuracy: {checkpoint['val_acc']:.2f}%")
        else:
            self.model.load_state_dict(checkpoint)
            print("   ✅ Loaded model state_dict")

        self.model = self.model.to(self.device)
        self.model.eval()
        print(f"   ✅ Model ready")

        print("📚 Loading FAISS index...")
        if not os.path.exists(index_path):
            raise FileNotFoundError(f"FAISS index not found: {index_path}")

        self.index = faiss.read_index(index_path)
        print(f"   ✅ Loaded index: {self.index.ntotal:,} vectors")

        print("📋 Loading metadata...")
        if not os.path.exists(metadata_path):
            raise FileNotFoundError(f"Metadata not found: {metadata_path}")

        with open(metadata_path, 'rb') as f:
            self.metadata = pickle.load(f)

        print(f"   ✅ Metadata: {self.metadata['num_classes']:,} classes")

        print("🏷️  Loading label map...")

        if 'label_map' in self.metadata:
            self.label_map = self.metadata['label_map']
            print(f"   ✅ Loaded from metadata: {len(self.label_map)} labels")
        elif os.path.exists(label_map_path):
            try:
                if label_map_path.endswith('.npy'):
                    self.label_map = np.load(label_map_path, allow_pickle=True).item()
                elif label_map_path.endswith('.json'):
                    with open(label_map_path, 'r', encoding='utf-8') as f:
                        self.label_map = json.load(f)
                else:
                    try:
                        self.label_map = np.load(label_map_path, allow_pickle=True).item()
                    except:
                        with open(label_map_path, 'r', encoding='utf-8') as f:
                            self.label_map = json.load(f)
                print(f"   ✅ Loaded from file: {len(self.label_map)} labels")
            except Exception as e:
                print(f"   ⚠️ Error loading label map: {e}")
                self.label_map = None
        else:
            print(f"   ⚠️  Label map not found, using class IDs")
            self.label_map = None

        if self.label_map:
            self.id_to_label = {v: k for k, v in self.label_map.items()}
        else:
            self.id_to_label = {i: f"Class_{i}" for i in set(self.metadata['labels'])}

        self.landmark_buffer = deque(maxlen=60)
        self.prediction_history = deque(maxlen=5)

        print("✨ Engine ready!\n")

    def normalize_landmarks(self, landmarks):
        if len(landmarks.shape) == 1:
            landmarks = landmarks.reshape(1, -1)

        LEFT_SHOULDER_IDX = 11
        RIGHT_SHOULDER_IDX = 12

        normalized = []
        for frame_flat in landmarks:
            frame = frame_flat.reshape(-1, 3)

            ls = frame[LEFT_SHOULDER_IDX, :3]
            rs = frame[RIGHT_SHOULDER_IDX, :3]

            center = (ls + rs) / 2
            shoulder_width = np.linalg.norm(ls - rs)

            if shoulder_width < 1e-6:
                shoulder_width = 1.0

            normalized_frame = (frame - center) / shoulder_width
            normalized.append(normalized_frame.flatten())

        return np.array(normalized)

    def add_frame(self, landmarks):

        normalized = self.normalize_landmarks(landmarks)[0]
        self.landmark_buffer.append(normalized)

    def should_predict(self):
        return len(self.landmark_buffer) >= 30

    def predict(self, confidence_threshold=0.7):
        if len(self.landmark_buffer) < 30:
            return None, 0.0, None

        sequence = np.array(list(self.landmark_buffer))

        if len(sequence) < 60:
            # Pad with zeros
            pad_size = 60 - len(sequence)
            padding = np.zeros((pad_size, 201))
            sequence = np.vstack([sequence, padding])
        elif len(sequence) > 60:
            # Take last 60
            sequence = sequence[-60:]

        x = torch.FloatTensor(sequence).unsqueeze(0).to(self.device)

        with torch.no_grad():
            query_embedding = self.model(x).cpu().numpy()

        faiss.normalize_L2(query_embedding)

        distances, indices = self.index.search(query_embedding, k=5)

        top_idx = indices[0][0]
        top_distance = distances[0][0]

        confidence = float(top_distance)

        if confidence < confidence_threshold:
            return None, confidence, None

        class_id = self.metadata['labels'][top_idx]
        label_text = self.id_to_label.get(class_id, f"Unknown_{class_id}")

        return label_text, confidence, class_id

    def predict_smooth(self, confidence_threshold=0.7):
        label, confidence, class_id = self.predict(confidence_threshold)

        if label is None:
            return None, 0.0, None

        self.prediction_history.append((label, confidence, class_id))

        if len(self.prediction_history) < 3:
            return None, 0.0, None

        recent_labels = [l for l, c, cid in self.prediction_history]
        counter = Counter(recent_labels)
        most_common_label, count = counter.most_common(1)[0]

        if count >= 3:
            avg_confidence = np.mean([
                c for l, c, cid in self.prediction_history if l == most_common_label
            ])

            for l, c, cid in self.prediction_history:
                if l == most_common_label:
                    return most_common_label, avg_confidence, cid

        return None, 0.0, None

    def clear_buffer(self):
        self.landmark_buffer.clear()
        self.prediction_history.clear()

    def get_top_k_predictions(self, k=5, confidence_threshold=0.5):
        if len(self.landmark_buffer) < 30:
            return []

        sequence = np.array(list(self.landmark_buffer))

        if len(sequence) < 60:
            pad_size = 60 - len(sequence)
            sequence = np.vstack([sequence, np.zeros((pad_size, 201))])
        elif len(sequence) > 60:
            sequence = sequence[-60:]

        x = torch.FloatTensor(sequence).unsqueeze(0).to(self.device)

        with torch.no_grad():
            query_embedding = self.model(x).cpu().numpy()

        faiss.normalize_L2(query_embedding)

        distances, indices = self.index.search(query_embedding, k=k)

        results = []
        for dist, idx in zip(distances[0], indices[0]):
            confidence = float(dist)

            if confidence < confidence_threshold:
                continue

            class_id = self.metadata['labels'][idx]
            label_text = self.id_to_label.get(class_id, f"Unknown_{class_id}")

            results.append((label_text, confidence, class_id))

        return results

def main():

    print("=" * 60)
    print("TESTING SIGN LANGUAGE RECOGNITION ENGINE")
    print("=" * 60)

    try:
        engine = SignRecognitionEngine()
    except FileNotFoundError as e:
        print(f"\n❌ Error: {e}")
        print("\nMake sure you have:")
        print("  1. sign_encoder_best.pth (trained model)")
        print("  2. sign_vector_store.index (FAISS index)")
        print("  3. metadata.pkl (metadata file)")
        print("\nRun build_faiss_index.py first!")
        return
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        return

    test_sample_path = 'data/Dataset_Processed/0/0.npz'

    if not os.path.exists(test_sample_path):
        print(f"\n⚠️  Test sample not found: {test_sample_path}")
        print("Using first available sample...")

        data_dir = 'data/Dataset_Processed'
        for class_id in sorted(os.listdir(data_dir)):
            class_path = os.path.join(data_dir, class_id)
            if os.path.isdir(class_path):
                files = [f for f in os.listdir(class_path) if f.endswith(('.npy', '.npz'))]
                if files:
                    test_sample_path = os.path.join(class_path, files[0])
                    break

    print(f"\n📂 Loading test sample: {test_sample_path}")

    if test_sample_path.endswith('.npz'):
        data = np.load(test_sample_path)
        test_landmarks = data['sequence']
    else:
        test_landmarks = np.load(test_sample_path)

    print(f"   Shape: {test_landmarks.shape}")

    print("\n🎬 Simulating streaming...")
    for frame_idx, frame in enumerate(test_landmarks):
        engine.add_frame(frame)

        if engine.should_predict() and frame_idx % 5 == 0:
            label, confidence, class_id = engine.predict_smooth(confidence_threshold=0.6)

            if label:
                print(f"   Frame {frame_idx:2d}: ✓ {label} (confidence: {confidence:.3f})")

    print("\n🎯 Final top-5 predictions:")
    top_k = engine.get_top_k_predictions(k=5, confidence_threshold=0.5)

    if not top_k:
        print("   No predictions above threshold")
    else:
        for i, (label, conf, cid) in enumerate(top_k, 1):
            print(f"   {i}. {label:<30} confidence: {conf:.3f}")

    print("\n✅ Test complete!")
    print("=" * 60)


if __name__ == "__main__":
    main()