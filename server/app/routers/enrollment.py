"""
User Enrollment & Fine-tuning Endpoints
========================================

Workflow:
1. POST /api/enrollment/calibrate       - Gửi video 30s → đo shoulder width → lưu profile
2. POST /api/enrollment/samples/submit  - Gửi landmarks JSON cho 1 từ (gọi nhiều lần)
3. POST /api/enrollment/finetune        - Kích hoạt fine-tune với samples đã collect
4. GET  /api/enrollment/profile/{id}   - Check status
5. DELETE /api/enrollment/reset/{id}   - Xóa enrollment
"""

import os
import cv2
import json
import logging
import asyncio
import numpy as np
import tempfile
from pathlib import Path
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.pipelines.user_enrollment import (
    UserEnrollmentManager,
    EnrollmentConfig,
    UserProfile,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/api/enrollment', tags=['enrollment'])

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

@router.post('/calibrate')
async def calibrate_body(
    token  : str        = Form(...),
    region : str        = Form(...),
    video  : UploadFile = File(..., description='~30s video MP4'),
):
    """
    Bước 1: Calibrate body measurements từ video ~30s.

    Client gửi multipart/form-data:
      - token: Clerk JWT
      - region: 'bac' | 'nam' | 'trung'
      - video: MP4 file (~30s, user đứng tự nhiên)

    Response:
      { success, user_id, region, shoulder_width_mean, is_calibrated }
    """
    payload = _verify_clerk_token(token)
    user_id = _extract_user_id(payload)

    if region not in ('bac', 'nam', 'trung'):
        raise HTTPException(400, f"Invalid region: {region}")

    # Đọc video vào tempfile
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
        tmp.write(await video.read())
        tmp_path = tmp.name

    try:
        frames = _extract_frames_from_video(tmp_path, max_frames=900)
    finally:
        os.unlink(tmp_path)

    if len(frames) < 30:
        raise HTTPException(400, 'Video quá ngắn. Cần ít nhất ~30 frames.')

    try:
        manager = get_manager()
        profile = manager.calibrate(user_id, region, frames)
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
    token          : str        = Form(...),
    word           : str        = Form(...),
    landmarks_data : str        = Form(...),
):
    """
    Bước 2a: Gửi landmarks sequence của 1 lần ký 1 từ.

    Gọi endpoint này 2-3 lần cho mỗi từ (mỗi lần = 1 lần ký).
    landmarks_data: JSON array các frame, mỗi frame = {p, l, r, t}

    Response: { status, word, attempt_index, total_samples }
    """
    payload = _verify_clerk_token(token)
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
    except Exception as e:
        raise HTTPException(500, f"Failed to save sample: {e}")

    all_samples = manager.get_collected_samples(user_id)
    words_collected = set(w for w, _ in all_samples)

    return JSONResponse({
        'status'        : 'sample_saved',
        'user_id'       : user_id,
        'word'          : word,
        'total_samples' : len(all_samples),
        'words_collected': list(words_collected),
    })


@router.post('/finetune')
async def finetune_model(
    token  : str = Form(...),
):
    """
    Bước 2b: Fine-tune model từ samples đã collect.

    Yêu cầu:
    - User đã calibrate
    - Đã collect ít nhất 2 lần ký cho mỗi từ

    Samples được load từ disk (đã lưu qua /samples/submit).
    Fine-tune chạy sync (có thể mất 1-3 phút).
    """
    payload = _verify_clerk_token(token)
    user_id = _extract_user_id(payload)

    manager = get_manager()
    profile = manager.get_profile(user_id)
    if not profile:
        raise HTTPException(404, f"User không tồn tại: {user_id}")
    if not profile.is_calibrated:
        raise HTTPException(400, "User chưa calibrate!")

    # Đọc samples đã lưu → group theo từ
    all_samples = manager.get_collected_samples(user_id)
    if not all_samples:
        raise HTTPException(400, "Chưa có samples. Gửi qua /samples/submit trước!")

    # Build word_frames: word → list of frame lists
    word_frames: dict = {}
    for word, sample_path in all_samples:
        try:
            with open(sample_path, encoding='utf-8') as f:
                landmarks_seq = json.load(f)  # list of dicts {p, l, r, t}
            if word not in word_frames:
                word_frames[word] = []
            # landmarks_seq là list frame (mỗi frame là dict {p, l, r, t})
            # manager.finetune() cần list of frame lists (BGR frames)
            # → Ta dùng finetune_from_landmarks() riêng (see below)
            word_frames[word].append(landmarks_seq)
        except Exception as e:
            logger.warning(f"Failed to load {word}/{sample_path}: {e}")

    if not word_frames:
        raise HTTPException(400, "Không đọc được samples từ disk!")

    # Chạy fine-tune từ landmarks (không cần BGR frames)
    try:
        model_path = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _finetune_from_landmarks(manager, user_id, word_frames)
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


