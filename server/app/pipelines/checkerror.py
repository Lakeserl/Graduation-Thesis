import cv2, time
import numpy as np
from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

cfg = InferenceConfig(
    confidence_threshold=0.1,
    window_size=60,    # ← giảm từ 120 xuống 60
    stride=5,          # ← giảm stride
    cooldown_s=1.0,
)
engine = VSLInferenceEngine(cfg)
engine.load()

cap = cv2.VideoCapture(0)
print("Ký 1 từ LIÊN TỤC trong 5 giây, không hạ tay\n")

while True:
    ret, frame = cap.read()
    if not ret: break

    result = engine.push_frame(frame)
    if result:
        print(f"→ '{result.word}' conf={result.confidence:.3f}")

    # Overlay hướng dẫn lên màn hình
    lm = engine.extractor.extract(frame)
    buf_len = len(engine.buffer.buffer)
    pct = buf_len / cfg.window_size * 100

    # Thanh progress
    bar_w = int(pct * 3)
    cv2.rectangle(frame, (10, 10), (10 + bar_w, 30),
                  (0, 255, 0) if pct >= 100 else (0, 165, 255), -1)
    cv2.putText(frame, f"Buffer: {buf_len}/{cfg.window_size}",
                (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,255), 2)

    cv2.imshow('VSL Debug', frame)
    if cv2.waitKey(1) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()