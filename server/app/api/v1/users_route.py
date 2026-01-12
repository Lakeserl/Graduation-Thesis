from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.config.db import get_db, get_redis
from app.config.security.dependency import get_current_user
from app.models.auth.users import User
from app.schemas.auth import MessageResponse
from app.schemas.user_schema import UserResponse, UpdateProfileRequest, ChangePasswordRequest
from app.services.v1.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user profile"
)
async def get_me(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Get authenticated user's profile information.

    **Requires:** Authorization header with Bearer token

    **Returns:** Complete user profile including:
    - Personal information (name, email, phone)
    - Profile details (avatar, about)
    - Online status (from Redis)
    - Account metadata (created_at, last_login)
    """
    service = UserService(db, redis)

    try:
        user = await service.get_user_profile(
            user_id=current_user.user_id,
            include_online_status=True
        )
        return UserResponse.model_validate(user)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update current user profile"
)
async def update_me(
        request: UpdateProfileRequest,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Update authenticated user's profile.

    **Updatable fields (all optional):**
    - **first_name**: User's first name
    - **last_name**: User's last name
    - **phone_number**: Phone number with country code
    - **gender**: male/female/other
    - **about**: Bio or description (max 500 chars)
    - **avatar_url**: Profile picture URL

    **Note:** Only provided fields will be updated (partial update).
    Password must be changed via separate endpoint.
    """
    service = UserService(db, redis)

    try:
        updated_user = await service.update_profile(
            user_id=current_user.user_id,
            first_name=request.first_name,
            last_name=request.last_name,
            phone_number=request.phone_number,
            gender=request.gender,
            about=request.about,
            avatar_url=request.avatar_url
        )

        return UserResponse.model_validate(updated_user)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )


@router.put(
    "/me/password",
    response_model=MessageResponse,
    summary="Change password"
)
async def change_password(
        request: ChangePasswordRequest,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Change user password.

    **Request Body:**
    - **old_password**: Current password for verification
    - **new_password**: New password (min 8 chars, 1 uppercase, 1 digit)

    **Security Measures:**
    - Old password must be correct
    - New password must be different from old
    - All active sessions will be logged out
    - Refresh token will be revoked

    ⚠️ **Important:** You'll need to login again with the new password.
    """
    service = UserService(db, redis)

    try:
        await service.change_password(
            user_id=current_user.user_id,
            old_password=request.old_password,
            new_password=request.new_password
        )

        return MessageResponse(
            message="Password changed successfully. Please login again with your new password."
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Get user by ID"
)
async def get_user_by_id(
        user_id: int,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis),
        _: User = Depends(get_current_user)  # Requires authentication
):
    """
    Get any user's public profile by ID.

    **Path Parameters:**
    - **user_id**: Target user's ID

    **Requires:** Authentication (can view other users' profiles)

    **Returns:** Public profile information including online status
    """
    service = UserService(db, redis)

    try:
        user = await service.get_user_profile(
            user_id=user_id,
            include_online_status=True
        )
        return UserResponse.model_validate(user)

    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )