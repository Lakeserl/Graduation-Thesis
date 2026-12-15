"""
Canonical SignConnect v1 API & WebSocket Router
================================================
Aligned with `docs/revival/01-ai-vsl-architecture.md` (Section 2.1–2.2).

Endpoints:
- WS     /ws/v1/vsl/stream
- GET    /api/v1/vocab
- POST   /api/v1/stt/token
- POST   /api/v1/vsl/translate-video
- GET    /api/v1/vsl/jobs/{job_id}
- DELETE /api/v1/account
- GET    /api/v1/health
- GET    /api/v1/models/status
"""

import asyncio
import json
import logging
import os
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from fastapi import (
    APIRouter,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.observability import metrics
from app.pipelines.inference import (
    InferenceConfig,
    VSLSession,
    get_model_registry,
)
from app.pipelines.preprocess import (
    FEATURE_SCHEMA_V1_201,
    FEATURE_SCHEMA_V1_226,
    LANDMARKS_DIM_201,
    LANDMARKS_DIM_226,
    TARGET_FPS,
    TARGET_FRAMES,
    is_rust_available,
    parse_v1_landmark_payload,
)
from app.pipelines.user_enrollment import EnrollmentConfig, UserEnrollmentManager
from app.services.gloss_to_sentence import glosses_to_sentence
from app.services.state_store import StateStore, create_redis_client_from_env

logger = logging.getLogger(__name__)

router = APIRouter(tags=["v1"])

# ══════════════════════════════════════════════════════════════════════════════
# Constants & Close Codes
# ══════════════════════════════════════════════════════════════════════════════

SERVER_VERSION = "3.1.0"

WS_CLOSE_AUTH = 4001
WS_CLOSE_BAD_CONFIG = 4002
WS_CLOSE_FORBIDDEN = 4003
WS_CLOSE_IDLE_TIMEOUT = 4008
WS_CLOSE_RATE_LIMIT = 4029

WS_AUTH_TIMEOUT_S = 5.0
WS_IDLE_TIMEOUT_S = 30.0
WS_MAX_FRAMES_PER_SEC = 60

VALID_REGIONS = ("all", "bac", "nam", "trung")
VALID_MODES = ("landmarks", "jpeg")
VALID_SCHEMAS = (FEATURE_SCHEMA_V1_226, FEATURE_SCHEMA_V1_201)

MAX_VIDEO_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
ALLOWED_VIDEO_EXTS = {".mp4", ".mov"}
ALLOWED_VIDEO_CONTENT_TYPES = {
    "video/mp4",
    "video/quicktime",
    "application/octet-stream",
}

# Monthly Deepgram STT quotas (seconds)
PLAN_STT_QUOTA_SECONDS: Dict[str, int] = {
    "free": 15 * 60,     # 15 minutes
    "plus": 120 * 60,    # 120 minutes
    "pro_max": 350 * 60, # 350 minutes
    "family": 400 * 60,  # 400 minutes
}

_SERVER_ROOT = Path(__file__).resolve().parents[2]
_VOCAB_PATH = _SERVER_ROOT / "data" / "vocab_100.json"

# ══════════════════════════════════════════════════════════════════════════════
# In-memory state (thread-safe) for active sessions, STT quotas & video jobs
# ══════════════════════════════════════════════════════════════════════════════

_state_lock = threading.Lock()
_active_ws_sessions = 0
_stt_usage_seconds: Dict[Tuple[str, str], float] = {}  # kept for backward-compat reset/inspection
_video_jobs: Dict[str, "VideoTranslationJob"] = {}
_state_store = StateStore(redis_client=create_redis_client_from_env())
_background_tasks: set[asyncio.Task[Any]] = set()
_enrollment_manager: Optional[UserEnrollmentManager] = None
_vocab_cache: Optional[Dict[str, Any]] = None
_vocab_mtime: float = -1.0

_VIDEO_JOB_TTL_S = 3600.0
_VIDEO_JOB_MAX_ENTRIES = 500


def _prune_expired_video_jobs() -> None:
    """Evict expired/excess completed video jobs (caller must hold _state_lock)."""
    now = time.time()
    expired_ids = [
        jid
        for jid, job in _video_jobs.items()
        if job.completed_at is not None and (now - job.completed_at) > _VIDEO_JOB_TTL_S
    ]
    for jid in expired_ids:
        _video_jobs.pop(jid, None)

    if len(_video_jobs) >= _VIDEO_JOB_MAX_ENTRIES:
        removable = sorted(
            (
                (job.completed_at or job.created_at, jid)
                for jid, job in _video_jobs.items()
                if job.status in ("completed", "failed")
            )
        )
        for _, jid in removable[: max(1, len(_video_jobs) - _VIDEO_JOB_MAX_ENTRIES + 1)]:
            _video_jobs.pop(jid, None)


@dataclass
class VideoTranslationJob:
    job_id: str
    user_id: str
    region: str
    use_llm_polish: bool = False
    status: str = "queued"  # queued | processing | completed | failed
    segments: List[Dict[str, Any]] = field(default_factory=list)
    transcript: str = ""
    polished_text: Optional[str] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    temp_path: Optional[str] = None

    def to_response(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "region": self.region,
            "segments": self.segments,
            "transcript": self.transcript,
            "polished_text": self.polished_text,
            "error": self.error,
        }


def _get_enrollment_manager() -> UserEnrollmentManager:
    global _enrollment_manager
    if _enrollment_manager is None:
        _enrollment_manager = UserEnrollmentManager(EnrollmentConfig())
    return _enrollment_manager


def _current_month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def reset_runtime_state_for_tests() -> None:
    """Clear in-memory quota/job/session counters (for unit tests)."""
    global _active_ws_sessions, _vocab_cache, _vocab_mtime
    with _state_lock:
        _active_ws_sessions = 0
        _stt_usage_seconds.clear()
        for job in _video_jobs.values():
            if job.temp_path and os.path.exists(job.temp_path):
                try:
                    os.unlink(job.temp_path)
                except OSError:
                    pass
        _video_jobs.clear()
        _state_store.clear()
        _vocab_cache = None
        _vocab_mtime = -1.0


# ══════════════════════════════════════════════════════════════════════════════
# Authentication Helpers (Header / First-Frame ONLY — never query string)
# ══════════════════════════════════════════════════════════════════════════════

def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    """Parse `Authorization: Bearer <token>` header."""
    if not authorization:
        return None
    parts = authorization.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1]:
        return parts[1]
    return None


