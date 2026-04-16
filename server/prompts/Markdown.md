# 🤟 VSL Recognition System — Project Documentation

> **Vietnamese Sign Language (VSL) Recognition for Video Call Subtitles**  
> Thesis/Capstone Project | Updated: March 2026

---

## 📋 Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Dataset & Data Pipeline](#3-dataset--data-pipeline)
4. [Model Architecture](#4-model-architecture)
5. [Training](#5-training)
6. [Inference Engine](#6-inference-engine)
7. [Backend — FastAPI](#7-backend--fastapi)
8. [Frontend — Next.js](#8-frontend--nextjs)
9. [Authentication — Clerk](#9-authentication--clerk)
10. [Deployment](#10-deployment)
11. [Results & Metrics](#11-results--metrics)
12. [Files & Codebase](#12-files--codebase)
13. [Pending Tasks](#13-pending-tasks)
14. [SOTA Comparison](#14-sota-comparison)

---

## 1. Project Overview

### Objective

Real-time Vietnamese Sign Language (VSL) recognition system for video calls:

- **Deaf person signs** → system recognizes → displays subtitle text for the hearing person
- **Hearing person speaks** → Whisper STT → displays text for the deaf person to read

### Tech Stack

| Component               | Technology          |
| ----------------------- | ------------------- |
| AI Server               | Python FastAPI      |
| Frontend + Chat Backend | Next.js (fullstack) |
| Model                   | Bi-LSTM + Attention |
| Landmark Extraction     | MediaPipe Holistic  |
| Speech-to-Text          | OpenAI Whisper      |
| Authentication          | Clerk               |
| Hardware (Train)        | Kaggle T4 x2        |
| Hardware (Local)        | AMD Radeon          |

### Responsibilities

- **AI/Backend Team**: Python FastAPI AI server (entire AI pipeline)
- **Frontend Team**: Next.js fullstack (UI, chat, video call)

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────┐
│                    User Browser                       │
│                                                       │
│  ┌─────────────────┐      ┌─────────────────────┐   │
│  │   Next.js App   │      │   WebSocket Client  │   │
│  │  (port 3000)    │      │  ws://ai-server/ws  │   │
│  │                 │      │  /vsl?token=...     │   │
│  │  - Video Call   │      └──────────┬──────────┘   │
│  │  - Chat         │                 │               │
│  │  - Subtitle UI  │                 │               │
│  │  - Clerk Auth   │                 │               │
│  └────────┬────────┘                 │               │
└───────────│──────────────────────────│───────────────┘
            │ HTTP/HTTPS               │ WebSocket (binary frames)
            ▼                          ▼
┌─────────────────┐      ┌────────────────────────────┐
│  Next.js Server │      │     FastAPI AI Server       │
│  (Vercel/VPS)   │      │     (VPS port 8000)         │
│                 │      │                             │
│  - Pages        │      │  ┌──────────────────────┐  │
│  - API Routes   │      │  │  /ws/vsl             │  │
│  - Clerk Session│      │  │  WebSocket Handler   │  │
│                 │      │  │  → JWT verify        │  │
│  Generate JWT → │─────►│  │  → decode JPEG       │  │
│  send to client │      │  │  → MediaPipe         │  │
│                 │      │  │  → Inference Engine  │  │
│                 │      │  │  → emit word JSON    │  │
│                 │      │  └──────────────────────┘  │
│                 │      │                             │
│                 │      │  ┌──────────────────────┐  │
│                 │      │  │  POST /api/stt        │  │
│                 │      │  │  → Whisper STT        │  │
│                 │      │  │  → return text        │  │
│                 │      │  └──────────────────────┘  │
└─────────────────┘      └────────────────────────────┘
```

### WebSocket Protocol

**Client → Server:** Binary JPEG frames (every 100ms = 10fps)

**Server → Client:** JSON messages

```json
// When a word is recognized
{"type": "word", "word": "you", "confidence": 0.94, "timestamp": 1234567890}

// When session starts/ends
{"type": "status", "status": "ready"}
{"type": "error", "message": "..."}
```

---

## 3. Dataset & Data Pipeline

### Data Source

- **URL**: https://qipedc.moet.gov.vn/dictionary
- **Raw**: ~4362 videos, word-level dictionary
- **Format**: MP4 videos, contains 3 regional dialects (North/South/Central)

### Processing Decisions

| Decision                 | Reason                                                |
| ------------------------ | ----------------------------------------------------- |
| `include_region=False`   | Merge N/S/C into 1 label → accuracy > number of words |
| `MIN_VIDEOS_PER_CLASS=3` | 83% of classes only have 1 video → untrainable        |
| `TARGET_FRAMES=120`      | Preserve enough temporal info                         |
| `NUM_AUGMENTATIONS=15`   | Mirror + noise + dropout combinations                 |

### Landmark Extraction (MediaPipe Holistic)

```
Input: Video frame (BGR)
Output: 201-dim vector

Breakdown:
  Pose (25 landmarks × 3) = 75 dims   ← only use 25 upper body landmarks
  Left hand (21 × 3)      = 63 dims
  Right hand (21 × 3)     = 63 dims
  ─────────────────────────────────
  Total                   = 201 dims

Post-processing:
  1. Center on the midpoint between shoulders
  2. Divide by shoulder_width (normalize scale)
```

> ⚠️ **IMPORTANT**: Inference must normalize exactly like the data processor.  
> Use `N_UPPER_BODY_POSE=25`, not 33!

### Dataset Statistics (v2 final)

```
Unique labels (classes) : 489 VSL + 1 background = 490
Total videos kept       : 1,475 / 4,362
Total samples (w/ aug)  : 27,100

  VSL samples     : 23,600
  Background      : 3,500
    ├── static          : 500
    ├── transition      : 500
    ├── HaGRID (real)   : 1,500
    └── transition_extra: 1,000

Imbalance ratio   : 2.00x (excellent)
Zero frame issues : 0

SPLIT (no leakage ✅):
  Train : 18,962 samples
  Val   :  4,106 samples
  Test  :  4,032 samples
```

### Output Structure

```
data/Dataset_Processed_v2/
├── sequences/
│   ├── 0/          ← label_id 0
│   │   ├── word_B_1_orig.npy
│   │   ├── word_B_1_aug_0.npy
│   │   └── ...
│   ├── 1/
│   └── ... (489 classes + 489=background)
├── label_map.json        ← {word: id}, 490 entries
├── metadata.json         ← 27,100 samples
├── metadata_train.json
├── metadata_val.json
├── metadata_test.json
├── statistics.json
└── data_quality_analysis.json
```

### Augmentation Strategies (15 total)

| ID  | Strategy                 |
| --- | ------------------------ |
| 0-1 | Minor rotation (±5°)     |
| 2-3 | Scale (0.85-1.15)        |
| 4-5 | Translate (±0.05)        |
| 6-7 | Time warp (0.8-1.2)      |
| 8   | Rotate + Scale combo     |
| 9   | Mirror (swap L/R hand)   |
| 10  | Gaussian noise (σ=0.008) |
| 11  | Landmark dropout (4%)    |
| 12  | Mirror + Rotate          |
| 13  | Mirror + Scale           |
| 14  | Noise + Time warp        |

### Background Class (class_id=489)

Required to handle **epenthesis** (hand movements between signs).

| Source           | Samples | Description                               |
| ---------------- | ------- | ----------------------------------------- |
| Static           | 500     | VSL pose + zero hands + noise             |
| Transition       | 500     | tail(seq_A) + interpolate + head(seq_B)   |
| HaGRID           | 1,500   | Real images without signs (112,691 JPEGs) |
| Transition extra | 1,000   | Additional epenthesis samples             |

**HaGRID dataset**: `innominate817/hagrid-classification-512p-no-gesture` (Kaggle)  
Path: `data/hagrid/no_gesture/hagrid-classification-512p-no-gesture/no_gesture/`

---

## 4. Model Architecture

### Bi-LSTM + Attention

```
Input: (batch, 120, 201)
         │
         ▼
┌─────────────────────┐
│   Input Projection  │  Linear(201→256) + LayerNorm + ReLU + Dropout(0.3)
└─────────┬───────────┘
          │ (batch, 120, 256)
          ▼
┌─────────────────────┐
│    Bi-LSTM          │  3 layers, hidden=256, bidirectional
│                     │  → output: (batch, 120, 512)
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Attention Layer    │  Additive attention (Bahdanau)
│                     │  W: 512→128, v: 128→1
│                     │  → context: (batch, 512)
│                     │  → weights: (batch, 120)  [visualizable]
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│   Classifier Head   │  LayerNorm + Dropout + Linear(512→256)
│                     │  + ReLU + Dropout + Linear(256→490)
└─────────┬───────────┘
          │
          ▼
      (batch, 490)   ← logits
```

**Why Bi-LSTM instead of Transformer:**

- Lighter → faster inference (<50ms target)
- Performs well with sequential temporal data
- Attention solves the epenthesis problem

**Parameters**: 4,582,762

### Loss Function

**Label Smoothing Cross Entropy** (smoothing=0.1)

- 90% probability for the correct class
- 10% distributed equally to the remaining classes
- Prevents overconfidence, improves generalization

---

## 5. Training

### Config

```python
HIDDEN_DIM      = 256
NUM_LAYERS      = 3
DROPOUT         = 0.3
ATTENTION_DIM   = 128
NUM_CLASSES     = 490

BATCH_SIZE      = 64
NUM_EPOCHS      = 80
LEARNING_RATE   = 3e-4
WEIGHT_DECAY    = 1e-4
LABEL_SMOOTHING = 0.1
GRAD_CLIP       = 1.0

# Scheduler: CosineAnnealingLR (T_max=80, eta_min=1e-6)
# Early stopping: patience=15, min_delta=1e-4
```

### Kaggle Setup

1. Upload `Dataset_Processed_v2.zip` → Kaggle Dataset named `vsl-processed-v2`
2. Create notebook → Add dataset → GPU T4 x2
3. `DATA_PATH = '/kaggle/input/datasets/lakeserl/vsl-processed-v2/Dataset_Processed_v2'`
4. Run `train.py`

### Training Results

```
Best checkpoint : epoch 49
Best val F1     : 0.4532

TEST SET:
  Accuracy         : 63.34%
  F1 Macro         : 0.4247
  F1 Weighted      : 0.5999
  Inference Latency: 7.55ms  ✅ (target <50ms)
  Background FPR   : 0.0057  ✅ (near zero false positive)
```

> **Note**: Train acc ~100% but val F1 ~0.45 → overfit because augmentations act too similarly to the original.
> This is expected with a small dataset (3 videos/class).

---

## 6. Inference Engine

### Pipeline

```
Video frame (BGR)
      │
      ▼
LandmarkExtractor (MediaPipe Holistic)
  - model_complexity = 2
  - min_detection_confidence = 0.3
  - Extract 25 pose + 21+21 hand landmarks
  - Normalize: center=shoulder_mid, scale=shoulder_width
      │ (201-dim vector)
      ▼
SlidingWindowBuffer
  - window_size = 120 frames
  - stride = 10 frames (~0.33s @ 30fps)
  - Emit window when full AND on stride step
      │ (120, 201) numpy array
      ▼
VSLBiLSTM.predict()
  - softmax → class_id, confidence
      │
      ▼
Filter:
  - background? → skip
  - confidence < 0.6? → skip
      │
      ▼
PredictionFilter (Voting + Debounce)
  - queue = last 5 predictions
  - emit if ≥3/5 share the same class
  - cooldown = 2s (don't emit same word)
      │
      ▼
PredictionResult(word, class_id, confidence, timestamp)
```

### Inference Config

```python
window_size          = 120      # frames
stride               = 10       # frames per slide
confidence_threshold = 0.6      # min softmax prob
background_class_id  = 489
vote_window          = 5        # predictions in queue
vote_threshold       = 3        # min votes to emit
cooldown_s           = 2.0      # debounce seconds
```

### Usage

```python
engine = VSLInferenceEngine()
engine.load()

# For each frame from webcam/video call:
result = engine.push_frame(frame_bgr)
if result:
    print(f"{result.word} ({result.confidence:.2f})")

# Alternatively, using pre-extracted landmarks (from client-side MediaPipe):
result = engine.push_landmark(landmark_201dim)
```

### Test Commands

```bash
# Test with webcam
python -m app.pipelines.inference --webcam --confidence 0.3

# Test with video file
python -m app.pipelines.inference --video path/to/video.mp4

# Test model with real data (bypass MediaPipe)
python -c "
import numpy as np, torch, torch.nn.functional as F, json
from pathlib import Path
from app.pipelines.inference import VSLBiLSTM

ckpt = torch.load('app/models/vsl_bilstm_best.pth', map_location='cpu')
model = VSLBiLSTM(); model.load_state_dict(ckpt['model_state']); model.eval()
lm = json.load(open('data/Dataset_Processed_v2/label_map.json'))
id2w = {v:k for k,v in lm.items()}

for label_id in [50, 103, 109]:
    seq = np.load(list(Path(f'data/Dataset_Processed_v2/sequences/{label_id}').glob('*_orig.npy'))[0]).astype('float32')
    logits, _ = model(torch.from_numpy(seq).unsqueeze(0))
    pred = F.softmax(logits, dim=-1)[0].argmax().item()
    print(f'{id2w[label_id]} → {id2w[pred]}')
"
```

---

## 7. Backend — FastAPI

### Project Structure

```
server/
├── app/
│   ├── main.py                  ← FastAPI app, mount routers
│   ├── models/
│   │   └── vsl_bilstm_best.pth  ← trained checkpoint
│   ├── pipelines/
│   │   ├── inference.py         ← VSLInferenceEngine ✅
│   │   ├── data_processer.py    ← data processing
│   │   └── background_generator.py
│   ├── routers/
│   │   └── vsl_ws.py            ← WebSocket handler (TODO)
│   └── utils/
├── data/
│   └── Dataset_Processed_v2/
├── Dockerfile
└── docker-compose.yml
```

### WebSocket Handler (vsl_ws.py) — TODO

```python
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from app.pipelines.inference import VSLInferenceEngine, InferenceConfig
import jwt, cv2, numpy as np

router = APIRouter()
engine = VSLInferenceEngine()

@router.on_event("startup")
async def startup():
    engine.load()

@router.websocket("/ws/vsl")
async def vsl_websocket(websocket: WebSocket, token: str = Query(...)):
    # 1. Verify JWT from Clerk/Next.js
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except:
        await websocket.close(code=4001)
        return

    await websocket.accept()
    engine.reset()

    try:
        while True:
            # Receive binary JPEG frame
            data = await websocket.receive_bytes()
            frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)

            result = engine.push_frame(frame)
            if result:
                await websocket.send_json({
                    "type": "word",
                    "word": result.word,
                    "confidence": result.confidence,
                    "timestamp": result.timestamp,
                })
    except WebSocketDisconnect:
        engine.reset()
```

### main.py

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import vsl_ws

app = FastAPI()

app.add_middleware(CORSMiddleware,
    allow_origins=["https://your-nextjs-domain.com"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(vsl_ws.router)

@app.get("/health")
def health():
    return {"status": "ok"}
```

---

## 8. Frontend — Next.js

### WebSocket Client

```javascript
// hooks/useVSLWebSocket.js
import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@clerk/nextjs';

export function useVSLWebSocket() {
	const { getToken } = useAuth();
	const ws = useRef(null);
	const [subtitles, setSubtitles] = useState([]);
	const videoRef = useRef(null);
	const canvasRef = useRef(null);
	const intervalRef = useRef(null);

	const connect = async () => {
		const token = await getToken();
		ws.current = new WebSocket(`wss://ai.yourdomain.com/ws/vsl?token=${token}`);

		ws.current.onmessage = (event) => {
			const data = JSON.parse(event.data);
			if (data.type === 'word') {
				setSubtitles((prev) => [...prev, data.word]);
			}
		};

		// Send frames at 10fps
		intervalRef.current = setInterval(() => {
			const canvas = canvasRef.current;
			const video = videoRef.current;
			if (!canvas || !video) return;

			const ctx = canvas.getContext('2d');
			ctx.drawImage(video, 0, 0, 320, 240);
			canvas.toBlob(
				(blob) => {
					if (ws.current?.readyState === WebSocket.OPEN) {
						ws.current.send(blob);
					}
				},
				'image/jpeg',
				0.7
			);
		}, 100);
	};

	const disconnect = () => {
		clearInterval(intervalRef.current);
		ws.current?.close();
		setSubtitles([]);
	};

	return { connect, disconnect, subtitles, videoRef, canvasRef };
}
```

### Subtitle Display Component

```jsx
// components/VSLSubtitle.jsx
export function VSLSubtitle({ subtitles }) {
	return (
		<div className="subtitle-bar">
			<p>{subtitles.slice(-10).join(' ')}</p>
		</div>
	);
}
```

---

## 9. Authentication — Clerk

### Flow

```
1. User login via Clerk (Next.js)
2. Clerk creates session token
3. Frontend fetches token: const token = await getToken()
4. Send token through WebSocket query param: ws://...?token={token}
5. FastAPI verifies token using Clerk public key
```

### FastAPI Verify Clerk Token

```python
import httpx
from jose import jwt

async def verify_clerk_token(token: str) -> dict:
    # Fetch public key from Clerk
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"https://api.clerk.dev/v1/jwks")
        jwks = resp.json()

    # Verify JWT
    payload = jwt.decode(token, jwks, algorithms=["RS256"])
    return payload
```

### Environment Variables

```bash
# FastAPI .env
CLERK_SECRET_KEY=sk_...
ALLOWED_ORIGINS=https://your-nextjs-domain.com

# Next.js .env
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_...
CLERK_SECRET_KEY=sk_...
NEXT_PUBLIC_AI_WS_URL=wss://ai.yourdomain.com
```

---

## 10. Deployment

### Infrastructure

```
yourdomain.com        → Vercel (Next.js)
ai.yourdomain.com     → VPS Ubuntu (FastAPI)
                           └── Nginx reverse proxy → port 8000
```

### Nginx Config (FastAPI)

```nginx
server {
    listen 443 ssl;
    server_name ai.yourdomain.com;

    location /ws/ {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }

    location / {
        proxy_pass http://localhost:8000;
    }
}
```

### Docker

```bash
# Build & run FastAPI
docker-compose up -d

# Dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

---

## 11. Results & Metrics

### Model Performance

| Metric            | Value  | Note                |
| ----------------- | ------ | ------------------- |
| Test Accuracy     | 63.34% | 490 classes         |
| F1 Macro          | 0.4247 | Unweighted avg      |
| F1 Weighted       | 0.5999 | Weighted by support |
| Inference Latency | 7.55ms | CPU, single sample  |
| Background FPR    | 0.57%  | False subtitle rate |
| Model Size        | ~18MB  | 4.5M parameters     |

### Thesis Framing

> **"First word-level isolated sign language recognition baseline for VSL MOET dataset, enabling future continuous SLR research"**

This is the **first VSL system** trained on the MOET dataset — there are no baselines for direct comparison, making these metrics state-of-the-art on this dataset.

### Demo Script for Reviewers

Sign each word, and let your hands rest down naturally for ~0.5-1 seconds between each word:

```
[you] → (rest) → [want] → (rest) → [eat] → (rest) → [no?]
```

The system will automatically detect the resting pauses using the background class.

---

## 12. Files & Codebase

### Completed Files

| File                                    | Description              | Status            |
| --------------------------------------- | ------------------------ | ----------------- |
| `app/pipelines/data_processer.py`       | Data processing v2       | ✅ Done           |
| `app/pipelines/background_generator.py` | Background class gen     | ✅ Done           |
| `app/pipelines/inference.py`            | Inference engine         | ✅ Done (testing) |
| `app/models/vsl_bilstm_best.pth`        | Trained checkpoint ep49  | ✅ Done           |
| `train.py`                              | Training script (Kaggle) | ✅ Done           |
| `data/Dataset_Processed_v2/`            | Processed dataset        | ✅ Done           |

### Pending Files

| File                         | Description               | Status             |
| ---------------------------- | ------------------------- | ------------------ |
| `app/routers/vsl_ws.py`      | FastAPI WebSocket handler | 🔲 TODO            |
| `app/main.py`                | FastAPI app entry         | 🔲 TODO            |
| Next.js `useVSLWebSocket.js` | WS client hook            | 🔲 TODO (Frontend) |
| Next.js `VSLSubtitle.jsx`    | Subtitle component        | 🔲 TODO (Frontend) |

### Key Paths

```
Model      : app/models/vsl_bilstm_best.pth
Label map  : data/Dataset_Processed_v2/label_map.json
Sequences  : data/Dataset_Processed_v2/sequences/{label_id}/
HaGRID     : data/hagrid/no_gesture/hagrid-classification-512p-no-gesture/no_gesture/
```

---

## 13. Pending Tasks

### Immediate

- [ ] Fix hand detection: `model_complexity=2`, `min_detection_confidence=0.3`
- [ ] Test webcam inference to ensure expected accuracy
- [ ] Write `app/routers/vsl_ws.py`
- [ ] Write `app/main.py`
- [ ] Test end-to-end: webcam → FastAPI → subtitle

### Next Phase

- [ ] Integrate Clerk auth into FastAPI WebSocket
- [ ] Connect with Next.js frontend
- [ ] Test continuous signing (single words separated by pauses)
- [ ] Deploy FastAPI to VPS
- [ ] Record demo video for the thesis

### Optional

- [ ] Add Whisper STT endpoint `/api/stt`
- [ ] Attention weights visualization (explainability for the thesis)
- [ ] Display top-k alternative predictions on the UI

---

## 14. SOTA Comparison

| Method           | Dataset      | Metric         | Note                |
| ---------------- | ------------ | -------------- | ------------------- |
| CorrNet (2023)   | Phoenix-2014 | WER 18.8%      | SOTA continuous SLR |
| TwoStream (2022) | Phoenix-2014 | WER 20.1%      |                     |
| SMKD (2021)      | Phoenix-2014 | WER 20.8%      |                     |
| **This work**    | **MOET VSL** | **Acc 63.34%** | **First baseline**  |

> Phoenix-2014 is the standard German SLR dataset. The MOET VSL dataset currently has no published baselines → this is the very first result.

---

## Appendix: Quick Commands

```bash
# Run webcam test
python -m app.pipelines.inference --webcam --confidence 0.3

# Re-run DataSplitter after adding data
python -c "from app.pipelines.data_processer import DataSplitter; DataSplitter('data/Dataset_Processed_v2').run()"

# Generate background class
python -m app.pipelines.background_generator

# Check label list
python -c "import json; lm=json.load(open('data/Dataset_Processed_v2/label_map.json')); [print(f'{v:3d}: {k}') for k,v in sorted(lm.items(), key=lambda x:x[1])]"

# Run FastAPI server
uvicorn app.main:app --reload --port 8000
```

---

_This document was auto-generated from the project's development workflow._  
_Last updated: March 2026_
