# 🎯 Hệ Thống Dịch Thủ Ngữ Video Call Real-time
## Vietnamese Sign Language (VSL) Real-time Video Call System

---

## 📋 Tổng Quan Kiến Trúc

### Phase 1: Training (Offline)
```
Raw Video Data (Bắc/Trung/Nam)
              ↓
[kaggle_train.py hoặc region_training.py] - Extract MediaPipe + Train BiLSTM
              ↓
Regional Models: bac_model.pth, trung_model.pth, nam_model.pth
              ↓
Saved in: server/app/models/
```

### Phase 2: User Enrollment (First-time Setup)
```
User logs in → Select Region (Bắc/Trung/Nam)
              ↓
[Calibration] Đứng trước camera 30s → Measure body metrics
              ↓
[Sample Collection] Ký 10 từ × 3 lần = 30 samples
              ↓
[Fine-tuning] Train user-specific model (2-5 phút)
              ↓
User Model: users/{user_id}_model.pth
```

### Phase 3: Real-time Video Call
```
Frontend (Next.js)
    ↓
[MediaPipe] Extract skeleton (pose + hand landmarks)
    ↓
[WebSocket /ws/vsl/skeleton] Send JSON with coordinates
    ↓
Backend (FastAPI)
    ↓
[Load Model] Regional base model OR user fine-tuned model
    ↓
[BiLSTM Inference] Process skeleton sequence (60 frames = 2s)
    ↓
[Return] Word + Confidence
    ↓
Frontend Display as Subtitles
```

---

## 🚀 Implementation Guide

### 1️⃣ TRAINING REGIONAL MODELS

#### Option A: Using kaggle_train.py (existing)
```bash
cd server
python kaggle_train.py \
    --regions bac trung nam \
    --epochs 100 \
    --save_dir app/models
```

#### Option B: Using region_training.py (new - recommended)
```bash
cd server
python -c "
from app.pipelines.region_training import train_regional_models
train_regional_models('data/Dataset_Processed')
"
```

**Output:**
```
server/app/models/
├── vsl_bilstm_bac_best.pth    # North region model
├── vsl_bilstm_trung_best.pth  # Central region model
└── vsl_bilstm_nam_best.pth    # South region model
```

---

### 2️⃣ BACKEND SETUP (FastAPI + WebSocket)

#### A. Update app/main.py (✅ Already done)
```python
from app.routers.vsl_ws_skeleton import router as vsl_skeleton_router
from app.routers.enrollment import router as enrollment_router

app.include_router(vsl_skeleton_router)
app.include_router(enrollment_router)
```

#### B. Update requirements.txt
```bash
# Add if missing:
httpx>=0.24
python-jose[cryptography]
```

#### C. Start Backend Server
```bash
cd server
python -m uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --reload
```

**Verify endpoints:**
```bash
# Health check
curl http://localhost:8000/health

# Model status
curl http://localhost:8000/api/models/status

# Enrollment health
curl http://localhost:8000/api/enrollment/health
```

---

### 3️⃣ FRONTEND SETUP (Next.js + MediaPipe)

#### A. Update package.json
```json
{
  "dependencies": {
    "@mediapipe/tasks-vision": "^0.10.2",
    "@clerk/nextjs": "^5.x"
  }
}
```

#### B. Install Dependencies
```bash
pnpm install @mediapipe/tasks-vision
```

#### C. Create Video Call Page
**File:** `src/app/(clerk)/video-call/page.tsx` (✅ Already created)

Features:
- ✅ MediaPipe skeleton extraction
- ✅ WebRTC with Google STUN servers
- ✅ WebSocket communication
- ✅ Real-time subtitle display
- ✅ Region selection (Bắc/Trung/Nam)

#### D. Update Routing
Add to `src/app/(clerk)/layout.tsx`:
```tsx
import Link from 'next/link';

export default function ClerkLayout({ children }) {
  return (
    <>
      <nav className="flex gap-4 p-4">
        <Link href="/profile">Profile</Link>
        <Link href="/video-call">Video Call</Link>
        <Link href="/enrollment">Enrollment</Link>
      </nav>
      {children}
    </>
  );
}
```

---

### 4️⃣ USER ENROLLMENT WORKFLOW

#### Step 1: Choose Region
```
Frontend: Select region (Bắc/Trung/Nam)
```

