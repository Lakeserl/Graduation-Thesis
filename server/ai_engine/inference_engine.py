import cv2
import numpy as np
import mediapipe as mp
import torch
import faiss
import pickle
from collections import Counter

# Import model
from train_model import SignLanguageEncoder


class ImprovedSignLanguageInference:
    def __init__(self,
                 model_path='data/sign_encoder_best.pth',
                 index_path='data/sign_vector_store.index',
                 metadata_path='data/metadata.pkl',
                 confidence_threshold=0.65):

        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.confidence_threshold = confidence_threshold

        # Load model
        self.model = SignLanguageEncoder(input_dim=201, hidden_dim=256, embedding_dim=128)
        checkpoint = torch.load(model_path, map_location=self.device)

        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            self.model.load_state_dict(checkpoint['model_state_dict'])
        else:
            self.model.load_state_dict(checkpoint)

        self.model.to(self.device)
        self.model.eval()

        # Load FAISS index
        self.index = faiss.read_index(index_path)

        # Load metadata
        with open(metadata_path, 'rb') as f:
            self.metadata = pickle.load(f)

        self.label_map = self.metadata.get('label_map', {})

        # Create reverse mapping: class_id -> label_text
        self.id_to_label = {}
        for label_text, class_id in self.label_map.items():
            self.id_to_label[class_id] = label_text

        # Mediapipe
        self.mp_holistic = mp.solutions.holistic
        self.holistic = self.mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
        )

        print(f"✅ Model loaded: {len(self.label_map)} classes")
        print(f"✅ FAISS index: {self.index.ntotal} vectors")
        print(f"✅ Confidence threshold: {self.confidence_threshold}")

    def extract_keypoints(self, results):
        """Extract landmarks từ MediaPipe"""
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

    def normalize_landmarks(self, sequence):
        """Normalize theo vai (giống preprocessing)"""
        LEFT_SHOULDER_IDX = 11
        RIGHT_SHOULDER_IDX = 12

        normalized_sequence = []

        for frame_flat in sequence:
            frame = frame_flat.reshape(-1, 3)

            ls = frame[LEFT_SHOULDER_IDX, :3]
            rs = frame[RIGHT_SHOULDER_IDX, :3]

            center = (ls + rs) / 2
            shoulder_width = np.linalg.norm(ls - rs)

            if shoulder_width < 1e-6:
                shoulder_width = 1.0

            normalized_frame = (frame - center) / shoulder_width
            normalized_sequence.append(normalized_frame.flatten())

        return np.array(normalized_sequence)

    def interpolate_to_60_frames(self, sequence, target_len=60):
        """Interpolate về 60 frames"""
        from scipy.interpolate import interp1d

        if len(sequence) < 2:
            return np.zeros((target_len, sequence.shape[1]))

        if len(sequence) == target_len:
            return sequence

        x_old = np.linspace(0, 1, len(sequence))
        x_new = np.linspace(0, 1, target_len)

        interpolated = np.zeros((target_len, sequence.shape[1]))

        for feature_idx in range(sequence.shape[1]):
            f = interp1d(x_old, sequence[:, feature_idx], kind='linear')
            interpolated[:, feature_idx] = f(x_new)

        return interpolated

    def process_video(self, video_path):
        """Process video và extract sequence"""
        cap = cv2.VideoCapture(video_path)
        raw_sequence = []

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            # Convert to RGB
            image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image.flags.writeable = False
            results = self.holistic.process(image)

            # Extract keypoints
            keypoints = self.extract_keypoints(results)
            raw_sequence.append(keypoints)

        cap.release()

        if len(raw_sequence) < 5:
            raise ValueError("Video quá ngắn! Cần ít nhất 5 frames")

        raw_sequence = np.array(raw_sequence)

        # Normalize
        normalized = self.normalize_landmarks(raw_sequence)

        # Interpolate to 60 frames
        sequence_60 = self.interpolate_to_60_frames(normalized, 60)

        return sequence_60

    def predict_with_debug(self, sequence, k=10):
        """
        Predict với debug info chi tiết

        Args:
            sequence: (60, 201) normalized landmarks
            k: số lượng neighbors để check

        Returns:
            dict với thông tin chi tiết
        """
        # Convert to tensor
        x = torch.FloatTensor(sequence).unsqueeze(0).to(self.device)

        # Get embedding
        with torch.no_grad():
            embedding = self.model(x).cpu().numpy()

        # Normalize embedding (critical!)
        faiss.normalize_L2(embedding)

        # Search top-k
        distances, indices = self.index.search(embedding, k)

        # Get labels của top-k
        top_labels = [self.metadata['labels'][idx] for idx in indices[0]]
        top_scores = distances[0]

        # Majority voting trong top-5
        top5_labels = top_labels[:5]
        label_counts = Counter(top5_labels)
        predicted_class_id = label_counts.most_common(1)[0][0]

        # Lấy tên label
        predicted_label = self.id_to_label.get(predicted_class_id, f"Unknown_{predicted_class_id}")

        # Top-1 confidence
        top1_confidence = float(top_scores[0])

        # Check confidence threshold
        is_confident = top1_confidence >= self.confidence_threshold

        # Tính consistency (bao nhiêu % trong top-5 cùng class)
        consistency = label_counts.most_common(1)[0][1] / 5.0

        # Gap giữa top-1 và top-2
        gap = top_scores[0] - top_scores[1] if len(top_scores) > 1 else 1.0

        # Debug info
        debug_info = {
            'top_k_predictions': [
                {
                    'rank': i + 1,
                    'class_id': int(top_labels[i]),
                    'label': self.id_to_label.get(top_labels[i], f"Unknown_{top_labels[i]}"),
                    'score': float(top_scores[i])
                }
                for i in range(min(k, len(top_labels)))
            ],
            'top5_consistency': f"{consistency * 100:.1f}%",
            'top1_top2_gap': f"{gap:.4f}"
        }

        # Rejection reasons
        rejection_reasons = []
        if top1_confidence < self.confidence_threshold:
            rejection_reasons.append(f"Low confidence ({top1_confidence:.2%} < {self.confidence_threshold:.2%})")
        if gap < 0.05:
            rejection_reasons.append(f"Ambiguous (gap={gap:.4f})")
        if consistency < 0.6:
            rejection_reasons.append(f"Inconsistent top-5 ({consistency * 100:.0f}%)")

        return {
            'status': 'accepted' if is_confident and not rejection_reasons else 'rejected',
            'predicted_class_id': int(predicted_class_id),
            'predicted_label': predicted_label,
            'confidence': top1_confidence,
            'rejection_reasons': rejection_reasons if rejection_reasons else None,
            'debug': debug_info
        }

    def predict_video(self, video_path, verbose=True):
        """
        Predict từ video file
        """
        # Process video
        sequence = self.process_video(video_path)

        # Predict
        result = self.predict_with_debug(sequence, k=10)

        if verbose:
            self._print_result(result)

        return result

    def _print_result(self, result):
        """In kết quả đẹp"""
        print("\n" + "=" * 60)
        print("🎯 PREDICTION RESULT")
        print("=" * 60)

        if result['status'] == 'accepted':
            print(f"✅ Status: ACCEPTED")
            print(f"📝 Prediction: {result['predicted_label']}")
            print(f"🎲 Confidence: {result['confidence']:.2%}")
        else:
            print(f"❌ Status: REJECTED")
            print(f"⚠️  Reasons:")
            for reason in result['rejection_reasons']:
                print(f"   - {reason}")
            print(f"\n💡 Best guess: {result['predicted_label']} ({result['confidence']:.2%})")

        print(f"\n📊 Top-5 consistency: {result['debug']['top5_consistency']}")
        print(f"📏 Top-1 vs Top-2 gap: {result['debug']['top1_top2_gap']}")

        print(f"\n🔝 Top-10 predictions:")
        for pred in result['debug']['top_k_predictions'][:10]:
            marker = "👉" if pred['rank'] == 1 else "  "
            print(f"{marker} {pred['rank']:2d}. {pred['label']:25s} - Score: {pred['score']:.4f}")

        print("=" * 60 + "\n")


