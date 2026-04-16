"""
User Enrollment & Fine-tuning Endpoints
========================================

Workflow:
1. POST /api/enrollment/calibrate - Collect body measurements (30s video)
2. POST /api/enrollment/samples - Collect sign samples for fine-tuning
3. POST /api/enrollment/finetune - Train personalized model
4. GET /api/enrollment/profile - Get user profile
5. DELETE /api/enrollment/reset - Reset enrollment
"""

import logging
import json
from pathlib import Path
from typing import Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Body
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
    """Lazy initialize enrollment manager"""
    global _manager
    if _manager is None:
        _manager = UserEnrollmentManager(EnrollmentConfig())
    return _manager


# ══════════════════════════════════════════════════════════════════════════════
# Request/Response Models
# ══════════════════════════════════════════════════════════════════════════════

class CalibrationRequest(BaseModel):
    """Request body for body calibration"""
    region: str  # 'bac', 'trung', 'nam'
    user_id: str


class CalibrationResponse(BaseModel):
    """Response from calibration"""
    status: str
    user_id: str
    region: str
    shoulders_detected: int
    message: str


class SignSample(BaseModel):
    """Single sign language sample"""
    word: str
    landmarks_sequence: list  # List[ndarray] or base64 encoded


class SampleCollectionResponse(BaseModel):
    """Response from sample collection"""
    status: str
    samples_collected: int
    total_required: int
    words_received: list


class FinetuningRequest(BaseModel):
    """Request to start fine-tuning"""
    user_id: str
    epochs: Optional[int] = 50
    learning_rate: Optional[float] = 1e-3


class FinetuningResponse(BaseModel):
    """Response from fine-tuning"""
    status: str
    user_id: str
    accuracy: float
    loss: float
    model_path: str


class UserProfileResponse(BaseModel):
    """User profile information"""
    user_id: str
    region: str
    is_calibrated: bool
    is_finetuned: bool
    shoulder_width_mean: float
    finetune_accuracy: float
    calibrated_at: str
    finetuned_at: str


# ══════════════════════════════════════════════════════════════════════════════
# Endpoints
# ══════════════════════════════════════════════════════════════════════════════

# Removed conflicting mock endpoints:
# - POST /calibrate
# - POST /calibrate/complete
# - POST /samples
# - POST /finetune
# These are implemented with real file upload handling in app/routers/vsl_ws.py


@router.get('/profile/{user_id}', response_model=UserProfileResponse)
async def get_user_profile(user_id: str):
    """Get user profile and calibration status"""
    
    manager = get_manager()
    profile = manager.get_profile(user_id)
    
    if not profile:
        raise HTTPException(status_code=404, detail=f"User not found: {user_id}")
    
    return UserProfileResponse(
        user_id=profile.user_id,
        region=profile.region,
        is_calibrated=profile.is_calibrated,
        is_finetuned=profile.is_finetuned,
        shoulder_width_mean=profile.shoulder_width_mean,
        finetune_accuracy=profile.finetune_accuracy,
        calibrated_at=profile.calibrated_at,
        finetuned_at=profile.finetuned_at,
    )


@router.delete('/reset/{user_id}')
async def reset_enrollment(user_id: str):
    """Reset user enrollment (delete all data)"""
    
    manager = get_manager()
    
    try:
        manager.delete_profile(user_id)
        logger.info(f"Enrollment reset for user: {user_id}")
        
        return {
            'status': 'reset_completed',
            'user_id': user_id,
            'message': 'All enrollment data deleted'
        }
    
    except Exception as e:
        logger.error(f"Reset failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ══════════════════════════════════════════════════════════════════════════════
# Health check
# ══════════════════════════════════════════════════════════════════════════════

@router.get('/health')
async def health():
    """Health check for enrollment service"""
    manager = get_manager()
    return {
        'status': 'ok',
        'service': 'enrollment',
        'user_profiles_dir': str(manager.cfg.user_profile_dir),
        'user_model_dir': str(manager.cfg.user_model_dir),
    }
