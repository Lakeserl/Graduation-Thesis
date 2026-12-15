# SignConnect AI Backend (`server/`)

The backend service for **SignConnect** exposes a **FastAPI** HTTP API and **WebSocket** streaming endpoints for real-time Vietnamese Sign Language (VSL) recognition, user body calibration & fine-tuning enrollment, async video translation, LLM gloss-to-sentence post-processing, and Prometheus observability.

---

## 🏗 Backend Architecture

```mermaid
flowchart TB
    Client["Web / Mobile Clients"] -->|"HTTP & WS :8080"| App["FastAPI App (app/main.py)"]

    subgraph Middleware["Cross-Cutting Middleware"]
        CORS["CORSMiddleware\n(ALLOWED_ORIGINS)"]
        MetricsMW["RequestMetricsMiddleware\n(Latency & Status Counters)"]
    end

    subgraph Routers["API & WebSocket Routers"]
        V1["vsl_v1.py\n/ws/v1/vsl/stream\n/api/v1/vsl/*, /api/v1/stt/token\n/api/v1/vocab, /api/v1/account"]
        LegacyWS["vsl_ws.py\n/ws/vsl, /ws/vsl/landmarks\n/api/enrollment/status/{id}"]
        EnrollHTTP["enrollment.py\n/api/enrollment/*"]
        EnrollWS["enrollment_ws.py\n/ws/enrollment/calibrate|finetune"]
    end

    subgraph Core["Pipelines & Services"]
        Inf["inference.py\nModelRegistry + VSLSession\n(BiLSTM + Attention)"]
        Rust["rust_bridge.py -> rust_core\n(MotionSegmenter + Preprocess)"]
        Enroll["user_enrollment.py\n(Calibrator & Fine-tuner)"]
        LLM["gloss_to_sentence.py\n(LLM API + Rule Fallback)"]
        Store["state_store.py\n(Redis + In-Memory Fallback)"]
        Safety["utils/path_safety.py\n& utils/auth_helpers.py"]
    end

    App --> Middleware
    Middleware --> Routers
    V1 --> Inf
    V1 --> LLM
    V1 --> Store
    LegacyWS --> Inf
    EnrollHTTP --> Enroll
    EnrollWS --> Enroll
    Inf --> Rust
    EnrollHTTP --> Safety
    EnrollWS --> Safety
    Enroll --> Safety
```

---

## 🔌 Key Endpoints

### Canonical v1 Endpoints (`app/routers/vsl_v1.py`)
| Method / Protocol | Path | Description |
| :--- | :--- | :--- |
| `WS` | `/ws/v1/vsl/stream` | Real-time binary landmark (`v1_201`/`v1_226`) or JPEG frame streaming with first-frame Clerk JWT auth, rate limiting (`60 fps`), and `VSLSession` inference |
| `POST` | `/api/v1/vsl/gloss-to-sentence` | Converts a sequence of VSL gloss tokens into natural Vietnamese using an OpenAI-compatible LLM (with deterministic rule-based fallback) |
| `POST` | `/api/v1/vsl/translate-video` | Async MP4/MOV upload (`<= 50MB`) queued to `StateStore` and processed via `VSLSession` |
| `GET` | `/api/v1/vsl/jobs/{job_id}` | Polls async video translation job status, segments, transcript, and optional polished text |
| `GET` | `/api/v1/vocab` | Returns the canonical vocabulary catalog (`data/vocab_100.json`) |
| `POST` | `/api/v1/stt/token` | Mints a temporary Deepgram STT token with monthly per-user quota tracking |
| `DELETE` | `/api/v1/account` | Purges user enrollment profiles, samples, and personalized models |
| `GET` | `/api/v1/health` | Detailed runtime health (version, `rust_core_enabled`, active WS sessions, queued jobs) |
| `GET` | `/api/v1/models/status` | Loaded `ModelRegistry` status per region |

### Enrollment & Observability Endpoints
| Method / Protocol | Path | Description |
| :--- | :--- | :--- |
| `WS` | `/ws/enrollment/calibrate` | Streams pose landmarks (`60 frames`) to measure and store `shoulder_width_mean` |
| `WS` | `/ws/enrollment/finetune` | Guided word-by-word landmark collection and personalized head fine-tuning |
| `POST` | `/api/enrollment/calibrate` | REST video upload (`<= 50MB`) body calibration |
| `POST` | `/api/enrollment/samples/submit` | Saves validated sign landmark samples under path-safe user storage |
| `POST` | `/api/enrollment/finetune` | Triggers fine-tuning from collected landmark samples |
| `GET` | `/health` | Basic health check (`status`, `version`, `rust_core_enabled`) |
| `GET` | `/metrics` | Prometheus text exposition metrics (`http_requests_total`, `http_request_duration_ms`, `vsl_inference_latency_ms`, `vsl_active_ws_sessions`, `vsl_gloss_to_sentence_total`) |

