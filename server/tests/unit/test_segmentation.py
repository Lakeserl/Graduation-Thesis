"""
Unit tests for unified motion-gated sign segmentation (`MotionSegmenter` &
backward-compatible `SlidingWindowBuffer` in `app.pipelines.inference`).

Verifies:
- Idle stream never emits.
- Isolated sign emits once with unified `(60, 201)` / `(60, 226)` shape.
- Short motion blips (< min_sign_frames) are discarded.
- Reset clears in-progress signing state cleanly.
- Shoulder-width invariance (far camera `sw=0.18` vs near camera `sw=0.45`).
- Frame-rate / `dt` invariance (10 FPS vs 30 FPS).
- Idle-tail trimming removes trailing stillness accumulated during `idle_timeout_s`.

Run standalone:
  python3 server/tests/unit/test_segmentation.py
Or with pytest:
  pytest server/tests/unit/test_segmentation.py
"""
import sys
from pathlib import Path

import numpy as np

_SERVER_ROOT = Path(__file__).resolve().parents[2]
if str(_SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVER_ROOT))

from app.pipelines.inference import (  # noqa: E402
    LANDMARKS_DIM,
    LANDMARKS_DIM_226,
    TARGET_FRAMES,
    MotionSegmenter,
    SlidingWindowBuffer,
)


def make_frame_201(
    wrist_x: float,
    *,
    shoulder_width: float = 0.20,
    hand: bool = True,
) -> np.ndarray:
    """Build a 201-dim RAW landmark frame with given shoulder width and wrist X."""
    f = np.zeros((67, 3), dtype=np.float32)
    half_sw = shoulder_width / 2.0
    f[11] = [0.5 - half_sw, 0.3, 0.0]  # left shoulder
    f[12] = [0.5 + half_sw, 0.3, 0.0]  # right shoulder
    f[15] = [wrist_x, 0.5, 0.0]        # left wrist
    f[16] = [wrist_x, 0.5, 0.0]        # right wrist
    if hand:
        f[25:67] = 0.5
    return f.flatten().astype(np.float32)


def make_frame_226(
    wrist_x: float,
    *,
    shoulder_width: float = 0.20,
    hand: bool = True,
    visibility: float = 0.92,
) -> np.ndarray:
    """Build a canonical v1_226 (25x4 pose + 21x3 LH + 21x3 RH) RAW landmark frame."""
    pose = np.zeros((25, 4), dtype=np.float32)
    half_sw = shoulder_width / 2.0
    pose[11] = [0.5 - half_sw, 0.3, 0.0, visibility]
    pose[12] = [0.5 + half_sw, 0.3, 0.0, visibility]
    pose[15] = [wrist_x, 0.5, 0.0, visibility]
    pose[16] = [wrist_x, 0.5, 0.0, visibility]
    hands = np.full((42, 3), 0.5 if hand else 0.0, dtype=np.float32)
    return np.concatenate([pose.reshape(-1), hands.reshape(-1)], axis=0)


def _new_buffer(**over) -> SlidingWindowBuffer:
    params = dict(
        window_size=TARGET_FRAMES,
        landmark_dim=LANDMARKS_DIM,
        motion_start_threshold=0.65,
        motion_stop_threshold=0.25,
        idle_timeout_s=0.40,
        max_sign_duration_s=8.0,
        min_sign_frames=8,
        pre_roll_frames=5,
        refractory_s=0.0,
    )
    params.update(over)
    return SlidingWindowBuffer(**params)


def test_unified_target_frames_is_60():
    assert TARGET_FRAMES == 60, f"Expected TARGET_FRAMES=60, got {TARGET_FRAMES}"


def test_idle_never_emits():
    """NEGATIVE: a still stream (no wrist motion) must never produce a sign."""
    buf = _new_buffer()
    dt = 1.0 / 15.0
    outputs = [buf.push(make_frame_201(0.5), ts_s=i * dt) for i in range(40)]
    assert all(o is None for o in outputs), "Idle frames must not trigger a sign"
    assert not buf.is_signing
    buf.close()


def test_one_sign_emits_once_with_correct_shape_201_and_226():
    """POSITIVE: idle -> motion -> stillness emits exactly one (60, D) window."""
    for dim, frame_fn in ((LANDMARKS_DIM, make_frame_201), (LANDMARKS_DIM_226, make_frame_226)):
        buf = _new_buffer(landmark_dim=dim)
        dt = 1.0 / 15.0
        t = 0.0
        outputs = []

        # 5 idle frames (seed pre-roll)
        for _ in range(5):
            outputs.append(buf.push(frame_fn(0.5), ts_s=t))
            t += dt

        # 12 moving frames (~2.25 SW/sec >> 0.65 start threshold)
        x = 0.5
        for _ in range(12):
            x += 0.03
            outputs.append(buf.push(frame_fn(x), ts_s=t))
            t += dt
        assert buf.is_signing, f"Buffer (dim={dim}) should be in signing state during motion"

        # 15 still frames (~1.0s > 0.40s idle_timeout_s)
        for _ in range(15):
            outputs.append(buf.push(frame_fn(x), ts_s=t))
            t += dt

        emitted = [o for o in outputs if o is not None]
        assert len(emitted) == 1, f"dim={dim}: Expected exactly 1 sign, got {len(emitted)}"
        assert emitted[0].shape == (60, dim), f"dim={dim}: Got {emitted[0].shape}"
        assert not buf.is_signing
        buf.close()


