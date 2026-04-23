# SignConnect Backend (Server)

This folder contains the backend server for the **SignConnect** graduation project.

It exposes a **FastAPI** HTTP API (authentication, users, health checks, etc.) and a **WebSocket signaling server** that coordinates real‑time communication and AI‑powered sign/gesture recognition. It also integrates with a Postgres database, Redis, and a separate AI engine for model training and inference.

---

## Architecture Overview

**Main components**

- **FastAPI HTTP API** (`main.py`)
  - Root health endpoint (`/`) and `/health`
  - API routers under `/api/v1` (auth, users, ...)
  - Auto-generated OpenAPI docs at `/docs` and `/redoc`

- **WebSocket Server** (`websocket_main.py`, `app/config/sign_connnect_server.py`)
  - Standalone WebSocket server built on `websockets`
  - Uses opcodes defined in `app/config/constant.py` (auth, rooms, AI streaming, chat, media, etc.)
  - Handles:
    - Session management and rate limiting
    - Room and user lifecycle (join/leave, status)
    - Hooks for AI landmarks / sign detection streaming (via AI engine)

- **Configuration & Infrastructure** (`app/config`)
  - `settings.py` – loads core settings from environment:
    - `DATABASE_URL`
    - `JWT_SECRET_KEY` (also used as API key for WebSocket)
    - `REDIS_PASSWORD`, Redis URL/port, rate limits, Argon2 parameters
  - `db.py` – async SQLAlchemy engine + Redis client helpers
  - `config.py` – AI / WebSocket configuration (model/index paths, thresholds, `HOST`, `PORT`, etc.)
  - `websocket.py` – WebSocket protocol + logging setup
  - `constant.py` – shared enums and opcode definitions

- **AI Engine** (`ai_engine/`)
  - `process_data.py` – preprocessing and dataset handling
  - `train_model.py` – training the sign encoder model
  - `build_faiss.py` – building the FAISS index over embeddings
  - `inference_engine.py` – runtime inference utilities
  - Model and index paths are configured in `app/config/config.py`:
    - `MODEL_PATH = app/data/sign_encoder_best.pth`
    - `INDEX_PATH = app/data/sign_vector_store.index`
    - `METADATA_PATH = app/data/metadata.pkl`

- **Data & Assets** (`data/`)
  - `Dataset/`, `Dataset_Processed/` – raw and processed datasets
  - `collectors/`, `chromedriver-linux64/` – data collection utilities

- **Scripts & Tooling**
  - `scripts/seed_db.py` – database seeding helper
  - `Makefile` – Alembic migration shortcuts and dev server runner (via `granian`)
  - `start.sh` – entrypoint script for Docker (runs `uvicorn main:app ...`)
  - `docker-compose.yml` – Postgres + Redis services for local development
  - `Dockerfile` – containerizing the FastAPI server

---

## Tech Stack

- **Language:** Python 3.12
- **Web framework:** FastAPI
- **ASGI server:** Uvicorn (locally, and in Docker), optionally Granian for dev (`make dev`)
- **Database:** PostgreSQL (async via `SQLAlchemy` + `asyncpg`)
- **Cache / rate limiting / session:** Redis
- **Messaging / realtime:** `websockets`
- **ML / AI:** TensorFlow, PyTorch, FAISS, scikit‑learn, MediaPipe, OpenCV
- **Migrations:** Alembic
- **Configuration:** `python-dotenv`, environment variables

---

## Project Structure

High‑level layout (simplified):

```text
server/
├─ main.py                   # FastAPI app entrypoint (HTTP API)
├─ websocket_main.py         # WebSocket signaling server entrypoint
├─ ai_engine/
│  ├─ process_data.py
│  ├─ train_model.py
│  ├─ build_faiss.py
│  └─ inference_engine.py
├─ app/
│  ├─ __init__.py
│  ├─ config/
│  │  ├─ settings.py         # DATABASE_URL, JWT, Redis, rate limits
│  │  ├─ db.py               # SQLAlchemy + Redis setup
│  │  ├─ config.py           # AI + WebSocket configuration
│  │  ├─ constant.py         # Opcodes, enums
│  │  ├─ websocket.py
│  │  └─ sign_connnect_server.py
│  ├─ models/                # ORM models & schemas
│  ├─ pipelines/             # AI / data pipelines
│  └─ utils/                 # Helpers (e.g. send_message)
├─ data/
│  ├─ Dataset/
│  ├─ Dataset_Processed/
│  ├─ collectors/
│  └─ chromedriver-linux64/
├─ scripts/
│  └─ seed_db.py
├─ requirements.txt
├─ Dockerfile
├─ docker-compose.yml
├─ Makefile
└─ start.sh
```

