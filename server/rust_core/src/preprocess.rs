//! Landmark sequence preprocessing for Vietnamese Sign Language (VSL).
//!
//! Supports both canonical `v1_226` (`25*4` pose `[x,y,z,vis]` + `21*3` left hand + `21*3` right hand),
//! legacy `v1_201` (`25*3` pose `[x,y,z]` + `21*3` left hand + `21*3` right hand),
//! and future `v1_280` (`v1_226` + `18*3` face NMMs).

pub const N_UPPER_BODY_POSE: usize = 25;
pub const N_HAND_LANDMARKS: usize = 21;
pub const HAND_FLOATS: usize = N_HAND_LANDMARKS * 3; // 63
pub const BOTH_HANDS_FLOATS: usize = HAND_FLOATS * 2; // 126

pub const LEFT_SHOULDER_IDX: usize = 11;
pub const RIGHT_SHOULDER_IDX: usize = 12;
pub const LEFT_WRIST_IDX: usize = 15;
pub const RIGHT_WRIST_IDX: usize = 16;

pub const DEFAULT_TARGET_FRAMES: usize = 60;
pub const DEFAULT_MAX_GAP: usize = 2;
pub const DEFAULT_CLIP_THRESHOLD: f32 = 5.0;
pub const DEFAULT_SMOOTH_WINDOW: usize = 3;

pub const DIM_V1_201: usize = 201;
pub const DIM_V1_226: usize = 226;
pub const DIM_V1_280: usize = 280;

/// Replace NaN / ±Inf with 0.0 to guarantee NaN/Inf-free numeric outputs.
#[inline]
pub fn sanitize(v: f32) -> f32 {
    if v.is_finite() {
        v
    } else {
        0.0
    }
}

/// Resolve pose stride (3 or 4) from an explicit stride or feature dimension.
/// Returns `None` if the stride/dimension combination is invalid.
#[inline]
pub fn resolve_pose_stride(dim: usize, pose_stride: usize) -> Option<usize> {
    let stride = if pose_stride == 0 {
        if dim == DIM_V1_226 || dim == DIM_V1_280 {
            4
        } else {
            3
        }
    } else {
        pose_stride
    };

    if stride != 3 && stride != 4 {
        return None;
    }

    let pose_dims = N_UPPER_BODY_POSE * stride;
    if dim < pose_dims || (dim - pose_dims) % 3 != 0 {
        return None;
    }
    Some(stride)
}

/// Resolve `pose_dims` from `dim` and an optional explicit `pose_dims` (0 = auto).
#[inline]
pub fn resolve_pose_dims(dim: usize, pose_dims: usize) -> Option<usize> {
    if pose_dims == 0 {
        let stride = resolve_pose_stride(dim, 0)?;
        Some(N_UPPER_BODY_POSE * stride)
    } else if pose_dims <= dim {
        Some(pose_dims)
    } else {
        None
    }
}

#[inline]
fn is_hand_landmark_missing(x: f32, y: f32, z: f32) -> bool {
    if !x.is_finite() || !y.is_finite() || !z.is_finite() {
        return true;
    }
    x == 0.0 && y == 0.0 && z == 0.0
}