#### Step 2: Body Calibration
```bash
POST /api/enrollment/calibrate
Body: {
    "region": "bac",
    "user_id": "user_123"
}

# User stands in front of camera for 30s
# System measures: shoulder width, arm length, etc.

POST /api/enrollment/calibrate/complete
Body: {
    "user_id": "user_123",
    "shoulder_width": 0.45,
    "arm_length": 0.35
}
```

#### Step 3: Collect Sign Samples
```bash
# User signs each word 2-3 times
POST /api/enrollment/samples
Body: {
    "user_id": "user_123",
    "word": "chào",
    "landmarks_data": "[...coordinates...]"
}

# Repeat for 10 different words
```

#### Step 4: Start Fine-tuning
```bash
POST /api/enrollment/finetune
Body: {
    "user_id": "user_123",
    "epochs": 50,
    "learning_rate": 0.001
}

# Takes 2-5 minutes
# Output: users/user_123_model.pth
```

#### Step 5: Verify Profile
```bash
GET /api/enrollment/profile/{user_id}

Response:
{
    "user_id": "user_123",
    "region": "bac",
    "is_calibrated": true,
    "is_finetuned": true,
    "finetune_accuracy": 0.94,
    ...
}
```

---

### 5️⃣ REAL-TIME VIDEO CALL

#### A. Frontend WebRTC + MediaPipe
```tsx
// In src/app/(clerk)/video-call/page.tsx

1. Start local video
   → navigator.mediaDevices.getUserMedia()

2. Initialize MediaPipe
   → await Holistic.createFromOptions()

3. Extract skeleton continuously
   → requestAnimationFrame(extractSkeleton)

4. Send to backend via WebSocket
   → ws.send(JSON.stringify(skeletonData))

5. Receive translations
   → ws.onmessage = (data) => setSubtitles(...)

6. Display subtitles
   → Real-time text overlay
```

#### B. Backend Processing Flow

**Endpoint:** `ws://localhost:8000/ws/vsl/skeleton`

**Request (from Frontend):**
```json
{
    "pose_landmarks": [x, y, z, x, y, z, ...],  // 75 coordinates
    "left_hand_landmarks": [...],                 // 63 coordinates
    "right_hand_landmarks": [...],                // 63 coordinates
    "timestamp": 1712000000.0
}
```

**Processing:**
```python
1. Verify JWT token (from Clerk)
2. Load user model:
   - If fine-tuned: use users/{user_id}_model.pth
   - Else: use regional base model (bac/trung/nam)
3. Normalize skeleton (per-frame shoulder-based)
4. Buffer frames until 60 frames (2 seconds)
5. Run BiLSTM inference
6. Return top prediction
```

**Response (to Frontend):**
```json
{
    "type": "word",
    "word": "chào",
    "confidence": 0.95,
    "timestamp": 1712000000.0,
    "personalized": true
}
```

---

## 📊 Data Flow Diagram

```
FRONTEND (Next.js)
┌─────────────────────────────────┐
│  Video Input (Webcam)           │
│         ↓                        │
│  MediaPipe Holistic             │
│  Extract: Pose + Hand           │
│         ↓                        │
│  Normalize Coordinates          │
│         ↓                        │
│  Send JSON via WebSocket        │
│         ↓                        │
│  Receive Words + Display        │
│  Subtitles                      │
│         ↓                        │
│  Render on Video (Overlay)      │
└─────────────────────────────────┘
          ↑

BACKEND (FastAPI)
┌─────────────────────────────────┐
│  WebSocket /ws/vsl/skeleton     │
│         ↓                        │
│  JWT Verification (Clerk)       │
│         ↓                        │
│  Load Model:                    │
│  ├─ Fine-tuned: users/{id}.pth │
│  └─ Base: {region}_model.pth    │
│         ↓                        │
│  Preprocess Skeleton            │
│  (normalize + repair gaps)      │
│         ↓                        │
│  BiLSTM Inference (60 frames)   │
│         ↓                        │
│  Confidence Filtering (>0.5)    │
│         ↓                        │
│  Return Word                    │
└─────────────────────────────────┘
```

---

## 🔧 Configuration

### Environment Variables (.env)