def verify_clerk_jwt(token: str) -> Dict[str, Any]:
    """
    Verify Clerk JWT via `clerk-backend-api`.
    Raises HTTPException(401) on invalid token or HTTPException(500) if unconfigured.
    """
    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise HTTPException(
            status_code=500,
            detail="Server misconfiguration: CLERK_SECRET_KEY not set",
        )
    try:
        from clerk_backend_api.security.verifytoken import (
            TokenVerificationError,
            VerifyTokenOptions,
            verify_token,
        )
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Server misconfiguration: clerk_backend_api unavailable ({exc})",
        )

    try:
        payload = verify_token(token, VerifyTokenOptions(secret_key=secret_key))
        return dict(payload)
    except TokenVerificationError as e:
        reason = getattr(e, "reason", None)
        reason_str = reason.value[0] if reason and hasattr(reason, "value") else "invalid"
        raise HTTPException(
            status_code=401,
            detail=f"Unauthorized: {e.args[0]} (reason={reason_str})",
        )
    except Exception as e:
        raise HTTPException(
            status_code=401,
            detail=f"Token verification failed: {e}",
        )


def require_bearer_auth(authorization: Optional[str]) -> Dict[str, Any]:
    """Validate Authorization Bearer header and return decoded JWT payload."""
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization Bearer header",
        )
    return verify_clerk_jwt(token)


def extract_user_id(payload: Dict[str, Any]) -> str:
    return str(payload.get("sub") or payload.get("user_id") or "anonymous")


def extract_user_plan(payload: Dict[str, Any]) -> str:
    """Resolve subscription tier (`free` | `plus` | `pro_max` | `family`) from JWT claims."""
    meta = payload.get("public_metadata") or payload.get("metadata") or {}
    raw = (
        payload.get("plan")
        or payload.get("tier")
        or (meta.get("plan") if isinstance(meta, dict) else None)
        or (meta.get("tier") if isinstance(meta, dict) else None)
        or "free"
    )
    normalized = str(raw).strip().lower().replace("-", "_").replace(" ", "_")
    return normalized if normalized in PLAN_STT_QUOTA_SECONDS else "free"


# ══════════════════════════════════════════════════════════════════════════════
# Vocab Catalog Loader
# ══════════════════════════════════════════════════════════════════════════════

