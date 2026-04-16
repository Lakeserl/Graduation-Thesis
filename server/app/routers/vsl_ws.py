import cv2
import json
import time
import logging
import asyncio
import numpy as np
from pathlib import Path
from typing import Dict, Optional

from fastapi import (APIRouter, WebSocket, WebSocketDisconnect,
                     Query, HTTPException, UploadFile, File, Form)
from fastapi.responses import JSONResponse

from app.pipelines.inference import VSLInferenceEngine, InferenceConfig
from app.pipelines.user_enrollment import UserEnrollmentManager, EnrollmentConfig

logger = logging.getLogger(__name__)

router = APIRouter()

_base_engines: Dict[str, VSLInferenceEngine] = {}

# Enrollment manager
_enrollment_manager: Optional[UserEnrollmentManager] = None


def get_base_engine(region: str) -> VSLInferenceEngine:
    """Lazy-load base engine theo region."""
    if region not in _base_engines:
        cfg    = InferenceConfig(region=region)
        engine = VSLInferenceEngine(cfg)
        engine.load()
        _base_engines[region] = engine
        logger.info(f"✅ Base engine loaded for region: {region}")
    return _base_engines[region]


def get_enrollment_manager() -> UserEnrollmentManager:
    global _enrollment_manager
    if _enrollment_manager is None:
        _enrollment_manager = UserEnrollmentManager(EnrollmentConfig())
    return _enrollment_manager


# ══════════════════════════════════════════════════════════════════════════════
# JWT Verification (Clerk)
# ══════════════════════════════════════════════════════════════════════════════

def verify_clerk_token(token: str) -> Dict:
    """
    Verify JWT session token từ Clerk bằng clerk-backend-api SDK.

    Dùng verify_token() – phù hợp để validate token truyền qua
    query param của WebSocket (không cần HTTP cookie/header đầy đủ).

    Returns:
        payload dict chứa ít nhất { "sub": <user_id>, ... }

    Raises:
        HTTPException(401) với lý do cụ thể khi token không hợp lệ.
    """
    import os
    from clerk_backend_api.security.verifytoken import (
        verify_token,
        VerifyTokenOptions,
        TokenVerificationError,
    )

    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise HTTPException(
            status_code=500,
            detail="Server misconfiguration: CLERK_SECRET_KEY not set",
        )

    try:
        payload = verify_token(
            token,
            VerifyTokenOptions(secret_key=secret_key),
        )
        # payload là dict với ít nhất: sub, iss, iat, exp, ...
        return payload

    except TokenVerificationError as e:
        # e.reason là TokenVerificationErrorReason enum
        # e.args[0]  là human-readable message
        raise HTTPException(
            status_code=401,
            detail=f"Unauthorized: {e.args[0]} (reason={e.reason.value[0]})",
        )
    except Exception as e:
        raise HTTPException(
            status_code=401,
            detail=f"Token verification failed: {str(e)}",
        )


def extract_user_id(payload: Dict) -> str:
    """Lấy user_id từ Clerk JWT payload (field 'sub')."""
    return payload.get('sub', payload.get('user_id', 'anonymous'))


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket: /ws/vsl
# ══════════════════════════════════════════════════════════════════════════════

