# Hướng Dẫn Tích Hợp VSL AI Server với Next.js

> **Tác giả:** Auto-generated  
> **Ngày cập nhật:** 2026-04-11  
> **Mục đích:** Hướng dẫn FE/BE Next.js kết nối với AI Server để nhận dạng thủ ngữ (VSL) realtime qua WebSocket.

---

## 1. Kiến Trúc Tổng Quan

```
┌──────────────────────────────────────────────────────────────────┐
│  NEXT.JS APP (port 3000)                                        │
│                                                                  │
│  ┌──────────┐    WebRTC P2P     ┌──────────┐                   │
│  │ User A   │ ◄───────────────► │ User B   │                   │
│  │ (ký thủ  │  Google STUN     │ (người   │                    │
│  │  ngữ)    │  :19302          │  nghe)   │                    │
│  └────┬─────┘                  └────┬─────┘                    │
│       │                             │                           │
│       │ MediaPipe (client-side)     │ Web Speech API            │
│       │ → SerializedLandmarks       │ (speech-to-text)          │
│       ▼                             ▼                           │
│  ┌──────────────────────────────────────────┐                  │
│  │          SUBTITLE DISPLAY                │                  │
│  │  🤟 chào → xin lỗi → cảm ơn            │ ← từ AI          │
│  │  🎤 Xin chào bạn, tôi khỏe             │ ← từ Speech      │
│  └──────────────────────────────────────────┘                  │
└───────────────┬──────────────────────────────────────────────────┘
                │ WebSocket (JSON landmarks)
                ▼
┌──────────────────────────────────────────────────────────────────┐
│  VSL AI SERVER - FastAPI (port 8000)                             │
│                                                                  │
│  WS /ws/vsl/landmarks  →  BiLSTM  →  "chào" (0.85)             │
│                                                                  │
│  REST APIs:                                                      │
│    POST /api/enrollment/calibrate                                │
│    POST /api/enrollment/finetune                                 │
│    GET  /api/enrollment/status/{user_id}                         │
│    GET  /health                                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 2. Hai Chế Độ WebSocket

AI Server cung cấp **2 endpoint WebSocket**:

| Endpoint            | Chế độ                | Client gửi                 | Khi nào dùng                                                    |
| ------------------- | --------------------- | -------------------------- | --------------------------------------------------------------- |
| `/ws/vsl`           | **JPEG mode**         | Binary JPEG frame          | FE **không** chạy MediaPipe, server tự extract landmarks từ ảnh |
| `/ws/vsl/landmarks` | **Landmarks mode** ⭐ | JSON `SerializedLandmarks` | FE **đã** chạy MediaPipe client-side, gửi landmarks trực tiếp   |

> [!IMPORTANT]
> **Nên dùng `/ws/vsl/landmarks`** (Landmarks mode) vì:
>
> - Tiết kiệm bandwidth (JSON ~2KB vs JPEG ~20KB/frame)
> - Server không cần chạy MediaPipe → nhẹ hơn, scale tốt hơn
> - Latency thấp hơn

---

## 3. Data Format — `SerializedLandmarks`

### 3.1. TypeScript Interfaces (FE đã có)

```typescript
/** Extracted face-region data from the 478-point face mesh. */
export interface SerializedFace {
	lE: [number, number, number][]; // Left eye contour — 16 points
	rE: [number, number, number][]; // Right eye contour — 16 points
	lEb: [number, number, number][]; // Left eyebrow — 10 points
	rEb: [number, number, number][]; // Right eyebrow — 10 points
	m: [number, number, number][]; // Mouth / lips contour — 49 points
}