def load_vocab_catalog(vocab_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load `server/data/vocab_100.json` with mtime-based in-memory caching."""
    global _vocab_cache, _vocab_mtime
    path = vocab_path or _VOCAB_PATH
    if not path.exists():
        raise FileNotFoundError(f"Vocabulary catalog not found at {path}")

    mtime = path.stat().st_mtime
    if vocab_path is None and _vocab_cache is not None and _vocab_mtime == mtime:
        return _vocab_cache

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    if vocab_path is None:
        _vocab_cache = data
        _vocab_mtime = mtime
    return data


# ══════════════════════════════════════════════════════════════════════════════
# Deepgram Temporary Token Minter
# ══════════════════════════════════════════════════════════════════════════════

def _mint_deepgram_temp_key(api_key: str, ttl_s: int = 90) -> Dict[str, Any]:
    """
    Mint a short-lived Deepgram temporary token/key using standard library urllib
    (no external HTTP client dependency required).
    Uses `/v1/projects/{project_id}/keys` when DEEPGRAM_PROJECT_ID is set,
    otherwise `/v1/auth/grant`.
    """
    project_id = os.getenv("DEEPGRAM_PROJECT_ID", "").strip()
    if project_id:
        url = f"https://api.deepgram.com/v1/projects/{project_id}/keys"
        body = json.dumps({
            "comment": "signconnect-ephemeral-stt",
            "scopes": ["usage:write"],
            "time_to_live_in_seconds": ttl_s,
        }).encode("utf-8")
    else:
        url = "https://api.deepgram.com/v1/auth/grant"
        body = json.dumps({"ttl_seconds": ttl_s}).encode("utf-8")

    req = urllib.request.Request(  # noqa: S310 - fixed https://api.deepgram.com URL
        url,
        data=body,
        headers={
            "Authorization": f"Token {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:  # noqa: S310 - fixed https://api.deepgram.com URL
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Deepgram API HTTP {exc.code}: {err_body[:200]}") from exc
    except Exception as exc:
        raise RuntimeError(f"Deepgram token mint failed: {exc}") from exc

    token = data.get("access_token") or data.get("key")
    if not token:
        raise RuntimeError("Deepgram response missing token/key field")
    return {
        "token": token,
        "expires_in_s": int(data.get("expires_in", ttl_s)),
    }


# ══════════════════════════════════════════════════════════════════════════════
# REST: Health & Models Status
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/api/v1/health")
def v1_health():
    with _state_lock:
        active_ws = _active_ws_sessions
        queued = sum(1 for j in _video_jobs.values() if j.status in ("queued", "processing"))
    return {
        "status": "ok",
        "version": SERVER_VERSION,
        "rust_core_enabled": is_rust_available(),
        "target_frames": TARGET_FRAMES,
        "fps": TARGET_FPS,
        "feature_schema": FEATURE_SCHEMA_V1_226,
        "active_ws_sessions": active_ws,
        "queued_jobs": queued,
    }


@router.get("/api/v1/models/status")
def v1_models_status():
    registry = get_model_registry()
    with _state_lock:
        active_ws = _active_ws_sessions
    return {
        "models": registry.status(),
        "rust_core_enabled": is_rust_available(),
        "active_ws_sessions": active_ws,
    }


class GlossToSentenceRequest(BaseModel):
    glosses: List[str] = Field(..., min_length=1, max_length=64)
    region: str = Field("all", description="all | bac | nam | trung")


@router.post("/api/v1/vsl/gloss-to-sentence")
def v1_gloss_to_sentence(payload: GlossToSentenceRequest):
    if payload.region not in VALID_REGIONS:
        raise HTTPException(status_code=400, detail=f"Invalid region: {payload.region}")
    result = glosses_to_sentence(payload.glosses, region=payload.region)
    metrics.inc_counter("vsl_gloss_to_sentence_total", provider=result.provider)
    return {
        "sentence": result.sentence,
        "glosses": result.glosses,
        "provider": result.provider,
        "model": result.model,
        "latency_ms": result.latency_ms,
    }


# ══════════════════════════════════════════════════════════════════════════════
# REST: Vocabulary Catalog & OTA Manifest
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/api/v1/vocab")
def get_vocab(
    region: str = Query("all", description="all | bac | nam | trung"),
):
    if region not in VALID_REGIONS:
        raise HTTPException(status_code=400, detail=f"Invalid region: {region}")

    try:
        catalog = load_vocab_catalog()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.error(f"Failed to load vocab catalog: {exc}")
        raise HTTPException(status_code=500, detail="Failed to load vocabulary catalog")

    return {
        "model_version": catalog.get("model_version", "v1.0.0-core100"),
        "region": region,
        "target_frames": catalog.get("target_frames", TARGET_FRAMES),
        "fps": catalog.get("fps", TARGET_FPS),
        "interpolation": catalog.get("interpolation", "linear"),
        "feature_schema": catalog.get("feature_schema", FEATURE_SCHEMA_V1_226),
        "vocab_size": catalog.get("vocab_size", len(catalog.get("signs", [])) + 1),
        "num_signs": catalog.get("num_signs", len(catalog.get("signs", []))),
        "background_class_id": catalog.get("background_class_id", 100),
        "background_label": catalog.get("background_label", "background"),
        "supported_regions": catalog.get("supported_regions", list(VALID_REGIONS)),
        "categories": catalog.get("categories", []),
        "signs": catalog.get("signs", []),
        "background_scenarios": catalog.get("background_scenarios", []),
    }


# ══════════════════════════════════════════════════════════════════════════════
# REST: STT Temporary Token with Monthly Quota Enforcement
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/api/v1/stt/token")
async def create_stt_token(
    authorization: Optional[str] = Header(default=None),
    used_seconds: float = Query(default=0.0, ge=0.0, le=3600.0),
    ttl_seconds: int = Query(default=90, ge=60, le=120),
):
    payload = require_bearer_auth(authorization)
    user_id = extract_user_id(payload)
    plan = extract_user_plan(payload)
    quota_limit = PLAN_STT_QUOTA_SECONDS[plan]
    month_key = _current_month_key()

    with _state_lock:
        if used_seconds > 0:
            current_used = _state_store.add_stt_usage(user_id, month_key, float(used_seconds))
        else:
            current_used = _state_store.get_stt_usage(user_id, month_key)
        _stt_usage_seconds[(user_id, month_key)] = current_used
        remaining_s = max(0.0, quota_limit - current_used)

    if remaining_s <= 0.0:
        status_code = 402 if plan == "free" else 429
        return JSONResponse(
            status_code=status_code,
            content={
                "code": "STT_QUOTA_EXCEEDED",
                "plan": plan,
                "quota_limit_s": quota_limit,
                "quota_remaining_s": 0,
                "fallback": "os_stt",
                "message": "Monthly cloud STT quota exhausted; falling back to OS STT.",
            },
        )

    api_key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    if not api_key:
        return JSONResponse(
            status_code=503,
            content={
                "code": "STT_NOT_CONFIGURED",
                "plan": plan,
                "quota_remaining_s": int(remaining_s),
                "fallback": "os_stt",
                "message": "DEEPGRAM_API_KEY is not configured on server.",
            },
        )

    try:
        minted = await asyncio.to_thread(_mint_deepgram_temp_key, api_key, ttl_seconds)
    except Exception as exc:
        logger.error(f"Deepgram key mint failed for user={user_id}: {exc}")
        return JSONResponse(
            status_code=503,
            content={
                "code": "STT_PROVIDER_UNAVAILABLE",
                "plan": plan,
                "quota_remaining_s": int(remaining_s),
                "fallback": "os_stt",
                "message": str(exc),
            },
        )

    return {
        "token": minted["token"],
        "expires_in_s": minted["expires_in_s"],
        "quota_remaining_s": int(remaining_s),
        "plan": plan,
    }


# ══════════════════════════════════════════════════════════════════════════════
# REST: Mode 2 — Async Video Translation
# ══════════════════════════════════════════════════════════════════════════════

def _persist_job(job: "VideoTranslationJob") -> None:
    payload = job.to_response()
    payload["user_id"] = job.user_id
    payload["created_at"] = job.created_at
    payload["completed_at"] = job.completed_at
    _state_store.set_job(job.job_id, payload)


def _run_video_translation_job(job: VideoTranslationJob) -> None:
    """Synchronous background worker running an isolated VSLSession over video frames."""
    job.status = "processing"
    _persist_job(job)
    session: Optional[VSLSession] = None
    try:
        import cv2

        registry = get_model_registry()
        bundle = registry.get_or_load(job.region)
        session = VSLSession(
            bundle=bundle,
            config=InferenceConfig(region=job.region),
            region=job.region,
            fps=float(TARGET_FPS),
            mirrored=False,
            top_k=3,
            feature_schema=FEATURE_SCHEMA_V1_201,
        )

        cap = cv2.VideoCapture(job.temp_path)
        if not cap.isOpened():
            raise RuntimeError("Could not open uploaded video file")

        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if src_fps <= 0 or src_fps > 240:
            src_fps = 30.0
        sample_step = max(1, int(round(src_fps / float(TARGET_FPS))))

        segments: List[Dict[str, Any]] = []
        frame_idx = 0
        sign_start_ms: Optional[int] = None

        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame_idx % sample_step == 0:
                    ts_s = frame_idx / src_fps
                    was_signing = session.is_signing
                    result = session.push_frame(frame, ts_s=ts_s)
                    now_signing = session.is_signing
                    if not was_signing and now_signing:
                        sign_start_ms = int(ts_s * 1000)
                    if result is not None:
                        end_ms = int(ts_s * 1000)
                        start_ms = sign_start_ms if sign_start_ms is not None else max(0, end_ms - 1000)
                        segments.append({
                            "start_ms": start_ms,
                            "end_ms": end_ms,
                            "word": result.word,
                            "gloss": result.gloss,
                            "confidence": round(result.confidence, 4),
                        })
                        sign_start_ms = None
                frame_idx += 1
        finally:
            cap.release()

        transcript = " ".join(seg["word"] for seg in segments).strip()
        job.segments = segments
        job.transcript = transcript
        if job.use_llm_polish and segments:
            gloss_seq = [seg["gloss"] for seg in segments if seg.get("gloss")]
            job.polished_text = glosses_to_sentence(gloss_seq, region=job.region).sentence
        else:
            job.polished_text = None
        job.status = "completed"
        job.completed_at = time.time()
        _persist_job(job)
    except Exception as exc:
        logger.error(f"Video translation job {job.job_id} failed: {exc}")
        job.status = "failed"
        job.error = str(exc)
        job.completed_at = time.time()
        _persist_job(job)
    finally:
        if session is not None:
            session.close()
        if job.temp_path and os.path.exists(job.temp_path):
            try:
                os.unlink(job.temp_path)
            except OSError:
                pass
            job.temp_path = None


@router.post("/api/v1/vsl/translate-video", status_code=202)
async def translate_video(
    file: UploadFile = File(..., description="MP4 or MOV clip (<= 50MB)"),
    region: str = Form("all"),
    use_llm_polish: bool = Form(False),
    authorization: Optional[str] = Header(default=None),
):
    payload = require_bearer_auth(authorization)
    user_id = extract_user_id(payload)

    if region not in VALID_REGIONS:
        raise HTTPException(status_code=400, detail=f"Invalid region: {region}")

    filename = (file.filename or "").lower()
    ext = Path(filename).suffix
    content_type = (file.content_type or "").lower()
    if ext not in ALLOWED_VIDEO_EXTS and content_type not in ALLOWED_VIDEO_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="Only MP4 and MOV video files are supported")

    suffix = ext if ext in ALLOWED_VIDEO_EXTS else ".mp4"
    total_bytes = 0
    tmp_path = None

    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp_path = tmp.name
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_VIDEO_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Video exceeds maximum size of {MAX_VIDEO_UPLOAD_BYTES // (1024 * 1024)}MB",
                    )
                tmp.write(chunk)
    except HTTPException:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    except Exception as exc:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise HTTPException(status_code=500, detail=f"Failed to read upload: {exc}")

    if total_bytes == 0:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise HTTPException(status_code=400, detail="Empty video upload")

    job_id = f"job_{uuid.uuid4().hex[:16]}"
    job = VideoTranslationJob(
        job_id=job_id,
        user_id=user_id,
        region=region,
        use_llm_polish=use_llm_polish,
        status="queued",
        temp_path=tmp_path,
    )
    with _state_lock:
        _prune_expired_video_jobs()
        _video_jobs[job_id] = job
    _persist_job(job)

    task = asyncio.create_task(asyncio.to_thread(_run_video_translation_job, job))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    return JSONResponse(
        status_code=202,
        content={"job_id": job_id, "status": "queued"},
    )


@router.get("/api/v1/vsl/jobs/{job_id}")
async def get_video_job(
    job_id: str,
    authorization: Optional[str] = Header(default=None),
):
    payload = require_bearer_auth(authorization)
    user_id = extract_user_id(payload)

    with _state_lock:
        job = _video_jobs.get(job_id)

    if job is not None:
        if job.user_id != user_id:
            raise HTTPException(status_code=403, detail="Forbidden")
        return job.to_response()

    stored = _state_store.get_job(job_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    if stored.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return {
        "job_id": stored["job_id"],
        "status": stored["status"],
        "region": stored["region"],
        "segments": stored.get("segments", []),
        "transcript": stored.get("transcript", ""),
        "polished_text": stored.get("polished_text"),
        "error": stored.get("error"),
    }


# ══════════════════════════════════════════════════════════════════════════════
# REST: Account & Data Deletion (Apple 5.1.1(v) & Google Play Data Deletion)
# ══════════════════════════════════════════════════════════════════════════════

@router.delete("/api/v1/account")
async def delete_account(
    authorization: Optional[str] = Header(default=None),
):
    payload = require_bearer_auth(authorization)
    user_id = extract_user_id(payload)

    manager = _get_enrollment_manager()
    file_purge = await asyncio.to_thread(manager.delete_profile, user_id)

    deleted_jobs = 0
    deleted_quotas = 0
    with _state_lock:
        for jid in [k for k, v in _video_jobs.items() if v.user_id == user_id]:
            job = _video_jobs.pop(jid)
            if job.temp_path and os.path.exists(job.temp_path):
                try:
                    os.unlink(job.temp_path)
                except OSError:
                    pass
            deleted_jobs += 1

        for qk in [k for k in _stt_usage_seconds.keys() if k[0] == user_id]:
            _stt_usage_seconds.pop(qk, None)
            deleted_quotas += 1

    return {
        "status": "deleted",
        "user_id": user_id,
        "purged": {
            "profiles": file_purge.get("deleted_profiles", 0),
            "models": file_purge.get("deleted_models", 0),
            "jobs": deleted_jobs,
            "quota_records": deleted_quotas,
        },
    }


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket: /ws/v1/vsl/stream
# ══════════════════════════════════════════════════════════════════════════════

def _decode_binary_landmarks(data: bytes, feature_schema: str) -> Tuple[Optional[np.ndarray], Optional[float]]:
    """
    Decode packed little-endian binary landmark frame:
    - 912 bytes: [ts_ms: float64 (8B)] + [226 float32 (904B)]
    - 904 bytes: [226 float32]
    - 812 bytes: [ts_ms: float64 (8B)] + [201 float32 (804B)]
    - 804 bytes: [201 float32]
    """
    n = len(data)
    if n == 8 + LANDMARKS_DIM_226 * 4:
        ts_ms = struct.unpack("<d", data[:8])[0]
        arr = np.frombuffer(data[8:], dtype="<f4").copy()
        return arr, ts_ms / 1000.0
    if n == LANDMARKS_DIM_226 * 4:
        return np.frombuffer(data, dtype="<f4").copy(), None
    if n == 8 + LANDMARKS_DIM_201 * 4:
        ts_ms = struct.unpack("<d", data[:8])[0]
        arr = np.frombuffer(data[8:], dtype="<f4").copy()
        return arr, ts_ms / 1000.0
    if n == LANDMARKS_DIM_201 * 4:
        return np.frombuffer(data, dtype="<f4").copy(), None
    return None, None


def _decode_jpeg_bgr(data: bytes) -> Optional[np.ndarray]:
    import cv2
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


async def _authenticate_ws(websocket: WebSocket) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Authenticate WS connection via:
      1) `Authorization: Bearer <jwt>` HTTP header, OR
      2) First JSON frame `{"type": "auth", "token": "<jwt>"}` within 5 seconds.
    NEVER reads query string `?token=`.
    Returns `(jwt_payload, buffered_first_msg)`.
    """
    # Reject tokens leaked in query params explicitly
    if "token" in websocket.query_params:
        await websocket.send_json({
            "type": "error",
            "code": "AUTH_FAILED",
            "message": "Token in query string is forbidden; use Authorization header or auth frame.",
        })
        await websocket.close(code=WS_CLOSE_AUTH, reason="Token in query string forbidden")
        return None, None

    token = extract_bearer_token(websocket.headers.get("authorization"))
    if token:
        try:
            return verify_clerk_jwt(token), None
        except HTTPException as exc:
            await websocket.send_json({
                "type": "error",
                "code": "AUTH_FAILED",
                "message": str(exc.detail),
            })
            await websocket.close(code=WS_CLOSE_AUTH, reason=str(exc.detail)[:120])
            return None, None

    # Fallback: expect first JSON frame {"type": "auth", "token": "..."} within 5s
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=WS_AUTH_TIMEOUT_S)
        msg = json.loads(raw)
    except asyncio.TimeoutError:
        await websocket.send_json({
            "type": "error",
            "code": "AUTH_FAILED",
            "message": "Authentication timeout (5s)",
        })
        await websocket.close(code=WS_CLOSE_AUTH, reason="Auth timeout")
        return None, None
    except Exception:
        await websocket.send_json({
            "type": "error",
            "code": "AUTH_FAILED",
            "message": "Invalid authentication frame",
        })
        await websocket.close(code=WS_CLOSE_AUTH, reason="Invalid auth frame")
        return None, None

    if not isinstance(msg, dict) or msg.get("type") != "auth" or not msg.get("token"):
        await websocket.send_json({
            "type": "error",
            "code": "AUTH_FAILED",
            "message": "First frame must be {type: 'auth', token: '<jwt>'}",
        })
        await websocket.close(code=WS_CLOSE_AUTH, reason="Missing auth frame")
        return None, None

    try:
        return verify_clerk_jwt(str(msg["token"])), None
    except HTTPException as exc:
        await websocket.send_json({
            "type": "error",
            "code": "AUTH_FAILED",
            "message": str(exc.detail),
        })
        await websocket.close(code=WS_CLOSE_AUTH, reason=str(exc.detail)[:120])
        return None, None


