from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from redis.asyncio import Redis
from typing import Optional
import logging

from app.models.auth.users import User
from app.config.security.jwtHandler import verify_password, get_password_hash
from app.config.security.redis_service import RedisService
from app.config.constant import Gender

logger = logging.getLogger(__name__)


class UserService:
    """User business logic layer"""

    def __init__(self, db: AsyncSession, redis: Redis):
        self.db = db
        self.redis_service = RedisService(redis)

    async def get_user_profile(
            self,
            user_id: int,
            include_online_status: bool = True
    ) -> User:
        """
        Get user profile with online status

        Args:
            user_id: User ID
            include_online_status: Whether to check Redis for online status

        Raises:
            ValueError: If user not found
        """
        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("User not found")

        if include_online_status:
            user.is_online = await self.redis_service.is_user_online(user_id)

        return user

    async def update_profile(
            self,
            user_id: int,
            first_name: Optional[str] = None,
            last_name: Optional[str] = None,
            phone_number: Optional[str] = None,
            gender: Optional[Gender] = None,
            about: Optional[str] = None,
            avatar_url: Optional[str] = None
    ) -> User:
        """
        Update user profile

        Args:
            user_id: User ID
            first_name: First name (optional)
            last_name: Last name (optional)
            phone_number: Phone number (optional)
            gender: Gender enum (optional)
            about: Bio/about text (optional)
            avatar_url: Avatar image URL (optional)

        Raises:
            ValueError: If user not found
        """
        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("User not found")

        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name
        if phone_number is not None:
            user.phone_number = phone_number
        if gender is not None:
            user.gender = gender
        if about is not None:
            user.about = about
        if avatar_url is not None:
            user.avatar_url = avatar_url

        await self.db.commit()
        await self.db.refresh(user)

        await self.redis_service.invalidate_user_cache(user_id)

        logger.info(f"Profile updated for user: {user_id}")
        return user

    async def change_password(
            self,
            user_id: int,
            old_password: str,
            new_password: str
    ) -> None:
        """
        Change user password

        Args:
            user_id: User ID
            old_password: Current password for verification
            new_password: New password

        Raises:
            ValueError: If old password incorrect or user not found
        """
        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("User not found")

        if not verify_password(old_password, user.password_hashed):
            raise ValueError("Incorrect current password")

        user.password_hashed = get_password_hash(new_password)

        user.refresh_token = None

        await self.db.commit()

        await self.redis_service.invalidate_user_cache(user_id)

        logger.info(f"Password changed for user: {user_id}")

    async def get_user_by_id(
            self,
            user_id: int
    ) -> Optional[User]:
        """
        Get user by ID (returns None if not found)

        Args:
            user_id: User ID

        Returns:
            User object or None
        """
        result = await self.db.execute(
            select(User).where(User.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_user_by_email(
            self,
            email: str
    ) -> Optional[User]:
        """
        Get user by email (returns None if not found)

        Args:
            email: User email

        Returns:
            User object or None
        """
        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        return result.scalar_one_or_none()