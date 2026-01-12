from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from redis.asyncio import Redis
from typing import Optional
import logging

from app.config.db import get_db, get_redis
from app.config.security.jwtHandler import decode_token
from app.config.security.redis_service import RedisService
from app.models.auth.users import User

logger = logging.getLogger(__name__)
security = HTTPBearer()


async def get_current_user(
        credentials: HTTPAuthorizationCredentials = Depends(security),
        db: AsyncSession = Depends(get_db),
        redis: Redis = Depends(get_redis)
):
    token = credentials.credentials
    redis_service = RedisService(redis)

    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")

    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token type")

    jti = payload.get("jti")
    if jti and await redis_service.is_token_blacklisted(jti):
        raise HTTPException(status_code=401, detail="Token revoked")

    user_id = payload.get("sub")

    cached_user_data = await redis_service.get_cached_user(user_id)

    if cached_user_data:
        user = User(**cached_user_data)
    else:
        try:
            result = await db.execute(select(User).where(User.user_id == int(user_id)))
            user = result.scalar_one_or_none()

            if user:
                user_dict = {
                    "user_id": user.user_id,
                    "email": user.email,
                    "is_active": user.is_active,
                    "is_deleted": user.is_deleted,
                }
                await redis_service.cache_user(user_id, user_dict, expire=300)
        except Exception as e:
            logger.error(f"DB Error: {e}")
            raise HTTPException(status_code=500, detail="Internal Server Error")

    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Inactive user")
    if user.is_deleted:
        raise HTTPException(status_code=403, detail="User deleted")

    return user

async def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    return current_user

async def rate_limit_check(
        request: Request,
        redis: Redis = Depends(get_redis)
):
    redis_service = RedisService(redis)
    identifier = request.client.host

    if not await redis_service.check_api_rate_limit(identifier):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": "60"}
        )