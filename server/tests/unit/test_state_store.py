"""Unit tests for Redis-backed StateStore with in-memory fallback."""

import json
import sys
import time
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.services.state_store import StateStore


class _FakeRedis:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def get(self, key: str):
        if self.fail:
            raise ConnectionError("redis down")
        return self.kv.get(key)

    def set(self, key: str, value: str, ex: int | None = None):
        if self.fail:
            raise ConnectionError("redis down")
        self.kv[key] = value
        if ex is not None:
            self.ttls[key] = ex

    def incrbyfloat(self, key: str, amount: float) -> float:
        if self.fail:
            raise ConnectionError("redis down")
        cur = float(self.kv.get(key, "0")) + amount
        self.kv[key] = str(cur)
        return cur

    def expire(self, key: str, ttl: int) -> None:
        if self.fail:
            raise ConnectionError("redis down")
        self.ttls[key] = ttl


class TestStateStore(unittest.TestCase):
    def test_in_memory_job_lifecycle_and_ttl_pruning(self) -> None:
        store = StateStore(redis_client=None, job_ttl_s=10.0, max_jobs=3)
        now = time.time()
        store.set_job("j1", {"job_id": "j1", "status": "completed", "completed_at": now - 20.0})
        store.set_job("j2", {"job_id": "j2", "status": "queued", "completed_at": None})

        self.assertIsNone(store.get_job("j1"))  # pruned due to TTL
        self.assertEqual(store.get_job("j2")["status"], "queued")
        self.assertEqual(store.count_active_jobs(), 1)

    def test_in_memory_stt_usage_accumulates_per_user_and_month(self) -> None:
        store = StateStore(redis_client=None)
        self.assertEqual(store.get_stt_usage("u1", "2026-12"), 0.0)
        self.assertEqual(store.add_stt_usage("u1", "2026-12", 45.0), 45.0)
        self.assertEqual(store.add_stt_usage("u1", "2026-12", 15.0), 60.0)
        self.assertEqual(store.get_stt_usage("u1", "2026-12"), 60.0)

    def test_redis_client_persists_jobs_and_stt_usage_with_ttl(self) -> None:
        fake = _FakeRedis()
        store = StateStore(redis_client=fake, job_ttl_s=3600.0)
        store.set_job("j9", {"job_id": "j9", "status": "completed", "transcript": "xin chào"})

        raw = fake.kv.get("vsl:job:j9")
        self.assertIsNotNone(raw)
        self.assertEqual(json.loads(raw)["transcript"], "xin chào")
        self.assertEqual(fake.ttls["vsl:job:j9"], 3600)

        # Even a fresh StateStore instance sharing Redis sees the job
        store2 = StateStore(redis_client=fake, job_ttl_s=3600.0)
        self.assertEqual(store2.get_job("j9")["transcript"], "xin chào")
        self.assertEqual(store2.add_stt_usage("u2", "2026-12", 30.0), 30.0)

    def test_redis_failure_falls_back_to_in_memory_without_crashing(self) -> None:
        broken = _FakeRedis(fail=True)
        store = StateStore(redis_client=broken)
        store.set_job("j_fb", {"job_id": "j_fb", "status": "queued"})
        self.assertEqual(store.get_job("j_fb")["status"], "queued")
        self.assertEqual(store.add_stt_usage("u3", "2026-12", 12.5), 12.5)


if __name__ == "__main__":
    unittest.main()