@router.websocket('/ws/vsl')
async def vsl_websocket(
    websocket: WebSocket,
    token : str = Query(..., description='Clerk JWT token'),
    region: str = Query('bac', description='bac | nam | trung'),
):
    await websocket.accept()

    try:
        payload = verify_clerk_token(token)
        user_id = extract_user_id(payload)
    except HTTPException as e:
        await websocket.send_json({'type': 'error', 'message': e.detail})
        await websocket.close(code=4001, reason=e.detail[:123])  # WS reason max 125 bytes
        return

    if region not in ('bac', 'nam', 'trung'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002, reason=f"Invalid region: {region}")
        return
    logger.info(f"WS connected: user={user_id} region={region}")

    try:
        manager = get_enrollment_manager()
        profile = manager.get_profile(user_id)

        if profile and profile.is_finetuned:
            # User đã fine-tune → dùng model riêng
            engine = manager.create_engine(user_id)
            logger.info(f"  Using personalized model for user: {user_id}")
        elif profile and profile.is_calibrated:
            # Chỉ calibrate, chưa fine-tune → dùng base + user profile
            engine = get_base_engine(region)
            engine.set_user_profile({
                'shoulder_width_mean': profile.shoulder_width_mean,
                'region': profile.region,
                'user_id': user_id,
            })
            logger.info(f"  Using base model + user calibration for: {user_id}")
        else:
            # Chưa enroll → dùng base model
            engine = get_base_engine(region)
            logger.info(f"  Using base model for: {user_id}")

    except Exception as e:
        logger.error(f"Engine load failed: {e}")
        await websocket.send_json({
            'type': 'error',
            'message': f'Model load failed: {str(e)}'
        })
        await websocket.close()
        return

    # Reset engine state cho session mới
    engine.reset()

    # 4. Notify client ready
    await websocket.send_json({
        'type'  : 'status',
        'status': 'ready',
        'region': region,
        'personalized': profile.is_finetuned if profile else False,
    })

    # 5. Main loop
    try:
        while True:
            # Nhận JPEG frame binary từ client
            data = await asyncio.wait_for(
                websocket.receive_bytes(),
                timeout=30.0
            )

            # Decode JPEG → numpy BGR
            frame = cv2.imdecode(
                np.frombuffer(data, np.uint8),
                cv2.IMREAD_COLOR
            )
            if frame is None:
                continue

            # Inference
            result = engine.push_frame(frame)

            if result:
                await websocket.send_json({
                    'type'      : 'word',
                    'word'      : result.word,
                    'confidence': round(result.confidence, 3),
                    'region'    : result.region,
                    'timestamp' : result.timestamp,
                })

    except asyncio.TimeoutError:
        logger.info(f"WS timeout: user={user_id}")
        await websocket.close(code=4008, reason='Timeout')

    except WebSocketDisconnect:
        logger.info(f"WS disconnected: user={user_id}")

    except Exception as e:
        logger.error(f"WS error: user={user_id} | {e}")
        try:
            await websocket.send_json({
                'type'   : 'error',
                'message': str(e),
            })
        except:
            pass

    finally:
        engine.reset()
        logger.info(f"WS session ended: user={user_id}")


# ══════════════════════════════════════════════════════════════════════════════
# REST: Enrollment
# ══════════════════════════════════════════════════════════════════════════════

@router.post('/api/enrollment/calibrate')
async def calibrate_body(
    token  : str        = Form(...),
    region : str        = Form(...),
    video  : UploadFile = File(..., description='~30s video MP4'),
):
    """
    Step 1: Calibrate body measurements từ video.

    Client gửi: video ~30s (MP4) + token + region
    Server trả: user_profile (shoulder_width, arm_length, ...)
    """
    # Verify token
    payload = verify_clerk_token(token)
    user_id = extract_user_id(payload)

    if region not in ('bac', 'nam', 'trung'):
        raise HTTPException(400, f"Invalid region: {region}")

    # Đọc video và extract frames
    import tempfile, os
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
        tmp.write(await video.read())
        tmp_path = tmp.name

    try:
        frames = _extract_frames_from_video(tmp_path, max_frames=900)
    finally:
        os.unlink(tmp_path)

    if len(frames) < 30:
        raise HTTPException(400, 'Video quá ngắn. Cần ít nhất 30 giây.')

    # Calibrate
    try:
        manager = get_enrollment_manager()
        profile = manager.calibrate(user_id, region, frames)
    except Exception as e:
        raise HTTPException(500, f'Calibration failed: {e}')

    return JSONResponse({
        'success'            : True,
        'user_id'            : user_id,
        'region'             : region,
        'shoulder_width_mean': profile.shoulder_width_mean,
        'is_calibrated'      : True,
        'message'            : 'Calibration thành công! Tiếp tục ký từ mẫu.',
    })


