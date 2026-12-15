"""
User Enrollment & Fine-tuning Endpoints
========================================

Workflow:
1. POST /api/enrollment/calibrate       - Gửi video 30s → đo shoulder width → lưu profile
2. POST /api/enrollment/samples/submit  - Gửi landmarks JSON cho 1 từ (gọi nhiều lần)
3. POST /api/enrollment/finetune        - Kích hoạt fine-tune với samples đã collect
4. GET  /api/enrollment/profile/{id}    - Check status
5. DELETE /api/enrollment/reset/{id}    - Xóa enrollment
"""

import os
import json
import time
import logging
import asyncio
import numpy as np
import tempfile
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Header, Query
from fastapi.responses import JSONResponse

from app.utils.auth_helpers import resolve_http_token

from app.pipelines.preprocess import (
    TARGET_FRAMES,
    N_UPPER_BODY_POSE,
    N_HAND_LANDMARKS,
    LEFT_SHOULDER_IDX,
    RIGHT_SHOULDER_IDX,
    preprocess_window,
)
from app.pipelines.user_enrollment import (
    UserEnrollmentManager,
    EnrollmentConfig,
    UserProfile,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/api/enrollment', tags=['enrollment'])

MAX_CALIBRATION_VIDEO_BYTES = 50 * 1024 * 1024  # 50 MB upload cap

# Global enrollment manager
_manager: Optional[UserEnrollmentManager] = None


def get_manager() -> UserEnrollmentManager:
    global _manager
    if _manager is None:
        _manager = UserEnrollmentManager(EnrollmentConfig())
    return _manager


def _verify_clerk_token(token: str) -> dict:
    """Verify Clerk JWT và trả về payload. Raise HTTPException nếu invalid."""
    from clerk_backend_api.security.verifytoken import (
        verify_token, VerifyTokenOptions, TokenVerificationError,
    )
    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise HTTPException(500, "Server misconfiguration: CLERK_SECRET_KEY not set")
    try:
        return verify_token(token, VerifyTokenOptions(secret_key=secret_key))
    except TokenVerificationError as e:
        raise HTTPException(401, f"Unauthorized: {e.args[0]}")
    except Exception as e:
        raise HTTPException(401, f"Token verification failed: {str(e)}")


def _extract_user_id(payload: dict) -> str:
    return payload.get('sub', payload.get('user_id', 'anonymous'))


def _extract_frames_from_video(video_path: str, max_frames: int = 900) -> list:
    import cv2
    cap = cv2.VideoCapture(video_path)
    frames = []
    while len(frames) < max_frames:
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(frame)
    cap.release()
    return frames


# ══════════════════════════════════════════════════════════════════════════════
# Endpoints
# ══════════════════════════════════════════════════════════════════════════════

def _require_auth_payload(
    authorization: Optional[str],
    legacy_token: Optional[str],
) -> dict:
    resolved = resolve_http_token(authorization, legacy_token)
    if not resolved:
        raise HTTPException(401, "Missing Authorization Bearer token")
    return _verify_clerk_token(resolved)


@router.post('/calibrate')
async def calibrate_body(
    token: Optional[str] = Form(default=None),
    region: str = Form(...),
    video: UploadFile = File(..., description='~30s video MP4'),
    authorization: Optional[str] = Header(default=None),
):
    """
    Bước 1: Calibrate body measurements từ video ~30s.
    """
    payload = _require_auth_payload(authorization, token)
    user_id = _extract_user_id(payload)

    if region not in ('bac', 'nam', 'trung', 'all'):
        raise HTTPException(400, f"Invalid region: {region}")

    tmp_path: Optional[str] = None
    total_bytes = 0
    try:
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
            tmp_path = tmp.name
            while True:
                chunk = await video.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_CALIBRATION_VIDEO_BYTES:
                    raise HTTPException(
                        413,
                        f"Video exceeds maximum size of {MAX_CALIBRATION_VIDEO_BYTES // (1024 * 1024)}MB",
                    )
                tmp.write(chunk)
        if total_bytes == 0:
            raise HTTPException(400, 'Empty video upload')
        frames = await asyncio.to_thread(_extract_frames_from_video, tmp_path, 900)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    if len(frames) < 30:
        raise HTTPException(400, 'Video quá ngắn. Cần ít nhất ~30 frames.')

    try:
        manager = get_manager()
        profile = await asyncio.to_thread(manager.calibrate, user_id, region, frames)
    except Exception as e:
        logger.error(f"Calibration failed for {user_id}: {e}")
        raise HTTPException(500, f"Calibration failed: {e}")

    return JSONResponse({
        'success'            : True,
        'user_id'            : user_id,
        'region'             : region,
        'shoulder_width_mean': profile.shoulder_width_mean,
        'is_calibrated'      : True,
        'message'            : 'Calibration thành công! Tiếp tục ký từ mẫu.',
    })


@router.post('/samples/submit')
async def submit_sign_sample(
    token: Optional[str] = Form(default=None),
    word: str = Form(...),
    landmarks_data: str = Form(...),
    authorization: Optional[str] = Header(default=None),
):
    """
    Bước 2a: Gửi landmarks sequence của 1 lần ký 1 từ.
    landmarks_data: JSON array các frame, mỗi frame = {p, l, r, t}
    """
    payload = _require_auth_payload(authorization, token)
    user_id = _extract_user_id(payload)

    manager = get_manager()
    profile = manager.get_profile(user_id)
    if not profile or not profile.is_calibrated:
        raise HTTPException(400, "User chưa calibrate. Chạy /calibrate trước!")

    try:
        landmarks_seq = json.loads(landmarks_data)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON trong landmarks_data")

    if not isinstance(landmarks_seq, list) or len(landmarks_seq) < 5:
        raise HTTPException(400, "Cần ít nhất 5 frames landmarks")

    try:
        manager.save_sample(user_id, word, landmarks_seq)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Failed to save sample: {e}")

    all_samples = manager.get_collected_samples(user_id)
    words_collected = sorted(set(w for w, _ in all_samples))

    return JSONResponse({
        'status'         : 'sample_saved',
        'user_id'        : user_id,
        'word'           : word,
        'total_samples'  : len(all_samples),
        'words_collected': words_collected,
    })


@router.post('/finetune')
async def finetune_model(
    token: Optional[str] = Form(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """
    Bước 2b: Fine-tune model từ samples đã collect.
    """
    payload = _require_auth_payload(authorization, token)
    user_id = _extract_user_id(payload)

    manager = get_manager()
    profile = manager.get_profile(user_id)
    if not profile:
        raise HTTPException(404, f"User không tồn tại: {user_id}")
    if not profile.is_calibrated:
        raise HTTPException(400, "User chưa calibrate!")

    all_samples = manager.get_collected_samples(user_id)
    if not all_samples:
        raise HTTPException(400, "Chưa có samples. Gửi qua /samples/submit trước!")

    word_frames: dict = {}
    for word, sample_path in all_samples:
        try:
            with open(sample_path, encoding='utf-8') as f:
                landmarks_seq = json.load(f)
            word_frames.setdefault(word, []).append(landmarks_seq)
        except Exception as e:
            logger.warning(f"Failed to load {word}/{sample_path}: {e}")

    if not word_frames:
        raise HTTPException(400, "Không đọc được samples từ disk!")

    try:
        model_path = await asyncio.to_thread(
            _finetune_from_landmarks, manager, user_id, word_frames
        )
    except Exception as e:
        logger.error(f"Fine-tune failed for {user_id}: {e}")
        raise HTTPException(500, f"Fine-tune failed: {e}")

    return JSONResponse({
        'success'      : True,
        'user_id'      : user_id,
        'model_path'   : model_path,
        'words_trained': list(word_frames.keys()),
        'message'      : f'Fine-tune xong {len(word_frames)} từ! Model sẵn sàng.',
    })


def _finetune_from_landmarks(
    manager: UserEnrollmentManager,
    user_id: str,
    word_landmarks: dict,
) -> str:
    """
    Fine-tune từ landmark sequences (không cần BGR frames hoặc MediaPipe).
    word_landmarks: { word → [ [frame_dict, ...], [frame_dict, ...] ] }
    """
    profile = manager._load_profile(user_id)
    target_frames = manager.get_target_frames_for_region(profile.region)
    word_samples = {}

    for word, attempts in word_landmarks.items():
        sequences = []
        for landmarks_seq in attempts:
            seq = _landmarks_seq_to_numpy_sequence(
                landmarks_seq,
                profile,
                target_frames=target_frames,
            )
            if seq is not None:
                sequences.append(seq)

        if len(sequences) >= manager.cfg.min_samples_per_word:
            word_samples[word] = sequences
            logger.info(f"  '{word}': {len(sequences)} sequences (target_frames={target_frames})")
        else:
            logger.warning(
                f"  '{word}': chỉ {len(sequences)} sequences, cần {manager.cfg.min_samples_per_word}"
            )

    if not word_samples:
        raise ValueError("Không đủ samples hợp lệ!")

    model_path = manager.finetuner.finetune(profile, word_samples)

    # Persist updated fine-tune flags on user profile
    profile.is_finetuned = True
    profile.finetuned_at = time.strftime('%Y-%m-%d %H:%M:%S')
    profile.model_path   = model_path
    manager.save_profile(user_id, profile)

    return model_path


def _landmarks_seq_to_numpy_sequence(
    landmarks_seq: list,
    profile: Optional[UserProfile] = None,
    target_frames: int = TARGET_FRAMES,
) -> Optional[np.ndarray]:
    """
    Convert list of `{p, l, r}` dicts → unified preprocessed numpy array `(target_frames, 201)`.
    Uses `app.pipelines.preprocess.preprocess_window` (default `TARGET_FRAMES = 60`, linear).
    """
    raw = []
    for frame_dict in landmarks_seq:
        pose_raw  = frame_dict.get('p') or frame_dict.get('pose') or []
        left_raw  = frame_dict.get('l') or frame_dict.get('left_hand') or []
        right_raw = frame_dict.get('r') or frame_dict.get('right_hand') or []

        pose  = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
        left  = np.zeros((N_HAND_LANDMARKS,  3), dtype=np.float32)
        right = np.zeros((N_HAND_LANDMARKS,  3), dtype=np.float32)

        for i, pt in enumerate(pose_raw[:N_UPPER_BODY_POSE]):
            if pt and len(pt) >= 3:
                pose[i] = [pt[0], pt[1], pt[2]]

        for i, pt in enumerate(left_raw[:N_HAND_LANDMARKS]):
            if pt and len(pt) >= 3:
                left[i] = [pt[0], pt[1], pt[2]]

        for i, pt in enumerate(right_raw[:N_HAND_LANDMARKS]):
            if pt and len(pt) >= 3:
                right[i] = [pt[0], pt[1], pt[2]]

        if not np.any(pose[LEFT_SHOULDER_IDX] != 0) or not np.any(pose[RIGHT_SHOULDER_IDX] != 0):
            continue

        frame_data = np.concatenate([pose, left, right], axis=0)  # (67, 3)
        raw.append(frame_data.flatten())

    if len(raw) < 5:
        return None

    sequence = np.asarray(raw, dtype=np.float32)
    return preprocess_window(sequence, target_frames=int(target_frames))


@router.get('/profile/{user_id}')
async def get_user_profile(
    user_id: str,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Lấy profile và status enrollment của user."""
    payload = _require_auth_payload(authorization, token)
    requester_id = _extract_user_id(payload)
    if requester_id != user_id:
        raise HTTPException(403, "Forbidden")

    manager = get_manager()
    profile = manager.get_profile(user_id)

    if not profile:
        return JSONResponse({
            'enrolled'      : False,
            'is_calibrated' : False,
            'is_finetuned'  : False,
        })

    samples = manager.get_collected_samples(user_id)
    words_collected = sorted(set(w for w, _ in samples))

    return JSONResponse({
        'enrolled'           : True,
        'user_id'            : user_id,
        'region'             : profile.region,
        'is_calibrated'      : profile.is_calibrated,
        'is_finetuned'       : profile.is_finetuned,
        'calibrated_at'      : profile.calibrated_at,
        'finetuned_at'       : profile.finetuned_at,
        'finetune_accuracy'  : profile.finetune_accuracy,
        'shoulder_width_mean': profile.shoulder_width_mean,
        'samples_collected'  : len(samples),
        'words_collected'    : words_collected,
    })


@router.delete('/reset/{user_id}')
async def reset_enrollment(
    user_id: str,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Xóa toàn bộ enrollment data của user."""
    payload = _require_auth_payload(authorization, token)
    requester_id = _extract_user_id(payload)
    if requester_id != user_id:
        raise HTTPException(403, "Forbidden")

    manager = get_manager()
    try:
        manager.delete_profile(user_id)
    except Exception as e:
        raise HTTPException(500, str(e))

    return JSONResponse({
        'status' : 'reset_completed',
        'user_id': user_id,
        'message': 'All enrollment data deleted',
    })


@router.get('/health')
async def health():
    """Health check cho enrollment service."""
    manager = get_manager()
    return {
        'status'          : 'ok',
        'service'         : 'enrollment',
        'user_profile_dir': str(manager.cfg.user_profile_dir),
        'user_model_dir'  : str(manager.cfg.user_model_dir),
    }
