//! `vsl_core_rs` — Zero-dependency Rust core for SignConnect VSL preprocessing and segmentation.

pub mod ffi;
pub mod preprocess;
pub mod segmenter;

pub use preprocess::{
    clean_sequence, interpolate_linear, normalize_landmarks, preprocess_window,
    repair_missing_hand_landmarks, DEFAULT_CLIP_THRESHOLD, DEFAULT_MAX_GAP, DEFAULT_SMOOTH_WINDOW,
    DEFAULT_TARGET_FRAMES, DIM_V1_201, DIM_V1_226, DIM_V1_280, LEFT_SHOULDER_IDX, LEFT_WRIST_IDX,
    N_HAND_LANDMARKS, N_UPPER_BODY_POSE, RIGHT_SHOULDER_IDX, RIGHT_WRIST_IDX,
};
pub use segmenter::{MotionSegmenter, SegmenterConfig};

#[cfg(test)]
mod tests {
    use super::*;

    fn approx_eq(a: f32, b: f32, eps: f32) -> bool {
        (a - b).abs() <= eps
    }

    /// Build a single synthetic frame with controllable shoulder width and wrist position.
    fn make_frame(
        dim: usize,
        pose_stride: usize,
        sw: f32,
        lw_xy: (f32, f32),
        rw_xy: (f32, f32),
        hand_val: f32,
    ) -> Vec<f32> {
        let mut frame = vec![0.0f32; dim];
        let pose_dims = N_UPPER_BODY_POSE * pose_stride;

        // Place shoulders symmetrically around x=0.5, y=0.3, z=0.0
        let ls_off = LEFT_SHOULDER_IDX * pose_stride;
        let rs_off = RIGHT_SHOULDER_IDX * pose_stride;
        frame[ls_off] = 0.5 - sw * 0.5;
        frame[ls_off + 1] = 0.3;
        frame[ls_off + 2] = 0.0;
        frame[rs_off] = 0.5 + sw * 0.5;
        frame[rs_off + 1] = 0.3;
        frame[rs_off + 2] = 0.0;

        // Wrists
        let lw_off = LEFT_WRIST_IDX * pose_stride;
        let rw_off = RIGHT_WRIST_IDX * pose_stride;
        frame[lw_off] = lw_xy.0;
        frame[lw_off + 1] = lw_xy.1;
        frame[lw_off + 2] = 0.05;
        frame[rw_off] = rw_xy.0;
        frame[rw_off + 1] = rw_xy.1;
        frame[rw_off + 2] = -0.05;

        // Distinct visibility values for v1_226
        if pose_stride == 4 {
            for p in 0..N_UPPER_BODY_POSE {
                frame[p * 4 + 3] = 0.5 + 0.02 * (p as f32); // 0.50 .. 0.98
            }
        }

        // Fill left and right hands if hand_val != 0
        if hand_val != 0.0 {
            for c in pose_dims..(pose_dims + 126).min(dim) {
                frame[c] = hand_val + 0.001 * ((c - pose_dims) as f32);
            }
        }

        frame
    }

    #[test]
    fn test_normalize_v1_201_shoulder_centered_and_scaled() {
        let mut seq = make_frame(DIM_V1_201, 3, 0.25, (0.25, 0.55), (0.75, 0.55), 0.6);
        normalize_landmarks(&mut seq, 1, DIM_V1_201, 3).unwrap();

        // Center is (0.5, 0.3, 0.0), sw = 0.25
        // Left shoulder (0.375, 0.3, 0.0) -> (-0.5, 0.0, 0.0)
        // Right shoulder (0.625, 0.3, 0.0) -> (+0.5, 0.0, 0.0)
        let ls = LEFT_SHOULDER_IDX * 3;
        let rs = RIGHT_SHOULDER_IDX * 3;
        assert!(approx_eq(seq[ls], -0.5, 1e-6));
        assert!(approx_eq(seq[ls + 1], 0.0, 1e-6));
        assert!(approx_eq(seq[ls + 2], 0.0, 1e-6));
        assert!(approx_eq(seq[rs], 0.5, 1e-6));
        assert!(approx_eq(seq[rs + 1], 0.0, 1e-6));

        // Left wrist (0.25, 0.55, 0.05) -> (-1.0, 1.0, 0.2)
        let lw = LEFT_WRIST_IDX * 3;
        assert!(approx_eq(seq[lw], -1.0, 1e-6));
        assert!(approx_eq(seq[lw + 1], 1.0, 1e-6));
        assert!(approx_eq(seq[lw + 2], 0.2, 1e-6));

        // First left hand landmark at index 75: (0.6, 0.601, 0.602)
        assert!(approx_eq(seq[75], (0.6 - 0.5) / 0.25, 1e-5));
        assert!(approx_eq(seq[76], (0.601 - 0.3) / 0.25, 1e-5));
        assert!(approx_eq(seq[77], 0.602 / 0.25, 1e-5));
    }

