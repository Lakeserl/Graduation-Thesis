import os
import logging
from typing import AsyncGenerator

import redis
from dotenv import load_dotenv
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.settings import DATABASE_URL

logger = logging.getLogger(__name__)
load_dotenv(override=True)

# engine = create_async_engine(
#     DATABASE_URL,
#     pool_size=20,
#     max_overflow=30,
#     pool_timeout=60,
#     pool_recycle=1800,
#     pool_pre_ping=True
#     )
#     ĐỪNG XÓA, PHÒNG HỜ THÔI CHỨ DELL XÀI

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False
)

redis_client: Redis = None

async def get_redis() -> Redis:
    global redis_client
    if redis_client is None:
        redis_client = Redis.from_url(
            f"redis://:{os.getenv('REDIS_PASSWORD')}@localhost:6388",
            encoding="utf-8",
            decode_responses=True,
            max_connections=50
        )
    return redis_client

async def close_redis():
    global redis_client
    if redis_client:
        await redis_client.close()
        redis_client = None

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            raise
        finally:
            await session.close()

sync_database_url = DATABASE_URL.replace('+asyncpg', '').replace('+aiomysql', '+pymysql')

if sync_database_url.startswith("sqlite"):
    sync_engine = create_engine(sync_database_url, echo=False)
else:
    sync_engine = create_engine(
        sync_database_url,
        echo=False,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_recycle=1800,
        pool_pre_ping=True
    )

SyncSessionLocal = sessionmaker(bind=sync_engine, expire_on_commit=False)

def get_db_sync():
    db = SyncSessionLocal()
    try:
        yield db
        db.commit()
    except Exception as e:
        logger.error(f"Sync database error: {e}")
        db.rollback()
        raise
    finally:
        db.close()

