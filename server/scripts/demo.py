import cv2
import mediapipe as mp
import numpy as np
import websocket
import json
import threading
from PIL import Image, ImageDraw, ImageFont

SERVER_URL = "ws://localhost:8000/ws/predict"
FONT_PATH = "arial.ttf"

server_result = "Dang ket noi..."
confidence_score = 0.0


def on_message(ws, message):
    global server_result, confidence_score
    try:
        data = json.loads(message)
        if data['status'] == 'detected':
            server_result = data['text']
            confidence_score = float(data['conf'])
        elif data['status'] == 'listening':
            server_result = "Dang nghe..."
            confidence_score = float(data.get('conf', 0.0))
    except Exception as e:
        print(f"Lỗi data: {e}")


def on_error(ws, error):
    print(f"Lỗi WS: {error}")


def on_open(ws):
    print("✅ Đã kết nối Server!")


def extract_keypoints(results):
    N_UPPER_BODY_POSE = 25
    N_HAND_LANDMARKS = 21

    pose_kps = np.zeros((N_UPPER_BODY_POSE, 3))
    if results.pose_landmarks:
        for i in range(min(N_UPPER_BODY_POSE, len(results.pose_landmarks.landmark))):
            lm = results.pose_landmarks.landmark[i]
            pose_kps[i] = [lm.x, lm.y, lm.z]

    left_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))
    if results.left_hand_landmarks:
        left_hand_kps = np.array([
            [lm.x, lm.y, lm.z] for lm in results.left_hand_landmarks.landmark
        ])

    right_hand_kps = np.zeros((N_HAND_LANDMARKS, 3))
    if results.right_hand_landmarks:
        right_hand_kps = np.array([
            [lm.x, lm.y, lm.z] for lm in results.right_hand_landmarks.landmark
        ])

    keypoints = np.concatenate([pose_kps, left_hand_kps, right_hand_kps])

    return keypoints.flatten()


def put_vietnamese_text(img, text, position, font_size=30, color=(0, 255, 0)):
    img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img_pil)

    try:
        font = ImageFont.truetype(FONT_PATH, font_size)
    except IOError:
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
        except:
            font = ImageFont.load_default()
            print("Vietnamese not found!")

    draw.text(position, text, font=font, fill=color)
    return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)


def draw_styled_landmarks(image, results, mp_holistic, mp_drawing):
    if results.pose_landmarks:
        mp_drawing.draw_landmarks(
            image,
            results.pose_landmarks,
            mp_holistic.POSE_CONNECTIONS,
            mp_drawing.DrawingSpec(color=(80, 110, 10), thickness=2, circle_radius=2),
            mp_drawing.DrawingSpec(color=(80, 256, 121), thickness=2, circle_radius=1)
        )

    if results.left_hand_landmarks:
        mp_drawing.draw_landmarks(
            image,
            results.left_hand_landmarks,
            mp_holistic.HAND_CONNECTIONS,
            mp_drawing.DrawingSpec(color=(121, 22, 76), thickness=2, circle_radius=2),
            mp_drawing.DrawingSpec(color=(121, 44, 250), thickness=2, circle_radius=1)
        )

    if results.right_hand_landmarks:
        mp_drawing.draw_landmarks(
            image,
            results.right_hand_landmarks,
            mp_holistic.HAND_CONNECTIONS,
            mp_drawing.DrawingSpec(color=(245, 117, 66), thickness=2, circle_radius=2),
            mp_drawing.DrawingSpec(color=(245, 66, 230), thickness=2, circle_radius=1)
        )

    return image


def main():
    ws = websocket.WebSocketApp(
        SERVER_URL,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error
    )
    wst = threading.Thread(target=ws.run_forever)
    wst.daemon = True
    wst.start()

    mp_holistic = mp.solutions.holistic
    mp_drawing = mp.solutions.drawing_utils

    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    print("\n" + "=" * 60)
    print("🎥 WEBCAM STARTED")
    print("=" * 60)
    print("👋 Thực hiện cử chỉ trước camera")
    print("🚪 Nhấn 'q' để thoát")
    print("=" * 60 + "\n")

    frames_without_detection = 0

    with mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=1
    ) as holistic:

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.flip(frame, 1)

            image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image.flags.writeable = False
            results = holistic.process(image)
            image.flags.writeable = True
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

            image = draw_styled_landmarks(image, results, mp_holistic, mp_drawing)

            has_pose = results.pose_landmarks is not None
            has_hands = (results.left_hand_landmarks is not None or
                         results.right_hand_landmarks is not None)

            if not has_pose or not has_hands:
                frames_without_detection += 1
            else:
                frames_without_detection = 0

            if ws.sock and ws.sock.connected:
                kps = extract_keypoints(results)

                if kps.shape[0] == 201:
                    try:
                        ws.send(json.dumps({"landmarks": kps.tolist()}))
                    except Exception as e:
                        print(f"⚠️ Send error: {e}")
                else:
                    print(f"⚠️ Invalid keypoints shape: {kps.shape}")

            overlay = image.copy()
            cv2.rectangle(overlay, (0, 0), (image.shape[1], 80), (0, 0, 0), -1)
            image = cv2.addWeighted(overlay, 0.6, image, 0.4, 0)

            if confidence_score > 0.8:
                text_color = (0, 255, 0)
                status_text = "✓ High Confidence"
            elif confidence_score > 0.6:
                text_color = (0, 255, 255)
                status_text = "~ Medium Confidence"
            else:
                text_color = (0, 165, 255)
                status_text = "? Low Confidence"

            display_text = f"AI: {server_result}"
            image = put_vietnamese_text(
                image, display_text, (20, 15),
                font_size=36, color=text_color
            )

            conf_width = int(300 * confidence_score)
            cv2.rectangle(image, (20, 50), (20 + conf_width, 60), text_color, -1)
            cv2.rectangle(image, (20, 50), (320, 60), (255, 255, 255), 2)

            image = put_vietnamese_text(
                image, f"{confidence_score:.1%}", (330, 40),
                font_size=18, color=(255, 255, 255)
            )

            if frames_without_detection > 10:
                warning_text = "⚠ Không phát hiện người! Di chuyển vào khung hình"
                image = put_vietnamese_text(
                    image, warning_text, (20, image.shape[0] - 80),
                    font_size=24, color=(0, 0, 255)
                )

            status_y = image.shape[0] - 40
            pose_status = "✓" if has_pose else "✗"
            hands_status = "✓" if has_hands else "✗"

            cv2.putText(
                image, f"Pose: {pose_status} | Hands: {hands_status} | Press Q to quit",
                (20, status_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1
            )

            cv2.imshow('SignConnect Demo - Fixed', image)

            # Handle keyboard
            if cv2.waitKey(10) & 0xFF == ord('q'):
                break

    cap.release()
    cv2.destroyAllWindows()
    print("\n✅ Đã đóng camera")


if __name__ == "__main__":
    main()