#!/usr/bin/env python3
"""
Calibrate sign-segmentation motion thresholds from REAL landmark data.

The live segmenter (app/pipelines/inference.py::SlidingWindowBuffer) starts a
sign when smoothed wrist velocity exceeds ``motion_start_threshold`` and ends it
after stillness below ``motion_stop_threshold``. Those values are in RAW
MediaPipe coordinate units and depend on your data and camera — this tool
measures them instead of guessing.

Pick ONE input:
  --raw-dir DIR      directory of *_raw.npy sequences (PREFERRED — numpy only,
                     no mediapipe/torch needed). Produced by the processing step
                     under <output_path>/sequences/<label_id>/<stem>_raw.npy
  --video FILE [...] one or more video files (uses the project's
                     LandmarkExtractor → needs the full server env + mediapipe)

Examples:
  python scripts/tune_motion_thresholds.py --raw-dir data/Dataset_Processed_v3/sequences
  python scripts/tune_motion_thresholds.py --video sample1.mp4 sample2.mp4

The wrist-velocity computation mirrors SlidingWindowBuffer._wrist_velocity
(max of L/R wrist xy displacement vs the previous frame, smoothed over 3 frames).
"""
import argparse
import glob
import os
import sys

import numpy as np

# Must match app/pipelines/inference.py
LEFT_WRIST_IDX = 15
RIGHT_WRIST_IDX = 16
SMOOTH = 3


def wrist_velocities(seq: np.ndarray) -> np.ndarray:
    """Per-frame smoothed max(L,R) wrist displacement for one RAW seq (T, 201)."""
    frames = seq.reshape(len(seq), -1, 3)
    lw = frames[:, LEFT_WRIST_IDX, :2]
    rw = frames[:, RIGHT_WRIST_IDX, :2]
    dl = np.linalg.norm(np.diff(lw, axis=0), axis=1)
    dr = np.linalg.norm(np.diff(rw, axis=0), axis=1)
    m = np.maximum(dl, dr)  # length T-1
    if len(m) >= SMOOTH:
        m = np.convolve(m, np.ones(SMOOTH) / SMOOTH, mode="same")
    return m


def load_raw_sequences(raw_dir: str):
    paths = glob.glob(os.path.join(raw_dir, "**", "*_raw.npy"), recursive=True)
    seqs = []
    for p in paths:
        try:
            a = np.load(p).astype(np.float32)
            if a.ndim == 2 and a.shape[1] >= 48 and len(a) > SMOOTH:
                seqs.append(a)
        except Exception:
            continue
    return seqs


def extract_from_videos(videos):
    """Needs the full server env (mediapipe + torch)."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import cv2
    from app.pipelines.inference import LandmarkExtractor

    ex = LandmarkExtractor()
    seqs = []
    for v in videos:
        cap = cv2.VideoCapture(v)
        frames = []
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            lm = ex.extract(fr)
            if lm is not None:
                frames.append(lm)
        cap.release()
        if len(frames) > SMOOTH:
            seqs.append(np.array(frames, dtype=np.float32))
    ex.close()
    return seqs


def recommend(all_m: np.ndarray) -> dict:
    """Heuristic thresholds from the velocity distribution.

    Training clips are isolated signs: mostly ACTIVE frames with brief idle at
    the boundaries. So low percentiles ≈ idle floor, mid/high ≈ active. Note that
    LIVE resting idle (hands down) is usually even lower than clip boundaries, so
    the recommended stop is a safe upper bound — lower it if idle still ends late.
    """
    p = lambda q: float(np.percentile(all_m, q))
    idle_floor = p(20)
    active = p(60)
    stop = round(max(idle_floor * 1.5, idle_floor + 0.001), 4)
    start = round(max(active, stop * 2.0), 4)
    return {"stop": stop, "start": start, "pct": {q: p(q) for q in (5, 10, 25, 50, 75, 90, 95)}}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir")
    ap.add_argument("--video", nargs="+")
    ap.add_argument("--max-clips", type=int, default=1000)
    args = ap.parse_args()

    if args.raw_dir:
        seqs = load_raw_sequences(args.raw_dir)
        print(f"Loaded {len(seqs)} raw sequences from {args.raw_dir}")
    elif args.video:
        seqs = extract_from_videos(args.video)
        print(f"Extracted {len(seqs)} sequences from {len(args.video)} video(s)")
    else:
        ap.error("provide --raw-dir or --video")

    if not seqs:
        print("No usable sequences found.")
        sys.exit(1)

    seqs = seqs[: args.max_clips]
    all_m = np.concatenate([wrist_velocities(s) for s in seqs])
    all_m = all_m[np.isfinite(all_m)]

    rec = recommend(all_m)
    print(f"\nWrist-velocity (raw units) over {len(all_m)} frames / {len(seqs)} clips:")
    for q, v in rec["pct"].items():
        print(f"  p{q:<2} = {v:.5f}")

    print("\nRecommended — paste into InferenceConfig:")
    print(f"  motion_stop_threshold  = {rec['stop']}")
    print(f"  motion_start_threshold = {rec['start']}")
    print("\nTuning notes:")
    print("  • start > stop gives hysteresis (prevents flicker).")
    print("  • Signs trigger late  → lower motion_start_threshold.")
    print("  • Idle false-triggers → raise motion_start_threshold / motion_stop_threshold.")
    print("  • idle_timeout_s (end latency) is a UX choice (0.4–0.8 s), not derived here.")


if __name__ == "__main__":
    main()
