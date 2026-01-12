from datetime import datetime
from typing import Optional
from redis.asyncio import Redis
from app.config.settings import (
    REFRESH_TOKEN_EXPIRE_DAYS,
    RATE_LIMIT_PER_MINUTE,
    RATE_LIMIT_LOGIN_PER_HOUR,
)
import logging

logger = logging.getLogger(__name__)

class RedisService:

    def __init__(self, redis: Redis):
        self.redis = redis

    async def store_refresh_token(self, user_id: int, jti: str) -> bool:
        """Store refresh token JTI - only 1 session per user"""
        key = f"refresh_token:{user_id}:{jti}"
        expire_seconds = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
        try:
            return await self.redis.setex(key, expire_seconds, jti)
        except Exception as e:
            logger.error(f"Error storing refresh token: {e}")
            return False

    async def get_refresh_token(self, user_id: int) -> Optional[str]:
        key = f"refresh_token:{user_id}"
        try:
            return await self.redis.get(key)
        except Exception as e:
            logger.error(f"Error getting refresh token: {e}")
            return None

    async def delete_refresh_token(self, user_id: int) -> bool:
        key = f"refresh_token:{user_id}"
        try:
            return await self.redis.delete(key) > 0
        except Exception as e:
            logger.error(f"Error deleting refresh token: {e}")
            return False

    async def is_token_blacklisted(self, jti: str) -> bool:
        key = f"blacklist:{jti}"
        try:
            return await self.redis.exists(key) > 0
        except Exception as e:
            logger.error(f"Error checking blacklist: {e}")
            return False

    async def blacklist_token(self, jti: str, expire_seconds: int) -> bool:
        key = f"blacklist:{jti}"
        try:
            return await self.redis.setex(key, expire_seconds, "1")
        except Exception as e:
            logger.error(f"Error blacklisting token: {e}")
            return False

    async def blacklist_token_with_ttl(self, jti: str, exp_timestamp: int) -> bool:
        ttl = max(0, exp_timestamp - int(datetime.utcnow().timestamp()))
        if ttl <= 0:
            return True
        return await self.blacklist_token(jti, ttl)

    async def check_rate_limit(self, identifier: str, limit: int, window: int) -> bool:
        key = f"rate_limit:{identifier}"
        try:
            val = await self.redis.incr(key)
            if val == 1:
                await self.redis.expire(key, window)
            return val <= limit
        except Exception as e:
            logger.error(f"Rate limit check error: {e}")
            return True

    async def check_login_rate_limit(self, identifier: str) -> bool:
        return await self.check_rate_limit(
            f"login:{identifier}",
            RATE_LIMIT_LOGIN_PER_HOUR,
            3600
        )

    async def check_api_rate_limit(self, identifier: str) -> bool:
        return await self.check_rate_limit(
            f"api:{identifier}",
            RATE_LIMIT_PER_MINUTE,
            60
        )

    async def set_user_online(self, user_id: int, ttl: int = 300) -> bool:
        key = f"online:{user_id}"
        try:
            return await self.redis.setex(key, ttl, "1")
        except Exception as e:
            logger.error(f"Error setting user online: {e}")
            return False

    async def is_user_online(self, user_id: int) -> bool:
        key = f"online:{user_id}"
        try:
            return await self.redis.exists(key) > 0
        except Exception as e:
            logger.error(f"Error checking user online: {e}")
            return False

    async def cache_user(self, user_id: int, user_data: dict, expire: int = 300):
        import json
        key = f"user:{user_id}"
        try:
            await self.redis.setex(key, expire, json.dumps(user_data))
        except Exception as e:
            logger.error(f"Error caching user: {e}")

    async def get_cached_user(self, user_id: int) -> Optional[dict]:
        import json
        key = f"user:{user_id}"
        try:
            data = await self.redis.get(key)
            return json.loads(data) if data else None
        except Exception as e:
            logger.error(f"Error getting cached user: {e}")
            return None

    async def invalidate_user_cache(self, user_id: int) -> bool:
        key = f"user:{user_id}"
        try:
            return await self.redis.delete(key) > 0
        except Exception as e:
            logger.error(f"Error invalidating user cache: {e}")
            return False