"""
Webcam evaluation script for VSLInferenceEngine.

Purpose:
- Evaluate webcam recognition with ground-truth words.
- Produce per-word/per-attempt results and summary accuracy.

Usage example:
  python tests/webcam_eval.py --region bac --words "chào,xinlỗi,cảmơn" --attempts 3 --capture-seconds 3
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Tuple
import sys

import cv2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.pipelines.inference import InferenceConfig, VSLInferenceEngine


@dataclass
class AttemptResult:
    expected_word: str
    attempt: int
    predicted_word: str
    is_correct: bool
    emitted_count: int
    top_candidates: List[Tuple[str, int, float]]


def normalize_word(word: str) -> str:
    return word.strip().lower().replace(" ", "")


def aggregate_predictions(predictions: List[Tuple[str, float]]) -> Tuple[str, List[Tuple[str, int, float]]]:
    """
    Aggregate emitted predictions from one signing attempt.
    Returns:
      - selected predicted word
      - top candidates as (word, count, avg_conf)
    """
    if not predictions:
        return "__no_prediction__", []

    bucket = defaultdict(list)
    for w, c in predictions:
        bucket[w].append(float(c))

    # Sort by count desc, then avg confidence desc.
    ranked = sorted(
        ((w, len(confs), sum(confs) / len(confs)) for w, confs in bucket.items()),
        key=lambda x: (x[1], x[2]),
        reverse=True,
    )
    return ranked[0][0], ranked


def run_attempt(
    cap: cv2.VideoCapture,
    engine: VSLInferenceEngine,
    expected_word: str,
    attempt_idx: int,
    capture_seconds: float,
) -> AttemptResult:
    print(f"\n--- Word: '{expected_word}' | Attempt {attempt_idx} ---")
    print("Get ready...")
    for sec in (3, 2, 1):
        print(f"{sec}...")
        time.sleep(1.0)
    print("SIGN NOW")

    start = time.time()
    emitted: List[Tuple[str, float]] = []

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        result = engine.push_frame(frame)
        if result:
            emitted.append((result.word, result.confidence))
            print(f"  -> {result.word!r} (conf={result.confidence:.3f})")

        cv2.imshow(f"VSL Webcam Eval [{engine.cfg.region}]", frame)
        # Keep UI responsive; allow quit.
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            raise KeyboardInterrupt("User requested stop")
        if time.time() - start >= capture_seconds:
            break

    predicted_word, ranked = aggregate_predictions(emitted)
    is_correct = normalize_word(predicted_word) == normalize_word(expected_word)
    if predicted_word == "__no_prediction__":
        is_correct = False

    print(f"Expected: {expected_word!r}")
    print(f"Predicted: {predicted_word!r}")
    print(f"Correct: {'YES' if is_correct else 'NO'}")
    if ranked:
        top_line = ", ".join([f"{w} (count={cnt}, avg_conf={avg:.3f})" for w, cnt, avg in ranked[:5]])
        print(f"Top candidates: {top_line}")

    engine.reset()

    return AttemptResult(
        expected_word=expected_word,
        attempt=attempt_idx,
        predicted_word=predicted_word,
        is_correct=is_correct,
        emitted_count=len(emitted),
        top_candidates=ranked[:5],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate VSL model on webcam with labeled attempts.")
    parser.add_argument("--region", choices=["bac", "nam", "trung"], default="bac")
    parser.add_argument("--words", type=str, required=True, help="Comma-separated words in label map")
    parser.add_argument("--attempts", type=int, default=3, help="Attempts per word")
    parser.add_argument("--capture-seconds", type=float, default=3.0, help="Capture duration per attempt")
    parser.add_argument("--camera-index", type=int, default=0, help="OpenCV camera index")
    parser.add_argument("--confidence", type=float, default=0.5, help="Inference confidence threshold")
    parser.add_argument("--window", type=int, default=60, help="Inference window size")
    parser.add_argument("--cooldown", type=float, default=1.5, help="Debounce cooldown in seconds")
    parser.add_argument("--save", type=str, default="", help="Optional output JSON path")
    args = parser.parse_args()

    cfg = InferenceConfig(
        region=args.region,
        confidence_threshold=args.confidence,
        window_size=args.window,
        cooldown_s=args.cooldown,
    )
    engine = VSLInferenceEngine(cfg)
    engine.load()

    words = [w.strip() for w in args.words.split(",") if w.strip()]
    if not words:
        raise ValueError("No words provided in --words")

    # Optional check for label-map existence
    known_words = set(engine.label_map.keys())
    unknown = [w for w in words if w not in known_words]
    if unknown:
        print(f"WARNING: {len(unknown)} words not found in label map of region={args.region}: {unknown}")
        print("Continue anyway, but these words will likely be marked incorrect.")

    cap = cv2.VideoCapture(args.camera_index)
    if not cap.isOpened():
        raise RuntimeError(
            f"Cannot open camera index {args.camera_index}. Try --camera-index 1 (or 2)."
        )

    results: List[AttemptResult] = []
    total = len(words) * args.attempts
    done = 0

    print("\nStarting webcam evaluation")
    print(f"Region: {args.region} | Words: {len(words)} | Attempts per word: {args.attempts}")
    print("Press 'q' in webcam window to stop early.")

    try:
        for word in words:
            for attempt in range(1, args.attempts + 1):
                done += 1
                print(f"\nProgress: {done}/{total}")
                attempt_result = run_attempt(
                    cap=cap,
                    engine=engine,
                    expected_word=word,
                    attempt_idx=attempt,
                    capture_seconds=args.capture_seconds,
                )
                results.append(attempt_result)
    finally:
        cap.release()
        cv2.destroyAllWindows()

    correct = sum(1 for r in results if r.is_correct)
    accuracy = (correct / len(results)) if results else 0.0

    # Per-word accuracy
    per_word: Dict[str, Dict[str, float]] = {}
    grouped = defaultdict(list)
    for r in results:
        grouped[r.expected_word].append(r.is_correct)
    for w, flags in grouped.items():
        per_word[w] = {
            "correct": int(sum(flags)),
            "total": int(len(flags)),
            "accuracy": float(sum(flags) / len(flags)),
        }

    summary = {
        "region": args.region,
        "attempts_per_word": args.attempts,
        "capture_seconds": args.capture_seconds,
        "confidence_threshold": args.confidence,
        "window_size": args.window,
        "cooldown_s": args.cooldown,
        "total_attempts": len(results),
        "correct_attempts": correct,
        "accuracy": accuracy,
        "per_word": per_word,
        "results": [asdict(r) for r in results],
    }

    print("\n" + "=" * 60)
    print("WEBCAM EVAL SUMMARY")
    print("=" * 60)
    print(f"Total attempts : {summary['total_attempts']}")
    print(f"Correct        : {summary['correct_attempts']}")
    print(f"Top-1 Accuracy : {summary['accuracy'] * 100:.2f}%")
    print("\nPer-word:")
    for w in words:
        m = per_word.get(w, {"correct": 0, "total": 0, "accuracy": 0.0})
        print(f"  - {w}: {m['correct']}/{m['total']} ({m['accuracy'] * 100:.1f}%)")

    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved report: {out}")


if __name__ == "__main__":
    main()
