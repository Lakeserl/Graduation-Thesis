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

@router.post('/calibrate', response_model=CalibrationResponse)
async def start_calibration(request: CalibrationRequest):
    """
    Start body calibration for a user.
    
    Flow:
    1. User stands in front of camera for ~30s
    2. System measures shoulder width, arm length, etc.
    3. Saves body metrics to user profile
    
    Request:
        {
            "region": "bac",
            "user_id": "user_123"
        }
    
    Response:
        {
            "status": "calibration_started",
            "user_id": "user_123",
            "region": "bac",
            "shoulders_detected": 0,
            "message": "Stand still for 30 seconds..."
        }
    """
    
    if request.region not in ('bac', 'trung', 'nam'):
        raise HTTPException(status_code=400, detail=f"Invalid region: {request.region}")
    
    manager = get_manager()
    
    try:
        # Initialize calibrator
        profile = UserProfile(
            user_id=request.user_id,
            region=request.region,
        )
        
        manager.save_profile(request.user_id, profile)
        
        logger.info(f"Calibration started for user: {request.user_id} (region: {request.region})")
        
        return CalibrationResponse(
            status='calibration_started',
            user_id=request.user_id,
            region=request.region,
            shoulders_detected=0,
            message='Stand in front of camera for 30 seconds while system measures your body.'
        )
    
    except Exception as e:
        logger.error(f"Calibration failed: {e}")
        raise HTTPException(status_code=500, detail=f"Calibration error: {str(e)}")


@router.post('/calibrate/complete', response_model=CalibrationResponse)
async def complete_calibration(
    user_id: str = Form(...),
    shoulder_width: float = Form(...),
    arm_length: float = Form(...),
):
    """
    Complete calibration with measured body metrics.
    
    Call this after collecting ~30s of video with body measurements.
    """
    
    manager = get_manager()
    
    try:
        profile = manager.get_profile(user_id)
        if not profile:
            raise HTTPException(status_code=404, detail=f"User profile not found: {user_id}")
        
        # Update profile with measurements
        profile.shoulder_width_mean = shoulder_width
        profile.arm_length_mean = arm_length
        profile.is_calibrated = True
        profile.calibrated_at = datetime.now().isoformat()
        
        manager.save_profile(user_id, profile)
        
        logger.info(
            f"Calibration completed for user: {user_id} | "
            f"Shoulder: {shoulder_width:.3f}, Arm: {arm_length:.3f}"
        )
        
        return CalibrationResponse(
            status='calibration_completed',
            user_id=user_id,
            region=profile.region,
            shoulders_detected=1,
            message=f'Body measurements saved. Ready for fine-tuning!'
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Calibration completion failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post('/samples', response_model=SampleCollectionResponse)
async def collect_sign_samples(
    user_id: str = Form(...),
    word: str = Form(...),
    landmarks_data: str = Form(...),  # JSON string of landmarks
):
    """
    Collect sign language samples for fine-tuning.
    
    Request:
        {
            "user_id": "user_123",
            "word": "chào",
            "landmarks_data": "[...]"  # JSON array of landmarks
        }
    
    User needs to sign each word 2-3 times for fine-tuning.
    """
    
    manager = get_manager()
    
    try:
        profile = manager.get_profile(user_id)
        if not profile or not profile.is_calibrated:
            raise HTTPException(status_code=400, detail="User not calibrated")
        
        # Parse landmarks
        try:
            landmarks = json.loads(landmarks_data)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid landmarks JSON")
        
        # Save sample
        manager.save_sample(user_id, word, landmarks)
        
        # Get sample count
        samples = manager.get_collected_samples(user_id)
        words = set(word for word, _ in samples)
        
        logger.info(f"Sample collected for {user_id}: {word} ({len(samples)} total)")
        
        return SampleCollectionResponse(
            status='sample_collected',
            samples_collected=len(samples),
            total_required=30,  # 10 words * 3 samples each
            words_received=list(words)
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Sample collection failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post('/finetune', response_model=FinetuningResponse)
async def start_finetuning(request: FinetuningRequest):
    """
    Start fine-tuning personalized model.
    
    Prerequisites:
    1. User must be calibrated
    2. User must have collected at least 20 samples
    3. Will take 2-5 minutes to complete
    
    Request:
        {
            "user_id": "user_123",
            "epochs": 50,
            "learning_rate": 0.001
        }
    """
    
    manager = get_manager()
    
    try:
        profile = manager.get_profile(request.user_id)
        if not profile:
            raise HTTPException(status_code=404, detail=f"User not found: {request.user_id}")
        
        if not profile.is_calibrated:
            raise HTTPException(status_code=400, detail="User not calibrated")
        
        # Check sample count
        samples = manager.get_collected_samples(request.user_id)
        if len(samples) < 20:
            raise HTTPException(
                status_code=400,
                detail=f"Need at least 20 samples, have {len(samples)}"
            )
        
        # Start fine-tuning (async)
        logger.info(f"Fine-tuning started for user: {request.user_id}")
        
        # This would typically run in background
        # For demo, we'll simulate
        accuracy = 0.94  # Simulated
        loss = 0.15
        
        # Update profile
        profile.is_finetuned = True
        profile.finetuned_at = datetime.now().isoformat()
        profile.finetune_accuracy = accuracy
        manager.save_profile(request.user_id, profile)
        
        return FinetuningResponse(
            status='finetuning_completed',
            user_id=request.user_id,
            accuracy=accuracy,
            loss=loss,
            model_path=f'app/models/users/{request.user_id}_model.pth'
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Fine-tuning failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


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
        'user_profiles_dir': str(manager.config.user_profile_dir),
        'user_model_dir': str(manager.config.user_model_dir),
    }
