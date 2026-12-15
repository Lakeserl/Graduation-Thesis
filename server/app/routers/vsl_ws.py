"""
Legacy VSL WebSocket Router (`/ws/vsl` and `/ws/vsl/landmarks`).

Refactored to eliminate the multi-user shared mutable `_base_engines` race
condition: read-only weights are loaded once via `ModelRegistry`, while every
WebSocket connection gets its own isolated `VSLSession` and offloads blocking
MediaPipe/PyTorch inference with `asyncio.to_thread()`.

Duplicate `/api/enrollment/calibrate` and `/api/enrollment/finetune` routes
that previously shadowed `app/routers/enrollment.py` have been removed.
"""

import asyncio
import json
import logging
import os
from typing import Dict, Optional

import numpy as np
from fastapi import APIRouter, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.utils.auth_helpers import resolve_http_token, resolve_ws_token

from app.pipelines.inference import (
    InferenceConfig,
    ModelBundle,
    VSLSession,
    get_model_registry,
)
from app.pipelines.preprocess import FEATURE_SCHEMA_V1_201
from app.pipelines.user_enrollment import EnrollmentConfig, UserEnrollmentManager

logger = logging.getLogger(__name__)

router = APIRouter()

# Enrollment manager (stateless file manager + calibrator)
_enrollment_manager: Optional[UserEnrollmentManager] = None


def get_base_bundle(region: str) -> ModelBundle:
    """Lazy-load read-only ModelBundle for region (shared safely across sessions)."""
    return get_model_registry().get_or_load(region)


def get_enrollment_manager() -> UserEnrollmentManager:
    global _enrollment_manager
    if _enrollment_manager is None:
        _enrollment_manager = UserEnrollmentManager(EnrollmentConfig())
    return _enrollment_manager


# ══════════════════════════════════════════════════════════════════════════════
# JWT Verification (Clerk) — also imported by enrollment_ws.py
# ══════════════════════════════════════════════════════════════════════════════

def verify_clerk_token(token: str) -> Dict:
    """
    Verify JWT session token từ Clerk bằng clerk-backend-api SDK.
    Returns payload dict containing at least `{"sub": <user_id>, ...}`.
    """
    from clerk_backend_api.security.verifytoken import (
        TokenVerificationError,
        VerifyTokenOptions,
        verify_token,
    )

    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise HTTPException(
            status_code=500,
            detail="Server misconfiguration: CLERK_SECRET_KEY not set",
        )

    try:
        return verify_token(
            token,
            VerifyTokenOptions(secret_key=secret_key),
        )
    except TokenVerificationError as e:
        reason = getattr(e, "reason", None)
        reason_str = reason.value[0] if reason and hasattr(reason, "value") else "invalid"
        raise HTTPException(
            status_code=401,
            detail=f"Unauthorized: {e.args[0]} (reason={reason_str})",
        )
    except Exception as e:
        raise HTTPException(
            status_code=401,
            detail=f"Token verification failed: {str(e)}",
        )


def extract_user_id(payload: Dict) -> str:
    """Lấy user_id từ Clerk JWT payload (field 'sub')."""
    return payload.get('sub', payload.get('user_id', 'anonymous'))


def _create_session_for_user(
    user_id: str,
    region: str,
    feature_schema: str = FEATURE_SCHEMA_V1_201,
) -> tuple[VSLSession, bool]:
    """
    Build an isolated per-connection `VSLSession` backed by a read-only `ModelBundle`.
    Never shares mutable segmenter, filter, or MediaPipe state between users.
    """
    manager = get_enrollment_manager()
    profile = manager.get_profile(user_id)
    registry = get_model_registry()

    personalized = False
    if profile and profile.is_finetuned and profile.model_path:
        bundle = registry.get_or_load(region, model_path=profile.model_path)
        personalized = True
        logger.info(f"  Using personalized bundle for user: {user_id}")
    else:
        bundle = registry.get_or_load(region)

    session = VSLSession(
        bundle=bundle,
        config=InferenceConfig(region=region),
        region=region,
        feature_schema=feature_schema,
    )

    if profile and profile.is_calibrated:
        session.set_user_profile({
            'shoulder_width_mean': profile.shoulder_width_mean,
            'region': profile.region,
            'user_id': user_id,
        })

    return session, personalized


