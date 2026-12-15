"""Thread-safe runtime state store with optional Redis backing and in-memory fallback.

Allows ``vsl_v1`` video-translation jobs and monthly STT quota counters to be
shared across multiple Uvicorn workers when ``REDIS_URL`` is configured, while
falling back seamlessly to an in-memory store for local dev and unit tests.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

_STT_QUOTA_TTL_S = 35 * 24 * 3600  # 35 days


def create_redis_client_from_env() -> Optional[Any]:
    """Create a synchronous Redis client from ``REDIS_URL`` if configured and reachable."""
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        return None
    try:
        import redis  # type: ignore[import-not-found]

        client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=1.5)
        client.ping()
        logger.info("Connected StateStore to Redis (%s)", redis_url.split("@")[-1])
        return client
    except Exception as exc:
        logger.warning("Redis unavailable (%s), using in-memory StateStore fallback", exc)
        return None


class StateStore:
    """Stores video translation jobs and monthly STT usage with Redis + in-memory fallback."""

    def __init__(
        self,
        redis_client: Optional[Any] = None,
        job_ttl_s: float = 3600.0,
        max_jobs: int = 500,
    ) -> None:
        self._redis = redis_client
        self._job_ttl_s = float(job_ttl_s)
        self._max_jobs = int(max_jobs)
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._stt_usage: Dict[Tuple[str, str], float] = {}

    def _prune_locked(self) -> None:
        now = time.time()
        expired = [
            jid
            for jid, data in self._jobs.items()
            if data.get("completed_at") is not None
            and (now - float(data["completed_at"])) > self._job_ttl_s
        ]
        for jid in expired:
            self._jobs.pop(jid, None)

        if len(self._jobs) > self._max_jobs:
            removable = sorted(
                (float(data.get("completed_at") or data.get("created_at") or 0.0), jid)
                for jid, data in self._jobs.items()
                if data.get("status") in ("completed", "failed")
            )
            excess = len(self._jobs) - self._max_jobs
            for _, jid in removable[:excess]:
                self._jobs.pop(jid, None)

    def set_job(self, job_id: str, payload: Dict[str, Any]) -> None:
        record = dict(payload)
        with self._lock:
            self._jobs[job_id] = record
            self._prune_locked()

        if self._redis is not None:
            try:
                self._redis.set(
                    f"vsl:job:{job_id}",
                    json.dumps(record, ensure_ascii=False),
                    ex=max(1, int(self._job_ttl_s)),
                )
            except Exception as exc:
                logger.warning("Redis set_job failed for %s: %s", job_id, exc)

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        if self._redis is not None:
            try:
                raw = self._redis.get(f"vsl:job:{job_id}")
                if raw:
                    return json.loads(raw)
            except Exception as exc:
                logger.warning("Redis get_job failed for %s: %s", job_id, exc)

        with self._lock:
            self._prune_locked()
            found = self._jobs.get(job_id)
            return dict(found) if found is not None else None

    def count_active_jobs(self) -> int:
        with self._lock:
            self._prune_locked()
            return sum(
                1 for data in self._jobs.values() if data.get("status") in ("queued", "processing")
            )

    def get_stt_usage(self, user_id: str, month_key: str) -> float:
        if self._redis is not None:
            try:
                val = self._redis.get(f"vsl:stt:{user_id}:{month_key}")
                if val is not None:
                    return float(val)
            except Exception as exc:
                logger.warning("Redis get_stt_usage failed: %s", exc)

        with self._lock:
            return float(self._stt_usage.get((user_id, month_key), 0.0))

    def add_stt_usage(self, user_id: str, month_key: str, seconds: float) -> float:
        if self._redis is not None:
            key = f"vsl:stt:{user_id}:{month_key}"
            try:
                updated = float(self._redis.incrbyfloat(key, float(seconds)))
                self._redis.expire(key, _STT_QUOTA_TTL_S)
                return updated
            except Exception as exc:
                logger.warning("Redis add_stt_usage failed: %s", exc)

        with self._lock:
            cur = self._stt_usage.get((user_id, month_key), 0.0) + float(seconds)
            self._stt_usage[(user_id, month_key)] = cur
            return cur

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._stt_usage.clear()
