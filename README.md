# SignConnect — Real-Time Vietnamese Sign Language Recognition & Video Calling Platform

**SignConnect** is a full-stack AI communication platform for real-time **Vietnamese Sign Language (VSL)** recognition, translation, and video calling. It combines a **Next.js** web application (WebRTC video calls, Socket.IO signaling, Deepgram Speech-to-Text) with a **FastAPI + WebSocket** AI server powered by **PyTorch (BiLSTM + Attention)**, **MediaPipe Holistic**, **Rust FFI (`rust_core`)**, and an **LLM gloss-to-sentence** post-processor.

---

## 🎥 Demo

- **YouTube Demo:** https://www.youtube.com/watch?v=D0aOYq8ERb0

---

## 🏗 System Architecture (High-Level)

```mermaid
flowchart TB
    subgraph Client["Frontend — Next.js 16 + React 19 (Port 3000)"]
        UI["Video Call UI & Camera\n(WebRTC + SimplePeer)"]
        Hooks["useVSLFrames / useHolisticCamera\nuseDeepgramSTT"]
        NextAPI["Next.js API Routes\n(Clerk Auth, Prisma ORM, Deepgram Token)"]
        Signaling["Socket.IO Signaling Server\n(src/server.ts)"]
    end

    subgraph Backend["AI Backend — FastAPI + Uvicorn (Port 8080)"]
        direction TB
        MW["Middleware Layer\nCORS + RequestMetricsMiddleware"]
        HTTP["REST Routers\n/api/v1/* & /api/enrollment/*"]
        WS["WebSocket Routers\n/ws/v1/vsl/stream, /ws/vsl, /ws/enrollment/*"]
        Obs["Observability\nJSON Logs + /metrics (Prometheus)"]
    end

    subgraph AIEngine["AI Processing & Acceleration Core"]
        direction TB
        MP["MediaPipe Holistic\n(Pose + Left/Right Hand Landmarks)"]
        Rust["Rust Core FFI (libvsl_core_rs.so)\nMotionSegmenter + Preprocess\n(with Pure-Python Fallback)"]
        Model["PyTorch VSLBiLSTM + Attention\n(60-frame window, Softmax + PredictionFilter)"]
        LLM["LLM Post-Processor\n(/api/v1/vsl/gloss-to-sentence)\nOpenAI-compatible + Rule Fallback"]
    end

    subgraph Infra["Data, State & Monitoring"]
        PG[("PostgreSQL\nUsers, Messages, Calls")]
        RD[("Redis\nJob Store & STT Quotas\n(In-Memory Fallback)")]
        Disk[("Local Storage / Checkpoints\n.pth Models & User Profiles")]
        Prom["Prometheus + Alerting\n(server/monitoring/alerts.yml)"]
    end

    UI -->|Video / Audio P2P| UI
    UI -->|Signaling| Signaling
    NextAPI --> PG
    Hooks -->|WS Binary Frames / Landmarks| WS
    Hooks -->|REST Jobs / Vocab / Gloss| HTTP
    MW --> HTTP
    MW --> WS
    WS -->|asyncio.to_thread| MP
    MP --> Rust
    Rust --> Model
    Model -->|Predicted Glosses| LLM
    HTTP --> LLM
    HTTP <--> RD
    WS <--> Disk
    Obs -->|Scrape GET /metrics| Prom
```

---

## 🔄 Detailed Runtime Flows

### 1. Real-Time Sign Recognition & Segmentation Flow (`/ws/v1/vsl/stream`)

```mermaid
flowchart LR
    Start(["Client Connects\nWS /ws/v1/vsl/stream"]) --> Auth{"First-Frame Auth\nClerk JWT Valid?"}
    Auth -- No --> Close4001["Close 4001\nUnauthorized"]
    Auth -- Yes --> Init["Create Isolated VSLSession\n+ Load Read-Only ModelBundle"]
    Init --> Recv["Receive Binary Payload\n(JPEG Frame or v1_201/v1_226 Landmarks)"]
    Recv --> Extract["Extract / Unmirror Landmarks\n(201-dim or 226-dim)"]
    Extract --> Seg{"Rust MotionSegmenter\nMotion > 0.65?"}
    Seg -- "Idle" --> Recv
    Seg -- "Signing Active" --> Buffer["Append to Active Window\n(Pre-roll: 5 frames)"]
    Buffer --> StopCond{"Motion < 0.25 for 0.45s\nOR Duration >= 8.0s?"}
    StopCond -- No --> Recv
    StopCond -- Yes --> MinFrames{"Frames >= 8?"}
    MinFrames -- No --> Reset["Discard Blip & Reset"] --> Recv
    MinFrames -- Yes --> Prep["preprocess_window()\nRepair -> Normalize -> Smooth -> Interpolate 60 frames"]
    Prep --> Infer["PyTorch VSLBiLSTM\nSoftmax + Margin Check"]
    Infer --> Filter{"PredictionFilter\nNot Background & Vote >= 1\n& Cooldown 0.5s?"}
    Filter -- No --> Recv
    Filter -- Yes --> Emit(["Emit JSON Prediction\n{word, gloss, confidence, latency_ms}"]) --> Recv
```