    #[test]
    fn test_normalize_v1_226_preserves_visibility_untouched() {
        let orig = make_frame(DIM_V1_226, 4, 0.4, (0.3, 0.5), (0.7, 0.5), 0.5);
        let mut seq = orig.clone();
        normalize_landmarks(&mut seq, 1, DIM_V1_226, 4).unwrap();

        // Shoulders -> (-0.5, 0, 0) and (+0.5, 0, 0)
        assert!(approx_eq(seq[LEFT_SHOULDER_IDX * 4], -0.5, 1e-6));
        assert!(approx_eq(seq[RIGHT_SHOULDER_IDX * 4], 0.5, 1e-6));

        // All 25 pose visibility channels MUST be bit-exact untouched!
        for p in 0..N_UPPER_BODY_POSE {
            let vis_idx = p * 4 + 3;
            assert_eq!(
                seq[vis_idx], orig[vis_idx],
                "visibility channel for pose landmark {p} was modified"
            );
        }

        // Left hand starts at 100, right hand at 163
        assert!(approx_eq(seq[100], (orig[100] - 0.5) / 0.4, 1e-5));
        assert!(approx_eq(seq[163], (orig[163] - 0.5) / 0.4, 1e-5));
    }

    #[test]
    fn test_repair_missing_hand_landmarks_both_schemas() {
        for &(dim, pose_dims) in &[(DIM_V1_201, 75usize), (DIM_V1_226, 100usize)] {
            // 7 frames:
            // - Left hand lm 0 missing at frames 1, 2 (gap=2 -> repaired!)
            // - Right hand lm 3 missing at frames 1, 2, 3 (gap=3 > max_gap=2 -> NOT repaired!)
            let n_frames = 7;
            let mut seq = vec![0.0f32; n_frames * dim];

            let lh_col = pose_dims; // left hand lm 0
            let rh_col = pose_dims + 63 + 3 * 3; // right hand lm 3

            // Frame 0: lh = (1.0, 2.0, 3.0)
            seq[lh_col] = 1.0;
            seq[lh_col + 1] = 2.0;
            seq[lh_col + 2] = 3.0;
            // Frame 3: lh = (4.0, 5.0, 6.0)
            seq[3 * dim + lh_col] = 4.0;
            seq[3 * dim + lh_col + 1] = 5.0;
            seq[3 * dim + lh_col + 2] = 6.0;

            // Frame 0: rh = (1.0, 1.0, 1.0)
            seq[rh_col] = 1.0;
            seq[rh_col + 1] = 1.0;
            seq[rh_col + 2] = 1.0;
            // Frame 4: rh = (5.0, 5.0, 5.0)
            seq[4 * dim + rh_col] = 5.0;
            seq[4 * dim + rh_col + 1] = 5.0;
            seq[4 * dim + rh_col + 2] = 5.0;

            repair_missing_hand_landmarks(&mut seq, n_frames, dim, pose_dims, 2).unwrap();

            // Gap=2 on left hand: frame 1 -> (2,3,4), frame 2 -> (3,4,5)
            assert!(approx_eq(seq[1 * dim + lh_col], 2.0, 1e-6));
            assert!(approx_eq(seq[1 * dim + lh_col + 1], 3.0, 1e-6));
            assert!(approx_eq(seq[1 * dim + lh_col + 2], 4.0, 1e-6));
            assert!(approx_eq(seq[2 * dim + lh_col], 3.0, 1e-6));
            assert!(approx_eq(seq[2 * dim + lh_col + 1], 4.0, 1e-6));
            assert!(approx_eq(seq[2 * dim + lh_col + 2], 5.0, 1e-6));

            // Gap=3 on right hand: stays 0.0
            for f in 1..=3 {
                assert_eq!(seq[f * dim + rh_col], 0.0);
                assert_eq!(seq[f * dim + rh_col + 1], 0.0);
                assert_eq!(seq[f * dim + rh_col + 2], 0.0);
            }
        }
    }

