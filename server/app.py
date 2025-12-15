"""
Sign Language Recognition - Streamlit App
Real-time recognition using webcam or video upload
"""
import streamlit as st
import cv2
import numpy as np
from tensorflow import keras
import yaml
import json
import os
from collections import deque
import tempfile

# Add src to path
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))
from src.utils.mediapipe_utils import KeypointExtractor, normalize_keypoints, draw_landmarks_on_frame

# Page config
st.set_page_config(
    page_title="Sign Language Recognition",
    page_icon="🤟",
    layout="wide"
)

# Custom CSS
st.markdown("""
<style>
.big-font {
    font-size: 50px !important;
    font-weight: bold;
    color: #1f77b4;
}
.prediction-box {
    padding: 20px;
    border-radius: 10px;
    background-color: #f0f2f6;
    margin: 10px 0;
}
.confidence-bar {
    height: 30px;
    background-color: #1f77b4;
    border-radius: 5px;
    transition: width 0.3s;
}
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def load_config():
    """Load configuration"""
    config_path = 'config/config.yaml'
    if not os.path.exists(config_path):
        st.error(f"Config file not found: {config_path}")
        st.stop()

    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


@st.cache_resource
def load_model_and_labels(config):
    """Load trained model and label map"""
    # Load model
    model_path = os.path.join(config['paths']['models'], 'final_model.keras')
    if not os.path.exists(model_path):
        model_path = os.path.join(config['paths']['checkpoints'], 'best_model.keras')

    if not os.path.exists(model_path):
        st.error(f"Model not found at {model_path}")
        st.error("Please train the model first using: python src/train.py")
        st.stop()

    model = keras.models.load_model(model_path)

    # Load label map
    label_map_path = os.path.join(config['paths']['logs'], 'label_map.json')
    if not os.path.exists(label_map_path):
        st.error(f"Label map not found at {label_map_path}")
        st.stop()

    with open(label_map_path, 'r') as f:
        label_map = json.load(f)

    # Reverse label map
    idx_to_label = {v: k for k, v in label_map.items()}

    return model, idx_to_label


@st.cache_resource
def load_keypoint_extractor(config):
    """Load MediaPipe keypoint extractor"""
    return KeypointExtractor(
        min_detection_confidence=config['mediapipe']['min_detection_confidence'],
        min_tracking_confidence=config['mediapipe']['min_tracking_confidence'],
        n_upper_body_landmarks=config['mediapipe']['n_upper_body_landmarks'],
        n_hand_landmarks=config['mediapipe']['n_hand_landmarks']
    )


class SignLanguageRecognizer:
    """Real-time sign language recognizer"""

    def __init__(self, model, idx_to_label, extractor, config):
        self.model = model
        self.idx_to_label = idx_to_label
        self.extractor = extractor
        self.config = config

        # Sequence buffer
        self.sequence_length = config['sequence']['target_length']
        self.keypoints_buffer = deque(maxlen=self.sequence_length)

        # Prediction smoothing
        self.smoothing_window = config['inference']['smoothing_window']
        self.predictions_buffer = deque(maxlen=self.smoothing_window)

        self.confidence_threshold = config['inference']['confidence_threshold']

    def reset(self):
        """Reset buffers"""
        self.keypoints_buffer.clear()
        self.predictions_buffer.clear()

    def process_frame(self, frame):
        """
        Process single frame and update buffers
        Returns: (processed_frame, prediction, confidence)
        """
        # Extract keypoints
        processed_frame, results = self.extractor.process_frame(frame)
        keypoints = self.extractor.extract_keypoints(results)

        # Validate keypoints
        if not self.extractor.validate_keypoints(keypoints):
            return processed_frame, None, 0.0

        # Add to buffer
        self.keypoints_buffer.append(keypoints)

        # Draw landmarks
        processed_frame = draw_landmarks_on_frame(processed_frame, keypoints)

        # Make prediction if buffer is full
        if len(self.keypoints_buffer) >= self.config['inference']['min_sequence_length']:
            prediction, confidence = self._predict()
            return processed_frame, prediction, confidence
        else:
            # Show buffer filling progress
            progress = len(self.keypoints_buffer) / self.sequence_length
            cv2.putText(
                processed_frame,
                f"Collecting frames: {len(self.keypoints_buffer)}/{self.sequence_length}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )
            return processed_frame, None, 0.0

    def _predict(self):
        """Make prediction from current buffer"""
        # Get current sequence
        sequence = list(self.keypoints_buffer)

        # Normalize
        sequence = normalize_keypoints(sequence)

        # Interpolate to target length if needed
        if len(sequence) != self.sequence_length:
            sequence = self._interpolate_sequence(sequence)

        # Convert to array
        sequence = np.array(sequence)
        sequence = np.expand_dims(sequence, axis=0)  # Add batch dimension

        # Predict
        predictions = self.model.predict(sequence, verbose=0)[0]

        # Get top prediction
        top_idx = np.argmax(predictions)
        confidence = predictions[top_idx]

        # Add to smoothing buffer
        self.predictions_buffer.append((top_idx, confidence))

        # Smooth predictions
        if len(self.predictions_buffer) >= self.smoothing_window:
            # Use majority voting
            pred_indices = [p[0] for p in self.predictions_buffer]
            pred_confidences = [p[1] for p in self.predictions_buffer]

            # Most common prediction
            from collections import Counter
            most_common = Counter(pred_indices).most_common(1)[0][0]
            avg_confidence = np.mean([c for i, c in zip(pred_indices, pred_confidences) if i == most_common])

            label = self.idx_to_label.get(most_common, "Unknown")

            # Only return if confidence is high enough
            if avg_confidence >= self.confidence_threshold:
                return label, avg_confidence

        return None, 0.0

    def _interpolate_sequence(self, sequence):
        """Interpolate sequence to target length"""
        from scipy.interpolate import interp1d

        if len(sequence) == 0:
            return None

        original_times = np.linspace(0, 1, len(sequence))
        target_times = np.linspace(0, 1, self.sequence_length)

        num_features = sequence[0].shape[0]
        interpolated = np.zeros((self.sequence_length, num_features))

        for feat_idx in range(num_features):
            feature_values = [frame[feat_idx] for frame in sequence]
            kind = 'cubic' if len(sequence) >= 4 else 'linear'
            interpolator = interp1d(
                original_times, feature_values,
                kind=kind, bounds_error=False, fill_value="extrapolate"
            )
            interpolated[:, feat_idx] = interpolator(target_times)

        return interpolated

    def predict_video(self, video_path):
        """Process entire video and return predictions"""
        cap = cv2.VideoCapture(video_path)

        predictions = []
        frames_processed = 0

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            _, prediction, confidence = self.process_frame(frame)

            if prediction and confidence > 0:
                predictions.append((prediction, confidence, frames_processed))

            frames_processed += 1

        cap.release()

        return predictions


def main():
    st.title("🤟 Sign Language Recognition")
    st.markdown("Real-time Vietnamese Sign Language Recognition using Deep Learning")

    # Load resources
    config = load_config()
    model, idx_to_label = load_model_and_labels(config)
    extractor = load_keypoint_extractor(config)

    # Initialize recognizer
    if 'recognizer' not in st.session_state:
        st.session_state.recognizer = SignLanguageRecognizer(
            model, idx_to_label, extractor, config
        )

    # Sidebar
    st.sidebar.header("⚙️ Settings")

    mode = st.sidebar.radio(
        "Recognition Mode",
        ["📹 Webcam", "📁 Upload Video", "ℹ️ About"]
    )

    if mode == "📹 Webcam":
        webcam_mode()
    elif mode == "📁 Upload Video":
        upload_mode()
    else:
        about_mode()


def webcam_mode():
    """Webcam real-time recognition"""
    st.header("📹 Webcam Recognition")

    col1, col2 = st.columns([2, 1])

    with col1:
        st.markdown("### Live Feed")

        # Placeholder for video
        video_placeholder = st.empty()

        # Control buttons
        col_btn1, col_btn2, col_btn3 = st.columns(3)

        with col_btn1:
            start_button = st.button("▶️ Start", type="primary")
        with col_btn2:
            stop_button = st.button("⏹️ Stop")
        with col_btn3:
            reset_button = st.button("🔄 Reset")

    with col2:
        st.markdown("### Prediction")
        prediction_placeholder = st.empty()
        confidence_placeholder = st.empty()

        st.markdown("### Instructions")
        st.info("""
        1. Click **Start** to begin
        2. Make sign language gestures
        3. Wait for prediction (collecting 60 frames)
        4. Prediction will appear on the right
        """)

    if reset_button:
        st.session_state.recognizer.reset()
        st.success("Buffers reset!")

    if start_button:
        cap = cv2.VideoCapture(0)

        if not cap.isOpened():
            st.error("Cannot access webcam. Please check your camera permissions.")
            return

        recognizer = st.session_state.recognizer
        recognizer.reset()

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # Process frame
            processed_frame, prediction, confidence = recognizer.process_frame(frame)

            # Convert BGR to RGB for display
            processed_frame = cv2.cvtColor(processed_frame, cv2.COLOR_BGR2RGB)

            # Display frame
            video_placeholder.image(processed_frame, channels="RGB", use_column_width=True)

            # Display prediction
            if prediction:
                prediction_placeholder.markdown(
                    f'<div class="prediction-box">'
                    f'<p class="big-font">{prediction}</p>'
                    f'</div>',
                    unsafe_allow_html=True
                )

                # Confidence bar
                confidence_placeholder.progress(float(confidence))
                confidence_placeholder.text(f"Confidence: {confidence:.2%}")
            else:
                prediction_placeholder.markdown(
                    '<div class="prediction-box"><p>Waiting for gesture...</p></div>',
                    unsafe_allow_html=True
                )

            # Check stop button
            if stop_button:
                break

        cap.release()


def upload_mode():
    """Upload video for recognition"""
    st.header("📁 Upload Video")

    uploaded_file = st.file_uploader(
        "Choose a video file",
        type=['mp4', 'avi', 'mov', 'mkv']
    )

    if uploaded_file is not None:
        # Save uploaded file temporarily
        tfile = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        tfile.write(uploaded_file.read())
        video_path = tfile.name

        # Display video
        st.video(uploaded_file)

        # Process button
        if st.button("🔍 Analyze Video", type="primary"):
            recognizer = st.session_state.recognizer
            recognizer.reset()

            with st.spinner("Processing video..."):
                predictions = recognizer.predict_video(video_path)

            if predictions:
                st.success(f"Found {len(predictions)} predictions!")

                # Display results
                st.subheader("Detected Signs:")

                # Aggregate predictions
                from collections import Counter
                pred_labels = [p[0] for p in predictions]
                pred_counts = Counter(pred_labels)

                for label, count in pred_counts.most_common(10):
                    avg_conf = np.mean([p[1] for p in predictions if p[0] == label])

                    col1, col2, col3 = st.columns([3, 1, 1])
                    with col1:
                        st.write(f"**{label}**")
                    with col2:
                        st.write(f"Count: {count}")
                    with col3:
                        st.write(f"Conf: {avg_conf:.2%}")
            else:
                st.warning("No signs detected in video. Try another video.")

        # Cleanup
        os.unlink(video_path)


def about_mode():
    """About page"""
    st.header("ℹ️ About")

    st.markdown("""
    ## Vietnamese Sign Language Recognition

    This application uses deep learning to recognize Vietnamese sign language in real-time.

    ### 🎯 Features
    - Real-time recognition from webcam
    - Video upload and batch processing
    - High accuracy with LSTM/Transformer models
    - Smooth predictions with temporal smoothing

    ### 🏗️ Architecture
    - **Pose Estimation**: MediaPipe Holistic
    - **Model**: Bidirectional LSTM / Transformer
    - **Sequence Length**: 60 frames
    - **Keypoints**: 67 landmarks (25 pose + 21×2 hands)

    ### 📊 Model Performance
    """)

    # Load and display metrics
    config = load_config()
    test_results_path = os.path.join(config['paths']['logs'], 'test_results.json')

    if os.path.exists(test_results_path):
        with open(test_results_path, 'r') as f:
            results = json.load(f)

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("Test Accuracy", f"{results.get('accuracy', 0):.2%}")
        with col2:
            st.metric("Top-5 Accuracy", f"{results.get('top_5_accuracy', 0):.2%}")
        with col3:
            label_map_path = os.path.join(config['paths']['logs'], 'label_map.json')
            with open(label_map_path, 'r') as f:
                label_map = json.load(f)
            st.metric("Number of Signs", len(label_map))

    st.markdown("""
    ### 👨‍💻 Usage Tips
    1. Ensure good lighting conditions
    2. Face the camera directly
    3. Make clear, deliberate gestures
    4. Wait for the model to collect enough frames
    5. Keep hands visible in the frame

    ### 🔧 Technical Details
    - Framework: TensorFlow 2.15
    - Pose Estimation: MediaPipe 0.10
    - UI: Streamlit
    - Python: 3.9+
    """)


if __name__ == "__main__":
    main()