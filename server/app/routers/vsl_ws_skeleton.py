"""
Enhanced WebSocket Router for Real-time Sign Language Translation
==================================================================

Handles:
1. MediaPipe skeleton data (pose landmarks)
2. Region-specific inference
3. User-specific fine-tuned models
4. Real-time subtitle streaming
5. Confidence filtering

WebSocket Protocol:
  Client → Server: JSON with base64-encoded skeleton data
  Server → Client: JSON with {'word', 'confidence', 'timestamp'}
"""

import json
import time
import logging
import asyncio
import numpy as np
from pathlib import Path
from typing import Dict, Optional, List
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, HTTPException
from pydantic import BaseModel

from app.pipelines.inference import VSLInferenceEngine, InferenceConfig
from app.pipelines.user_enrollment import UserEnrollmentManager, EnrollmentConfig

logger = logging.getLogger(__name__)

router = APIRouter()

# Global engine cache (per region)
_base_engines: Dict[str, VSLInferenceEngine] = {}

# User enrollment manager (for fine-tuned models)
_enrollment_manager: Optional[UserEnrollmentManager] = None

# MediaPipe skeleton data model
class SkeletonData(BaseModel):
    """Dữ liệu khung xương từ MediaPipe"""
    pose_landmarks: List[float]  # 25 * 3 = 75 (x, y, z)
    left_hand_landmarks: List[float]  # 21 * 3 = 63
    right_hand_landmarks: List[float]  # 21 * 3 = 63
    timestamp: float
    
    def to_normalized_array(self) -> np.ndarray:
        """Convert to normalized numpy array (201 dimensions)"""
        # Combine: pose (75) + left_hand (63) + right_hand (63) = 201
        combined = np.array(
            self.pose_landmarks + self.left_hand_landmarks + self.right_hand_landmarks,
            dtype=np.float32
        )
        return combined


def get_base_engine(region: str) -> VSLInferenceEngine:
    """Lazy-load base engine theo region"""
    if region not in _base_engines:
        cfg = InferenceConfig(region=region)
        engine = VSLInferenceEngine(cfg)
        engine.load()
        _base_engines[region] = engine
        logger.info(f"✅ Base engine loaded for region: {region}")
    return _base_engines[region]


def get_enrollment_manager() -> UserEnrollmentManager:
    """Get or create enrollment manager for user fine-tuning"""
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
        return payload

    except TokenVerificationError as e:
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
    """Lấy user_id từ Clerk JWT payload"""
    return payload.get('sub', payload.get('user_id', 'anonymous'))


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket: Real-time VSL Translation with Skeleton Data
# ══════════════════════════════════════════════════════════════════════════════