def _finetune_from_landmarks(manager: UserEnrollmentManager,
                              user_id: str, word_landmarks: dict) -> str:
    """
    Fine-tune từ landmark sequences (không cần BGR frames).
    word_landmarks: { word → [ [frame_dict, ...], [frame_dict, ...] ] }
    """
    profile = manager._load_profile(user_id)
    from app.pipelines.user_enrollment import SampleCollector

    collector = SampleCollector(profile)
    word_samples = {}

    for word, attempts in word_landmarks.items():
        sequences = []
        for landmarks_seq in attempts:
            # Convert landmark dicts (từ FE) → numpy frames (67, 3) → extract sequence
            seq = _landmarks_seq_to_numpy_sequence(landmarks_seq, profile)
            if seq is not None:
                sequences.append(seq)

        if len(sequences) >= manager.cfg.min_samples_per_word:
            word_samples[word] = sequences
            logger.info(f"  '{word}': {len(sequences)} sequences")
        else:
            logger.warning(f"  '{word}': chỉ {len(sequences)} sequences, cần {manager.cfg.min_samples_per_word}")

    collector.close()

    if not word_samples:
        raise ValueError("Không đủ samples hợp lệ!")

    return manager.finetuner.finetune(profile, word_samples)


def _landmarks_seq_to_numpy_sequence(landmarks_seq: list, profile: UserProfile):
    """
    Convert list of {p, l, r} dicts → numpy (60, 201).
    Dùng normalize per-frame (match training pipeline).
    """
    from scipy.interpolate import interp1d

    N_UPPER = 25
    N_HAND  = 21
    TARGET  = 60
    LS_IDX  = 11
    RS_IDX  = 12

    raw = []
    for frame_dict in landmarks_seq:
        pose_raw  = frame_dict.get('p') or []
        left_raw  = frame_dict.get('l') or []
        right_raw = frame_dict.get('r') or []

        pose  = np.zeros((N_UPPER, 3), dtype=np.float32)
        left  = np.zeros((N_HAND,  3), dtype=np.float32)
        right = np.zeros((N_HAND,  3), dtype=np.float32)

        for i, pt in enumerate(pose_raw[:N_UPPER]):
            if pt and len(pt) >= 3:
                pose[i] = [pt[0], pt[1], pt[2]]

        for i, pt in enumerate(left_raw[:N_HAND]):
            if pt and len(pt) >= 3:
                left[i] = [pt[0], pt[1], pt[2]]

        for i, pt in enumerate(right_raw[:N_HAND]):
            if pt and len(pt) >= 3:
                right[i] = [pt[0], pt[1], pt[2]]

        if not np.any(pose[LS_IDX] != 0) or not np.any(pose[RS_IDX] != 0):
            continue  # skip frame không có shoulder

        frame_data = np.concatenate([pose, left, right], axis=0)  # (67, 3)

        # Normalize per-frame (match training pipeline)
        ls     = frame_data[LS_IDX, :3]
        rs     = frame_data[RS_IDX, :3]
        center = (ls + rs) / 2.0
        sw     = np.linalg.norm(ls - rs)
        if sw < 1e-6:
            sw = 1.0
        frame_data = (frame_data - center) / sw
        raw.append(frame_data.flatten())

    if len(raw) < 5:
        return None

    sequence = np.array(raw, dtype=np.float32)

    if len(sequence) != TARGET:
        x_old = np.linspace(0, 1, len(sequence))
        x_new = np.linspace(0, 1, TARGET)
        f = interp1d(x_old, sequence, axis=0, kind='cubic')
        sequence = f(x_new).astype(np.float32)

    return sequence  # (60, 201)


@router.get('/profile/{user_id}')
async def get_user_profile(user_id: str, token: str = Query(...)):
    """Lấy profile và status enrollment của user."""
    payload = _verify_clerk_token(token)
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
    words_collected = list(set(w for w, _ in samples))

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
async def reset_enrollment(user_id: str, token: str = Query(...)):
    """Xóa toàn bộ enrollment data của user."""
    payload = _verify_clerk_token(token)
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