---

## Getting Started

### 1. Prerequisites

- Python **3.12**
- `pip` (latest recommended)
- [Docker](https://www.docker.com/) and Docker Compose (optional, for infra)
- PostgreSQL and Redis (can be started via `docker-compose`)

### 2. Installation

From the repository root (where `server/` lives):

```bash
cd server

# (Recommended) Create and activate a virtual environment
python3.12 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

---

## Configuration

Environment variables are loaded via `python-dotenv` (`load_dotenv()` in `settings.py` and `config.py`), so you can keep them in a `.env` file in `server/`.

### 3. Run the WebSocket Signaling Server

The WebSocket server is started from `websocket_main.py`:

```bash
cd server
python websocket_main.py
```

By default (from `Config` in `app/config/config.py`):

- Host: `0.0.0.0` (or as overridden by `HOST`)
- Port: `8765` (or as overridden by `PORT`)

Clients must authenticate using an API key that matches `JWT_SECRET_KEY`.

---

## Running with Docker

### Build the image

From `server/`:

```bash
docker build -t signconnect-backend .
```

### Run the container

```bash
docker run --env-file .env -p 8080:8080 signconnect-backend
```

The `Dockerfile`:

- Uses `python:3.12`
- Installs `requirements.txt`
- Copies the entire `server/` context
- Exposes port **8080**
- Runs `start.sh`, which executes:

```bash
uvicorn main:app --host 0.0.0.0 --reload --port ${PORT:-8080}
```

API will be available at `http://localhost:8080/`.

> Note: You still need Postgres and Redis running (e.g., via `docker compose up -d`).

---

## Download & Process Data

This project includes a full pipeline to **download raw sign language videos** and **convert them into landmark sequences** used by the AI model.

All commands below assume you run them from the **`server/`** directory.

### 1. Download raw data

The crawler lives at `app/data/download_data.py`. It:

- Crawls sign language videos and metadata from the source website
- Stores videos under `data/Dataset/Videos/`
- Stores labels/metadata under `data/Dataset/Text/` (e.g. `label.csv`, `videos_list.json`)
- Can optionally upload the dataset to Hugging Face (`Lakeserl/SignConnect`)

Run:

```bash
cd server
python data/collectors/download_data.py
```

The script will:

- Automatically download ChromeDriver if needed into `data/chromedriver-linux64/`
- Crawl the website and download videos + labels
- Save progress to `data/Dataset/Text/crawl_progress.json` so you can resume
- Ask whether you want to upload the resulting dataset to Hugging Face

> Requirements: a working Chrome/Chromium environment, internet access, and (optionally) a Hugging Face account/token for upload.

### 2. Process data into landmark sequences

Once `data/Dataset/` is populated, use the processing pipeline in `app/pipelines/data_processer.py` to extract MediaPipe landmarks, normalize them, augment sequences, split into train/val/test, and run data quality checks.

Run:

```bash
cd server
python app/pipelines/data_processer.py
```

By default, `data_processer.py` is configured to:

- Read raw videos/labels from: `data/Dataset/`
- Write processed sequences and metadata to: `data/Dataset_Processed/`
  - `sequences/` – processed landmark sequences
  - `metadata*.json` – metadata and dataset splits
  - `statistics.json`, `data_quality_analysis.json` – analysis reports

You should run **data processing** after new data has been downloaded or updated.

---

## AI Engine Workflows

Located in `app/pipelines/`:

1. Ensure `data/Dataset_Processed/` is up to date (via `app/pipelines/data_processer.py`).

---

## Health Checks

When the HTTP API is running:

- `GET /`  
  Returns overall service status, API name, version, and key endpoints.

- `GET /health`  
  Returns a more detailed health payload (API, database, Redis).

These endpoints are useful for monitoring and deployment checks.

---

## Useful Commands (Summary)

From `server/`:

```bash
# Install dependencies
pip install -r requirements.txt

# Run WebSocket server
python websocket_main.py

# Run DB migrations
make upg

# Run dev server with Granian (optional)
pip install "granian[reload]"
make dev
```

---

## Notes

- This backend is designed as part of a **graduation thesis**, so structure and APIs are optimized for experimentation and prototyping.
- For production use, harden environment variable management, secrets storage, logging, and security (JWT lifetimes, CORS, rate limits, etc.).
