#!/usr/bin/env python3
"""
demo_enrollment.py — Demo đầy đủ cho nhận dạng thủ ngữ VSL
============================================================

Script này thực hiện 4 bước:
  1. CALIBRATE: Đo thông số body (đứng yên trước camera ~3s)
  2. RECORD:    Ký từng từ mẫu trước camera (mỗi từ 3 lần)
  3. FINE-TUNE: Điều chỉnh model cho phù hợp với bạn
  4. TEST:      Test thủ ngữ tự do qua webcam

Chạy:
    cd server
    python demo_enrollment.py --region bac
    python demo_enrollment.py --region bac --words "chào,cảmơn,xin lỗi"
    python demo_enrollment.py --region bac --skip-calibrate  # nếu đã calibrate

Phím tắt khi recording:
    SPACE = Bắt đầu/Kết thúc recording
    r     = Record lại lần cuối
    n     = Bỏ qua từ hiện tại
    q     = Thoát
"""

import cv2
import sys
import time
import json
import logging
import argparse
import numpy as np
from pathlib import Path
from collections import defaultdict

import os
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
os.environ['GLOG_minloglevel'] = '3'

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Step 1: Calibration
# ══════════════════════════════════════════════════════════════════════════════

def calibrate_webcam(cap, duration_s=5) -> list:
    """Thu thập frames để calibrate body. User đứng yên, đối diện camera."""
    print("\n" + "=" * 60)
    print("📐 STEP 1: CALIBRATION")
    print("=" * 60)
    print("Đứng đối diện camera, để lộ 2 vai.")
    print(f"Bắt đầu trong 3 giây...")
    print()

    # Countdown
    for i in range(3, 0, -1):
        ret, frame = cap.read()
        if ret:
            h, w = frame.shape[:2]
            cv2.putText(frame, f"Calibration starts in {i}...",
                        (50, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.2,
                        (0, 255, 255), 3)
            cv2.imshow("VSL Demo", frame)
        cv2.waitKey(1000)

    # Collect frames
    frames = []
    start = time.time()
    while time.time() - start < duration_s:
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(frame.copy())

        # Show progress
        elapsed = time.time() - start
        h, w = frame.shape[:2]
        progress = elapsed / duration_s
        cv2.rectangle(frame, (50, h - 60), (50 + int((w - 100) * progress), h - 40),
                      (0, 255, 0), -1)
        cv2.rectangle(frame, (50, h - 60), (w - 50, h - 40), (255, 255, 255), 2)
        cv2.putText(frame, f"Calibrating... {elapsed:.1f}/{duration_s}s",
                    (50, h - 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (0, 255, 0), 2)
        cv2.putText(frame, "Stand still, face camera",
                    (50, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0, 255, 255), 2)
        cv2.imshow("VSL Demo", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            return []

    print(f"✅ Collected {len(frames)} frames for calibration")
    return frames


# ══════════════════════════════════════════════════════════════════════════════
# Step 2: Record signs
# ══════════════════════════════════════════════════════════════════════════════

def record_signs(cap, words: list, samples_per_word: int = 3,
                 record_duration_s: float = 4.0) -> dict:
    """
    Cho user ký từng từ mẫu.
    Returns: {word: [[frames_attempt1], [frames_attempt2], ...]}
    """
    print("\n" + "=" * 60)
    print("🤟 STEP 2: RECORD SIGNS")
    print("=" * 60)
    print(f"Bạn sẽ ký {len(words)} từ, mỗi từ {samples_per_word} lần.")
    print(f"Mỗi lần ký kéo dài {record_duration_s}s.")
    print()
    print("Phím tắt:")
    print("  SPACE = Bắt đầu ký")
    print("  n     = Bỏ qua từ")
    print("  q     = Thoát")
    print()

    word_frames = {}

    for word_idx, word in enumerate(words):
        attempts = []
        attempt = 0

        while attempt < samples_per_word:
            # Show instructions
            print(f"\n  [{word_idx + 1}/{len(words)}] Từ: \"{word}\" "
                  f"(lần {attempt + 1}/{samples_per_word})")
            print(f"  Nhấn SPACE khi sẵn sàng ký...")

            # Wait for SPACE
            waiting = True
            while waiting:
                ret, frame = cap.read()
                if not ret:
                    break
                h, w = frame.shape[:2]

                # Draw instructions
                cv2.rectangle(frame, (0, 0), (w, 80), (40, 40, 40), -1)
                cv2.putText(frame,
                            f"Word: \"{word}\" ({attempt + 1}/{samples_per_word})",
                            (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                            (0, 255, 255), 2)
                cv2.putText(frame,
                            f"[{word_idx + 1}/{len(words)}] Press SPACE to start, N=skip, Q=quit",
                            (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                            (200, 200, 200), 1)

                cv2.imshow("VSL Demo", frame)
                key = cv2.waitKey(30) & 0xFF

                if key == ord(' '):
                    waiting = False
                elif key == ord('n'):
                    print(f"  ⏭️  Skipped \"{word}\"")
                    attempt = samples_per_word  # skip all attempts
                    waiting = False
                elif key == ord('q'):
                    return word_frames

            if attempt >= samples_per_word:
                break

            # Countdown 2s
            for countdown in range(2, 0, -1):
                ret, frame = cap.read()
                if ret:
                    h, w = frame.shape[:2]
                    cv2.putText(frame, f"Start signing \"{word}\" in {countdown}...",
                                (30, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                                (0, 0, 255), 3)
                    cv2.imshow("VSL Demo", frame)
                cv2.waitKey(1000)

            # Record
            recording_frames = []
            rec_start = time.time()
            print(f"  🔴 Recording... ({record_duration_s}s)")

            while time.time() - rec_start < record_duration_s:
                ret, frame = cap.read()
                if not ret:
                    break
                recording_frames.append(frame.copy())

                # Show recording UI
                h, w = frame.shape[:2]
                elapsed = time.time() - rec_start
                progress = elapsed / record_duration_s

                # Red recording indicator
                cv2.circle(frame, (30, 30), 12, (0, 0, 255), -1)
                cv2.putText(frame, f"REC \"{word}\" {elapsed:.1f}s",
                            (50, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                            (0, 0, 255), 2)
                # Progress bar
                cv2.rectangle(frame, (50, h - 30),
                              (50 + int((w - 100) * progress), h - 15),
                              (0, 0, 255), -1)
                cv2.rectangle(frame, (50, h - 30), (w - 50, h - 15),
                              (255, 255, 255), 2)

                cv2.imshow("VSL Demo", frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    return word_frames

            attempts.append(recording_frames)
            print(f"  ✅ Recorded {len(recording_frames)} frames")
            attempt += 1

        if attempts:
            word_frames[word] = attempts
            print(f"  📦 \"{word}\": {len(attempts)} recordings saved")

    return word_frames


# ══════════════════════════════════════════════════════════════════════════════
# Step 3: Fine-tune
# ══════════════════════════════════════════════════════════════════════════════

def do_finetune(user_id, region, calibration_frames, word_frames):
    """Run calibration + fine-tuning."""
    from app.pipelines.user_enrollment import (
        UserEnrollmentManager, EnrollmentConfig
    )

    print("\n" + "=" * 60)
    print("🧠 STEP 3: FINE-TUNING")
    print("=" * 60)

    cfg = EnrollmentConfig()
    manager = UserEnrollmentManager(cfg)

    # Calibrate
    print("\n📐 Calibrating body measurements...")
    profile = manager.calibrate(user_id, region, calibration_frames)
    print(f"  shoulder_width = {profile.shoulder_width_mean:.4f}")
    print(f"  arm_length     = {profile.arm_length_mean:.4f}")

    # Fine-tune
    # word_frames format: {word: [[frames_attempt1], [frames_attempt2]]}
    # Cần normalize word để match label_map (bỏ dấu cách)
    normalized_frames = {}
    for word, attempts in word_frames.items():
        normalized_word = word.replace(' ', '')
        normalized_frames[normalized_word] = attempts

    print(f"\n🎯 Fine-tuning with {len(normalized_frames)} words...")
    for word, attempts in normalized_frames.items():
        print(f"  \"{word}\": {len(attempts)} recordings")

    model_path = manager.finetune(user_id, normalized_frames)
    print(f"\n✅ Fine-tuned model saved: {model_path}")

    return model_path


# ══════════════════════════════════════════════════════════════════════════════
# Step 4: Test webcam
# ══════════════════════════════════════════════════════════════════════════════

def test_webcam(cap, user_id, region, model_path=None):
    """Test thủ ngữ tự do với model đã fine-tune."""
    from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

    print("\n" + "=" * 60)
    print("🧪 STEP 4: TEST WEBCAM")
    print("=" * 60)

    # Load model
    cfg = InferenceConfig(
        region               = region,
        model_path           = model_path,
        confidence_threshold = 0.15,   # thấp hơn cho fine-tuned model
        margin_threshold     = 0.01,
    )

    print("⏳ Loading model...")
    engine = VSLInferenceEngine(cfg)
    engine.load()

    # Apply user profile nếu có
    profile_path = Path('app/user_profiles') / f'{user_id}.json'
    if profile_path.exists():
        with open(profile_path) as f:
            profile = json.load(f)
        engine.set_user_profile({
            'shoulder_width_mean': profile['shoulder_width_mean'],
            'region': region,
        })
        print(f"✅ User profile loaded (shoulder={profile['shoulder_width_mean']:.4f})")

    n_classes = len(engine.id_to_word)
    print(f"✅ Model ready: {n_classes} classes")
    print()
    print("Bắt đầu ký thủ ngữ trước camera!")
    print("Phím: q=Thoát | r=Reset | SPACE=Pause")
    print("=" * 60)

    detected_words = []
    paused = False

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if paused:
                h, w = frame.shape[:2]
                cv2.putText(frame, "PAUSED (SPACE to resume)", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                cv2.imshow("VSL Demo", frame)
                key = cv2.waitKey(30) & 0xFF
                if key == ord(' '): paused = False
                elif key == ord('q'): break
                continue

            # Inference
            result = engine.push_frame(frame)

            if result:
                detected_words.append({
                    'word': result.word,
                    'confidence': result.confidence,
                    'time': time.strftime('%H:%M:%S'),
                })
                print(f"  ✅ \"{result.word}\" "
                      f"(confidence={result.confidence:.3f}, "
                      f"margin={result.margin:.3f})")

            # Draw UI
            h, w = frame.shape[:2]

            # Header
            cv2.rectangle(frame, (0, 0), (w, 35), (40, 40, 40), -1)
            cv2.putText(frame, f"VSL [{region.upper()}] | Detected: {len(detected_words)}",
                        (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (0, 255, 0), 2)

            # Buffer status
            buf_len = len(engine.buffer.buffer)
            signing = engine.buffer.signing
            status = "SIGNING" if signing else "idle"
            color = (0, 255, 0) if signing else (128, 128, 128)
            cv2.putText(frame, f"Buffer: {buf_len}/120 | {status}",
                        (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

            # Latest detection flash
            if result:
                cv2.rectangle(frame, (0, h - 70), (w, h), (0, 100, 0), -1)
                cv2.putText(frame,
                            f">>> {result.word} ({result.confidence:.0%})",
                            (10, h - 25), cv2.FONT_HERSHEY_SIMPLEX, 1.2,
                            (0, 255, 0), 3)

            # Detected words history
            elif detected_words:
                recent = detected_words[-6:]
                text = " → ".join([d['word'] for d in recent])
                cv2.rectangle(frame, (0, h - 35), (w, h), (40, 40, 40), -1)
                cv2.putText(frame, text, (10, h - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                            (0, 255, 255), 2)

            cv2.imshow("VSL Demo", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            elif key == ord('r'):
                engine.reset()
                detected_words.clear()
                print("\n  📌 [RESET]\n")
            elif key == ord(' '):
                paused = True

    except KeyboardInterrupt:
        pass

    # Summary
    print()
    print("=" * 60)
    print("📊 SESSION SUMMARY")
    print("=" * 60)
    if detected_words:
        print(f"  Total detections: {len(detected_words)}")
        print(f"  Sequence: {' → '.join([d['word'] for d in detected_words])}")
        print()
        # Word frequency
        freq = {}
        for d in detected_words:
            freq[d['word']] = freq.get(d['word'], 0) + 1
        for word, count in sorted(freq.items(), key=lambda x: -x[1]):
            print(f"    {word:25s}: {count}x")
    else:
        print("  No words detected")
    print("=" * 60)

    return detected_words


# ══════════════════════════════════════════════════════════════════════════════
# Quick test mode (no enrollment, just base model)
# ══════════════════════════════════════════════════════════════════════════════

def quick_test(cap, region):
    """Test nhanh với base model (không enrollment)."""
    print("\n" + "=" * 60)
    print("🚀 QUICK TEST (No enrollment, base model)")
    print("=" * 60)
    return test_webcam(cap, user_id="quick_test", region=region, model_path=None)


# ══════════════════════════════════════════════════════════════════════════════
# Main
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description='VSL Demo — Enrollment + Test')
    parser.add_argument('--region', type=str, default='bac',
                        choices=['bac', 'nam', 'trung'])
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--user-id', type=str, default='demo_user')
    parser.add_argument('--words', type=str, default=None,
                        help='Danh sách từ cách nhau bởi dấu phẩy. '
                             'VD: "chào,cảmơn,xin lỗi,bạn,tôi"')
    parser.add_argument('--samples', type=int, default=3,
                        help='Số lần ký mỗi từ (default: 3)')
    parser.add_argument('--record-duration', type=float, default=4.0,
                        help='Thời gian mỗi lần ký, seconds (default: 4)')
    parser.add_argument('--skip-calibrate', action='store_true',
                        help='Bỏ qua calibration (dùng profile cũ)')
    parser.add_argument('--skip-enroll', action='store_true',
                        help='Bỏ qua enrollment, test thẳng với base model')
    parser.add_argument('--test-only', action='store_true',
                        help='Chỉ test (dùng model đã fine-tune trước đó)')
    args = parser.parse_args()

    # Resolve word list
    if args.words:
        words = [w.strip() for w in args.words.split(',')]
    else:
        # Kiểm tra label_map để tìm 10 từ phổ biến mà model biết
        label_map_path = f'data/Dataset_Processed_v3/label_map_{args.region}.json'
        try:
            with open(label_map_path) as f:
                label_map = json.load(f)
            # Default words — phải có trong label_map (đã verify)
            default_words = [
                'chào', 'chàomừng', 'xinlỗi', 'bạn', 'giúpđỡ',
                'cha', 'ănuống', 'bạntrai', 'bạngái', 'chamẹ'
            ]
            words = [w for w in default_words if w in label_map]
            if not words:
                # Fallback: lấy 10 từ đầu tiên từ label_map
                words = list(label_map.keys())[:10]
        except FileNotFoundError:
            words = ['chào', 'cảmơn', 'xinlỗi', 'bạn', 'tôi']

    print("=" * 60)
    print("🤟 VSL Sign Language Demo")
    print("=" * 60)
    print(f"  Region    : {args.region}")
    print(f"  User ID   : {args.user_id}")
    print(f"  Camera    : {args.camera}")
    print(f"  Words     : {words}")
    print(f"  Samples   : {args.samples}/word")
    print()

    # Open camera
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"❌ Không mở được camera {args.camera}")
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    # Fullscreen window
    cv2.namedWindow("VSL Demo", cv2.WINDOW_NORMAL)
    cv2.setWindowProperty("VSL Demo", cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    try:
        if args.skip_enroll:
            # Quick test mode
            quick_test(cap, args.region)

        elif args.test_only:
            # Test-only mode — dùng model đã fine-tune
            user_model = f'app/models/users/vsl_bilstm_{args.region}_{args.user_id}.pth'
            if not Path(user_model).exists():
                print(f"⚠️  User model không tồn tại: {user_model}")
                print("   Sử dụng base model thay thế...")
                user_model = None
            test_webcam(cap, args.user_id, args.region, model_path=user_model)

        else:
            # Full enrollment flow
            # Step 1: Calibrate
            if args.skip_calibrate:
                profile_path = Path('app/user_profiles') / f'{args.user_id}.json'
                if profile_path.exists():
                    print(f"📌 Using existing profile: {profile_path}")
                    calibration_frames = None
                else:
                    print("⚠️  No existing profile, running calibration...")
                    calibration_frames = calibrate_webcam(cap, duration_s=5)
            else:
                calibration_frames = calibrate_webcam(cap, duration_s=5)

            if calibration_frames is not None and len(calibration_frames) < 30:
                print("❌ Calibration thất bại (không đủ frames)")
                return

            # Step 2: Record signs
            word_frames = record_signs(
                cap, words,
                samples_per_word=args.samples,
                record_duration_s=args.record_duration,
            )

            if not word_frames:
                print("❌ Không có recordings nào!")
                return

            print(f"\n📦 Total recordings: "
                  f"{sum(len(v) for v in word_frames.values())}")

            # Step 3: Fine-tune
            if calibration_frames is None:
                # Load existing calibration, just fine-tune
                from app.pipelines.user_enrollment import (
                    UserEnrollmentManager, EnrollmentConfig
                )
                manager = UserEnrollmentManager(EnrollmentConfig())
                normalized_frames = {}
                for word, attempts in word_frames.items():
                    normalized_word = word.replace(' ', '')
                    normalized_frames[normalized_word] = attempts

                model_path = manager.finetune(args.user_id, normalized_frames)
            else:
                model_path = do_finetune(
                    args.user_id, args.region,
                    calibration_frames, word_frames,
                )

            # Step 4: Test
            print("\n🎉 Fine-tuning hoàn tất! Bắt đầu test...")
            time.sleep(1)
            test_webcam(cap, args.user_id, args.region, model_path=model_path)

    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