fn repair_single_hand(
    seq: &mut [f32],
    n_frames: usize,
    dim: usize,
    hand_offset: usize,
    max_gap: usize,
) {
    if hand_offset + HAND_FLOATS > dim {
        return;
    }

    for lm_idx in 0..N_HAND_LANDMARKS {
        let col = hand_offset + lm_idx * 3;
        let mut t = 0usize;
        while t < n_frames {
            let base = t * dim + col;
            if !is_hand_landmark_missing(seq[base], seq[base + 1], seq[base + 2]) {
                t += 1;
                continue;
            }

            let start = t;
            while t < n_frames {
                let b = t * dim + col;
                if is_hand_landmark_missing(seq[b], seq[b + 1], seq[b + 2]) {
                    t += 1;
                } else {
                    break;
                }
            }
            let end = t - 1; // inclusive
            let gap_len = end - start + 1;

            if gap_len <= max_gap && start > 0 && t < n_frames {
                let left_base = (start - 1) * dim + col;
                let right_base = t * dim + col;
                let lx = seq[left_base];
                let ly = seq[left_base + 1];
                let lz = seq[left_base + 2];
                let rx = seq[right_base];
                let ry = seq[right_base + 1];
                let rz = seq[right_base + 2];

                let denom = (gap_len + 1) as f32;
                for k in 0..gap_len {
                    let alpha = (k + 1) as f32 / denom;
                    let dst = (start + k) * dim + col;
                    seq[dst] = lx + alpha * (rx - lx);
                    seq[dst + 1] = ly + alpha * (ry - ly);
                    seq[dst + 2] = lz + alpha * (rz - lz);
                }
            } else {
                // Unrepaired missing frames: sanitize any non-finite values to 0.0.
                for k in start..=end {
                    let dst = k * dim + col;
                    seq[dst] = sanitize(seq[dst]);
                    seq[dst + 1] = sanitize(seq[dst + 1]);
                    seq[dst + 2] = sanitize(seq[dst + 2]);
                }
            }
        }
    }
}

/// Linearly interpolate short missing hand landmark gaps (`<= max_gap`) in-place.
///
/// Works on both `v1_226` (`pose_dims = 100`) and legacy `v1_201` (`pose_dims = 75`).
pub fn repair_missing_hand_landmarks(
    seq: &mut [f32],
    n_frames: usize,
    dim: usize,
    pose_dims: usize,
    max_gap: usize,
) -> Result<(), &'static str> {
    let expected = n_frames
        .checked_mul(dim)
        .ok_or("n_frames * dim overflow")?;
    if seq.len() < expected {
        return Err("sequence buffer too small");
    }
    if n_frames == 0 || dim == 0 {
        return Ok(());
    }

    let resolved_pose_dims =
        resolve_pose_dims(dim, pose_dims).ok_or("invalid pose_dims for dim")?;

    if n_frames < 3 || max_gap < 1 {
        // Still sanitize any non-finite hand values.
        let hand_end = (resolved_pose_dims + BOTH_HANDS_FLOATS).min(dim);
        for f in 0..n_frames {
            let row = f * dim;
            for c in resolved_pose_dims..hand_end {
                seq[row + c] = sanitize(seq[row + c]);
            }
        }
        return Ok(());
    }

    let seq_slice = &mut seq[..expected];
    // Left hand
    repair_single_hand(seq_slice, n_frames, dim, resolved_pose_dims, max_gap);
    // Right hand
    repair_single_hand(
        seq_slice,
        n_frames,
        dim,
        resolved_pose_dims + HAND_FLOATS,
        max_gap,
    );
    Ok(())
}