/** Compact landmark payload — safe to JSON.stringify and send over WS. */
export interface SerializedLandmarks {
	f: SerializedFace | null; // Face regions
	p: [number, number, number, number][] | null; // 33 pose [x, y, z, visibility]
	l: [number, number, number][] | null; // 21 left-hand [x, y, z]
	r: [number, number, number][] | null; // 21 right-hand [x, y, z]
	t: number; // timestamp
}
```

### 3.2. Server sử dụng những field nào?

| Field                |   Sử dụng?   | Chi tiết                                                                         |
| -------------------- | :----------: | -------------------------------------------------------------------------------- |
| **`p`** (pose)       |  ✅ **CÓ**   | Lấy **25 điểm đầu** từ 33 pose landmarks. Chỉ dùng `[x, y, z]`, bỏ `visibility`. |
| **`l`** (left hand)  |  ✅ **CÓ**   | Dùng toàn bộ **21 điểm** `[x, y, z]`                                             |
| **`r`** (right hand) |  ✅ **CÓ**   | Dùng toàn bộ **21 điểm** `[x, y, z]`                                             |
| **`f`** (face)       | ❌ **KHÔNG** | Model không sử dụng face data. Gửi hay không đều OK.                             |
| **`t`** (timestamp)  | ❌ **KHÔNG** | Server không cần. Gửi hay không đều OK.                                          |

> [!NOTE]
> Model AI sử dụng tổng cộng **67 landmarks × 3 tọa độ = 201 dimensions**:
>
> - 25 pose (upper body) × 3 = 75 dims
> - 21 left hand × 3 = 63 dims
> - 21 right hand × 3 = 63 dims

### 3.3. Pose Landmarks — 25 Upper Body Points

Server chỉ lấy **25 điểm đầu** từ 33 pose landmarks của MediaPipe:

```
Index │ Tên                    │ Ghi chú
──────┼────────────────────────┼──────────────────
  0   │ nose                   │
  1   │ left_eye_inner         │
  2   │ left_eye               │
  3   │ left_eye_outer         │
  4   │ right_eye_inner        │
  5   │ right_eye              │
  6   │ right_eye_outer        │
  7   │ left_ear               │
  8   │ right_ear              │
  9   │ mouth_left             │
 10   │ mouth_right            │
 11   │ left_shoulder          │ ⭐ Dùng để normalize
 12   │ right_shoulder         │ ⭐ Dùng để normalize
 13   │ left_elbow             │
 14   │ right_elbow            │
 15   │ left_wrist             │
 16   │ right_wrist            │
 17   │ left_pinky             │
 18   │ right_pinky            │
 19   │ left_index             │
 20   │ right_index            │
 21   │ left_thumb             │
 22   │ right_thumb            │
 23   │ left_hip               │
 24   │ right_hip              │
```

> [!TIP]
> FE gửi đủ 33 điểm cũng không sao. Server tự cắt lấy 25 điểm đầu.

---

## 4. WebSocket API — `/ws/vsl/landmarks`

### 4.1. Kết Nối

```
ws://<AI_SERVER>:8000/ws/vsl/landmarks?token=<JWT>&region=bac
```

**Query parameters:**

| Param    | Bắt buộc | Mô tả             | Giá trị                                   |
| -------- | :------: | ----------------- | ----------------------------------------- |
| `token`  |    ✅    | JWT token (Clerk) | string                                    |
| `region` |    ❌    | Vùng miền model   | `"bac"` (default) \| `"nam"` \| `"trung"` |

### 4.2. Luồng Giao Tiếp

```
Client                          Server
  │                                │
  │──── WS Connect ───────────────►│
  │                                │
  │◄── {"type":"status",           │
  │     "status":"ready",          │
  │     "region":"bac",            │
  │     "mode":"landmarks"} ──────│
  │                                │
  │──── JSON.stringify({           │
  │       p: [[x,y,z,v], ...],    │  (gửi liên tục ~10fps)
  │       l: [[x,y,z], ...],      │
  │       r: [[x,y,z], ...],      │
  │       f: {...} | null,         │
  │       t: 123456789             │
  │     }) ───────────────────────►│
  │                                │
  │◄── {"type":"word",             │  (khi detect được từ)
  │     "word":"chào",             │
  │     "confidence": 0.85,        │
  │     "region":"bac",            │
  │     "timestamp": 1712345678.9} │
  │                                │
  │◄── {"type":"error",            │  (nếu lỗi)
  │     "message":"..."} ─────────│
  │                                │
```

### 4.3. Server Response Messages

**Kết nối thành công:**

```json
{
	"type": "status",
	"status": "ready",
	"region": "bac",
	"mode": "landmarks"
}
```

**Nhận diện được từ:**

```json
{
	"type": "word",
	"word": "chào",
	"confidence": 0.853,
	"region": "bac",
	"timestamp": 1712345678.9
}
```

**Lỗi:**

```json
{
	"type": "error",
	"message": "Model load failed: ..."
}
```

### 4.4. WebSocket Close Codes

| Code   | Ý nghĩa                            |
| ------ | ---------------------------------- |
| `4001` | Token không hợp lệ                 |
| `4002` | Region không hợp lệ                |
| `4008` | Timeout (không gửi data trong 30s) |

---

## 5. Code Mẫu Next.js

### 5.1. React Hook: `useVSLLandmarks.ts`

```typescript
// hooks/useVSLLandmarks.ts