# ==========================================
# DEBUGGING TOOLS
# ==========================================

def verify_label_map(metadata_path='data/metadata.pkl'):
    """Kiểm tra label map có đúng không"""
    print("\n🔍 VERIFYING LABEL MAP...")
    print("=" * 60)

    with open(metadata_path, 'rb') as f:
        metadata = pickle.load(f)

    label_map = metadata.get('label_map', {})

    print(f"Total classes: {len(label_map)}")
    print("\nAll labels:")

    # Sort by class_id
    sorted_labels = sorted(label_map.items(), key=lambda x: x[1])

    for label_text, class_id in sorted_labels:
        # Count samples in this class
        count = sum(1 for l in metadata['labels'] if l == class_id)
        print(f"  {class_id:3d}: {label_text:30s} ({count} samples)")

    print("=" * 60)

    return label_map


def analyze_predictions(inference_engine, test_samples=5):
    """Test trên vài samples ngẫu nhiên từ dataset"""
    print("\n🧪 ANALYZING RANDOM SAMPLES...")
    print("=" * 60)

    metadata = inference_engine.metadata

    # Lấy random samples
    import random
    sample_indices = random.sample(range(len(metadata['labels'])), test_samples)

    for idx in sample_indices:
        sample_path = metadata['metadata'][idx]['path']
        true_label_id = metadata['labels'][idx]
        true_label = inference_engine.id_to_label.get(true_label_id, "Unknown")

        print(f"\n📁 Sample: {sample_path}")
        print(f"✅ True label: {true_label} (ID: {true_label_id})")

        # Load sequence
        sequence = np.load(sample_path)

        # Predict
        result = inference_engine.predict_with_debug(sequence, k=10)

        # Compare
        is_correct = result['predicted_class_id'] == true_label_id
        print(f"🎯 Predicted: {result['predicted_label']} (ID: {result['predicted_class_id']})")
        print(f"📊 Result: {'✅ CORRECT' if is_correct else '❌ WRONG'}")
        print(f"🎲 Confidence: {result['confidence']:.2%}")

        if not is_correct:
            print(f"\n⚠️  Top-5 predictions:")
            for pred in result['debug']['top_k_predictions'][:5]:
                marker = "✓" if pred['class_id'] == true_label_id else " "
                print(f"   {marker} {pred['rank']}. {pred['label']} - {pred['score']:.4f}")


# ==========================================
# MAIN USAGE
# ==========================================

if __name__ == "__main__":
    # 1. Verify label map first
    print("STEP 1: Verify Label Map")
    label_map = verify_label_map()

    # 2. Initialize inference engine
    print("\nSTEP 2: Initialize Inference Engine")
    inference = ImprovedSignLanguageInference(
        confidence_threshold=0.65  # Có thể điều chỉnh 0.5-0.8
    )

    # 3. Analyze random samples
    print("\nSTEP 3: Analyze Random Samples")
    analyze_predictions(inference, test_samples=10)

    # 4. Test trên video mới (nếu có)
    print("\n" + "=" * 60)
    print("READY FOR REAL-TIME INFERENCE!")
    print("=" * 60)
    print("\nUsage:")
    print("  result = inference.predict_video('path/to/video.mp4')")