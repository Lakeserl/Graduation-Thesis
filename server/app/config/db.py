import os

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import AsyncSession
from contextlib import asynccontextmanager
from config.database.factory import DatabaseFactory
from config.settings import DATABASE_URL
from utils.db_decorator import enable_proactive_sequence_sync

import logging

logger = logging.getLogger(__name__)
load_dotenv(override=True)

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def get_gesys_database():
    try:
        database = DatabaseFactory.get_database(
            db_type="rdbms",
            db_url=DATABASE_URL,
            engine=engine,
            session_factory=SessionLocal
        )
        crud = database.create_crud_operations()

        yield crud

    except Exception as e:
        raise e


async def get_db():
    db = SessionLocal()
    enable_proactive_sequence_sync(db)
    try:

        yield db
        await db.commit()
    except Exception as e:
        await db.rollback()
        raise e
    finally:
        await db.close()

sync_database_url = DATABASE_URL.replace('+asyncpg', '').replace('+aiomysql', '+pymysql')

if sync_database_url.startswith("sqlite"):
    # SQLite does not support pool_size, max_overflow, pool_timeout
    sync_engine = create_engine(sync_database_url)
else:
    sync_engine = create_engine(
        sync_database_url,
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
        db.rollback()
        raise e
    finally:
        db.close()