/// Per-frame shoulder-centered `(ls + rs) / 2` and shoulder-width-scaled (`norm(ls - rs)`,
/// falling back to `1.0` when `< 1e-6`) normalization in-place.
///
/// In `v1_226` (`pose_stride = 4`), pose landmarks `0..25` have layout `[x, y, z, vis]`:
/// `(x, y, z)` are normalized while finite `vis` channels are preserved untouched
/// (non-finite `vis` is sanitized to `0.0`).
/// Remaining landmarks (left hand, right hand, optional face) have stride 3 `[x, y, z]`.
pub fn normalize_landmarks(
    seq: &mut [f32],
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
) -> Result<(), &'static str> {
    let expected = n_frames
        .checked_mul(dim)
        .ok_or("n_frames * dim overflow")?;
    if seq.len() < expected {
        return Err("sequence buffer too small");
    }
    if n_frames == 0 || dim == 0 {
        return Ok(());
    }

    let stride = resolve_pose_stride(dim, pose_stride).ok_or("invalid pose_stride for dim")?;
    let pose_dims = N_UPPER_BODY_POSE * stride;
    let ls_off = LEFT_SHOULDER_IDX * stride;
    let rs_off = RIGHT_SHOULDER_IDX * stride;
    let extra_landmarks = (dim - pose_dims) / 3;

    for f in 0..n_frames {
        let base = f * dim;
        let frame = &mut seq[base..base + dim];

        let ls_x = sanitize(frame[ls_off]);
        let ls_y = sanitize(frame[ls_off + 1]);
        let ls_z = sanitize(frame[ls_off + 2]);

        let rs_x = sanitize(frame[rs_off]);
        let rs_y = sanitize(frame[rs_off + 1]);
        let rs_z = sanitize(frame[rs_off + 2]);

        let cx = (ls_x + rs_x) * 0.5;
        let cy = (ls_y + rs_y) * 0.5;
        let cz = (ls_z + rs_z) * 0.5;

        let dx = ls_x - rs_x;
        let dy = ls_y - rs_y;
        let dz = ls_z - rs_z;
        let mut sw = (dx * dx + dy * dy + dz * dz).sqrt();
        if !sw.is_finite() || sw < 1e-6 {
            sw = 1.0;
        }

        // Pose landmarks (0..25)
        for p in 0..N_UPPER_BODY_POSE {
            let off = p * stride;
            frame[off] = (sanitize(frame[off]) - cx) / sw;
            frame[off + 1] = (sanitize(frame[off + 1]) - cy) / sw;
            frame[off + 2] = (sanitize(frame[off + 2]) - cz) / sw;
            if stride == 4 {
                // Preserve finite visibility untouched.
                frame[off + 3] = sanitize(frame[off + 3]);
            }
        }

        // Hands (+ optional face NMMs), stride 3 [x, y, z]
        for h in 0..extra_landmarks {
            let off = pose_dims + h * 3;
            frame[off] = (sanitize(frame[off]) - cx) / sw;
            frame[off + 1] = (sanitize(frame[off + 1]) - cy) / sw;
            frame[off + 2] = (sanitize(frame[off + 2]) - cz) / sw;
        }
    }

    Ok(())
}

#[inline]
fn is_visibility_channel(col: usize, pose_stride: usize) -> bool {
    pose_stride == 4 && col < N_UPPER_BODY_POSE * 4 && col % 4 == 3
}

/// Clip outliers to `[-clip_threshold, clip_threshold]` and apply edge-padded moving-average
/// temporal smoothing (`smooth_window`), while preserving visibility channels in `[0.0, 1.0]`
/// for `v1_226` (`pose_stride == 4`).
pub fn clean_sequence(
    seq: &mut [f32],
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
    clip_threshold: f32,
    smooth_window: usize,
) -> Result<(), &'static str> {
    let expected = n_frames
        .checked_mul(dim)
        .ok_or("n_frames * dim overflow")?;
    if seq.len() < expected {
        return Err("sequence buffer too small");
    }
    if n_frames == 0 || dim == 0 {
        return Ok(());
    }

    let stride = if pose_stride == 0 {
        if dim == DIM_V1_226 || dim == DIM_V1_280 {
            4
        } else {
            3
        }
    } else if pose_stride == 3 || pose_stride == 4 {
        pose_stride
    } else {
        return Err("invalid pose_stride");
    };

    let thresh = if clip_threshold.is_finite() && clip_threshold > 0.0 {
        clip_threshold
    } else {
        DEFAULT_CLIP_THRESHOLD
    };

    // Step 1: Sanitize and clip.
    for f in 0..n_frames {
        let row = f * dim;
        for c in 0..dim {
            let v = sanitize(seq[row + c]);
            seq[row + c] = if is_visibility_channel(c, stride) {
                v.clamp(0.0, 1.0)
            } else {
                v.clamp(-thresh, thresh)
            };
        }
    }

    // Step 2: Edge-padded moving average temporal smoothing on coordinate channels.
    if smooth_window <= 1 {
        return Ok(());
    }
    let win = if smooth_window % 2 == 0 {
        smooth_window + 1
    } else {
        smooth_window
    };
    if n_frames < win {
        return Ok(());
    }

    let pad = (win / 2) as isize;
    let inv_win = 1.0f32 / (win as f32);
    let max_idx = (n_frames - 1) as isize;

    let src = seq[..expected].to_vec();
    for f in 0..n_frames {
        let dst_row = f * dim;
        let fi = f as isize;
        for c in 0..dim {
            if is_visibility_channel(c, stride) {
                // Visibility already clamped to [0, 1]; preserve per-frame visibility.
                continue;
            }
            let mut sum = 0.0f32;
            for k in -pad..=pad {
                let src_f = (fi + k).clamp(0, max_idx) as usize;
                sum += src[src_f * dim + c];
            }
            seq[dst_row + c] = sum * inv_win;
        }
    }

    Ok(())
}

/// Linearly resample `(n_frames, dim)` to `(target_frames, dim)` into `out`.
///
/// Matches `scipy.interpolate.interp1d(linspace(0, 1, n_frames), seq, axis=0, kind='linear')`.
/// Returns zeros if `n_frames < 2`.
pub fn interpolate_linear(
    seq: &[f32],
    n_frames: usize,
    dim: usize,
    target_frames: usize,
    out: &mut [f32],
) -> Result<(), &'static str> {
    let in_len = n_frames
        .checked_mul(dim)
        .ok_or("n_frames * dim overflow")?;
    let out_len = target_frames
        .checked_mul(dim)
        .ok_or("target_frames * dim overflow")?;

    if seq.len() < in_len {
        return Err("input sequence buffer too small");
    }
    if out.len() < out_len {
        return Err("output sequence buffer too small");
    }
    if target_frames == 0 || dim == 0 {
        return Ok(());
    }

    if n_frames < 2 {
        out[..out_len].fill(0.0);
        return Ok(());
    }

    if n_frames == target_frames {
        for i in 0..out_len {
            out[i] = sanitize(seq[i]);
        }
        return Ok(());
    }

    if target_frames == 1 {
        for c in 0..dim {
            out[c] = sanitize(seq[c]);
        }
        return Ok(());
    }

    let scale = (n_frames - 1) as f64 / (target_frames - 1) as f64;
    for i in 0..target_frames {
        let pos = (i as f64) * scale;
        let idx0 = (pos.floor() as usize).min(n_frames - 1);
        let idx1 = (idx0 + 1).min(n_frames - 1);
        let alpha = (pos - idx0 as f64) as f32;

        let row0 = idx0 * dim;
        let row1 = idx1 * dim;
        let dst_row = i * dim;
        for c in 0..dim {
            let v0 = sanitize(seq[row0 + c]);
            let v1 = sanitize(seq[row1 + c]);
            out[dst_row + c] = v0 + alpha * (v1 - v0);
        }
    }

    Ok(())
}

/// Fused single-call preprocessing pipeline:
/// `repair_missing_hand_landmarks -> normalize_landmarks -> clean_sequence -> interpolate_linear`.
///
/// Does not mutate `seq_in`. Writes `(target_frames, dim)` into `out`.
#[allow(clippy::too_many_arguments)]
pub fn preprocess_window(
    seq_in: &[f32],
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
    target_frames: usize,
    max_gap: usize,
    clip_threshold: f32,
    smooth_window: usize,
    out: &mut [f32],
) -> Result<(), &'static str> {
    let in_len = n_frames
        .checked_mul(dim)
        .ok_or("n_frames * dim overflow")?;
    let out_len = target_frames
        .checked_mul(dim)
        .ok_or("target_frames * dim overflow")?;

    if seq_in.len() < in_len {
        return Err("input sequence buffer too small");
    }
    if out.len() < out_len {
        return Err("output sequence buffer too small");
    }
    if target_frames == 0 || dim == 0 {
        return Ok(());
    }
    if n_frames == 0 {
        out[..out_len].fill(0.0);
        return Ok(());
    }

    let stride = resolve_pose_stride(dim, pose_stride).ok_or("invalid pose_stride for dim")?;
    let pose_dims = N_UPPER_BODY_POSE * stride;

    let mut work = seq_in[..in_len].to_vec();
    repair_missing_hand_landmarks(&mut work, n_frames, dim, pose_dims, max_gap)?;
    normalize_landmarks(&mut work, n_frames, dim, stride)?;
    clean_sequence(&mut work, n_frames, dim, stride, clip_threshold, smooth_window)?;
    interpolate_linear(&work, n_frames, dim, target_frames, &mut out[..out_len])?;
    Ok(())
}