import { useRef, useCallback, useState, useEffect } from 'react';

const AI_SERVER_WS = process.env.NEXT_PUBLIC_VSL_AI_WS || 'ws://localhost:8000';

interface VSLWord {
	word: string;
	confidence: number;
	region: string;
	timestamp: number;
}

interface UseVSLLandmarksOptions {
	token: string;
	region?: 'bac' | 'nam' | 'trung';
	onWord?: (w: VSLWord) => void;
	onError?: (msg: string) => void;
	onStatusChange?: (connected: boolean) => void;
}

export function useVSLLandmarks({
	token,
	region = 'bac',
	onWord,
	onError,
	onStatusChange,
}: UseVSLLandmarksOptions) {
	const wsRef = useRef<WebSocket | null>(null);
	const [connected, setConnected] = useState(false);
	const [ready, setReady] = useState(false);

	// Kết nối WebSocket
	const connect = useCallback(() => {
		if (!token || wsRef.current) return;

		const url = `${AI_SERVER_WS}/ws/vsl/landmarks?token=${encodeURIComponent(token)}&region=${region}`;
		const ws = new WebSocket(url);
		wsRef.current = ws;

		ws.onopen = () => {
			setConnected(true);
			onStatusChange?.(true);
			console.log('[VSL] WebSocket connected');
		};

		ws.onmessage = (event) => {
			try {
				const msg = JSON.parse(event.data);

				switch (msg.type) {
					case 'status':
						if (msg.status === 'ready') {
							setReady(true);
							console.log(
								`[VSL] Ready | region=${msg.region} mode=${msg.mode}`
							);
						}
						break;

					case 'word':
						onWord?.({
							word: msg.word,
							confidence: msg.confidence,
							region: msg.region,
							timestamp: msg.timestamp,
						});
						break;

					case 'error':
						onError?.(msg.message);
						console.error('[VSL] Server error:', msg.message);
						break;
				}
			} catch (e) {
				console.error('[VSL] Parse error:', e);
			}
		};

		ws.onclose = (event) => {
			setConnected(false);
			setReady(false);
			wsRef.current = null;
			onStatusChange?.(false);
			console.log(
				`[VSL] WebSocket closed: code=${event.code} reason=${event.reason}`
			);
		};

		ws.onerror = (event) => {
			console.error('[VSL] WebSocket error:', event);
			onError?.('WebSocket connection error');
		};
	}, [token, region, onWord, onError, onStatusChange]);

	// Ngắt kết nối
	const disconnect = useCallback(() => {
		wsRef.current?.close();
		wsRef.current = null;
		setConnected(false);
		setReady(false);
	}, []);

	// Gửi landmarks — GỌI HÀM NÀY MỖI FRAME (~10fps)
	const sendLandmarks = useCallback((landmarks: SerializedLandmarks) => {
		if (wsRef.current?.readyState !== WebSocket.OPEN) return;
		wsRef.current.send(JSON.stringify(landmarks));
	}, []);

	// Cleanup khi unmount
	useEffect(() => () => disconnect(), [disconnect]);

	return {
		connect,
		disconnect,
		sendLandmarks,
		connected,
		ready,
	};
}

// ─── Type definitions ───────────────────────────────────────────

export interface SerializedFace {
	lE: [number, number, number][];
	rE: [number, number, number][];
	lEb: [number, number, number][];
	rEb: [number, number, number][];
	m: [number, number, number][];
}

export interface SerializedLandmarks {
	f: SerializedFace | null;
	p: [number, number, number, number][] | null;
	l: [number, number, number][] | null;
	r: [number, number, number][] | null;
	t: number;
}
```

### 5.2. Sử Dụng Trong Component

```tsx
// components/VideoCall.tsx

import { useRef, useState } from 'react';
import { useVSLLandmarks, SerializedLandmarks } from '@/hooks/useVSLLandmarks';

