//! Per-session motion-gated sign boundary detector (`MotionSegmenter`).
//!
//! Improvements over legacy Python `SlidingWindowBuffer`:
//! 1. Wrist velocity is normalized by BOTH per-frame shoulder width AND elapsed time `dt`
//!    (`displacement / (shoulder_width * dt)`), giving distance- and FPS-invariance.
//! 2. Tracks trailing idle frames accumulated during `idle_timeout_s` and trims the idle tail
//!    before running fused preprocessing and emitting the active sign window.
//! 3. Uses `Option<f64>` for `last_emit_time` so relative timestamps starting at `0.0` work cleanly.
//! 4. Exposes `is_signing()` and `last_motion()` for live UI feedback (`state: {signing, motion}`).

use std::collections::VecDeque;

use crate::preprocess::{
    preprocess_window, resolve_pose_stride, sanitize, BOTH_HANDS_FLOATS, DEFAULT_CLIP_THRESHOLD,
    DEFAULT_MAX_GAP, DEFAULT_SMOOTH_WINDOW, DEFAULT_TARGET_FRAMES, DIM_V1_226, LEFT_SHOULDER_IDX,
    LEFT_WRIST_IDX, N_UPPER_BODY_POSE, RIGHT_SHOULDER_IDX, RIGHT_WRIST_IDX,
};

pub const DT_MIN_S: f64 = 1.0 / 60.0;
pub const DT_MAX_S: f64 = 0.5;
pub const DT_FALLBACK_S: f64 = 1.0 / 15.0;
pub const HAND_PRESENCE_EPS: f32 = 1e-4;
pub const MOTION_SMOOTH_WINDOW: usize = 3;

#[derive(Debug, Clone)]
pub struct SegmenterConfig {
    pub dim: usize,
    pub pose_stride: usize,
    pub target_frames: usize,
    pub motion_start_threshold: f32,
    pub motion_stop_threshold: f32,
    pub idle_timeout_s: f64,
    pub max_sign_duration_s: f64,
    pub min_sign_frames: usize,
    pub pre_roll_frames: usize,
    pub refractory_s: f64,
    pub max_gap: usize,
    pub clip_threshold: f32,
    pub smooth_window: usize,
}

impl Default for SegmenterConfig {
    fn default() -> Self {
        Self {
            dim: DIM_V1_226,
            pose_stride: 4,
            target_frames: DEFAULT_TARGET_FRAMES,
            motion_start_threshold: 0.65,
            motion_stop_threshold: 0.25,
            idle_timeout_s: 0.6,
            max_sign_duration_s: 8.0,
            min_sign_frames: 8,
            pre_roll_frames: 5,
            refractory_s: 0.3,
            max_gap: DEFAULT_MAX_GAP,
            clip_threshold: DEFAULT_CLIP_THRESHOLD,
            smooth_window: DEFAULT_SMOOTH_WINDOW,
        }
    }
}

pub struct MotionSegmenter {
    cfg: SegmenterConfig,
    pose_stride: usize,
    pose_dims: usize,

    is_signing: bool,
    active: Vec<f32>,
    active_frames: usize,
    idle_since: Option<f64>,
    idle_tail_count: usize,
    sign_start: f64,
    last_emit_time: Option<f64>,

    prev_wrist: Option<([f32; 2], [f32; 2])>,
    prev_ts: Option<f64>,
    pre_roll: VecDeque<Vec<f32>>,
    motion_hist: VecDeque<f32>,

    last_motion: f32,
    last_emitted_raw_frames: usize,
    last_trimmed_frames: usize,
}

impl MotionSegmenter {
    pub fn new(mut cfg: SegmenterConfig) -> Result<Self, &'static str> {
        let pose_stride =
            resolve_pose_stride(cfg.dim, cfg.pose_stride).ok_or("invalid dim/pose_stride")?;
        cfg.pose_stride = pose_stride;
        if cfg.target_frames == 0 {
            return Err("target_frames must be > 0");
        }
        if !cfg.motion_start_threshold.is_finite() || cfg.motion_start_threshold < 0.0 {
            return Err("invalid motion_start_threshold");
        }
        if !cfg.motion_stop_threshold.is_finite() || cfg.motion_stop_threshold < 0.0 {
            return Err("invalid motion_stop_threshold");
        }
        if !cfg.idle_timeout_s.is_finite() || cfg.idle_timeout_s < 0.0 {
            return Err("invalid idle_timeout_s");
        }
        if !cfg.max_sign_duration_s.is_finite() || cfg.max_sign_duration_s <= 0.0 {
            return Err("invalid max_sign_duration_s");
        }
        if !cfg.refractory_s.is_finite() || cfg.refractory_s < 0.0 {
            return Err("invalid refractory_s");
        }

