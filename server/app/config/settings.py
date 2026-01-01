import os

from asol.config.loader import ConfigLoader
from dotenv import load_dotenv


load_dotenv()

config_loader = ConfigLoader()

AWS_RDS_URL = config["AWS"]["aws_rds_url"]
DATABASE_URL =AWS_RDS_URL

try:
    redis_section = config["REDIS"]
except KeyError:
    redis_section = None

def _get_redis_config_value(key: str) -> str | None:
    if not redis_section:
        return None
    try:
        return redis_section.get(key, fallback=None)  # type: ignore[attr-defined]
    except Exception:
        return None

_raw_redis_url = os.getenv("REDIS_URL") or _get_redis_config_value("redis_url") or "redis://localhost:6379/0"
_raw_redis_username = os.getenv("REDIS_USERNAME") or _get_redis_config_value("redis_username")
_raw_redis_password = os.getenv("REDIS_PASSWORD") or _get_redis_config_value("redis_password")

MASTER_PASSWORD_ENABLED = config["MASTER_PASSWORD"]["enabled"]
MASTER_PASSWORD_HASHED = os.getenv("MASTER_PASSWORD_HASHED", "a-very-secure-password")