@router.websocket('/ws/vsl/skeleton')
async def vsl_skeleton_websocket(
    websocket: WebSocket,
    token: str = Query(..., description='Clerk JWT token'),
    region: str = Query('bac', description='bac | nam | trung'),
):
    """
    WebSocket endpoint cho real-time VSL recognition từ skeleton data.

    Client gửi: JSON {
        "pose_landmarks": [...],
        "left_hand_landmarks": [...],
        "right_hand_landmarks": [...],
        "timestamp": 1712000000.0
    }
    
    Server trả: JSON {
        "type": "word",
        "word": "chào",
        "confidence": 0.95,
        "timestamp": 1712000000.0,
        "region": "bac",
        "personalized": false
    }
    """

    await websocket.accept()

    # 1. Verify token
    try:
        payload = verify_clerk_token(token)
        user_id = extract_user_id(payload)
    except HTTPException as e:
        await websocket.send_json({'type': 'error', 'message': e.detail})
        await websocket.close(code=4001, reason=e.detail[:123])  # WS reason max 125 bytes
        return

    # 2. Validate region
    if region not in ('bac', 'nam', 'trung'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002, reason=f"Invalid region: {region}")
        return

    logger.info(f"WS skeleton connected: user={user_id} region={region}")

    # 3. Load engine (user model nếu có, không thì base model)
    try:
        manager = get_enrollment_manager()
        profile = manager.get_profile(user_id)

        if profile and profile.is_finetuned:
            # User đã fine-tune → dùng model riêng
            engine = manager.create_engine(user_id)
            personalized = True
            logger.info(f"Using personalized model for user: {user_id}")
        elif profile and profile.is_calibrated:
            # Chỉ calibrate, chưa fine-tune → dùng base + user profile
            engine = get_base_engine(region)
            engine.set_user_profile({
                'shoulder_width_mean': profile.shoulder_width_mean,
                'region': profile.region,
                'user_id': user_id,
            })
            personalized = False
            logger.info(f"Using base model + user calibration for: {user_id}")
        else:
            # Chưa enroll → dùng base model
            engine = get_base_engine(region)
            personalized = False
            logger.info(f"Using base model for: {user_id}")

    except Exception as e:
        logger.error(f"Engine load failed: {e}")
        await websocket.send_json({
            'type': 'error',
            'message': f'Model load failed: {str(e)}'
        })
        await websocket.close()
        return

    # Reset engine state
    engine.reset()

    # 4. Notify client ready
    await websocket.send_json({
        'type': 'status',
        'status': 'ready',
        'region': region,
        'personalized': personalized,
        'user_id': user_id,
    })

    # 5. Main loop - receive and process skeleton data
    try:
        frame_buffer = []
        FPS = 30
        BUFFER_SIZE = 60  # accumulate 2 seconds of video
        
        while True:
            # Receive skeleton data from client
            raw_data = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=30.0
            )

            try:
                data = json.loads(raw_data)
                skeleton = SkeletonData(**data)
            except Exception as e:
                logger.warning(f"Invalid skeleton data: {e}")
                continue

            # Add to buffer
            skeleton_array = skeleton.to_normalized_array()
            frame_buffer.append(skeleton_array)

            # Process when buffer is full (2 seconds of video)
            if len(frame_buffer) >= BUFFER_SIZE:
                # Create sequence from buffer
                sequence = np.array(frame_buffer[-BUFFER_SIZE:], dtype=np.float32)
                
                # Run inference
                result = engine.predict_sequence(sequence)

                if result and result.confidence > 0.5:  # Filter low confidence
                    await websocket.send_json({
                        'type': 'word',
                        'word': result.word,
                        'confidence': round(result.confidence, 3),
                        'region': result.region,
                        'timestamp': skeleton.timestamp,
                        'personalized': personalized,
                    })
                    
                    # Clear buffer after prediction
                    frame_buffer = frame_buffer[BUFFER_SIZE//2:]  # Keep 50% overlap

    except asyncio.TimeoutError:
        logger.info(f"WS timeout: user={user_id}")
        await websocket.close(code=4008, reason='Timeout')

    except WebSocketDisconnect:
        logger.info(f"WS disconnected: user={user_id}")

    except Exception as e:
        logger.error(f"WS error: user={user_id} | {e}", exc_info=True)
        try:
            await websocket.send_json({
                'type': 'error',
                'message': str(e)
            })
        except Exception as send_exc:
            logger.debug(f"Failed to send WS error payload: {send_exc}")
        try:
            await websocket.close(code=1011, reason='Internal error')
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# Alternative: Binary frame data (JPEG) - for bandwidth optimization
# ══════════════════════════════════════════════════════════════════════════════

@router.websocket('/ws/vsl/frame')
async def vsl_frame_websocket(
    websocket: WebSocket,
    token: str = Query(..., description='Clerk JWT token'),
    region: str = Query('bac', description='bac | nam | trung'),
):
    """
    Legacy endpoint - receives JPEG frames and extracts skeleton internally.
    Slower but simpler for clients.
    """
    import cv2
    
    # (Similar to original implementation in vsl_ws.py)
    await websocket.accept()

    # Verify token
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

    logger.info(f"WS frame connected: user={user_id} region={region}")

    # Load engine
    try:
        manager = get_enrollment_manager()
        profile = manager.get_profile(user_id)
        
        if profile and profile.is_finetuned:
            engine = manager.create_engine(user_id)
        else:
            engine = get_base_engine(region)
    except Exception as e:
        await websocket.close()
        return

    engine.reset()
    await websocket.send_json({'type': 'status', 'status': 'ready'})

    try:
        while True:
            data = await asyncio.wait_for(
                websocket.receive_bytes(),
                timeout=30.0
            )

            # Decode JPEG
            frame = cv2.imdecode(
                np.frombuffer(data, np.uint8),
                cv2.IMREAD_COLOR
            )
            if frame is None:
                continue

            # Inference (push_frame extracts skeleton internally)
            result = engine.push_frame(frame)

            if result:
                await websocket.send_json({
                    'type': 'word',
                    'word': result.word,
                    'confidence': round(result.confidence, 3),
                    'timestamp': result.timestamp,
                })

    except asyncio.TimeoutError:
        await websocket.close(code=4008, reason='Timeout')
    except WebSocketDisconnect:
        logger.info(f"WS frame disconnected: user={user_id}")
    except Exception as e:
        logger.error(f"WS frame error: {e}")
        await websocket.close(code=1011)
