#!/usr/bin/env python3
"""
test_webcam.py - Test VSL Sign Language Recognition với Webcam
==============================================================

Chạy:
    cd server
    python test_webcam.py --region bac
    python test_webcam.py --region bac --debug
    python test_webcam.py --region bac --confidence 0.15

Phím tắt:
    q     = Thoát
    r     = Reset buffer + lịch sử
    d     = Bật/tắt debug mode (hiện top-5 predictions)
    s     = Hiện thống kê
    SPACE = Pause/Resume
"""

import cv2
import sys
import time
import logging
import argparse
import numpy as np
from collections import deque

# Tắt log noise
import os
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
os.environ['GLOG_minloglevel'] = '3'

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description='VSL Webcam Test')
    parser.add_argument('--region', type=str, default='bac',
                        choices=['bac', 'nam', 'trung'],
                        help='Vùng miền: bac | nam | trung')
    parser.add_argument('--model', type=str, default=None,
                        help='Path tới .pth file (mặc định tìm theo region)')
    parser.add_argument('--confidence', type=float, default=0.15,
                        help='Confidence threshold (default: 0.15)')
    parser.add_argument('--margin', type=float, default=0.01,
                        help='Margin threshold (default: 0.01)')
    parser.add_argument('--window', type=int, default=120,
                        help='Window size (default: 120)')
    parser.add_argument('--cooldown', type=float, default=0.5,
                        help='Cooldown giữa 2 lần emit cùng từ (default: 0.5s)')
    parser.add_argument('--camera', type=int, default=0,
                        help='Camera ID (default: 0)')
    parser.add_argument('--debug', action='store_true',
                        help='Bật debug mode (hiện top-5 predictions)')
    parser.add_argument('--no-display', action='store_true',
                        help='Không hiện cửa sổ camera (chỉ terminal)')
    args = parser.parse_args()

    # ── Load engine ──────────────────────────────────────────────────────────
    from app.pipelines.inference import VSLInferenceEngine, InferenceConfig

    cfg = InferenceConfig(
        region               = args.region,
        model_path           = args.model,
        window_size          = args.window,
        confidence_threshold = args.confidence,
        margin_threshold     = args.margin,
        cooldown_s           = args.cooldown,
    )

    print("=" * 60)
    print("🤟 VSL Sign Language Webcam Test")
    print("=" * 60)
    print(f"  Region      : {cfg.region}")
    print(f"  Confidence  : {cfg.confidence_threshold}")
    print(f"  Margin      : {cfg.margin_threshold}")
    print(f"  Window      : {cfg.window_size} frames")
    print(f"  Cooldown    : {cfg.cooldown_s}s")
    print()

    print("⏳ Loading model...")
    engine = VSLInferenceEngine(cfg)
    engine.load()

    n_classes = len(engine.id_to_word)
    print(f"✅ Model loaded: {n_classes} classes")
    print(f"   Background ID: {engine._bg_class_id}")
    print()

    # ── Open camera ──────────────────────────────────────────────────────────
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"❌ Không mở được camera {args.camera}")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    # Fullscreen window
    window_name = f'VSL [{cfg.region}]'
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"📷 Camera: {actual_w}x{actual_h}")
    print()
    print("Phím tắt: q=Thoát | r=Reset | d=Debug | s=Stats | SPACE=Pause")
    print("=" * 60)

    # ── State ────────────────────────────────────────────────────────────────
    debug_mode = args.debug
    paused = False
    detected_words = []
    frame_count = 0
    start_time = time.time()
    fps_history = deque(maxlen=30)
    last_frame_time = time.time()

    # ── Stats ────────────────────────────────────────────────────────────────
    stats = {
        'total_frames': 0,
        'landmark_frames': 0,  # frames có landmarks
        'sign_frames': 0,      # frames không phải background
        'predictions': 0,
        'words': {},
    }

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("⚠️  Camera frame error")
                break

            frame_count += 1
            now = time.time()
            dt = now - last_frame_time
            last_frame_time = now
            if dt > 0:
                fps_history.append(1.0 / dt)

            if paused:
                cv2.putText(frame, "PAUSED (SPACE to resume)", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                if not args.no_display:
                    cv2.imshow(f'VSL [{cfg.region}]', frame)
                key = cv2.waitKey(30) & 0xFF
                if key == ord(' '):
                    paused = False
                elif key == ord('q'):
                    break
                continue

            stats['total_frames'] += 1

            # ── Inference ────────────────────────────────────────────────────
            result = engine.push_frame(frame)

            # ── Debug: track buffer stats ────────────────────────────────
            if engine.buffer.signing:
                stats['sign_frames'] += 1
            stats['landmark_frames'] += 1  # approx

            if result:
                stats['predictions'] += 1
                word = result.word
                stats['words'][word] = stats['words'].get(word, 0) + 1
                detected_words.append(word)

                # Terminal output
                print(f"  ✅ '{word}' "
                      f"(conf={result.confidence:.3f}, margin={result.margin:.3f})")

            # ── Draw overlay ─────────────────────────────────────────────────
            if not args.no_display:
                h, w_frame = frame.shape[:2]

                # FPS
                avg_fps = np.mean(fps_history) if fps_history else 0
                cv2.putText(frame, f"FPS: {avg_fps:.0f}", (w_frame - 120, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

                # Region
                cv2.putText(frame, f"Region: {cfg.region.upper()}",
                            (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                            (255, 200, 0), 2)

                # Buffer status
                buf_len = len(engine.buffer.buffer)
                signing = engine.buffer.signing
                sign_frames = engine.buffer.sign_frames
                status_color = (0, 255, 0) if signing else (128, 128, 128)
                cv2.putText(frame,
                            f"Buffer: {buf_len}/{cfg.window_size} "
                            f"| Sign: {sign_frames}f "
                            f"| {'SIGNING' if signing else 'idle'}",
                            (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                            status_color, 1)

                # Detected words (last 8)
                if detected_words:
                    text = " → ".join(detected_words[-8:])
                    # Background rectangle
                    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX,
                                                   0.7, 2)
                    cv2.rectangle(frame, (5, h - 40), (tw + 15, h - 5),
                                  (0, 0, 0), -1)
                    cv2.putText(frame, text, (10, h - 15),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                                (0, 255, 255), 2)

                # Latest prediction highlight
                if result:
                    cv2.putText(frame,
                                f">>> {result.word} ({result.confidence:.0%})",
                                (10, h - 55), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                                (0, 255, 0), 2)

                # Debug: top-5 predictions
                if debug_mode and result:
                    # Hiển thị top-5 dự đoán cho prediction vừa emit
                    # (không push lại buffer vì engine.push_frame đã xử lý)
                    cv2.putText(frame, "-- Top 5 --",
                                (w_frame - 300, 60),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                                (200, 200, 200), 1)

                cv2.imshow(f'VSL [{cfg.region}]', frame)

            # ── Key handling ─────────────────────────────────────────────────
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            elif key == ord('r'):
                engine.reset()
                detected_words.clear()
                stats['sign_frames'] = 0
                print("\n  📌 [RESET] Buffer cleared\n")
            elif key == ord('d'):
                debug_mode = not debug_mode
                print(f"  🔍 Debug mode: {'ON' if debug_mode else 'OFF'}")
            elif key == ord('s'):
                _print_stats(stats, frame_count, start_time)
            elif key == ord(' '):
                paused = True
                print("  ⏸️  Paused")

    except KeyboardInterrupt:
        print("\n\n⏹  Interrupted")

    finally:
        cap.release()
        cv2.destroyAllWindows()

    # ── Final summary ────────────────────────────────────────────────────────
    elapsed = time.time() - start_time
    print()
    print("=" * 60)
    print("📊 SESSION SUMMARY")
    print("=" * 60)
    print(f"  Duration    : {elapsed:.1f}s")
    print(f"  Frames      : {frame_count}")
    print(f"  Predictions : {stats['predictions']}")
    print(f"  Words       : {len(detected_words)}")

    if detected_words:
        print(f"\n  Detected sequence:")
        print(f"    {' → '.join(detected_words)}")

    if stats['words']:
        print(f"\n  Word frequency:")
        for word, count in sorted(stats['words'].items(),
                                   key=lambda x: -x[1]):
            print(f"    {word:30s}: {count}x")

    print("=" * 60)


def _print_stats(stats, frame_count, start_time):
    elapsed = time.time() - start_time
    landmark_pct = (stats['landmark_frames'] / max(stats['total_frames'], 1)) * 100
    sign_pct = (stats['sign_frames'] / max(stats['total_frames'], 1)) * 100

    print()
    print("  ─── STATS ───")
    print(f"  Frames      : {stats['total_frames']} ({elapsed:.1f}s)")
    print(f"  Landmarks   : {stats['landmark_frames']} ({landmark_pct:.0f}%)")
    print(f"  Sign frames : {stats['sign_frames']} ({sign_pct:.0f}%)")
    print(f"  Predictions : {stats['predictions']}")
    if stats['words']:
        print(f"  Words       : {stats['words']}")
    print("  ─────────────")
    print()


if __name__ == '__main__':
    main()