    #[test]
    fn test_clean_sequence_clips_smooths_and_preserves_visibility() {
        let n_frames = 5;
        let dim = DIM_V1_226;
        let mut seq = vec![0.0f32; n_frames * dim];

        // Coordinate channel 0: [0, 10 (clipped to 5), 0, -10 (clipped to -5), 0]
        let vals = [0.0f32, 10.0, 0.0, -10.0, 0.0];
        // Visibility channel 3 (pose lm 0 vis): [0.9, 1.5 (clamped to 1.0), -0.2 (clamped to 0.0), 0.75, 0.8]
        let vis = [0.9f32, 1.5, -0.2, 0.75, 0.8];
        for f in 0..n_frames {
            seq[f * dim] = vals[f];
            seq[f * dim + 3] = vis[f];
        }

        clean_sequence(&mut seq, n_frames, dim, 4, 5.0, 3).unwrap();

        // After clip -> [0, 5, 0, -5, 0]
        // Edge-padded window=3:
        // f=0: (0+0+5)/3 = 5/3
        // f=1: (0+5+0)/3 = 5/3
        // f=2: (5+0-5)/3 = 0
        // f=3: (0-5+0)/3 = -5/3
        // f=4: (-5+0+0)/3 = -5/3
        let expected_c0 = [5.0 / 3.0, 5.0 / 3.0, 0.0, -5.0 / 3.0, -5.0 / 3.0];
        let expected_vis = [0.9, 1.0, 0.0, 0.75, 0.8];
        for f in 0..n_frames {
            assert!(approx_eq(seq[f * dim], expected_c0[f], 1e-6));
            assert!(approx_eq(seq[f * dim + 3], expected_vis[f], 1e-6));
            assert!((0.0..=1.0).contains(&seq[f * dim + 3]));
        }
    }

    #[test]
    fn test_interpolate_linear_exact() {
        // 3 frames -> 5 frames of linear ramp [0, 2, 4] -> [0, 1, 2, 3, 4]
        let seq = [0.0f32, 10.0, 2.0, 20.0, 4.0, 30.0];
        let mut out = vec![0.0f32; 5 * 2];
        interpolate_linear(&seq, 3, 2, 5, &mut out).unwrap();

        let expected = [0.0f32, 10.0, 1.0, 15.0, 2.0, 20.0, 3.0, 25.0, 4.0, 30.0];
        for i in 0..expected.len() {
            assert!(approx_eq(out[i], expected[i], 1e-6));
        }
    }

    #[test]
    fn test_segmenter_shoulder_width_invariance() {
        // Same physical motion speed (1.2 shoulder-widths/sec) at far distance (sw=0.18)
        // vs near distance (sw=0.45) must produce identical normalized velocity & segmentation!
        let dt = 1.0 / 15.0;
        let speed_sw_per_s = 1.2f32;

        let mut motions = Vec::new();
        for &sw in &[0.18f32, 0.45f32] {
            let mut seg = MotionSegmenter::new(SegmenterConfig::default()).unwrap();
            let mut x = 0.2f32;
            let mut peak_motion = 0.0f32;
            let mut started_at = None;

            for i in 0..10 {
                let ts = (i as f64) * dt;
                if i > 0 {
                    x += speed_sw_per_s * sw * (dt as f32);
                }
                let frame = make_frame(DIM_V1_226, 4, sw, (x, 0.5), (0.7, 0.5), 0.4);
                let _ = seg.push_vec(&frame, ts).unwrap();
                peak_motion = peak_motion.max(seg.last_motion());
                if seg.is_signing() && started_at.is_none() {
                    started_at = Some(i);
                }
            }
            assert!(started_at.is_some(), "segmenter failed to start for sw={sw}");
            motions.push((peak_motion, started_at.unwrap()));
        }

        assert_eq!(motions[0].1, motions[1].1, "start frame must be sw-invariant");
        assert!(
            approx_eq(motions[0].0, motions[1].0, 1e-4),
            "peak motion {} vs {} must match across sw=0.18 and sw=0.45",
            motions[0].0,
            motions[1].0
        );
        assert!(approx_eq(motions[0].0, speed_sw_per_s, 1e-3));
    }