### 2. User Calibration & Personalization Flow (`/ws/enrollment/*`)

```mermaid
sequenceDiagram
    autonumber
    actor User as Signer (Client)
    participant FE as Next.js Modal
    participant WS as Enrollment WS (/ws/enrollment/*)
    participant Mgr as UserEnrollmentManager
    participant Store as Profile & Model Disk

    User->>FE: Start Calibration
    FE->>WS: Connect + Auth (Header / First-Frame / Query)
    WS-->>FE: {type: "ready", target_frames: 60}
    loop Stream Pose Landmarks
        FE->>WS: {p: [33 pose points]}
        WS->>WS: Measure shoulder width (idx 11-12)
    end
    WS->>Mgr: Save shoulder_width_mean & std
    Mgr->>Store: Write <user_id>.json
    WS-->>FE: {type: "done"} & Close(1000)

    User->>FE: Start Fine-Tuning (Sample Collection)
    FE->>WS: Connect /ws/enrollment/finetune
    loop For Each Target Word (3 attempts)
        WS-->>FE: {type: "instruction", word, video_url}
        FE->>WS: {type: "start"} + Stream {p, l, r, t}
        WS->>WS: Validate hand visibility (>= 10 valid frames)
        alt Poor Quality
            WS-->>FE: {type: "retry", reason}
        else Accepted
            WS-->>FE: {type: "next", accepted: true}
        end
    end
    WS-->>FE: {type: "finetuning"}
    WS->>Mgr: Fine-tune personalized classifier head
    Mgr->>Store: Save personalized .pth & update profile
    WS-->>FE: {type: "done", words_trained} & Close(1000)
```

### 3. Async Video Translation & Observability Flow

```mermaid
flowchart LR
    Upload["POST /api/v1/vsl/translate-video\n(MP4/MOV <= 50MB)"] --> Validate{"Valid Auth &\nFile Size <= 50MB?"}
    Validate -- No --> Err["400 / 401 / 413"]
    Validate -- Yes --> Queue["Create job_id\nPersist to StateStore (Redis / Memory)"]
    Queue --> Resp202["Return 202 Accepted\n{job_id, status: queued}"]
    Queue -.->|asyncio.to_thread| Worker["Background Worker\nRun VSLSession on Video Frames"]
    Worker --> Polish{"use_llm_polish\n== true?"}
    Polish -- Yes --> LLMCall["glosses_to_sentence()\nOpenAI API or Rule Fallback"]
    Polish -- No --> SaveDone["Update StateStore\nstatus = completed, TTL = 3600s"]
    LLMCall --> SaveDone
    ClientPoll["GET /api/v1/vsl/jobs/{job_id}"] --> StateRead["Read StateStore\nVerify user_id Ownership"]
    StateRead --> Resp200["Return Transcript, Segments & Polished Text"]

    Req["All HTTP / WS Requests"] --> Metrics["RequestMetricsMiddleware\nLatency Histograms & Counters"]
    Metrics --> Scrape["GET /metrics\n(Prometheus Format)"]
    Scrape --> Alerts["Alert Rules (alerts.yml)\n5xx > 5% | p95 > 150ms | Down"]
```

---

## 🧰 Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Computer Vision & ML** | PyTorch (`VSLBiLSTM` + Attention), MediaPipe Holistic, OpenCV, scikit-learn |
| **LLM Post-Processing** | OpenAI-compatible Chat Completions API (`gloss_to_sentence.py`) with rule-based fallback |
| **Performance Core** | Rust (`server/rust_core` via C ABI + `ctypes`) for landmark preprocessing & motion segmentation |
| **Backend & Realtime** | Python 3.12, FastAPI, Uvicorn, WebSockets, SQLAlchemy, Alembic |
| **Frontend** | Next.js 16, React 19, TypeScript, Tailwind CSS, Socket.IO, SimplePeer, Clerk, Prisma |
| **Data & Caching** | PostgreSQL, Redis (`StateStore` with in-memory fallback) |
| **DevOps & Observability** | Docker, Docker Compose, GitHub Actions (ESLint, Prettier, Ruff, Python & Rust tests), Prometheus `/metrics`, `alerts.yml` |