```bash
# Backend
ALLOWED_ORIGINS=http://localhost:3000,https://yourdomain.com
DATABASE_URL=postgresql://user:pass@localhost/vsl_db

# Clerk Authentication
CLERK_API_KEY=your_clerk_api_key
CLERK_FRONTEND_API=your_clerk_frontend_api

# WebRTC
STUN_SERVERS=stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302
```

### Backend Configuration

**File:** `server/app/pipelines/user_enrollment.py`

```python
@dataclass
class EnrollmentConfig:
    # Paths
    base_model_dir = 'app/models'                    # Regional models
    user_model_dir = 'app/models/users'               # User fine-tuned models
    user_profile_dir = 'app/user_profiles'            # Profile metadata

    # Calibration
    min_calibration_frames = 30  # ~1 second at 30 FPS

    # Fine-tuning
    finetune_epochs = 50
    finetune_lr = 1e-3
    finetune_batch_size = 8
    min_samples_per_word = 2  # 2-3 samples per word

    # Sample collection
    sample_words = [
        'chào', 'chàomừng', 'xinlỗi', 'bạn', 'giúpđỡ',
        'cha', 'ănuống', 'bạntrai', 'bạngái', 'chamẹ'
    ]
```

---

## 🧪 Testing

### 1. Test Regional Model Loading
```bash
curl http://localhost:8000/api/models/status

Response:
{
    "models": {
        "bac": {"model_exists": true, "loaded": false},
        "trung": {"model_exists": true, "loaded": false},
        "nam": {"model_exists": true, "loaded": false}
    }
}
```

### 2. Test Enrollment Flow
```bash
# 1. Create profile
curl -X POST http://localhost:8000/api/enrollment/calibrate \
    -H "Content-Type: application/json" \
    -d '{"region": "bac", "user_id": "test_user"}'

# 2. Complete calibration
curl -X POST http://localhost:8000/api/enrollment/calibrate/complete \
    -F "user_id=test_user" \
    -F "shoulder_width=0.45" \
    -F "arm_length=0.35"

# 3. Collect samples (repeat 30 times)
curl -X POST http://localhost:8000/api/enrollment/samples \
    -F "user_id=test_user" \
    -F "word=chào" \
    -F "landmarks_data=[...]"

# 4. Fine-tune
curl -X POST http://localhost:8000/api/enrollment/finetune \
    -H "Content-Type: application/json" \
    -d '{"user_id": "test_user"}'

# 5. Check profile
curl http://localhost:8000/api/enrollment/profile/test_user
```

### 3. Test WebSocket Connection
```bash
# Using websocat or similar WebSocket client
websocat 'ws://localhost:8000/ws/vsl/skeleton?token=YOUR_JWT&region=bac'

# Send skeleton data
send: {
    "pose_landmarks": [...],
    "left_hand_landmarks": [...],
    "right_hand_landmarks": [...],
    "timestamp": 1712000000.0
}

# Receive translation
receive: {"type": "word", "word": "chào", "confidence": 0.95, ...}
```

---

## 📁 Project Structure

```
server/
├── app/
│   ├── main.py                          # ✅ Updated with new routers
│   ├── pipelines/
│   │   ├── region_training.py           # ✅ NEW: Regional model training
│   │   ├── inference.py                 # BiLSTM model + inference
│   │   ├── user_enrollment.py           # User calibration & fine-tuning
│   │   └── data_processer.py            # Data preprocessing
│   ├── routers/
│   │   ├── vsl_ws.py                    # Original WebSocket (frames)
│   │   ├── vsl_ws_skeleton.py           # ✅ NEW: Skeleton-based WebSocket
│   │   └── enrollment.py                # ✅ NEW: Enrollment endpoints
│   ├── models/
│   │   ├── vsl_bilstm_bac_best.pth      # Regional model
│   │   ├── vsl_bilstm_trung_best.pth    # Regional model
│   │   ├── vsl_bilstm_nam_best.pth      # Regional model
│   │   └── users/
│   │       └── {user_id}_model.pth      # User fine-tuned models
│   └── user_profiles/
│       └── {user_id}.json               # User profile metadata
│
src/
├── app/
│   ├── (clerk)/
│   │   ├── video-call/
│   │   │   └── page.tsx                 # ✅ NEW: Video call component
│   │   ├── sign-in/
│   │   ├── sign-up/
│   │   ├── profile/
│   │   └── enrollment/
│   │       └── page.tsx                 # TODO: Enrollment UI
│   └── layout.tsx
```

