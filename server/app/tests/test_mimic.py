# test_mimic.py — chạy video MOET + webcam cùng lúc để so sánh
import cv2
import numpy as np
from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

cfg = InferenceConfig(
    confidence_threshold=0.1,
    window_size=120,   # ← phải là 120
    stride=10,
    cooldown_s=1.0,
    vote_window=3,     # ← giảm từ 5 xuống 3 cho dễ trigger
    vote_threshold=2,  # ← giảm từ 3 xuống 2
)
engine = VSLInferenceEngine(cfg)
engine.load()

# Mở video MOET để tham khảo
moet_video = cv2.VideoCapture('data/Dataset/Videos/D0001N.mp4')  # chọn từ muốn test
webcam = cv2.VideoCapture(0)

print("Nhìn video MOET bên trái, bắt chước ký bên phải\n")

while True:
    ret1, moet_frame = moet_video.read()
    ret2, cam_frame  = webcam.read()
    if not ret2: break
    if not ret1:
        moet_video.set(cv2.CAP_PROP_POS_FRAMES, 0)  # loop video
        _, moet_frame = moet_video.read()

    result = engine.push_frame(cam_frame)
    if result:
        print(f"✅ '{result.word}' conf={result.confidence:.3f}")

    # Resize để hiển thị cạnh nhau
    moet_show = cv2.resize(moet_frame, (400, 300))
    cam_show  = cv2.resize(cam_frame,  (400, 300))

    # Vẽ label kết quả lên cam
    word_display = result.word if result else "..."
    cv2.putText(cam_show, word_display, (10, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)

    combined = np.hstack([moet_show, cam_show])
    cv2.putText(combined, "MOET (mau theo)", (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,0), 2)
    cv2.putText(combined, "Webcam ban", (415, 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,0), 2)

    cv2.imshow('VSL Mirror Test', combined)
    key = cv2.waitKey(33) & 0xFF  # ~30fps
    if key == ord('q'): break
    if key == ord('r'): engine.reset()

moet_video.release()
webcam.release()
cv2.destroyAllWindows()