    #[test]
    fn test_segmenter_dt_invariance_10fps_vs_30fps() {
        // Same physical speed (1.0 sw/sec) at 10fps vs 30fps must yield identical steady-state velocity!
        let sw = 0.30f32;
        let speed_sw_per_s = 1.0f32;
        let mut steady_motions = Vec::new();

        for &fps in &[10.0f64, 30.0f64] {
            let dt = 1.0 / fps;
            let mut seg = MotionSegmenter::new(SegmenterConfig::default()).unwrap();
            let mut x = 0.2f32;
            for i in 0..8 {
                let ts = (i as f64) * dt;
                if i > 0 {
                    x += speed_sw_per_s * sw * (dt as f32);
                }
                let frame = make_frame(DIM_V1_226, 4, sw, (x, 0.5), (0.7, 0.5), 0.4);
                let _ = seg.push_vec(&frame, ts).unwrap();
            }
            assert!(seg.is_signing());
            steady_motions.push(seg.last_motion());
        }

        assert!(
            approx_eq(steady_motions[0], steady_motions[1], 1e-4),
            "10fps motion {} vs 30fps motion {} must match",
            steady_motions[0],
            steady_motions[1]
        );
        assert!(approx_eq(steady_motions[0], speed_sw_per_s, 1e-3));
    }

    #[test]
    fn test_segmenter_idle_tail_trimming_and_emit() {
        let fps = 15.0f64;
        let dt = 1.0 / fps;
        let sw = 0.30f32;
        let mut seg = MotionSegmenter::new(SegmenterConfig {
            dim: DIM_V1_226,
            pose_stride: 4,
            target_frames: 60,
            idle_timeout_s: 0.6,
            min_sign_frames: 8,
            pre_roll_frames: 5,
            ..Default::default()
        })
        .unwrap();

        let mut t = 0.0f64;
        let mut x = 0.3f32;
        let mut emitted = None;

        // 5 still pre-roll frames
        for _ in 0..5 {
            let frame = make_frame(DIM_V1_226, 4, sw, (x, 0.5), (0.7, 0.5), 0.4);
            assert!(seg.push_vec(&frame, t).unwrap().is_none());
            assert!(!seg.is_signing());
            t += dt;
        }

        // 15 moving frames at 1.5 sw/s
        for _ in 0..15 {
            x += 1.5 * sw * (dt as f32);
            let frame = make_frame(DIM_V1_226, 4, sw, (x, 0.5), (0.7, 0.5), 0.4);
            assert!(seg.push_vec(&frame, t).unwrap().is_none());
            t += dt;
        }
        assert!(seg.is_signing(), "should be actively signing");
        let active_before_idle = seg.active_frames();

        // Feed still frames until idle_timeout_s (0.6s -> ~10-12 frames including 3-frame motion smoothing decay)
        for _ in 0..25 {
            let frame = make_frame(DIM_V1_226, 4, sw, (x, 0.5), (0.7, 0.5), 0.4);
            if let Some(win) = seg.push_vec(&frame, t).unwrap() {
                emitted = Some(win);
                break;
            }
            t += dt;
        }

        let win = emitted.expect("segmenter should emit window after idle timeout");
        assert!(!seg.is_signing(), "is_signing must be false after emit");
        assert_eq!(win.len(), 60 * DIM_V1_226);
        assert!(win.iter().all(|v| v.is_finite()));

        // Verify idle tail was actually trimmed!
        assert!(
            seg.last_trimmed_frames() >= 8,
            "expected >= 8 idle tail frames trimmed, got {}",
            seg.last_trimmed_frames()
        );
        // Emitted raw frames should be close to active_before_idle (plus 1-2 decay/settling frames),
        // NOT inflated by ~10 idle frames.
        assert!(
            seg.last_emitted_raw_frames() <= active_before_idle + 3,
            "idle tail leaked into emitted window: raw={} vs active_before_idle={}",
            seg.last_emitted_raw_frames(),
            active_before_idle
        );
    }