---

## 🎓 Key Concepts

### 1. Regional Models vs. Fine-tuned Models
- **Regional Models**: Trained on 3 regions' data, general vocabulary
- **Fine-tuned Models**: Personalized per user, adapts to body metrics & signing style

### 2. Skeleton Data Format
```
Total: 201 dimensions
├── Pose (25 joints × 3 = 75): shoulders, elbows, wrists, spine, etc.
├── Left Hand (21 landmarks × 3 = 63): fingers
└── Right Hand (21 landmarks × 3 = 63): fingers
```

### 3. BiLSTM Architecture
```
Input (60 frames × 201 dims)
    ↓
Input Projection (201 → 256)
    ↓
Bidirectional LSTM (3 layers, 256 hidden)
    ↓
Attention Layer (attend to important frames)
    ↓
Classifier (256 → 490 vocab words)
    ↓
Output: Word + Confidence
```

### 4. Confidence Threshold
- Predictions with confidence < 0.5 are filtered out
- Prevents spam/noise in subtitles

---

## 🚨 Troubleshooting

### Issue 1: "Model not loaded"
```
Error: "Model file not found"
Fix: Ensure region_training.py completed successfully
     Check: ls -la server/app/models/vsl_bilstm_*.pth
```

### Issue 2: "WebSocket connection refused"
```
Error: "Could not connect to ws://localhost:8000"
Fix: 1. Start backend: python -m uvicorn app.main:app
     2. Check CORS origins in .env: ALLOWED_ORIGINS
     3. Verify frontend WebSocket URL
```

### Issue 3: "Token verification failed"
```
Error: "Invalid token: [error]"
Fix: 1. Ensure Clerk is properly configured
     2. Pass correct JWT in WebSocket query: ?token={jwt}
     3. Check token expiration
```

### Issue 4: "No translations being received"
```
Problem: Skeleton data sent but no predictions
Fix: 1. Check confidence filter (> 0.5)
     2. Ensure buffer has 60 frames (2 seconds)
     3. Verify preprocessing matches training pipeline
     4. Check model accuracy: GET /api/enrollment/profile/{user_id}
```

---

## 📈 Performance Tips

1. **Reduce WebSocket Frequency**: Send skeleton every 3 frames (10 FPS) instead of 30 FPS
2. **Batch Predictions**: Process multiple sequences in parallel
3. **Use GPU**: Set `CUDA_VISIBLE_DEVICES=0` for inference acceleration
4. **Cache Models**: Load once, reuse for all users in session
5. **Regional Selection**: Users in same region share base model (memory efficient)

---

## 🔐 Security

1. **JWT Authentication**: All WebSocket connections require valid Clerk JWT
2. **User Isolation**: Fine-tuned models stored per-user
3. **Rate Limiting**: Implement on enrollment endpoints
4. **HTTPS/WSS**: Use https:// and wss:// in production

---

## 📞 Support

For issues or questions:
1. Check this documentation first
2. Review error logs: `server/logs/`
3. Test individual components:
   - Model training: `region_training.py`
   - Enrollment: `/api/enrollment/*`
   - WebSocket: Integration tests
4. Check GitHub issues

---

## Implementation Checklist

- [ ] Train 3 regional models with `region_training.py`
- [ ] Update `server/app/main.py` with new routers ✅
- [ ] Verify FastAPI endpoints running
- [ ] Install `@mediapipe/tasks-vision` in frontend
- [ ] Create `src/app/(clerk)/video-call/page.tsx` ✅
- [ ] Create enrollment UI component
- [ ] Test enrollment workflow
- [ ] Test WebSocket connection
- [ ] Deploy backend to production
- [ ] Configure Clerk authentication
- [ ] Test end-to-end video call with subtitles
- [ ] Performance optimization (if needed)

---

## Next Steps

1. **Train Models**: Start with `region_training.py`
2. **Test Backend API**: Verify all endpoints with curl
3. **Build Enrollment UI**: Create form for body calibration + sample collection
4. **Deploy**: Push to production with Docker
5. **Monitor**: Log predictions and user satisfaction metrics

Good luck! 🚀
