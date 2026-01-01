from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from collections import deque, Counter
import json
import numpy as np
from app.services.ai_engine import ai_service
from app.core.config import settings
from app.utils.normalization import normalize_landmarks

router = APIRouter()


@router.websocket("/predict")
async def websocket_ai_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("🔌 AI Client Connected")

    # Buffer riêng cho mỗi client
    buffer = deque(maxlen=settings.SEQUENCE_LENGTH)
    history = deque(maxlen=settings.SMOOTHING_WINDOW)
 
    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)

            if "landmarks" in payload:
                # 1. Normalize & Buffer
                norm = normalize_landmarks(payload["landmarks"])
                buffer.append(norm)

                response = {"text": "", "conf": 0.0, "status": "listening"}

                # 2. Predict khi đủ frame
                if len(buffer) == settings.SEQUENCE_LENGTH:
                    text, score = ai_service.predict(list(buffer))

                    # 3. Smoothing
                    if score > settings.CONFIDENCE_THRESHOLD:
                        history.append(text)
                    else:
                        history.append(None)

                    # Logic xác nhận: Nếu 3/5 lần gần nhất cùng 1 từ -> Chốt
                    most_common = Counter(history).most_common(1)
                    if most_common and most_common[0][0]:
                        final_text = most_common[0][0]
                        if most_common[0][1] >= 3:
                            response = {
                                "text": final_text,
                                "conf": round(score, 2),
                                "status": "detected"
                            }

                await websocket.send_json(response)

    except WebSocketDisconnect:
        print("❌ AI Client Disconnected")
    except Exception as e:
        print(f"⚠️ Error: {e}")