    #[test]
    fn test_edge_cases_zero_frames_nan_missing_shoulders() {
        // 1. Zero frames -> zero output, no panic
        let mut out = vec![1.0f32; 60 * DIM_V1_226];
        preprocess_window(&[], 0, DIM_V1_226, 4, 60, 2, 5.0, 3, &mut out).unwrap();
        assert!(out.iter().all(|&v| v == 0.0));

        // 2. Single frame (< 2) -> zero output, no panic
        let one = make_frame(DIM_V1_226, 4, 0.0, (0.5, 0.5), (0.5, 0.5), 0.5);
        preprocess_window(&one, 1, DIM_V1_226, 4, 60, 2, 5.0, 3, &mut out).unwrap();
        assert!(out.iter().all(|&v| v == 0.0));

        // 3. NaN, Inf, and missing shoulders (ls == rs == 0)
        let mut dirty = vec![0.0f32; 5 * DIM_V1_226];
        dirty[0] = f32::NAN;
        dirty[1] = f32::INFINITY;
        dirty[2] = f32::NEG_INFINITY;
        dirty[3] = f32::NAN; // vis
        dirty[100] = f32::NAN; // left hand
        dirty[101] = 1e9;
        preprocess_window(&dirty, 5, DIM_V1_226, 4, 60, 2, 5.0, 3, &mut out).unwrap();
        assert!(out.iter().all(|v| v.is_finite()));

        // 4. Segmenter handles NaN / empty frames / missing shoulders cleanly
        let mut seg = MotionSegmenter::new(SegmenterConfig::default()).unwrap();
        let nan_frame = vec![f32::NAN; DIM_V1_226];
        assert!(seg.push_vec(&nan_frame, 0.0).unwrap().is_none());
        assert!(seg.push_vec(&nan_frame, f64::NAN).unwrap().is_none());
        assert!(seg.push_vec(&[], 0.1).unwrap().is_none());
        assert!(seg.last_motion().is_finite());
        assert!(!seg.is_signing());
    }

    #[test]
    fn test_ffi_null_safety_and_lifecycle() {
        assert_eq!(ffi::vsl_core_version(), 0x00_01_00);
        assert_eq!(
            ffi::vsl_normalize_landmarks(std::ptr::null_mut(), 5, DIM_V1_226, 4),
            ffi::ERR_NULL_PTR
        );
        assert_eq!(
            ffi::vsl_normalize_landmarks(std::ptr::null_mut(), 0, DIM_V1_226, 4),
            0
        );
        assert!(!ffi::vsl_segmenter_is_signing(std::ptr::null()));
        ffi::vsl_segmenter_free(std::ptr::null_mut());

        // Full FFI segmenter lifecycle
        let h = ffi::vsl_segmenter_new(
            DIM_V1_226, 4, 60, 0.65, 0.25, 0.6, 8.0, 8, 5, 0.3, 2, 5.0, 3,
        );
        assert!(!h.is_null());
        assert!(!ffi::vsl_segmenter_is_signing(h));
        let frame = make_frame(DIM_V1_226, 4, 0.3, (0.4, 0.5), (0.6, 0.5), 0.3);
        let mut out = vec![0.0f32; 60 * DIM_V1_226];
        let rc = ffi::vsl_segmenter_push(h, frame.as_ptr(), frame.len(), 0.0, out.as_mut_ptr(), out.len());
        assert_eq!(rc, 0);
        ffi::vsl_segmenter_reset(h);
        ffi::vsl_segmenter_free(h);
    }

