from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.config.db import get_db, get_redis
from app.config.security.dependency import rate_limit_check, get_current_user
from app.config.security.redis_service import RedisService
from app.config.security.jwtHandler import decode_token
from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    RefreshTokenRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    TokenResponse,
    MessageResponse
)
from app.models.auth.users import User
from app.config.settings import ACCESS_TOKEN_EXPIRE_MINUTES
from app.services.v1.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register new user"
)
async def register(
        request: RegisterRequest,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis),
        _: None = Depends(rate_limit_check)
):
    """
    Register a new user account and receive authentication tokens.

    **Request Body:**
    - **email**: Valid email address (must be unique)
    - **password**: Minimum 8 characters, must contain 1 uppercase and 1 digit
    - **first_name**: User's first name
    - **last_name**: User's last name
    - **phone_number**: Optional phone number
    - **gender**: male/female/other (default: male)

    **Returns:** access_token and refresh_token for immediate use.
    """
    service = AuthService(db, redis)

    try:
        user, access_token, refresh_token = await service.register_user(
            email=request.email,
            password=request.password,
            first_name=request.first_name,
            last_name=request.last_name,
            phone_number=request.phone_number,
            gender=request.gender
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login with email and password"
)
async def login(
        request: LoginRequest,
        req: Request,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Authenticate user with email and password.

    **Request Body:**
    - **email**: Registered email address
    - **password**: User's password

    **Returns:**
    - access_token (expires in 30 minutes)
    - refresh_token (expires in 7 days)

    **Rate Limit:** 5 attempts per hour per email+IP
    """
    redis_service = RedisService(redis)

    # Rate limit check for login
    identifier = f"{request.email}:{req.client.host}"
    if not await redis_service.check_login_rate_limit(identifier):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again in 1 hour.",
            headers={"Retry-After": "3600"}
        )

    service = AuthService(db, redis)

    try:
        user, access_token, refresh_token = await service.login_user(
            email=request.email,
            password=request.password
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"}
        )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token"
)
async def refresh_token(
        request: RefreshTokenRequest,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Get new access_token and refresh_token using refresh_token.

    **Implements token rotation:** old refresh_token is automatically revoked.

    **Request Body:**
    - **refresh_token**: Current valid refresh token

    **Returns:** New token pair
    """
    service = AuthService(db, redis)

    try:
        new_access_token, new_refresh_token = await service.refresh_tokens(
            refresh_token=request.refresh_token
        )

        return TokenResponse(
            access_token=new_access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
            expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"}
        )


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Logout current user"
)
async def logout(
        req: Request,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Logout user by:
    1. Blacklisting current access_token
    2. Revoking refresh_token in database
    3. Removing online status from Redis

    **Requires:** Authorization header with Bearer token
    """
    service = AuthService(db, redis)

    auth_header = req.headers.get("Authorization", "")
    access_token = auth_header.replace("Bearer ", "") if auth_header.startswith("Bearer ") else ""

    await service.logout_user(
        access_token=access_token,
        user_id=current_user.user_id
    )

    return MessageResponse(message="Logged out successfully")


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    summary="Request password reset"
)
async def forgot_password(
        request: ForgotPasswordRequest,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis),
        _: None = Depends(rate_limit_check)
):
    """
    Request password reset token.

    **Security Note:** Always returns success message even if email doesn't exist
    to prevent email enumeration attacks.

    **TODO:** Send reset_token via email in production.
    **Development:** Returns token in response for testing.
    """
    service = AuthService(db, redis)

    try:
        reset_token = await service.request_password_reset(
            email=request.email
        )

        # TODO: Send email with reset link in production
        # For development, return token directly
        return MessageResponse(
            message=f"Password reset requested. Token: {reset_token} (Development only)"
        )

    except ValueError:
        return MessageResponse(
            message="If the email exists, a reset link has been sent"
        )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Reset password with token"
)
async def reset_password(
        request: ResetPasswordRequest,
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    """
    Reset password using reset token from email.

    **Request Body:**
    - **email**: User's email address
    - **token**: Reset token received via email
    - **new_password**: New password (min 8 chars, 1 uppercase, 1 digit)

    **Security:** All existing sessions will be logged out after password reset.
    """
    service = AuthService(db, redis)

    try:
        await service.reset_password(
            token=request.token,
            email=request.email,
            new_password=request.new_password
        )

        return MessageResponse(
            message="Password reset successfully. Please login with your new password."
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )