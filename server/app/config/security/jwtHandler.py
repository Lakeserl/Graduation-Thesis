import uuid
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

import logging
from jose import JWTError, jwt
from jose.exceptions import ExpiredSignatureError
from passlib.context import CryptContext
from app.config.settings import (
    JWT_SECRET_KEY,
    JWT_ALGORITHM,
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    ARGON2_TIME_COST,
    ARGON2_MEMORY_COST,
    ARGON2_PARALLELISM
)

from app.config.db import logger

pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__time_cost=ARGON2_TIME_COST,
    argon2__memory_cost=ARGON2_MEMORY_COST,
    argon2__parallelism=ARGON2_PARALLELISM,
    argon2__type="id"
)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    import logging
    logger = logging.getLogger(__name__)
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception as e:
        logger.error(f"Sai pass tml: {str(e)}")
        return False

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: Dict[str, Any]) -> tuple[str, str]:
    encode = data.copy()
    jti = uuid.uuid4().hex
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    encode.update({"exp": expire, "type": "access", "jti": jti})
    token = jwt.encode(encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, jti

def create_refresh_token(data: Dict[str, Any]) -> tuple[str, str]:
    encode = data.copy()
    jti = uuid.uuid4().hex
    expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    encode.update({
        "exp": expire,
        "type": "refresh",
        "jti": jti
    })
    token = jwt.encode(encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, jti

def decode_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except ExpiredSignatureError:
        logger.info("Token expired")
        return None
    except JWTError as e:
        logger.warning(f"Token decode error: {e}")
        return None