    #[test]
    fn test_segmenter_refractory_and_short_blip_rejection_and_max_duration() {
        let dt = 1.0 / 15.0;
        let sw = 0.30f32;

        // 1. Short blip (< min_sign_frames after idle tail trim) must be rejected.
        let mut seg = MotionSegmenter::new(SegmenterConfig {
            dim: DIM_V1_201,
            pose_stride: 3,
            target_frames: 60,
            min_sign_frames: 8,
            pre_roll_frames: 2,
            idle_timeout_s: 0.4,
            refractory_s: 0.3,
            ..Default::default()
        })
        .unwrap();

        let mut t = 0.0;
        let mut x = 0.3f32;
        // 2 moving frames (pre-roll=2 + 1 active = 3 < 8)
        for _ in 0..3 {
            x += 1.5 * sw * (dt as f32);
            let f = make_frame(DIM_V1_201, 3, sw, (x, 0.5), (0.7, 0.5), 0.4);
            assert!(seg.push_vec(&f, t).unwrap().is_none());
            t += dt;
        }
        // Hold still past idle_timeout_s -> finalized & discarded because < min_sign_frames
        for _ in 0..15 {
            let f = make_frame(DIM_V1_201, 3, sw, (x, 0.5), (0.7, 0.5), 0.4);
            assert!(seg.push_vec(&f, t).unwrap().is_none());
            t += dt;
        }
        assert!(!seg.is_signing());

        // 2. Max sign duration cap triggers emit even under continuous motion.
        let mut seg2 = MotionSegmenter::new(SegmenterConfig {
            dim: DIM_V1_226,
            pose_stride: 4,
            target_frames: 60,
            max_sign_duration_s: 1.0,
            min_sign_frames: 8,
            refractory_s: 0.3,
            ..Default::default()
        })
        .unwrap();

        let mut emitted_t = None;
        let mut t2 = 0.0;
        let mut x2 = 0.2f32;
        for _ in 0..40 {
            x2 += 1.5 * sw * (dt as f32);
            let f = make_frame(DIM_V1_226, 4, sw, (x2, 0.5), (0.7, 0.5), 0.4);
            if seg2.push_vec(&f, t2).unwrap().is_some() {
                emitted_t = Some(t2);
                break;
            }
            t2 += dt;
        }
        let emit_time = emitted_t.expect("max_sign_duration_s should force emit");
        assert!(!seg2.is_signing());

        // 3. Refractory window blocks immediate re-start within 0.3s.
        let t_refrac = emit_time + 0.1;
        x2 += 2.0 * sw * 0.1;
        let f_refrac = make_frame(DIM_V1_226, 4, sw, (x2, 0.5), (0.7, 0.5), 0.4);
        assert!(seg2.push_vec(&f_refrac, t_refrac).unwrap().is_none());
        assert!(!seg2.is_signing(), "refractory window must block restart");

        // After refractory_s (0.3s), motion restarts signing.
        let t_after = emit_time + 0.45;
        x2 += 2.0 * sw * 0.35;
        let f_after = make_frame(DIM_V1_226, 4, sw, (x2, 0.5), (0.7, 0.5), 0.4);
        assert!(seg2.push_vec(&f_after, t_after).unwrap().is_none());
        assert!(seg2.is_signing(), "must restart after refractory window");
    }

    #[test]
    fn test_fused_preprocess_matches_step_by_step() {
        let n_frames = 14;
        let dim = DIM_V1_226;
        let mut raw = Vec::with_capacity(n_frames * dim);
        for i in 0..n_frames {
            let hand_val = if i == 4 || i == 5 { 0.0 } else { 0.3 + 0.02 * (i as f32) };
            let f = make_frame(
                dim,
                4,
                0.28 + 0.01 * ((i % 3) as f32),
                (0.3 + 0.02 * (i as f32), 0.5),
                (0.7 - 0.01 * (i as f32), 0.45),
                hand_val,
            );
            raw.extend_from_slice(&f);
        }

        let mut fused = vec![0.0f32; 60 * dim];
        preprocess_window(&raw, n_frames, dim, 4, 60, 2, 5.0, 3, &mut fused).unwrap();

        let mut step = raw.clone();
        repair_missing_hand_landmarks(&mut step, n_frames, dim, 100, 2).unwrap();
        normalize_landmarks(&mut step, n_frames, dim, 4).unwrap();
        clean_sequence(&mut step, n_frames, dim, 4, 5.0, 3).unwrap();
        let mut stepped = vec![0.0f32; 60 * dim];
        interpolate_linear(&step, n_frames, dim, 60, &mut stepped).unwrap();

        for i in 0..fused.len() {
            assert_eq!(fused[i], stepped[i], "mismatch at index {i}");
        }
    }
}