        let pose_dims = N_UPPER_BODY_POSE * pose_stride;
        let pre_roll_cap = cfg.pre_roll_frames.max(1);

        Ok(Self {
            cfg,
            pose_stride,
            pose_dims,
            is_signing: false,
            active: Vec::new(),
            active_frames: 0,
            idle_since: None,
            idle_tail_count: 0,
            sign_start: 0.0,
            last_emit_time: None,
            prev_wrist: None,
            prev_ts: None,
            pre_roll: VecDeque::with_capacity(pre_roll_cap),
            motion_hist: VecDeque::with_capacity(MOTION_SMOOTH_WINDOW),
            last_motion: 0.0,
            last_emitted_raw_frames: 0,
            last_trimmed_frames: 0,
        })
    }

    #[inline]
    pub fn dim(&self) -> usize {
        self.cfg.dim
    }

    #[inline]
    pub fn target_frames(&self) -> usize {
        self.cfg.target_frames
    }

    #[inline]
    pub fn is_signing(&self) -> bool {
        self.is_signing
    }

    #[inline]
    pub fn last_motion(&self) -> f32 {
        self.last_motion
    }

    #[inline]
    pub fn active_frames(&self) -> usize {
        self.active_frames
    }

    #[inline]
    pub fn last_emitted_raw_frames(&self) -> usize {
        self.last_emitted_raw_frames
    }

    #[inline]
    pub fn last_trimmed_frames(&self) -> usize {
        self.last_trimmed_frames
    }

    pub fn reset(&mut self) {
        self.is_signing = false;
        self.active.clear();
        self.active_frames = 0;
        self.idle_since = None;
        self.idle_tail_count = 0;
        self.sign_start = 0.0;
        self.last_emit_time = None;
        self.prev_wrist = None;
        self.prev_ts = None;
        self.pre_roll.clear();
        self.motion_hist.clear();
        self.last_motion = 0.0;
        self.last_emitted_raw_frames = 0;
        self.last_trimmed_frames = 0;
    }

    fn compute_normalized_wrist_velocity(&mut self, frame: &[f32], ts: f64) -> f32 {
        let s = self.pose_stride;
        let lw_off = LEFT_WRIST_IDX * s;
        let rw_off = RIGHT_WRIST_IDX * s;
        let ls_off = LEFT_SHOULDER_IDX * s;
        let rs_off = RIGHT_SHOULDER_IDX * s;

        let lw = [frame[lw_off], frame[lw_off + 1]];
        let rw = [frame[rw_off], frame[rw_off + 1]];

        let mut velocity = 0.0f32;
        if let (Some((pl, pr)), Some(prev_ts)) = (self.prev_wrist, self.prev_ts) {
            let dlx = lw[0] - pl[0];
            let dly = lw[1] - pl[1];
            let drx = rw[0] - pr[0];
            let dry = rw[1] - pr[1];
            let disp_l = (dlx * dlx + dly * dly).sqrt();
            let disp_r = (drx * drx + dry * dry).sqrt();
            let disp = disp_l.max(disp_r);

            // Per-frame 2D shoulder width matching 2D wrist displacement.
            let sdx = frame[ls_off] - frame[rs_off];
            let sdy = frame[ls_off + 1] - frame[rs_off + 1];
            let mut sw = (sdx * sdx + sdy * sdy).sqrt();
            if !sw.is_finite() || sw < 1e-6 {
                sw = 1.0;
            }

            let raw_dt = ts - prev_ts;
            let dt = if raw_dt.is_finite() {
                raw_dt.clamp(DT_MIN_S, DT_MAX_S)
            } else {
                DT_FALLBACK_S
            };

            let v = (disp as f64) / ((sw as f64) * dt);
            velocity = if v.is_finite() { v as f32 } else { 0.0 };
        }

        self.prev_wrist = Some((lw, rw));
        self.prev_ts = Some(ts);
        velocity
    }

    fn has_hand(&self, frame: &[f32]) -> bool {
        let start = self.pose_dims;
        let end = (start + BOTH_HANDS_FLOATS).min(self.cfg.dim);
        for &v in &frame[start..end] {
            if v.abs() > HAND_PRESENCE_EPS {
                return true;
            }
        }
        false
    }

    /// Push one raw landmark frame with timestamp in seconds.
    ///
    /// Returns `Ok(true)` if a completed sign window was preprocessed and written into `out_window`
    /// (`target_frames * dim` floats), or `Ok(false)` if still accumulating / idle.
    pub fn push(
        &mut self,
        raw_frame: &[f32],
        timestamp_s: f64,
        out_window: &mut [f32],
    ) -> Result<bool, &'static str> {
        let out_needed = self
            .cfg
            .target_frames
            .checked_mul(self.cfg.dim)
            .ok_or("target_frames * dim overflow")?;
        if out_window.len() < out_needed {
            return Err("out_window buffer too small");
        }

        let ts = if timestamp_s.is_finite() {
            timestamp_s
        } else {
            self.prev_ts.map(|p| p + DT_FALLBACK_S).unwrap_or(0.0)
        };

        // Copy / pad / truncate & sanitize into a `dim`-sized frame.
        let mut frame = vec![0.0f32; self.cfg.dim];
        let copy_len = raw_frame.len().min(self.cfg.dim);
        for i in 0..copy_len {
            frame[i] = sanitize(raw_frame[i]);
        }

        // Normalized wrist velocity + 3-frame moving average.
        let inst_v = self.compute_normalized_wrist_velocity(&frame, ts);
        if self.motion_hist.len() == MOTION_SMOOTH_WINDOW {
            self.motion_hist.pop_front();
        }
        self.motion_hist.push_back(inst_v);
        let motion = self.motion_hist.iter().sum::<f32>() / (self.motion_hist.len() as f32);
        self.last_motion = motion;

        // Maintain pre-roll ring buffer.
        if self.cfg.pre_roll_frames > 0 {
            if self.pre_roll.len() == self.cfg.pre_roll_frames {
                self.pre_roll.pop_front();
            }
            self.pre_roll.push_back(frame.clone());
        }

        if !self.is_signing {
            let past_refractory = match self.last_emit_time {
                None => true,
                Some(last) => (ts - last) > self.cfg.refractory_s,
            };

            if self.has_hand(&frame)
                && motion > self.cfg.motion_start_threshold
                && past_refractory
            {
                self.is_signing = true;
                self.sign_start = ts;
                self.idle_since = None;
                self.idle_tail_count = 0;
                self.active.clear();
                self.active_frames = 0;

                if self.cfg.pre_roll_frames > 0 {
                    for f in &self.pre_roll {
                        self.active.extend_from_slice(f);
                        self.active_frames += 1;
                    }
                } else {
                    self.active.extend_from_slice(&frame);
                    self.active_frames = 1;
                }
            }
            return Ok(false);
        }

        // Currently signing: append frame.
        self.active.extend_from_slice(&frame);
        self.active_frames += 1;

        if motion < self.cfg.motion_stop_threshold {
            self.idle_tail_count += 1;
            match self.idle_since {
                None => {
                    self.idle_since = Some(ts);
                }
                Some(idle_start) => {
                    if (ts - idle_start) >= self.cfg.idle_timeout_s {
                        return self.finalize(ts, out_window);
                    }
                }
            }
        } else {
            self.idle_since = None;
            self.idle_tail_count = 0;
        }

        if (ts - self.sign_start) >= self.cfg.max_sign_duration_s {
            return self.finalize(ts, out_window);
        }

        Ok(false)
    }

    /// Push one frame and return `Option<Vec<f32>>` (convenience wrapper for Rust callers).
    pub fn push_vec(
        &mut self,
        raw_frame: &[f32],
        timestamp_s: f64,
    ) -> Result<Option<Vec<f32>>, &'static str> {
        let mut out = vec![0.0f32; self.cfg.target_frames * self.cfg.dim];
        if self.push(raw_frame, timestamp_s, &mut out)? {
            Ok(Some(out))
        } else {
            Ok(None)
        }
    }

    fn finalize(&mut self, ts: f64, out_window: &mut [f32]) -> Result<bool, &'static str> {
        // CRITICAL FIX: trim trailing idle frames accumulated during `idle_timeout_s`.
        // Keep at most 1 natural settling frame after the last active frame (`active[:last_active_idx + 2]`),
        // discarding all remaining trailing idle frames.
        let trim_frames = self.idle_tail_count.saturating_sub(1);
        let kept_frames = self.active_frames.saturating_sub(trim_frames);

        let dim = self.cfg.dim;
        let kept_floats = kept_frames * dim;

        // Reset active state before returning.
        self.is_signing = false;
        self.idle_since = None;
        self.idle_tail_count = 0;
        self.last_emit_time = Some(ts);
        self.last_trimmed_frames = trim_frames;

        if kept_frames < self.cfg.min_sign_frames {
            self.active.clear();
            self.active_frames = 0;
            self.last_emitted_raw_frames = 0;
            return Ok(false);
        }

        self.last_emitted_raw_frames = kept_frames;

        let res = preprocess_window(
            &self.active[..kept_floats],
            kept_frames,
            dim,
            self.pose_stride,
            self.cfg.target_frames,
            self.cfg.max_gap,
            self.cfg.clip_threshold,
            self.cfg.smooth_window,
            out_window,
        );

        self.active.clear();
        self.active_frames = 0;

        res?;
        Ok(true)
    }
}
