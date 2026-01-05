import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

#JWT
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")

if not JWT_SECRET_KEY:
    raise ValueError("JWT_SECRET_KEY must be set in environment variables")

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

REDIS_URL = f"redis://:{os.getenv('REDIS_PASSWORD')}@localhost:6388"
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")

RATE_LIMIT_PER_MINUTE = 60
RATE_LIMIT_LOGIN_PER_HOUR = 5

ARGON2_TIME_COST = 2
ARGON2_MEMORY_COST = 65536
ARGON2_PARALLELISM = 4