@router.websocket("/ws/v1/vsl/stream")
async def vsl_v1_stream(websocket: WebSocket):
    global _active_ws_sessions
    await websocket.accept()

    payload, _ = await _authenticate_ws(websocket)
    if payload is None:
        return

    user_id = extract_user_id(payload)
    plan = extract_user_plan(payload)

    # Default session settings (overridden by optional initial `config` frame)
    mode = "landmarks"
    region = "all"
    fps = float(TARGET_FPS)
    mirrored = False
    feature_schema = FEATURE_SCHEMA_V1_226
    top_k = 3
    use_llm_polish = False

    # Wait for optional `config` frame or first operational frame
    pending_msg: Optional[Dict[str, Any]] = None
    try:
        first_event = await asyncio.wait_for(websocket.receive(), timeout=WS_IDLE_TIMEOUT_S)
        if first_event.get("type") == "websocket.disconnect":
            return
        if "text" in first_event and first_event["text"] is not None:
            parsed = json.loads(first_event["text"])
            if isinstance(parsed, dict) and parsed.get("type") == "config":
                mode = str(parsed.get("mode", mode))
                region = str(parsed.get("region", region))
                fps = float(parsed.get("fps", fps))
                mirrored = bool(parsed.get("mirrored", mirrored))
                feature_schema = str(parsed.get("feature_schema", feature_schema))
                top_k = int(parsed.get("top_k", top_k))
                use_llm_polish = bool(parsed.get("use_llm_polish", use_llm_polish))
            else:
                pending_msg = parsed if isinstance(parsed, dict) else None
    except asyncio.TimeoutError:
        await websocket.close(code=WS_CLOSE_IDLE_TIMEOUT, reason="Idle timeout")
        return
    except WebSocketDisconnect:
        return
    except Exception as exc:
        await websocket.send_json({
            "type": "error",
            "code": "INVALID_PAYLOAD",
            "message": f"Invalid config frame: {exc}",
        })
        await websocket.close(code=WS_CLOSE_BAD_CONFIG, reason="Invalid config")
        return

    # Validate config
    if (
        mode not in VALID_MODES
        or region not in VALID_REGIONS
        or feature_schema not in VALID_SCHEMAS
        or not (1.0 <= fps <= 60.0)
        or not (1 <= top_k <= 10)
    ):
        await websocket.send_json({
            "type": "error",
            "code": "INVALID_CONFIG",
            "message": f"Invalid config: mode={mode}, region={region}, schema={feature_schema}, fps={fps}, top_k={top_k}",
        })
        await websocket.close(code=WS_CLOSE_BAD_CONFIG, reason="Invalid config")
        return

    # Entitlement gate (matches Architecture Section 2.2 close code 4003)
    if plan == "free" and (mode == "jpeg" or use_llm_polish):
        await websocket.send_json({
            "type": "error",
            "code": "ENTITLEMENT_REQUIRED",
            "message": "Upgrade plan to use server-side JPEG mode or LLM sentence polish.",
        })
        await websocket.close(code=WS_CLOSE_FORBIDDEN, reason="Entitlement required")
        return

    # Load read-only shared bundle & create isolated per-connection VSLSession
    try:
        registry = get_model_registry()
        bundle = await asyncio.to_thread(registry.get_or_load, region)
        session = VSLSession(
            bundle=bundle,
            config=InferenceConfig(region=region, fps=fps, top_k=top_k),
            region=region,
            fps=fps,
            mirrored=mirrored,
            top_k=top_k,
            feature_schema=feature_schema,
        )
    except Exception as exc:
        logger.error(f"v1 WS model load failed (region={region}): {exc}")
        await websocket.send_json({
            "type": "error",
            "code": "MODEL_UNAVAILABLE",
            "message": f"Model load failed: {exc}",
        })
        await websocket.close(code=WS_CLOSE_BAD_CONFIG, reason="Model unavailable")
        return

    with _state_lock:
        _active_ws_sessions += 1
        metrics.set_gauge("vsl_active_ws_sessions", float(_active_ws_sessions))

    prev_signing = False
    rate_window_start = time.monotonic()
    rate_frame_count = 0

    try:
        await websocket.send_json({
            "type": "status",
            "status": "ready",
            "session_id": session.session_id,
            "model_version": bundle.model_version,
            "feature_schema": session.feature_schema,
            "vocab_size": len(bundle.label_map),
            "target_frames": bundle.target_frames,
            "fps": session.fps,
            "rust_core_enabled": is_rust_available(),
        })

        async def _handle_json_msg(msg: Dict[str, Any]) -> bool:
            """Return False if connection should be closed."""
            nonlocal prev_signing, rate_window_start, rate_frame_count
            msg_type = msg.get("type")

            if msg_type == "ping":
                await websocket.send_json({
                    "type": "pong",
                    "ts_ms": msg.get("ts_ms", int(time.time() * 1000)),
                })
                return True

            if msg_type == "reset":
                await asyncio.to_thread(session.reset)
                prev_signing = False
                await websocket.send_json({"type": "state", "signing": False, "motion": 0.0})
                return True

            if msg_type == "frame" or "pose" in msg or "p" in msg:
                now_m = time.monotonic()
                if now_m - rate_window_start >= 1.0:
                    rate_window_start = now_m
                    rate_frame_count = 0
                rate_frame_count += 1
                if rate_frame_count > WS_MAX_FRAMES_PER_SEC:
                    await websocket.send_json({
                        "type": "error",
                        "code": "RATE_LIMITED",
                        "message": f"Exceeded {WS_MAX_FRAMES_PER_SEC} frames/sec limit",
                    })
                    await websocket.close(code=WS_CLOSE_RATE_LIMIT, reason="Rate limited")
                    return False

                ts_ms = msg.get("ts_ms")
                ts_s = float(ts_ms) / 1000.0 if ts_ms is not None else None
                landmark = parse_v1_landmark_payload(msg, schema=session.feature_schema)
                if landmark is None:
                    return True

                result = await asyncio.to_thread(session.push_landmark, landmark, ts_s)
                now_signing = session.is_signing
                if now_signing != prev_signing:
                    prev_signing = now_signing
                    await websocket.send_json({
                        "type": "state",
                        "signing": now_signing,
                        "motion": round(session.last_motion, 4),
                    })

                if result is not None:
                    metrics.inc_counter("vsl_inference_total", region=result.region)
                    metrics.observe_histogram(
                        "vsl_inference_latency_ms",
                        float(result.latency_ms),
                        region=result.region,
                    )
                    await websocket.send_json({
                        "type": "prediction",
                        "word": result.word,
                        "gloss": result.gloss,
                        "class_id": result.class_id,
                        "confidence": round(result.confidence, 4),
                        "margin": round(result.margin, 4),
                        "top_k": result.top_k,
                        "region": result.region,
                        "ts_ms": int(result.timestamp * 1000),
                        "latency_ms": round(result.latency_ms, 2),
                    })
                return True

            return True

        if pending_msg is not None:
            if not await _handle_json_msg(pending_msg):
                return

        while True:
            event = await asyncio.wait_for(websocket.receive(), timeout=WS_IDLE_TIMEOUT_S)
            if event.get("type") == "websocket.disconnect":
                break

            if event.get("text") is not None:
                try:
                    msg = json.loads(event["text"])
                except json.JSONDecodeError:
                    await websocket.send_json({
                        "type": "error",
                        "code": "INVALID_PAYLOAD",
                        "message": "Malformed JSON frame",
                    })
                    continue

                if isinstance(msg, dict):
                    if not await _handle_json_msg(msg):
                        break
            elif event.get("bytes") is not None:
                raw_bytes = event["bytes"]
                now_m = time.monotonic()
                if now_m - rate_window_start >= 1.0:
                    rate_window_start = now_m
                    rate_frame_count = 0
                rate_frame_count += 1
                if rate_frame_count > WS_MAX_FRAMES_PER_SEC:
                    await websocket.send_json({
                        "type": "error",
                        "code": "RATE_LIMITED",
                        "message": f"Exceeded {WS_MAX_FRAMES_PER_SEC} frames/sec limit",
                    })
                    await websocket.close(code=WS_CLOSE_RATE_LIMIT, reason="Rate limited")
                    break

                if mode == "landmarks":
                    landmark, ts_s = _decode_binary_landmarks(raw_bytes, session.feature_schema)
                    if landmark is None:
                        continue
                    result = await asyncio.to_thread(session.push_landmark, landmark, ts_s)
                else:
                    frame = await asyncio.to_thread(_decode_jpeg_bgr, raw_bytes)
                    if frame is None:
                        continue
                    result = await asyncio.to_thread(session.push_frame, frame)

                now_signing = session.is_signing
                if now_signing != prev_signing:
                    prev_signing = now_signing
                    await websocket.send_json({
                        "type": "state",
                        "signing": now_signing,
                        "motion": round(session.last_motion, 4),
                    })

                if result is not None:
                    metrics.inc_counter("vsl_inference_total", region=result.region)
                    metrics.observe_histogram(
                        "vsl_inference_latency_ms",
                        float(result.latency_ms),
                        region=result.region,
                    )
                    await websocket.send_json({
                        "type": "prediction",
                        "word": result.word,
                        "gloss": result.gloss,
                        "class_id": result.class_id,
                        "confidence": round(result.confidence, 4),
                        "margin": round(result.margin, 4),
                        "top_k": result.top_k,
                        "region": result.region,
                        "ts_ms": int(result.timestamp * 1000),
                        "latency_ms": round(result.latency_ms, 2),
                    })

    except asyncio.TimeoutError:
        logger.info(f"v1 WS idle timeout: user={user_id} session={session.session_id}")
        await websocket.close(code=WS_CLOSE_IDLE_TIMEOUT, reason="Idle timeout")
    except WebSocketDisconnect:
        logger.info(f"v1 WS disconnected: user={user_id} session={session.session_id}")
    except Exception as exc:
        logger.error(f"v1 WS error: user={user_id} | {exc}")
        try:
            await websocket.send_json({
                "type": "error",
                "code": "INTERNAL_ERROR",
                "message": str(exc),
            })
        except Exception as send_exc:
            logger.debug("Failed to send v1 WS error payload: %s", send_exc)
    finally:
        session.close()
        with _state_lock:
            _active_ws_sessions = max(0, _active_ws_sessions - 1)
            metrics.set_gauge("vsl_active_ws_sessions", float(_active_ws_sessions))
        logger.info(f"v1 WS session ended: user={user_id} session={session.session_id}")