def _decode_jpeg(data: bytes) -> Optional[np.ndarray]:
    import cv2
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket: /ws/vsl (Legacy JPEG stream — per-connection isolated VSLSession)
# ══════════════════════════════════════════════════════════════════════════════

@router.websocket('/ws/vsl')
async def vsl_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None, description='Clerk JWT token (legacy fallback; prefer first-frame auth)'),
    region: str = Query('bac', description='bac | nam | trung'),
):
    await websocket.accept()

    resolved_token = await resolve_ws_token(websocket, query_token=token)
    if not resolved_token:
        await websocket.send_json({'type': 'error', 'message': 'Missing authentication token'})
        await websocket.close(code=4001, reason='Missing authentication token')
        return

    try:
        payload = verify_clerk_token(resolved_token)
        user_id = extract_user_id(payload)
    except HTTPException as e:
        await websocket.send_json({'type': 'error', 'message': e.detail})
        await websocket.close(code=4001, reason=e.detail[:123])
        return

    if region not in ('bac', 'nam', 'trung', 'all'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002, reason=f"Invalid region: {region}")
        return
    logger.info(f"WS connected: user={user_id} region={region}")

    try:
        session, personalized = await asyncio.to_thread(
            _create_session_for_user, user_id, region, FEATURE_SCHEMA_V1_201
        )
    except Exception as e:
        logger.error(f"Session init failed: {e}")
        await websocket.send_json({
            'type': 'error',
            'message': f'Model load failed: {str(e)}',
        })
        await websocket.close()
        return

    try:
        await websocket.send_json({
            'type'        : 'status',
            'status'      : 'ready',
            'region'      : region,
            'session_id'  : session.session_id,
            'personalized': personalized,
        })

        while True:
            data = await asyncio.wait_for(
                websocket.receive_bytes(),
                timeout=30.0,
            )

            frame = await asyncio.to_thread(_decode_jpeg, data)
            if frame is None:
                continue

            result = await asyncio.to_thread(session.push_frame, frame)

            if result:
                await websocket.send_json({
                    'type'      : 'word',
                    'word'      : result.word,
                    'confidence': round(result.confidence, 3),
                    'region'    : result.region,
                    'timestamp' : result.timestamp,
                    'top_k'     : result.top_k,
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
        except Exception as send_exc:
            logger.debug("Failed to send WS error payload: %s", send_exc)

    finally:
        session.close()
        logger.info(f"WS session ended: user={user_id} session={session.session_id}")


# ══════════════════════════════════════════════════════════════════════════════
# REST: Enrollment status (kept for backward compatibility)
# ══════════════════════════════════════════════════════════════════════════════

@router.get('/api/enrollment/status/{user_id}')
async def enrollment_status(
    user_id: str,
    token: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Check enrollment status của user."""
    resolved_token = resolve_http_token(authorization, token)
    if not resolved_token:
        raise HTTPException(401, 'Missing Authorization Bearer token')
    payload      = verify_clerk_token(resolved_token)
    requester_id = extract_user_id(payload)

    if requester_id != user_id:
        raise HTTPException(403, 'Forbidden')

    manager = get_enrollment_manager()
    profile = manager.get_profile(user_id)

    if not profile:
        return JSONResponse({
            'enrolled'     : False,
            'is_calibrated': False,
            'is_finetuned' : False,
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
    """Preload read-only base ModelBundles on server startup."""
    logger.info("🚀 Preloading read-only VSL ModelBundles...")
    registry = get_model_registry()
    for region in ('bac', 'nam', 'trung'):
        try:
            await asyncio.to_thread(registry.get_or_load, region)
        except FileNotFoundError:
            logger.warning(
                f"  ⚠️  Model cho region '{region}' chưa có. "
                f"Train xong rồi đặt vào app/models/"
            )
        except Exception as e:
            logger.error(f"  ❌ Failed to load {region}: {e}")

    logger.info("✅ VSL ModelRegistry ready!")


def _parse_frontend_landmarks(payload: dict) -> np.ndarray:
    """
    Parse payload từ frontend (Interface SerializedLandmarks)
    thành Numpy array 201-dim cho Inference session.
    """
    pose_kps       = np.zeros((25, 3), dtype=np.float32)
    left_hand_kps  = np.zeros((21, 3), dtype=np.float32)
    right_hand_kps = np.zeros((21, 3), dtype=np.float32)

    pose_data = payload.get('p')
    if pose_data and len(pose_data) > 0:
        length = min(25, len(pose_data))
        for i in range(length):
            if pose_data[i] and len(pose_data[i]) >= 3:
                pose_kps[i] = [pose_data[i][0], pose_data[i][1], pose_data[i][2]]

    left_data = payload.get('l')
    if left_data and len(left_data) > 0:
        length = min(21, len(left_data))
        for i in range(length):
            if left_data[i] and len(left_data[i]) >= 3:
                left_hand_kps[i] = [left_data[i][0], left_data[i][1], left_data[i][2]]

    right_data = payload.get('r')
    if right_data and len(right_data) > 0:
        length = min(21, len(right_data))
        for i in range(length):
            if right_data[i] and len(right_data[i]) >= 3:
                right_hand_kps[i] = [right_data[i][0], right_data[i][1], right_data[i][2]]

    return np.concatenate([pose_kps, left_hand_kps, right_hand_kps]).flatten().astype(np.float32)


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket: /ws/vsl/landmarks (per-connection isolated VSLSession)
# ══════════════════════════════════════════════════════════════════════════════

@router.websocket('/ws/vsl/landmarks')
async def vsl_landmarks_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    region: str = Query('bac'),
):
    await websocket.accept()

    resolved_token = await resolve_ws_token(websocket, query_token=token)
    if not resolved_token:
        await websocket.send_json({'type': 'error', 'message': 'Missing authentication token'})
        await websocket.close(code=4001, reason='Missing authentication token')
        return

    try:
        payload = verify_clerk_token(resolved_token)
        user_id = extract_user_id(payload)
    except HTTPException as e:
        await websocket.send_json({'type': 'error', 'message': e.detail})
        await websocket.close(code=4001, reason=e.detail[:123])
        return

    if region not in ('bac', 'nam', 'trung', 'all'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002)
        return

    try:
        session, personalized = await asyncio.to_thread(
            _create_session_for_user, user_id, region, FEATURE_SCHEMA_V1_201
        )
    except Exception as e:
        logger.error(f"WS/landmarks session init failed: {e}")
        await websocket.send_json({'type': 'error', 'message': f'Model load failed: {str(e)}'})
        await websocket.close()
        return

    await websocket.send_json({
        'type'        : 'status',
        'status'      : 'ready',
        'region'      : region,
        'mode'        : 'landmarks',
        'session_id'  : session.session_id,
        'personalized': personalized,
    })

    try:
        while True:
            data = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=30.0,
            )
            msg = json.loads(data)
            msg_list = msg if isinstance(msg, list) else [msg]

            for m in msg_list:
                ts_s = None
                if isinstance(m, dict) and m.get('t') is not None:
                    ts_val = float(m['t'])
                    ts_s = ts_val / 1000.0 if ts_val > 1e11 else ts_val

                if 'p' in m or 'l' in m or 'r' in m:
                    landmark = _parse_frontend_landmarks(m)
                elif 'landmarks' in m and isinstance(m['landmarks'], dict):
                    landmark = _parse_frontend_landmarks(m['landmarks'])
                elif (
                    m.get('type') == 'landmarks'
                    and 'landmarks' in m
                    and isinstance(m['landmarks'], list)
                    and len(m['landmarks']) in (201, 226)
                ):
                    landmark = np.array(m['landmarks'], dtype=np.float32)
                else:
                    continue

                result = await asyncio.to_thread(session.push_landmark, landmark, ts_s)

                if result:
                    await websocket.send_json({
                        'type'      : 'word',
                        'word'      : result.word,
                        'confidence': round(result.confidence, 3),
                        'region'    : result.region,
                        'timestamp' : result.timestamp,
                        'top_k'     : result.top_k,
                    })

    except asyncio.TimeoutError:
        await websocket.close(code=4008)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WS/landmarks error: user={user_id} | {e}")
    finally:
        session.close()
        logger.info(f"WS/landmarks session ended: user={user_id} session={session.session_id}")