export default function VideoCall({
	userToken,
	signalingSocket,
	remoteUserId,
}) {
	const [subtitles, setSubtitles] = useState<string[]>([]);
	const localVideoRef = useRef<HTMLVideoElement>(null);

	const { connect, disconnect, sendLandmarks, connected, ready } =
		useVSLLandmarks({
			token: userToken,
			region: 'bac',
			onWord: (w) => {
				console.log(
					`✅ Detected: "${w.word}" (${(w.confidence * 100).toFixed(1)}%)`
				);

				// Thêm vào subtitle
				setSubtitles((prev) => [...prev.slice(-8), w.word]);

				// Gửi cho đối phương qua signaling
				signalingSocket?.emit('subtitle', {
					to: remoteUserId,
					text: w.word,
					type: 'sign',
					confidence: w.confidence,
				});
			},
			onError: (msg) => {
				console.error('VSL Error:', msg);
			},
		});

	// Khi bắt đầu call → connect WS
	const startRecognition = () => {
		connect();
	};

	// MediaPipe detect callback — GỌI MỖI FRAME
	const onMediaPipeResults = (landmarks: SerializedLandmarks) => {
		sendLandmarks(landmarks);
	};

	return (
		<div>
			<video ref={localVideoRef} autoPlay muted />

			{/* Subtitle bar */}
			<div className="subtitle-bar">
				<span className="status">
					{connected
						? ready
							? '🟢 AI Ready'
							: '🟡 Loading...'
						: '🔴 Disconnected'}
				</span>
				<div className="sign-subtitle">🤟 {subtitles.join(' → ')}</div>
			</div>

			<button onClick={startRecognition} disabled={connected}>
				{connected ? 'Connected' : 'Start VSL Recognition'}
			</button>
		</div>
	);
}
```

### 5.3. Kết Hợp Với MediaPipe Client-Side

```typescript
// utils/mediapipe.ts
// Ví dụ extract landmarks từ MediaPipe và gửi qua hook

import { SerializedLandmarks, SerializedFace } from '@/hooks/useVSLLandmarks';

/**
 * Convert MediaPipe Holistic results → SerializedLandmarks
 * Gọi hàm này trong MediaPipe onResults callback.
 */
export function serializeLandmarks(
	results: any, // MediaPipe HolisticResults
	timestamp: number
): SerializedLandmarks {
	// Pose: 33 điểm [x, y, z, visibility]
	let p: [number, number, number, number][] | null = null;
	if (results.poseLandmarks) {
		p = results.poseLandmarks.map((lm: any) => [
			lm.x,
			lm.y,
			lm.z,
			lm.visibility ?? 0,
		]);
	}

	// Left hand: 21 điểm [x, y, z]
	let l: [number, number, number][] | null = null;
	if (results.leftHandLandmarks) {
		l = results.leftHandLandmarks.map((lm: any) => [lm.x, lm.y, lm.z]);
	}

	// Right hand: 21 điểm [x, y, z]
	let r: [number, number, number][] | null = null;
	if (results.rightHandLandmarks) {
		r = results.rightHandLandmarks.map((lm: any) => [lm.x, lm.y, lm.z]);
	}

	// Face: optional, server KHÔNG dùng nhưng vẫn có thể gửi
	let f: SerializedFace | null = null;
	// ... (serialize face nếu cần)

	return { f, p, l, r, t: timestamp };
}
```

### 5.4. Ví Dụ Một Frame Data Thực Tế

```json
{
	"p": [
		[0.512, 0.234, -0.021, 0.99],
		[0.518, 0.22, -0.025, 0.98],
		[0.52, 0.222, -0.024, 0.97],
		"... (33 phần tử tổng cộng)"
	],
	"l": [
		[0.62, 0.51, -0.015],
		[0.625, 0.49, -0.018],
		"... (21 phần tử tổng cộng)"
	],
	"r": [
		[0.38, 0.52, -0.012],
		[0.375, 0.5, -0.016],
		"... (21 phần tử tổng cộng)"
	],
	"f": null,
	"t": 1712345678900
}
```

> [!NOTE]
> **Giá trị tọa độ:** MediaPipe trả về normalized `[0, 1]` range — `x` và `y` là tỷ lệ so với kích thước ảnh, `z` là depth tương đối. **GỬI NGUYÊN, KHÔNG CẦN SCALE.**

---

## 6. So Sánh 2 Mode: JPEG vs Landmarks

| Tiêu chí      |        `/ws/vsl` (JPEG)         |      `/ws/vsl/landmarks` ⭐       |
| ------------- | :-----------------------------: | :-------------------------------: |
| Client gửi    |       Binary JPEG (~20KB)       |         JSON text (~2KB)          |
| Bandwidth     |     🔴 Cao (200KB/s @10fps)     |         🟢 Thấp (20KB/s)          |
| Server load   |     🔴 Cao (chạy MediaPipe)     |      🟢 Thấp (chỉ inference)      |
| Latency       |          🟡 Trung bình          |              🟢 Thấp              |
| FE complexity | 🟢 Đơn giản (chỉ capture frame) | 🟡 Cần chạy MediaPipe client-side |
| Accuracy      |           Giống nhau            |            Giống nhau             |

---

## 7. Environment Variables

### Next.js (`.env.local`):

```env
NEXT_PUBLIC_VSL_AI_WS=ws://localhost:8000
```

### AI Server (`.env`):

```env
ALLOWED_ORIGINS=http://localhost:3000,https://your-domain.com
```

---

## 8. Cách Chạy

```bash
# Terminal 1 — AI Server:
cd server
uvicorn app.main:app --host 0.0.0.0 --port 8000

# Terminal 2 — Next.js App:
cd your-nextjs-project
npm run dev
```

**Test kết nối:**

```bash
curl http://localhost:8000/health
# → {"status":"ok","version":"3.0.0"}
```

---

## 9. Lưu Ý Quan Trọng

> [!WARNING]
>
> ### JWT Authentication
>
> Server hiện dùng **Clerk JWT** (verify qua `api.clerk.dev`).  
> Nếu Next.js dùng auth khác (NextAuth, Supabase...), cần sửa hàm `verify_clerk_token()` trong `server/app/routers/vsl_ws.py`.  
> Hoặc **tạm bypass auth để test nhanh**.

> [!IMPORTANT]
>
> ### Frame Rate
>
> Gửi **~10fps** là đủ. Gửi nhiều hơn chỉ tốn tài nguyên.  
> Server sử dụng **motion detection** để tự detect khi nào user bắt đầu/kết thúc ký, nên không cần lo về timing.

> [!TIP]
>
> ### Khi tay không visible
>
> Nếu MediaPipe không detect được tay → gửi `l: null` hoặc `r: null`.  
> Server sẽ tự fill với zeros (tay ở vị trí neutral). Đây là behavior bình thường.

> [!NOTE]
>
> ### Timeout
>
> Nếu client không gửi data trong **30 giây**, server sẽ tự đóng WebSocket (code `4008`).  
> Nên gửi ít nhất 1 frame mỗi 20s kể cả khi user không ký (gửi null hands cũng được).

### Label Format

Từ trong model **KHÔNG có dấu cách**:

- `"xinlỗi"` chứ không phải `"xin lỗi"`
- `"chàomừng"` chứ không phải `"chào mừng"`

**Khi hiển thị subtitle, nên tự thêm dấu cách nếu cần.**

---

## 10. Checklist Tích Hợp

- [ ] Setup env var `NEXT_PUBLIC_VSL_AI_WS`
- [ ] Chạy MediaPipe client-side (hoặc dùng JPEG mode)
- [ ] Implement `useVSLLandmarks` hook (hoặc adapt theo code mẫu)
- [ ] Kết nối WS khi user join video call
- [ ] Gửi landmarks mỗi frame (~10fps)
- [ ] Handle `"word"` message → hiển thị subtitle
- [ ] Handle `"error"` message → hiển thị lỗi
- [ ] Handle reconnect khi WS bị đóng
- [ ] Gửi subtitle cho đối phương qua signaling
- [ ] Test với AI Server chạy local

---

## 11. REST APIs (Enrollment — Optional)

### Calibrate body (Step 1)

```
POST /api/enrollment/calibrate
Content-Type: multipart/form-data

Fields: token, region, video (MP4 ~30s)
```

### Fine-tune model (Step 2)

```
POST /api/enrollment/finetune
Content-Type: multipart/form-data

Fields: token, samples (JSON file)
```

### Check status

```
GET /api/enrollment/status/{user_id}?token=<JWT>
```

> Chi tiết đầy đủ xem file `INTEGRATION_GUIDE.txt` (phiên bản cũ).