@router.post('/api/enrollment/finetune')
async def finetune_model(
    token  : str         = Form(...),
    samples: UploadFile  = File(..., description='JSON file chứa word samples'),
):
    """
    Step 2: Fine-tune model từ samples user ký.

    Client gửi: JSON file với format:
    {
      "bạn": {
        "attempt_1": "base64_video_mp4",
        "attempt_2": "base64_video_mp4"
      },
      "tôi": {...}
    }
    """
    import base64, tempfile, os

    # Verify token
    payload = verify_clerk_token(token)
    user_id = extract_user_id(payload)

    manager = get_enrollment_manager()
    profile = manager.get_profile(user_id)

    if not profile or not profile.is_calibrated:
        raise HTTPException(400, 'User chưa calibrate. Chạy /calibrate trước!')

    # Parse samples JSON
    try:
        samples_data = json.loads(await samples.read())
    except Exception:
        raise HTTPException(400, 'Invalid JSON format')

    # Decode video samples
    word_frames = {}
    for word, attempts in samples_data.items():
        frames_list = []
        for attempt_key, video_b64 in attempts.items():
            try:
                video_bytes = base64.b64decode(video_b64)
                with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
                    tmp.write(video_bytes)
                    tmp_path = tmp.name

                frames = _extract_frames_from_video(tmp_path, max_frames=300)
                os.unlink(tmp_path)

                if frames:
                    frames_list.append(frames)
            except Exception as e:
                logger.warning(f"Failed to process {word}/{attempt_key}: {e}")

        if frames_list:
            word_frames[word] = frames_list

    if not word_frames:
        raise HTTPException(400, 'Không có samples hợp lệ')

    # Fine-tune (chạy async để không block)
    try:
        model_path = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: manager.finetune(user_id, word_frames)
        )
    except Exception as e:
        raise HTTPException(500, f'Fine-tune failed: {e}')

    return JSONResponse({
        'success'   : True,
        'user_id'   : user_id,
        'model_path': model_path,
        'words_trained': list(word_frames.keys()),
        'message'   : f'Fine-tune xong {len(word_frames)} từ! Model sẵn sàng.',
    })


@router.get('/api/enrollment/status/{user_id}')
async def enrollment_status(
    user_id: str,
    token  : str = Query(...),
):
    """Check enrollment status của user."""
    payload         = verify_clerk_token(token)
    requester_id    = extract_user_id(payload)

    # Chỉ cho phép xem status của chính mình
    if requester_id != user_id:
        raise HTTPException(403, 'Forbidden')

    manager = get_enrollment_manager()
    profile = manager.get_profile(user_id)

    if not profile:
        return JSONResponse({
            'enrolled'      : False,
            'is_calibrated' : False,
            'is_finetuned'  : False,
        })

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
    })

@router.on_event('startup')
async def startup():
    """Preload tất cả base engines khi server start."""
    logger.info("🚀 Loading VSL base engines...")
    for region in ('bac', 'nam', 'trung'):
        try:
            get_base_engine(region)
        except FileNotFoundError:
            logger.warning(
                f"  ⚠️  Model cho region '{region}' chưa có. "
                f"Train xong rồi đặt vào app/models/"
            )
        except Exception as e:
            logger.error(f"  ❌ Failed to load {region}: {e}")

    logger.info("✅ VSL engines ready!")


def _extract_frames_from_video(video_path: str,
                                max_frames: int = 900) -> list:
    """Extract frames từ video file."""
    cap    = cv2.VideoCapture(video_path)
    frames = []

    while len(frames) < max_frames:
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(frame)

    cap.release()
    return frames