def test_short_blip_is_discarded():
    """NEGATIVE: a sign shorter than `min_sign_frames` is dropped (returns None)."""
    buf = _new_buffer(min_sign_frames=50)
    dt = 1.0 / 15.0
    t = 0.0
    outputs = []
    x = 0.5
    for _ in range(5):
        x += 0.04
        outputs.append(buf.push(make_frame_201(x), ts_s=t))
        t += dt
    for _ in range(15):
        outputs.append(buf.push(make_frame_201(x), ts_s=t))
        t += dt

    assert all(o is None for o in outputs), "Too-short sign must be discarded"
    buf.close()


def test_reset_clears_state():
    """Resetting mid-sign must drop the in-progress sign."""
    buf = _new_buffer()
    dt = 1.0 / 15.0
    t = 0.0
    x = 0.5
    for _ in range(6):
        x += 0.04
        buf.push(make_frame_201(x), ts_s=t)
        t += dt
    assert buf.is_signing is True
    buf.reset()
    assert buf.is_signing is False and buf.active_frames == 0
    buf.close()


def test_shoulder_width_invariance():
    """
    Physical motion of 1.5 shoulder-widths/sec must yield identical normalized
    velocity whether the signer is far (`sw=0.18`) or near (`sw=0.45`).
    """
    dt = 1.0 / 15.0
    vel_sw_per_sec = 1.5

    def measure_peak_motion(sw: float) -> float:
        seg = MotionSegmenter(dim=LANDMARKS_DIM_226, target_frames=60)
        x = 0.3
        dx = vel_sw_per_sec * sw * dt
        for i in range(8):
            seg.push(make_frame_226(x, shoulder_width=sw), ts_s=i * dt)
            x += dx
        m = seg.last_motion
        seg.close()
        return m

    m_far = measure_peak_motion(0.18)
    m_near = measure_peak_motion(0.45)
    assert abs(m_far - vel_sw_per_sec) < 0.05, f"far motion={m_far}, expected ~{vel_sw_per_sec}"
    assert abs(m_near - vel_sw_per_sec) < 0.05, f"near motion={m_near}, expected ~{vel_sw_per_sec}"
    assert abs(m_far - m_near) < 1e-4, f"Mismatch far={m_far} vs near={m_near}"


def test_dt_invariance_10fps_vs_30fps():
    """
    Same physical speed (1.5 SW/sec) sampled at 10 FPS vs 30 FPS must produce
    the same normalized motion and trigger identically.
    """
    sw = 0.25
    vel_sw_per_sec = 1.5

    def run_at_fps(fps: float):
        seg = MotionSegmenter(dim=LANDMARKS_DIM_226, target_frames=60)
        dt = 1.0 / fps
        dx = vel_sw_per_sec * sw * dt
        x = 0.2
        t = 0.0
        for _ in range(int(fps * 0.5)):
            seg.push(make_frame_226(x, shoulder_width=sw), ts_s=t)
            x += dx
            t += dt
        m = seg.last_motion
        signing = seg.is_signing
        seg.close()
        return m, signing

    m10, s10 = run_at_fps(10.0)
    m30, s30 = run_at_fps(30.0)
    assert s10 and s30, f"Both 10fps ({s10}) and 30fps ({s30}) must trigger signing"
    assert abs(m10 - m30) < 1e-3, f"dt invariance failed: 10fps={m10}, 30fps={m30}"


def test_idle_tail_trimming():
    """
    During `idle_timeout_s = 0.6s` at 15 FPS (~9 idle frames), the segmenter
    MUST trim the trailing idle tail before preprocessing & emitting the window.
    """
    seg = MotionSegmenter(
        dim=LANDMARKS_DIM_226,
        target_frames=60,
        idle_timeout_s=0.6,
        min_sign_frames=8,
        pre_roll_frames=3,
    )
    dt = 1.0 / 15.0
    t = 0.0

    # 3 idle pre-roll
    for _ in range(3):
        seg.push(make_frame_226(0.4), ts_s=t)
        t += dt
    # 12 active moving frames
    x = 0.4
    for _ in range(12):
        x += 0.03
        seg.push(make_frame_226(x), ts_s=t)
        t += dt
    # 15 idle frames (triggers 0.6s idle timeout)
    emitted = None
    for _ in range(15):
        out = seg.push(make_frame_226(x), ts_s=t)
        t += dt
        if out is not None:
            emitted = out
            break

    assert emitted is not None, "Expected sign to finalize after idle timeout"
    assert emitted.shape == (60, LANDMARKS_DIM_226)
    assert seg.last_trimmed_frames >= 7, (
        f"Expected >= 7 idle tail frames trimmed, got {seg.last_trimmed_frames}"
    )
    seg.close()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"  FAIL  {fn.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"  ERROR {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