---

## ⚙️ AI Preprocessing & Segmentation Pipeline

```mermaid
flowchart LR
    Raw["Raw Frame Landmarks\n(v1_201 or v1_226)"] --> Unmirror["Optional Unmirror\n(swap L/R hands & shoulders)"]
    Unmirror --> RustOrPy{"libvsl_core_rs.so\nAvailable?"}
    RustOrPy -- Yes --> RustSeg["Rust MotionSegmenter\n& Fused Preprocess (C ABI)"]
    RustOrPy -- No --> PySeg["Python Fallback Segmenter\n& Preprocess"]
    RustSeg --> Window["60-Frame Normalized Window\n(Shoulder-centered & scaled)"]
    PySeg --> Window
    Window --> BiLSTM["PyTorch VSLBiLSTM\n(3-layer BiLSTM + Attention)"]
    BiLSTM --> Filter["PredictionFilter\n(Reject background, vote=3/1, cooldown=0.5s)"]
```

- **Rust FFI (`server/rust_core/`):** Exposes panic-safe `extern "C"` functions (`ffi.rs`) over `preprocess.rs` and `segmenter.rs` for zero-GIL execution via `ctypes` (`app/pipelines/rust_bridge.py`).
- **PyTorch Model (`app/pipelines/train_v3.py`, `inference.py`):** Sequence classifier (`VSLBiLSTM`) trained with `LabelSmoothingCrossEntropy` and an explicit `background` class.

---

## 📁 Directory Layout

```text
server/
├── app/
│   ├── main.py                      # FastAPI entrypoint, CORS, middleware, /health, /metrics
│   ├── observability.py             # JsonLogFormatter, MetricsRegistry, RequestMetricsMiddleware
│   ├── config/                      # Settings, DB/Redis config, constants
│   ├── data/                        # Data collectors (download_data.py, upload_hugging_face.py)
│   ├── models/                      # Regional .pth checkpoints & training logs
│   ├── pipelines/
│   │   ├── data_processer.py        # MediaPipe extraction, augmentation, video-ID split
│   │   ├── train_v3.py              # VSLBiLSTM training & evaluation
│   │   ├── inference.py             # ModelRegistry, VSLSession, PredictionFilter
│   │   ├── preprocess.py            # Feature schemas & unified preprocessing API
│   │   ├── rust_bridge.py           # ctypes bindings to libvsl_core_rs.so + Python fallback
│   │   └── user_enrollment.py       # BodyCalibrator, SampleCollector, UserEnrollmentManager
│   ├── routers/                     # vsl_v1.py, vsl_ws.py, enrollment.py, enrollment_ws.py
│   ├── services/                    # gloss_to_sentence.py, state_store.py, ai_inference.py
│   └── utils/                       # auth_helpers.py, path_safety.py, send_message.py
├── monitoring/alerts.yml            # Prometheus alert rules (5xx rate, p95 latency, service down)
├── rust_core/                       # Rust crate (Cargo.toml, src/*.rs)
├── tests/unit/                      # Unit test suites
├── Dockerfile                       # Multi-stage Rust + Python 3.12 container (UVICORN_WORKERS=1 default)
├── docker-compose.yml               # Local PostgreSQL & Redis
├── requirements.txt                 # Python dependencies
└── start.sh                         # Container entrypoint
```

---

## 🚀 Running Locally & with Docker

### Local Development
```bash
cd server
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# Start Postgres & Redis
docker compose up -d

# Run FastAPI server
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### Build Rust Core (Optional)
```bash
cd server/rust_core
cargo build --release
cargo test
```

### Docker Container
```bash
cd server
docker build -t signconnect-backend .
docker run --env-file .env -p 8080:8080 signconnect-backend
```
> **Note on Scaling:** The Docker image defaults to `UVICORN_WORKERS=1` for predictable in-memory WebSocket session tracking. Configure `REDIS_URL` so `StateStore` shares async video jobs and STT quotas across workers when scaling horizontally.