---

## 📊 Model & Evaluation Metrics

- **Architecture (`server/app/pipelines/train_v3.py`):** 3-layer Bidirectional LSTM (`hidden_dim=256`, `attention_dim=128`) over 60-frame normalized landmark windows (`201` or `226` dims) with `LabelSmoothingCrossEntropy` and an explicit `background` class to reject non-sign motion.
- **Regional Benchmark (`server/app/models/train_log_bac.json`):** `bac` model trained across **3,271 classes** (36,151 train / 9,839 val / 6,602 test samples, video-ID-grouped split) — **98.55% test accuracy**, **0.993 macro-F1** at epoch 38. *(Note: `nam` and `trung` checkpoints are currently baseline 1-epoch placeholders; the frontend pins `bac` until regional retraining is completed.)*
- **Held-Out Clip Evaluation (`server/result_bac.json`, 100 clips):** **93.0% Top-1 Accuracy** (93/100) and **99.0% Top-5 Accuracy** (99/100).

---

## 📁 Project Structure

```text
.
├── src/                        # Next.js 16 frontend, API routes, Socket.IO server & hooks
├── prisma/                     # Prisma schema & PostgreSQL migrations
├── docs/revival/               # Architecture & data collection specifications
├── server/
│   ├── app/
│   │   ├── main.py             # FastAPI entrypoint, CORS, RequestMetricsMiddleware, /metrics
│   │   ├── observability.py    # JSON logger & Prometheus-compatible metrics registry
│   │   ├── routers/            # vsl_v1.py, vsl_ws.py, enrollment.py, enrollment_ws.py
│   │   ├── pipelines/          # inference.py, preprocess.py, rust_bridge.py, train_v3.py, user_enrollment.py
│   │   ├── services/           # gloss_to_sentence.py, state_store.py, ai_inference.py
│   │   └── utils/              # auth_helpers.py, path_safety.py, send_message.py
│   ├── rust_core/              # Rust crate (libvsl_core_rs.so) for FFI preprocessing & segmentation
│   ├── monitoring/alerts.yml   # Prometheus alerting rules
│   ├── tests/unit/             # Python unit tests (segmentation, v1 server, security, state store)
│   ├── Dockerfile              # Multi-stage build (Rust builder -> Python 3.12 runtime)
│   └── docker-compose.yml      # PostgreSQL + Redis for local development
└── .github/workflows/          # CI pipelines (code-quality.yml + backend-ci.yml)
```

---

## 🚀 Getting Started

### Prerequisites
- **Node.js** >= 18 & **pnpm**
- **Python 3.12**
- **PostgreSQL** & **Redis** (or **Docker & Docker Compose**)
- **Rust toolchain** *(optional, only if rebuilding `server/rust_core` locally; pre-built or Python fallback works out of the box)*

### 1. Start Infrastructure (PostgreSQL & Redis)
```bash
cd server
docker compose up -d
```

### 2. Setup & Run the AI Backend
```bash
cd server
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Create `server/.env`:
```env
DATABASE_URL="postgresql+asyncpg://postgres:<DB_PASSWORD>@localhost:5432/signconnect"
JWT_SECRET_KEY="<JWT_SECRET_KEY>"
CLERK_SECRET_KEY="<CLERK_SECRET_KEY>"
REDIS_URL="redis://localhost:6388/0"
ALLOWED_ORIGINS="http://localhost:3000,http://127.0.0.1:3000"
LOG_FORMAT="json"
# Optional LLM post-processing (falls back to rule-based formatting if unset)
LLM_API_KEY=""
LLM_BASE_URL="https://api.openai.com/v1"
LLM_MODEL="gpt-4o-mini"
```

Start the FastAPI server:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### 3. Setup & Run the Frontend (Next.js)
```bash
pnpm install
cp .env.example .env
# Fill in POSTGRES_URI, REDIS_URL, Clerk keys, DEEPGRAM_KEY, and NEXT_PUBLIC_VSL_AI_WS=ws://localhost:8080
pnpm run prisma:generate
pnpm dev
```
Open [http://localhost:3000](http://localhost:3000).

---

## 🧪 Running Tests & Quality Checks

```bash
# Backend dependency-light unit tests
cd server && python3 -m unittest \
  tests/unit/test_observability_and_llm.py \
  tests/unit/test_security_and_path_safety.py \
  tests/unit/test_state_store.py -v

# Rust core unit tests
cd server/rust_core && cargo test

# Frontend checks
pnpm run lint && pnpm run format:check
```

👉 **For detailed backend API, WebSocket, and AI pipeline documentation, see [server/Readme.md](./server/Readme.md).**
