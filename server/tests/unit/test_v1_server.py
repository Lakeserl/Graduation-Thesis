"""
Comprehensive Unit & Integration Tests for Revived SignConnect Server
=====================================================================
Tests:
1. Rust vs NumPy preprocessing parity (`< 1e-5`) for `v1_201` and `v1_226`,
   visibility preservation, gap repair, linear interpolation to 60 frames,
   and `is_rust_available() == True`.
2. Anatomical `unmirror_frame` correctness (`x -> 1 - x` on present joints,
   missing stays 0, full upper-body pose pair swap + left/right hand swap).
3. `VSLSession` concurrency isolation (2 concurrent sessions sharing one
   read-only `ModelBundle` in parallel threads never corrupt each other's
   segmenter/filter state; `push_landmark` & `push_frame` both return
   structured `PredictionResult` with `top_k` and `is_signing`).
4. `FineTuneDataset` & `_landmarks_seq_to_numpy_sequence` shape consistency
   (unified `(60, 201)` matches default checkpoint, dynamic checkpoint
   `target_frames` validation, rejects mismatched shapes).
5. Canonical v1 API & WebSocket endpoints (`GET /api/v1/health`,
   `GET /api/v1/models/status`, `GET /api/v1/vocab`, `POST /api/v1/stt/token`
   quota enforcement 402/429 & 503, `POST /api/v1/vsl/translate-video` +
   `GET /api/v1/vsl/jobs/{job_id}`, `DELETE /api/v1/account`, and
   `WS /ws/v1/vsl/stream` close codes `4001`/`4002`/`4003`/`4008`, `ping`/`pong`,
   and live `frame` -> `prediction`). Works both with real FastAPI `TestClient`
   and in lightweight stdlib+NumPy environments without FastAPI installed.

Run standalone:
  python3 server/tests/unit/test_v1_server.py
Or with pytest:
  pytest server/tests/unit/test_v1_server.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

_SERVER_ROOT = Path(__file__).resolve().parents[2]
if str(_SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVER_ROOT))

# ── Provide lightweight FastAPI shim ONLY if FastAPI isn't installed locally ──
_HAS_REAL_FASTAPI = False
try:
    import fastapi  # noqa: F401
    _HAS_REAL_FASTAPI = True
except ImportError:
    _fa = types.ModuleType("fastapi")
    _fa_resp = types.ModuleType("fastapi.responses")
    _fa_mw = types.ModuleType("fastapi.middleware")
    _fa_cors = types.ModuleType("fastapi.middleware.cors")

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: Any = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    class WebSocketDisconnect(Exception):
        pass

    class JSONResponse:
        def __init__(self, content: Any, status_code: int = 200):
            self.content = content
            self.status_code = status_code

    class APIRouter:
        def __init__(self, *args, **kwargs):
            self.routes = []

        def _dec(self, *args, **kwargs):
            return lambda fn: fn

        get = post = delete = put = websocket = on_event = _dec

    class FastAPI(APIRouter):
        def add_middleware(self, *args, **kwargs):
            pass

        def include_router(self, *args, **kwargs):
            pass

    class UploadFile:
        def __init__(self, filename: str, data: bytes, content_type: str = "video/mp4"):
            self.filename = filename
            self.content_type = content_type
            self._data = data
            self._offset = 0

        async def read(self, size: int = -1) -> bytes:
            if self._offset >= len(self._data):
                return b""
            if size < 0:
                chunk = self._data[self._offset :]
                self._offset = len(self._data)
                return chunk
            chunk = self._data[self._offset : self._offset + size]
            self._offset += len(chunk)
            return chunk

    def _param(default=None, *args, **kwargs):
        return default

    _fa.APIRouter = APIRouter
    _fa.FastAPI = FastAPI
    _fa.HTTPException = HTTPException
    _fa.WebSocket = object
    _fa.WebSocketDisconnect = WebSocketDisconnect
    _fa.UploadFile = UploadFile
    _fa.File = _param
    _fa.Form = _param
    _fa.Header = _param
    _fa.Query = _param
    _fa_resp.JSONResponse = JSONResponse
    _fa_cors.CORSMiddleware = object

    sys.modules["fastapi"] = _fa
    sys.modules["fastapi.responses"] = _fa_resp
    sys.modules["fastapi.middleware"] = _fa_mw
    sys.modules["fastapi.middleware.cors"] = _fa_cors

from app.pipelines.preprocess import (  # noqa: E402
    FEATURE_SCHEMA_V1_201,
    FEATURE_SCHEMA_V1_226,
    INTERP_KIND,
    LANDMARKS_DIM_201,
    LANDMARKS_DIM_226,
    TARGET_FPS,
    TARGET_FRAMES,
    MotionSegmenter,
    is_rust_available,
    normalize_landmarks,
    parse_v1_landmark_payload,
    preprocess_window,
    unmirror_frame,
    v1_226_to_v1_201,
)
from app.pipelines.inference import (  # noqa: E402
    InferenceConfig,
    ModelBundle,
    ModelRegistry,
    VSLSession,
    get_model_registry,
)
from app.pipelines.user_enrollment import (  # noqa: E402
    EnrollmentConfig,
    FineTuneDataset,
    UserEnrollmentManager,
    UserProfile,
    resolve_checkpoint_target_frames,
)
from app.routers import enrollment as enrollment_router  # noqa: E402
from app.routers import vsl_v1  # noqa: E402


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _make_sign_stream(
    dim: int = LANDMARKS_DIM_226,
    *,
    sw: float = 0.22,
    fps: float = 15.0,
    x_offset: float = 0.0,
    hand_val: float = 0.55,
):
    """Return list of `(frame, ts_s)` representing idle -> sign -> idle."""
    dt = 1.0 / fps
    frames = []
    t = 0.0

    def _mk(wx: float) -> np.ndarray:
        if dim == LANDMARKS_DIM_226:
            pose = np.zeros((25, 4), dtype=np.float32)
            pose[11] = [0.5 - sw / 2, 0.3, 0.0, 0.95]
            pose[12] = [0.5 + sw / 2, 0.3, 0.0, 0.96]
            pose[15] = [wx, 0.5, 0.0, 0.91]
            pose[16] = [wx, 0.5, 0.0, 0.90]
            hands = np.full((42, 3), hand_val, dtype=np.float32)
            return np.concatenate([pose.reshape(-1), hands.reshape(-1)])
        f = np.zeros((67, 3), dtype=np.float32)
        f[11] = [0.5 - sw / 2, 0.3, 0.0]
        f[12] = [0.5 + sw / 2, 0.3, 0.0]
        f[15] = [wx, 0.5, 0.0]
        f[16] = [wx, 0.5, 0.0]
        f[25:67] = hand_val
        return f.flatten()

    # 4 idle frames
    for _ in range(4):
        frames.append((_mk(0.35 + x_offset), t))
        t += dt
    # 12 active moving frames
    wx = 0.35 + x_offset
    for _ in range(12):
        wx += 0.03
        frames.append((_mk(wx), t))
        t += dt
    # 14 idle frames to trigger idle_timeout_s
    for _ in range(14):
        frames.append((_mk(wx), t))
        t += dt
    return frames


def _make_mock_bundle(region: str = "all") -> ModelBundle:
    """Deterministic read-only ModelBundle that predicts based on hand mean."""
    label_map = {"xin chào": 0, "cảm ơn": 1, "background": 2}
    id_to_word = {v: k for k, v in label_map.items()}

    def _predict_fn(window: np.ndarray, top_k: int):
        # Differentiate class 0 vs class 1 purely from normalized hand signal
        hand_mean = float(window[:, 75:].mean())
        if hand_mean >= 0.0:
            cid, other = 0, 1
        else:
            cid, other = 1, 0
        candidates = [
            {"word": id_to_word[cid], "gloss": "GLOSS_" + str(cid), "class_id": cid, "confidence": 0.92},
            {"word": id_to_word[other], "gloss": "GLOSS_" + str(other), "class_id": other, "confidence": 0.06},
            {"word": "background", "gloss": "BACKGROUND", "class_id": 2, "confidence": 0.02},
        ]
        return cid, 0.92, 0.86, candidates[:top_k]

    return ModelBundle(
        region=region,
        model=object(),
        label_map=label_map,
        bg_class_id=2,
        target_frames=60,
        input_dim=201,
        model_version="v1.0.0-test",
        predict_fn=_predict_fn,
    )


# ══════════════════════════════════════════════════════════════════════════════
# 1. Unified Preprocessing & Rust vs NumPy Parity Tests
# ══════════════════════════════════════════════════════════════════════════════

def test_rust_core_loaded_and_unified_constants():
    assert TARGET_FRAMES == 60
    assert TARGET_FPS == 15
    assert INTERP_KIND == "linear"
    assert is_rust_available() is True, "Compiled libvsl_core_rs.so must be loaded"


def test_rust_vs_numpy_preprocess_parity_201_and_226():
    rng = np.random.default_rng(42)
    for dim in (LANDMARKS_DIM_201, LANDMARKS_DIM_226):
        seq = rng.uniform(0.1, 0.9, size=(23, dim)).astype(np.float32)
        # Inject realistic shoulders & a 2-frame hand dropout gap
        stride = 4 if dim == LANDMARKS_DIM_226 else 3
        seq[:, 11 * stride : 11 * stride + 3] = [0.4, 0.3, 0.0]
        seq[:, 12 * stride : 12 * stride + 3] = [0.6, 0.3, 0.0]
        if stride == 4:
            for p in range(25):
                seq[:, p * 4 + 3] = 0.87
        pose_dims = 25 * stride
        seq[5:7, pose_dims : pose_dims + 6] = 0.0  # short missing hand gap

        out_rs = preprocess_window(seq, target_frames=60, use_rust=True)
        out_np = preprocess_window(seq, target_frames=60, use_rust=False)

        assert out_rs.shape == (60, dim)
        assert out_np.shape == (60, dim)
        max_diff = float(np.max(np.abs(out_rs - out_np)))
        assert max_diff < 1e-5, f"dim={dim}: Rust vs NumPy max_diff={max_diff} >= 1e-5"

        if stride == 4:
            # Verify pose visibility channel is preserved untouched in [0, 1]
            vis = out_rs[:, 3 : 25 * 4 : 4]
            assert np.allclose(vis, 0.87, atol=1e-5), "Visibility channel was altered!"


def test_unmirror_frame_anatomical_correctness():
    frame = np.zeros(LANDMARKS_DIM_226, dtype=np.float32)
    pose = frame[:100].reshape(25, 4)
    pose[11] = [0.3, 0.25, -0.1, 0.95]  # left shoulder
    pose[12] = [0.7, 0.26, -0.2, 0.91]  # right shoulder
    pose[15] = [0.2, 0.55, 0.0, 0.88]   # left wrist
    # index 16 (right wrist) stays missing (0,0,0,0)
    frame[:100] = pose.reshape(-1)
    # Left hand present, right hand missing
    lh = np.full((21, 3), [0.25, 0.5, -0.05], dtype=np.float32)
    frame[100:163] = lh.reshape(-1)

    unmirrored = unmirror_frame(frame, pose_stride=4)
    u_pose = unmirrored[:100].reshape(25, 4)
    u_lh = unmirrored[100:163].reshape(21, 3)
    u_rh = unmirrored[163:226].reshape(21, 3)

    # Old left shoulder (0.3) flipped -> 0.7 and moved to right shoulder (12)
    assert np.allclose(u_pose[12], [0.7, 0.25, -0.1, 0.95], atol=1e-5)
    # Old right shoulder (0.7) flipped -> 0.3 and moved to left shoulder (11)
    assert np.allclose(u_pose[11], [0.3, 0.26, -0.2, 0.91], atol=1e-5)
    # Old missing right wrist stays (0,0,0) at new left wrist (15)
    assert np.allclose(u_pose[15, :3], [0.0, 0.0, 0.0], atol=1e-6)
    # Old left wrist (0.2) flipped -> 0.8 and moved to right wrist (16)
    assert np.allclose(u_pose[16], [0.8, 0.55, 0.0, 0.88], atol=1e-5)
    # Old left hand flipped -> 0.75 and swapped to right hand; new left hand stays 0
    assert np.allclose(u_lh, 0.0, atol=1e-6)
    assert np.allclose(u_rh[:, 0], 0.75, atol=1e-5)


# ══════════════════════════════════════════════════════════════════════════════
# 2. VSLSession Concurrency Isolation & API Tests
# ══════════════════════════════════════════════════════════════════════════════

def test_vsl_session_concurrency_isolation():
    """
    Two concurrent VSLSessions sharing one read-only ModelBundle must NEVER
    corrupt each other's segmentation buffers, filters, or reset state.
    """
    bundle = _make_mock_bundle(region="all")
    sess_a = VSLSession(
        bundle=bundle,
        config=InferenceConfig(region="all", confidence_threshold=0.65, margin_threshold=0.20),
        feature_schema=FEATURE_SCHEMA_V1_226,
    )
    sess_b = VSLSession(
        bundle=bundle,
        config=InferenceConfig(region="all", confidence_threshold=0.65, margin_threshold=0.20),
        feature_schema=FEATURE_SCHEMA_V1_226,
    )

    stream_a = _make_sign_stream(LANDMARKS_DIM_226, hand_val=0.85)  # positive normalized -> class 0
    stream_b = _make_sign_stream(LANDMARKS_DIM_226, hand_val=0.05)  # negative normalized -> class 1

    # Verify mid-sign reset on B does NOT disturb A
    for frame, ts in stream_a[:10]:
        sess_a.push_landmark(frame, ts_s=ts)
    assert sess_a.is_signing is True
    sess_b.reset()
    assert sess_a.is_signing is True, "Resetting Session B corrupted Session A!"

    # Now finish A and run B concurrently across threads
    sess_a.reset()
    results: Dict[str, List] = {"a": [], "b": []}
    errors: List[Exception] = []

    def _worker(name: str, sess: VSLSession, stream):
        try:
            for frame, ts in stream:
                res = sess.push_landmark(frame, ts_s=ts)
                if res is not None:
                    results[name].append(res)
        except Exception as exc:
            errors.append(exc)

    ta = threading.Thread(target=_worker, args=("a", sess_a, stream_a))
    tb = threading.Thread(target=_worker, args=("b", sess_b, stream_b))
    ta.start()
    tb.start()
    ta.join()
    tb.join()

    assert not errors, f"Concurrent session errors: {errors}"
    assert len(results["a"]) == 1, f"Session A expected 1 prediction, got {len(results['a'])}"
    assert len(results["b"]) == 1, f"Session B expected 1 prediction, got {len(results['b'])}"
    assert results["a"][0].word == "xin chào"
    assert results["b"][0].word == "cảm ơn"
    assert len(results["a"][0].top_k) == 3
    assert isinstance(results["a"][0].is_signing, bool)
    assert sess_a.extractor is None, "Landmarks-only session must not initialize MediaPipe!"

    sess_a.close()
    sess_b.close()


def test_vsl_session_push_frame_with_mock_extractor():
    bundle = _make_mock_bundle(region="bac")
    stream = _make_sign_stream(LANDMARKS_DIM_201, hand_val=0.85)
    idx = {"i": 0}

    class _MockExtractor:
        def __init__(self):
            self.closed = False

        def extract(self, frame_bgr):
            i = idx["i"]
            idx["i"] += 1
            return stream[i][0]

        def close(self):
            self.closed = True

    extractor_holder = []

    def _factory():
        ex = _MockExtractor()
        extractor_holder.append(ex)
        return ex

    sess = VSLSession(
        bundle=bundle,
        config=InferenceConfig(region="bac"),
        feature_schema=FEATURE_SCHEMA_V1_201,
        extractor_factory=_factory,
    )
    dummy_bgr = np.zeros((16, 16, 3), dtype=np.uint8)
    emitted = []
    for _, ts in stream:
        r = sess.push_frame(dummy_bgr, ts_s=ts)
        if r is not None:
            emitted.append(r)

    assert len(emitted) == 1
    assert emitted[0].word == "xin chào"
    assert len(emitted[0].top_k) == 3
    sess.close()
    assert extractor_holder and extractor_holder[0].closed is True


# ══════════════════════════════════════════════════════════════════════════════
# 3. Enrollment / FineTuneDataset Shape Consistency Tests
# ══════════════════════════════════════════════════════════════════════════════

def test_finetune_dataset_and_enrollment_shape_consistency():
    # Build synthetic landmark dicts (15 frames)
    lm_dicts = []
    for i in range(15):
        pose = [[0.0, 0.0, 0.0] for _ in range(25)]
        pose[11] = [0.4, 0.3, 0.0]
        pose[12] = [0.6, 0.3, 0.0]
        pose[15] = [0.4 + 0.01 * i, 0.5, 0.0]
        pose[16] = [0.6 - 0.01 * i, 0.5, 0.0]
        lh = [[0.4, 0.5, 0.0] for _ in range(21)]
        rh = [[0.6, 0.5, 0.0] for _ in range(21)]
        lm_dicts.append({"p": pose, "l": lh, "r": rh})

    seq_60 = enrollment_router._landmarks_seq_to_numpy_sequence(lm_dicts)
    assert seq_60 is not None and seq_60.shape == (60, 201), f"Got {None if seq_60 is None else seq_60.shape}"

    # Default FineTuneDataset accepts (60, 201) and rejects stale (120, 201)
    stale_120 = np.zeros((120, 201), dtype=np.float32)
    ds = FineTuneDataset(
        word_samples={"chào": [seq_60, stale_120]},
        label_map={"chào": 0, "background": 1},
        bg_class_id=1,
        target_frames=resolve_checkpoint_target_frames({}),
        input_dim=201,
    )
    assert len(ds) == 1, f"Expected 1 valid (60, 201) sample, got {len(ds)}"

    # Dynamic checkpoint config (e.g. target_frames=45) is honored
    seq_45 = enrollment_router._landmarks_seq_to_numpy_sequence(lm_dicts, target_frames=45)
    assert seq_45 is not None and seq_45.shape == (45, 201)
    ds_45 = FineTuneDataset(
        word_samples={"chào": [seq_45, seq_60]},
        label_map={"chào": 0, "background": 1},
        bg_class_id=1,
        target_frames=resolve_checkpoint_target_frames({"target_frames": 45}),
        input_dim=201,
    )
    assert len(ds_45) == 1


# ══════════════════════════════════════════════════════════════════════════════
# 4. Canonical v1 REST & WebSocket Route Tests
# ══════════════════════════════════════════════════════════════════════════════

class _MockWebSocket:
    """In-memory async WebSocket harness for testing `vsl_v1_stream` directly."""

    def __init__(self, headers=None, query_params=None, incoming=None):
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.query_params = dict(query_params or {})
        self._incoming = list(incoming or [])
        self.accepted = False
        self.sent: List[Dict[str, Any]] = []
        self.closed_code: Optional[int] = None
        self.closed_reason: Optional[str] = None

    async def accept(self):
        self.accepted = True

    async def send_json(self, data: Dict[str, Any]):
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed_code = code
        self.closed_reason = reason

    async def receive_text(self) -> str:
        ev = await self.receive()
        if "text" in ev:
            return ev["text"]
        raise RuntimeError("No text frame")

    async def receive(self) -> Dict[str, Any]:
        if not self._incoming:
            return {"type": "websocket.disconnect"}
        item = self._incoming.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, bytes):
            return {"type": "websocket.receive", "bytes": item}
        if isinstance(item, dict):
            return {"type": "websocket.receive", "text": json.dumps(item)}
        return {"type": "websocket.receive", "text": str(item)}


def test_v1_rest_health_vocab_stt_video_and_account_delete():
    vsl_v1.reset_runtime_state_for_tests()

    # 1. Health & Models status
    health = vsl_v1.v1_health()
    assert health["status"] == "ok"
    assert health["rust_core_enabled"] is True
    assert health["target_frames"] == 60
    assert health["fps"] == 15

    mstatus = vsl_v1.v1_models_status()
    assert "models" in mstatus and set(mstatus["models"].keys()) == {"all", "bac", "nam", "trung"}

    # 2. Vocab catalog loads server/data/vocab_100.json
    vocab = vsl_v1.get_vocab(region="all")
    assert vocab["target_frames"] == 60
    assert vocab["fps"] == 15
    assert vocab["feature_schema"] == "v1_226"
    assert vocab["num_signs"] == 100
    assert len(vocab["signs"]) == 100
    assert len(vocab["background_scenarios"]) == 8

    # 3. Mock Clerk JWT verification
    orig_verify = vsl_v1.verify_clerk_jwt
    orig_dg_key = os.environ.get("DEEPGRAM_API_KEY")
    orig_mgr = vsl_v1._enrollment_manager

    def _fake_verify(token: str):
        if token == "valid-free":
            return {"sub": "user_free_1", "plan": "free"}
        if token == "valid-plus":
            return {"sub": "user_plus_1", "plan": "plus"}
        raise vsl_v1.HTTPException(status_code=401, detail="Invalid token")

    vsl_v1.verify_clerk_jwt = _fake_verify
    try:
        # 3a. STT token without DEEPGRAM_API_KEY -> 503 with os_stt fallback
        os.environ.pop("DEEPGRAM_API_KEY", None)
        resp_503 = asyncio.run(
            vsl_v1.create_stt_token(authorization="Bearer valid-free", used_seconds=0.0, ttl_seconds=90)
        )
        assert resp_503.status_code == 503
        assert resp_503.content["fallback"] == "os_stt"

        # 3b. Exhaust Free 15m (900s) quota -> 402 Payment Required
        resp_402 = asyncio.run(
            vsl_v1.create_stt_token(authorization="Bearer valid-free", used_seconds=900.0, ttl_seconds=90)
        )
        assert resp_402.status_code == 402
        assert resp_402.content["code"] == "STT_QUOTA_EXCEEDED"
        assert resp_402.content["quota_remaining_s"] == 0

        # 3c. Exhaust Plus 120m (7200s) quota -> 429 Too Many Requests
        resp_429 = asyncio.run(
            vsl_v1.create_stt_token(authorization="Bearer valid-plus", used_seconds=7200.0, ttl_seconds=90)
        )
        assert resp_429.status_code == 429
        assert resp_429.content["code"] == "STT_QUOTA_EXCEEDED"

        # 4. DELETE /api/v1/account purges local profiles, user models, jobs & quota state
        with tempfile.TemporaryDirectory() as tmpdir:
            p_dir = Path(tmpdir) / "user_profiles"
            m_dir = Path(tmpdir) / "models" / "users"
            mgr = UserEnrollmentManager(
                EnrollmentConfig(
                    base_model_dir=tmpdir,
                    user_model_dir=str(m_dir),
                    user_profile_dir=str(p_dir),
                )
            )
            mgr.save_profile("user_free_1", UserProfile(user_id="user_free_1", region="bac", is_calibrated=True))
            mgr.save_sample("user_free_1", "chào", [{"p": [], "l": [], "r": []}])
            fake_model = m_dir / "vsl_bilstm_bac_user_free_1.pth"
            fake_model.write_bytes(b"fake-weights")
            vsl_v1._enrollment_manager = mgr

            # Seed a video job for user_free_1
            vsl_v1._video_jobs["job_test123"] = vsl_v1.VideoTranslationJob(
                job_id="job_test123", user_id="user_free_1", region="all", status="completed"
            )

            del_res = asyncio.run(vsl_v1.delete_account(authorization="Bearer valid-free"))
            assert del_res["status"] == "deleted"
            assert del_res["user_id"] == "user_free_1"
            assert del_res["purged"]["profiles"] >= 2
            assert del_res["purged"]["models"] == 1
            assert del_res["purged"]["jobs"] == 1
            assert del_res["purged"]["quota_records"] == 1
            assert not (p_dir / "user_free_1.json").exists()
            assert not (p_dir / "user_free_1").exists()
            assert not fake_model.exists()
            assert "job_test123" not in vsl_v1._video_jobs
    finally:
        vsl_v1.verify_clerk_jwt = orig_verify
        vsl_v1._enrollment_manager = orig_mgr
        if orig_dg_key is not None:
            os.environ["DEEPGRAM_API_KEY"] = orig_dg_key


def test_v1_websocket_auth_config_entitlement_ping_and_prediction():
    vsl_v1.reset_runtime_state_for_tests()
    registry = get_model_registry()
    registry.clear()
    registry.register("all", _make_mock_bundle("all"))

    orig_verify = vsl_v1.verify_clerk_jwt

    def _fake_verify(token: str):
        if token == "free-jwt":
            return {"sub": "u_free", "plan": "free"}
        if token == "pro-jwt":
            return {"sub": "u_pro", "plan": "pro_max"}
        raise vsl_v1.HTTPException(status_code=401, detail="Bad token")

    vsl_v1.verify_clerk_jwt = _fake_verify
    try:
        # 1. Reject query param ?token=... with close code 4001
        ws_q = _MockWebSocket(query_params={"token": "free-jwt"})
        asyncio.run(vsl_v1.vsl_v1_stream(ws_q))
        assert ws_q.closed_code == 4001

        # 2. Reject invalid config region with close code 4002
        ws_cfg = _MockWebSocket(
            headers={"Authorization": "Bearer free-jwt"},
            incoming=[{"type": "config", "region": "invalid_region", "mode": "landmarks"}],
        )
        asyncio.run(vsl_v1.vsl_v1_stream(ws_cfg))
        assert ws_cfg.closed_code == 4002

        # 3. Reject JPEG mode on free tier with close code 4003
        ws_ent = _MockWebSocket(
            headers={"Authorization": "Bearer free-jwt"},
            incoming=[{"type": "config", "region": "all", "mode": "jpeg"}],
        )
        asyncio.run(vsl_v1.vsl_v1_stream(ws_ent))
        assert ws_ent.closed_code == 4003

        # 4. Idle timeout -> close code 4008
        ws_idle = _MockWebSocket(
            headers={"Authorization": "Bearer pro-jwt"},
            incoming=[
                {"type": "config", "region": "all", "mode": "landmarks"},
                asyncio.TimeoutError(),
            ],
        )
        asyncio.run(vsl_v1.vsl_v1_stream(ws_idle))
        assert ws_idle.closed_code == 4008

        # 5. First-frame auth + config + ping/pong + streaming sign -> prediction
        stream = _make_sign_stream(LANDMARKS_DIM_226, hand_val=0.85)
        frame_msgs = []
        for arr, ts in stream:
            frame_msgs.append({
                "type": "frame",
                "ts_ms": int(ts * 1000),
                "landmarks": arr.tolist(),
            })

        ws_ok = _MockWebSocket(
            incoming=[
                {"type": "auth", "token": "pro-jwt"},
                {"type": "config", "region": "all", "mode": "landmarks", "fps": 15, "top_k": 3},
                {"type": "ping", "ts_ms": 123456},
                *frame_msgs,
            ]
        )
        asyncio.run(vsl_v1.vsl_v1_stream(ws_ok))
        types_sent = [m["type"] for m in ws_ok.sent]
        assert "status" in types_sent
        assert "pong" in types_sent
        assert any(m.get("type") == "pong" and m.get("ts_ms") == 123456 for m in ws_ok.sent)
        preds = [m for m in ws_ok.sent if m.get("type") == "prediction"]
        assert len(preds) == 1, f"Expected 1 WS prediction, got {preds}"
        assert preds[0]["word"] == "xin chào"
        assert len(preds[0]["top_k"]) == 3

        # 6. Rate limiting (>60 frames/sec) -> close code 4029
        flood_frame = {"type": "frame", "ts_ms": 0, "landmarks": [0.0] * LANDMARKS_DIM_226}
        ws_rl = _MockWebSocket(
            headers={"Authorization": "Bearer pro-jwt"},
            incoming=[
                {"type": "config", "region": "all", "mode": "landmarks"},
                *([flood_frame] * 65),
            ],
        )
        asyncio.run(vsl_v1.vsl_v1_stream(ws_rl))
        assert ws_rl.closed_code == 4029, f"Expected 4029 rate limit, got {ws_rl.closed_code}"
    finally:
        vsl_v1.verify_clerk_jwt = orig_verify
        registry.clear()


def test_v1_translate_video_endpoints_and_limits():
    vsl_v1.reset_runtime_state_for_tests()
    orig_verify = vsl_v1.verify_clerk_jwt
    orig_runner = vsl_v1._run_video_translation_job

    def _fake_verify(token: str):
        if token == "u1":
            return {"sub": "user_1", "plan": "plus"}
        if token == "u2":
            return {"sub": "user_2", "plan": "free"}
        raise vsl_v1.HTTPException(status_code=401, detail="Bad token")

    def _stub_worker(job):
        job.status = "completed"
        job.segments = [{"start_ms": 100, "end_ms": 900, "word": "xin chào", "gloss": "XIN_CHAO", "confidence": 0.91}]
        job.transcript = "xin chào"
        if job.temp_path and os.path.exists(job.temp_path):
            os.unlink(job.temp_path)
            job.temp_path = None

    vsl_v1.verify_clerk_jwt = _fake_verify
    vsl_v1._run_video_translation_job = _stub_worker
    try:
        from fastapi import UploadFile

        async def _scenario():
            # Valid MP4 upload -> 202 Accepted + job_id
            up = UploadFile("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 128, "video/mp4")
            resp = await vsl_v1.translate_video(
                file=up, region="all", use_llm_polish=False, authorization="Bearer u1"
            )
            assert resp.status_code == 202
            job_id = resp.content["job_id"]
            assert resp.content["status"] == "queued"

            # Wait briefly for background task
            await asyncio.sleep(0.05)

            # Owner fetches completed job
            job_data = await vsl_v1.get_video_job(job_id=job_id, authorization="Bearer u1")
            assert job_data["status"] == "completed"
            assert job_data["transcript"] == "xin chào"
            assert len(job_data["segments"]) == 1

            # Different user gets 403
            got_403 = False
            try:
                await vsl_v1.get_video_job(job_id=job_id, authorization="Bearer u2")
            except vsl_v1.HTTPException as exc:
                got_403 = exc.status_code == 403
            assert got_403, "Non-owner must receive 403 on GET /api/v1/vsl/jobs/{job_id}"

            # Bad extension -> 400
            bad_up = UploadFile("notes.txt", b"hello", "text/plain")
            got_400 = False
            try:
                await vsl_v1.translate_video(
                    file=bad_up, region="all", use_llm_polish=False, authorization="Bearer u1"
                )
            except vsl_v1.HTTPException as exc:
                got_400 = exc.status_code == 400
            assert got_400, "Unsupported video type must return 400"

        asyncio.run(_scenario())
    finally:
        vsl_v1.verify_clerk_jwt = orig_verify
        vsl_v1._run_video_translation_job = orig_runner
        vsl_v1.reset_runtime_state_for_tests()


def test_legacy_vsl_ws_eliminated_shared_base_engines_and_main_wiring():
    from app.routers import vsl_ws

    assert not hasattr(vsl_ws, "_base_engines"), (
        "Shared mutable `_base_engines` must be eliminated from vsl_ws.py"
    )
    assert hasattr(vsl_ws, "verify_clerk_token")
    assert hasattr(vsl_ws, "extract_user_id")
    assert hasattr(vsl_ws, "get_enrollment_manager")

    main_src = (_SERVER_ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "vsl_v1" in main_src
    assert "vsl_ws_skeleton" not in main_src, "Broken vsl_ws_skeleton must not be mounted in main.py"
    assert "_base_engines" not in main_src

    start_sh = (_SERVER_ROOT / "start.sh").read_text(encoding="utf-8")
    assert "app.main:app" in start_sh
    assert "--reload" not in start_sh

    dockerfile = (_SERVER_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "rust:1.83-slim" in dockerfile
    assert "python:3.12-slim" in dockerfile
    assert "libvsl_core_rs.so" in dockerfile


def test_vsl_inference_engine_backward_compatible_wrapper():
    from app.pipelines.inference import VSLInferenceEngine

    registry = get_model_registry()
    registry.clear()
    registry.register("bac", _make_mock_bundle("bac"))
    try:
        engine = VSLInferenceEngine(InferenceConfig(region="bac", feature_schema=FEATURE_SCHEMA_V1_201))
        engine.load()
        assert engine.label_map["xin chào"] == 0
        assert engine.cfg.target_frames == 60

        stream = _make_sign_stream(LANDMARKS_DIM_201, hand_val=0.85)
        preds = []
        for lm, ts in stream:
            res = engine.push_landmark(lm, ts_s=ts)
            if res is not None:
                preds.append(res)
        assert len(preds) == 1
        assert preds[0].word == "xin chào"
        assert len(preds[0].top_k) == 3

        top_k = engine.get_top_k(np.ones((60, 201), dtype=np.float32), k=2)
        assert len(top_k) == 2
        engine.reset()
        engine.close()
    finally:
        registry.clear()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"  FAIL  {fn.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"  ERROR {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
