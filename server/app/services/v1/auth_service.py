from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from redis.asyncio import Redis
from datetime import datetime
from typing import Optional, Tuple
import logging

from app.models.auth.users import User
from app.config.security.jwtHandler import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
    get_password_hash
)
from app.config.security.redis_service import RedisService
from app.config.settings import ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS
from app.config.constant import Gender

logger = logging.getLogger(__name__)


class AuthService:
    """Auth business logic layer"""

    def __init__(self, db: AsyncSession, redis: Redis):
        self.db = db
        self.redis_service = RedisService(redis)

    async def register_user(
            self,
            email: str,
            password: str,
            first_name: str,
            last_name: str,
            phone_number: Optional[str] = None,
            gender: Gender = Gender.MALE
    ) -> Tuple[User, str, str]:
        """
        Register new user and return tokens

        Returns:
            Tuple[User, access_token, refresh_token]

        Raises:
            ValueError: If email already exists
        """
        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        if result.scalar_one_or_none():
            raise ValueError("Email already registered")

        password_hashed = get_password_hash(password)
        new_user = User(
            email=email,
            password_hashed=password_hashed,
            first_name=first_name,
            last_name=last_name,
            phone_number=phone_number,
            gender=gender,
            is_active=True,
            is_deleted=False
        )

        self.db.add(new_user)
        await self.db.commit()
        await self.db.refresh(new_user)

        access_token, refresh_token = await self._generate_token_pair(new_user)

        new_user.refresh_token = refresh_token
        await self.db.commit()

        logger.info(f"User registered: {new_user.user_id} - {email}")
        return new_user, access_token, refresh_token

    async def login_user(
            self,
            email: str,
            password: str
    ) -> Tuple[User, str, str]:
        """
        Login user with email/password

        Returns:
            Tuple[User, access_token, refresh_token]

        Raises:
            ValueError: If credentials invalid
        """
        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("Invalid credentials")

        if not verify_password(password, user.password_hashed):
            raise ValueError("Invalid credentials")

        if not user.is_active:
            raise ValueError("Account is inactive")

        if user.is_deleted:
            raise ValueError("Account has been deleted")

        user.last_login = datetime.utcnow()

        access_token, refresh_token = await self._generate_token_pair(user)

        user.refresh_token = refresh_token
        await self.db.commit()

        await self.redis_service.set_user_online(user.user_id)

        logger.info(f"User logged in: {user.user_id} - {email}")
        return user, access_token, refresh_token

    async def refresh_tokens(
            self,
            refresh_token: str
    ) -> Tuple[str, str]:
        """
        Refresh access token using refresh token (Token Rotation)

        Returns:
            Tuple[new_access_token, new_refresh_token]

        Raises:
            ValueError: If refresh token invalid
        """
        payload = decode_token(refresh_token)
        if not payload:
            raise ValueError("Invalid refresh token")

        if payload.get("type") != "refresh":
            raise ValueError("Invalid token type")

        user_id = int(payload.get("sub"))

        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user or not user.is_active or user.is_deleted:
            raise ValueError("User not found or inactive")

        if user.refresh_token != refresh_token:
            raise ValueError("Refresh token has been revoked")

        new_access_token, new_refresh_token = await self._generate_token_pair(user)

        user.refresh_token = new_refresh_token
        await self.db.commit()

        logger.info(f"Tokens refreshed for user: {user_id}")
        return new_access_token, new_refresh_token

    async def logout_user(
            self,
            access_token: str,
            user_id: int
    ) -> None:
        """
        Logout user: blacklist access token & revoke refresh token

        Args:
            access_token: Current access token
            user_id: User ID
        """
        payload = decode_token(access_token)
        if payload:
            jti = payload.get("jti")
            exp = payload.get("exp")

            if jti and exp:
                await self.redis_service.blacklist_token_with_ttl(jti, exp)

        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if user:
            user.refresh_token = None
            await self.db.commit()

        await self.redis_service.redis.delete(f"online:{user_id}")

        logger.info(f"User logged out: {user_id}")

    async def request_password_reset(
            self,
            email: str
    ) -> str:
        """
        Generate password reset token

        Returns:
            Reset token string

        Raises:
            ValueError: If email not found
        """
        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("Email not found")

        import secrets
        reset_token = secrets.token_urlsafe(32)

        key = f"reset_token:{email}"
        await self.redis_service.redis.setex(key, 3600, reset_token)

        logger.info(f"Password reset requested for: {email}")
        return reset_token

    async def reset_password(
            self,
            token: str,
            email: str,
            new_password: str
    ) -> None:
        """
        Reset password using token

        Raises:
            ValueError: If token invalid or user not found
        """
        key = f"reset_token:{email}"
        stored_token = await self.redis_service.redis.get(key)

        if not stored_token or stored_token != token:
            raise ValueError("Invalid or expired reset token")

        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("User not found")

        user.password_hashed = get_password_hash(new_password)

        user.refresh_token = None

        await self.db.commit()

        await self.redis_service.redis.delete(key)

        logger.info(f"Password reset for user: {user.user_id}")

    async def _generate_token_pair(self, user: User) -> Tuple[str, str]:
        """Internal: Generate access + refresh token pair"""
        token_data = {
            "sub": str(user.user_id),
            "email": user.email
        }

        access_token, access_jti = create_access_token(token_data)
        refresh_token, refresh_jti = create_refresh_token(token_data)

        await self.redis_service.store_refresh_token(user.user_id, refresh_jti)

        return access_token, refresh_token