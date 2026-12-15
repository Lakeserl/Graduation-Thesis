//! Safe C ABI (`extern "C"`) bindings for `vsl_core_rs`.
//!
//! Designed to be loaded via Python `ctypes` (which automatically releases the GIL
//! during every C call). All entrypoints validate pointers, check integer overflows,
//! and catch panics so UB or unwinding across FFI can never occur.

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice;

use crate::preprocess;
use crate::segmenter::{MotionSegmenter, SegmenterConfig};

pub const ERR_NULL_PTR: i32 = -1;
pub const ERR_INVALID_ARG: i32 = -2;
pub const ERR_OVERFLOW: i32 = -3;
pub const ERR_PANIC: i32 = -99;

/// ABI version identifier (`0x00_01_00` = v0.1.0).
#[no_mangle]
pub extern "C" fn vsl_core_version() -> u32 {
    0x00_01_00
}

#[no_mangle]
pub extern "C" fn vsl_repair_missing_hand_landmarks(
    seq: *mut f32,
    n_frames: usize,
    dim: usize,
    pose_dims: usize,
    max_gap: usize,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if n_frames == 0 || dim == 0 {
            return 0;
        }
        if seq.is_null() {
            return ERR_NULL_PTR;
        }
        let len = match n_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let buf = unsafe { slice::from_raw_parts_mut(seq, len) };
        match preprocess::repair_missing_hand_landmarks(buf, n_frames, dim, pose_dims, max_gap) {
            Ok(()) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
pub extern "C" fn vsl_normalize_landmarks(
    seq: *mut f32,
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if n_frames == 0 || dim == 0 {
            return 0;
        }
        if seq.is_null() {
            return ERR_NULL_PTR;
        }
        let len = match n_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let buf = unsafe { slice::from_raw_parts_mut(seq, len) };
        match preprocess::normalize_landmarks(buf, n_frames, dim, pose_stride) {
            Ok(()) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
pub extern "C" fn vsl_clean_sequence(
    seq: *mut f32,
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
    clip_threshold: f32,
    smooth_window: usize,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if n_frames == 0 || dim == 0 {
            return 0;
        }
        if seq.is_null() {
            return ERR_NULL_PTR;
        }
        let len = match n_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let buf = unsafe { slice::from_raw_parts_mut(seq, len) };
        match preprocess::clean_sequence(
            buf,
            n_frames,
            dim,
            pose_stride,
            clip_threshold,
            smooth_window,
        ) {
            Ok(()) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
pub extern "C" fn vsl_interpolate_linear(
    seq_in: *const f32,
    n_frames: usize,
    dim: usize,
    target_frames: usize,
    out: *mut f32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if target_frames == 0 || dim == 0 {
            return 0;
        }
        if out.is_null() {
            return ERR_NULL_PTR;
        }
        let out_len = match target_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let out_slice = unsafe { slice::from_raw_parts_mut(out, out_len) };

        if n_frames == 0 {
            out_slice.fill(0.0);
            return 0;
        }
        if seq_in.is_null() {
            return ERR_NULL_PTR;
        }
        let in_len = match n_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let in_slice = unsafe { slice::from_raw_parts(seq_in, in_len) };

        match preprocess::interpolate_linear(in_slice, n_frames, dim, target_frames, out_slice) {
            Ok(()) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
#[allow(clippy::too_many_arguments)]
pub extern "C" fn vsl_preprocess_window(
    seq_in: *const f32,
    n_frames: usize,
    dim: usize,
    pose_stride: usize,
    target_frames: usize,
    max_gap: usize,
    clip_threshold: f32,
    smooth_window: usize,
    out: *mut f32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if target_frames == 0 || dim == 0 {
            return 0;
        }
        if out.is_null() {
            return ERR_NULL_PTR;
        }
        let out_len = match target_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let out_slice = unsafe { slice::from_raw_parts_mut(out, out_len) };

        if n_frames == 0 {
            out_slice.fill(0.0);
            return 0;
        }
        if seq_in.is_null() {
            return ERR_NULL_PTR;
        }
        let in_len = match n_frames.checked_mul(dim) {
            Some(l) => l,
            None => return ERR_OVERFLOW,
        };
        let in_slice = unsafe { slice::from_raw_parts(seq_in, in_len) };

        match preprocess::preprocess_window(
            in_slice,
            n_frames,
            dim,
            pose_stride,
            target_frames,
            max_gap,
            clip_threshold,
            smooth_window,
            out_slice,
        ) {
            Ok(()) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
#[allow(clippy::too_many_arguments)]
pub extern "C" fn vsl_segmenter_new(
    dim: usize,
    pose_stride: usize,
    target_frames: usize,
    motion_start_threshold: f32,
    motion_stop_threshold: f32,
    idle_timeout_s: f64,
    max_sign_duration_s: f64,
    min_sign_frames: usize,
    pre_roll_frames: usize,
    refractory_s: f64,
    max_gap: usize,
    clip_threshold: f32,
    smooth_window: usize,
) -> *mut MotionSegmenter {
    catch_unwind(AssertUnwindSafe(|| {
        let cfg = SegmenterConfig {
            dim,
            pose_stride,
            target_frames,
            motion_start_threshold,
            motion_stop_threshold,
            idle_timeout_s,
            max_sign_duration_s,
            min_sign_frames,
            pre_roll_frames,
            refractory_s,
            max_gap,
            clip_threshold,
            smooth_window,
        };
        match MotionSegmenter::new(cfg) {
            Ok(seg) => Box::into_raw(Box::new(seg)),
            Err(_) => std::ptr::null_mut(),
        }
    }))
    .unwrap_or(std::ptr::null_mut())
}

/// Push one landmark frame into the segmenter.
///
/// Return values:
/// - `1`: completed sign window written to `out_window` (`target_frames * dim` floats).
/// - `0`: no window emitted yet.
/// - `< 0`: error code.
#[no_mangle]
pub extern "C" fn vsl_segmenter_push(
    handle: *mut MotionSegmenter,
    frame: *const f32,
    frame_len: usize,
    timestamp_s: f64,
    out_window: *mut f32,
    out_len: usize,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() || out_window.is_null() {
            return ERR_NULL_PTR;
        }
        if frame_len > 0 && frame.is_null() {
            return ERR_NULL_PTR;
        }
        let seg = unsafe { &mut *handle };
        let frame_slice = if frame_len == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(frame, frame_len) }
        };
        let out_slice = if out_len == 0 {
            &mut []
        } else {
            unsafe { slice::from_raw_parts_mut(out_window, out_len) }
        };

        match seg.push(frame_slice, timestamp_s, out_slice) {
            Ok(true) => 1,
            Ok(false) => 0,
            Err(_) => ERR_INVALID_ARG,
        }
    }))
    .unwrap_or(ERR_PANIC)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_is_signing(handle: *const MotionSegmenter) -> bool {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() {
            return false;
        }
        let seg = unsafe { &*handle };
        seg.is_signing()
    }))
    .unwrap_or(false)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_last_motion(handle: *const MotionSegmenter) -> f32 {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() {
            return 0.0;
        }
        let seg = unsafe { &*handle };
        seg.last_motion()
    }))
    .unwrap_or(0.0)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_active_frames(handle: *const MotionSegmenter) -> usize {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() {
            return 0;
        }
        let seg = unsafe { &*handle };
        seg.active_frames()
    }))
    .unwrap_or(0)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_last_emitted_raw_frames(handle: *const MotionSegmenter) -> usize {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() {
            return 0;
        }
        let seg = unsafe { &*handle };
        seg.last_emitted_raw_frames()
    }))
    .unwrap_or(0)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_last_trimmed_frames(handle: *const MotionSegmenter) -> usize {
    catch_unwind(AssertUnwindSafe(|| {
        if handle.is_null() {
            return 0;
        }
        let seg = unsafe { &*handle };
        seg.last_trimmed_frames()
    }))
    .unwrap_or(0)
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_reset(handle: *mut MotionSegmenter) {
    let _ = catch_unwind(AssertUnwindSafe(|| {
        if !handle.is_null() {
            let seg = unsafe { &mut *handle };
            seg.reset();
        }
    }));
}

#[no_mangle]
pub extern "C" fn vsl_segmenter_free(handle: *mut MotionSegmenter) {
    let _ = catch_unwind(AssertUnwindSafe(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle));
            }
        }
    }));
}