def _parse_frontend_landmarks(payload: dict) -> np.ndarray:
    """
    Parse payload từ frontend (Interface SerializedLandmarks)
    thành Numpy array 201-dim cho Inference engine.
    """
    pose_kps       = np.zeros((25, 3), dtype=np.float32)
    left_hand_kps  = np.zeros((21, 3), dtype=np.float32)
    right_hand_kps = np.zeros((21, 3), dtype=np.float32)

    # 1. Pose (Frontend gửi 33 điểm, [x, y, z, visibility])
    pose_data = payload.get('p')
    if pose_data and len(pose_data) > 0:
        # Lấy tối đa 25 điểm đầu tiên (N_UPPER_BODY_POSE)
        length = min(25, len(pose_data))
        for i in range(length):
            if pose_data[i] and len(pose_data[i]) >= 3:
                pose_kps[i] = [pose_data[i][0], pose_data[i][1], pose_data[i][2]]

    # 2. Left hand (Frontend gửi 21 điểm [x, y, z])
    left_data = payload.get('l')
    if left_data and len(left_data) > 0:
        length = min(21, len(left_data))
        for i in range(length):
            if left_data[i] and len(left_data[i]) >= 3:
                left_hand_kps[i] = [left_data[i][0], left_data[i][1], left_data[i][2]]
                
    # 3. Right hand (Frontend gửi 21 điểm [x, y, z])
    right_data = payload.get('r')
    if right_data and len(right_data) > 0:
        length = min(21, len(right_data))
        for i in range(length):
            if right_data[i] and len(right_data[i]) >= 3:
                right_hand_kps[i] = [right_data[i][0], right_data[i][1], right_data[i][2]]
                
    # Nối lại và flatten thành 201-dim
    return np.concatenate([pose_kps, left_hand_kps, right_hand_kps]).flatten().astype(np.float32)


@router.websocket('/ws/vsl/landmarks')
async def vsl_landmarks_websocket(
    websocket: WebSocket,
    token : str = Query(...),
    region: str = Query('bac'),
):
    await websocket.accept()

    # Auth
    try:
        payload = verify_clerk_token(token)
        user_id = extract_user_id(payload)
    except HTTPException as e:
        await websocket.send_json({'type': 'error', 'message': e.detail})
        await websocket.close(code=4001, reason=e.detail[:123])
        return

    if region not in ('bac', 'nam', 'trung'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002)
        return

    # Load engine: ưu tiên personalized model nếu user đã fine-tune
    try:
        manager = get_enrollment_manager()
        profile = manager.get_profile(user_id)

        if profile and profile.is_finetuned:
            engine = manager.create_engine(user_id)
            personalized = True
            logger.info(f"WS/landmarks: personalized model | user={user_id}")
        elif profile and profile.is_calibrated:
            engine = get_base_engine(region)
            engine.set_user_profile({
                'shoulder_width_mean': profile.shoulder_width_mean,
                'region': profile.region,
                'user_id': user_id,
            })
            personalized = False
            logger.info(f"WS/landmarks: base + calibration | user={user_id}")
        else:
            engine = get_base_engine(region)
            personalized = False
            logger.info(f"WS/landmarks: base model | user={user_id}")

    except Exception as e:
        logger.error(f"WS/landmarks engine load failed: {e}")
        await websocket.send_json({'type': 'error', 'message': f'Model load failed: {str(e)}'})
        await websocket.close()
        return

    engine.reset()

    await websocket.send_json({
        'type'       : 'status',
        'status'     : 'ready',
        'region'     : region,
        'mode'       : 'landmarks',
        'personalized': personalized,
    })

    try:
        while True:
            data = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=30.0
            )
            msg = json.loads(data)

            msg_list = msg if isinstance(msg, list) else [msg]

            for m in msg_list:
                if 'p' in m or 'l' in m or 'r' in m:
                    landmark = _parse_frontend_landmarks(m)
                elif 'landmarks' in m and isinstance(m['landmarks'], dict):
                    landmark = _parse_frontend_landmarks(m['landmarks'])
                elif (m.get('type') == 'landmarks' and 'landmarks' in m
                        and isinstance(m['landmarks'], list)
                        and len(m['landmarks']) == 201):
                    landmark = np.array(m['landmarks'], dtype=np.float32)
                else:
                    continue

                result = engine.push_landmark(landmark)

                if result:
                    await websocket.send_json({
                        'type'      : 'word',
                        'word'      : result.word,
                        'confidence': round(result.confidence, 3),
                        'region'    : result.region,
                        'timestamp' : result.timestamp,
                    })

    except asyncio.TimeoutError:
        await websocket.close(code=4008)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WS/landmarks error: user={user_id} | {e}")
    finally:
        engine.reset()
        logger.info(f"WS/landmarks session ended: user={user_id}")