# Kiến trúc Sản phẩm & Ứng dụng Di động Flutter — SignConnect Revival (iOS & Android)

> **Mục tiêu tài liệu**: Thiết kế lại **SignConnect** từ một bản demo khóa luận web gọi video 1-1 thành một **ứng dụng di động thương mại (Flutter — Apple App Store & Google Play)** đóng vai trò **thông dịch viên Ngôn ngữ Ký hiệu Việt Nam (VSL) hàng ngày** cho người Khiếm Thính, nghe kém và suy giảm khả năng nói.
>
> **Đồng bộ kiến trúc**: Mọi đặc tả API/WebSocket, định dạng vector landmark (`v1_226`), tốc độ khung hình (`15 FPS`), độ dài chuỗi (`TARGET_FRAMES = 60`), bộ từ vựng Phase 1 (**80 ký hiệu cốt lõi + 1 lớp `background` = 81 lớp**) và chiến lược **Offline-First Hybrid (On-Device MediaPipe Tasks + TFLite/ONNX INT8 + Cloud WS)** trong tài liệu này được đồng bộ trực tiếp với tài liệu `docs/revival/01-ai-vsl-architecture.md`.

---

## 0. Kiểm toán Hiện trạng Prototype Web & Lý do Chuyển sang Flutter Native

Trước khi thiết kế ứng dụng di động, bảng dưới đây tổng hợp các điểm thực tế đã xác minh trực tiếp trong mã nguồn hiện tại (`src/` và `server/`) và lý do không thể đóng gói trực tiếp bản web hiện tại để bán trên App Store / Google Play:

| Thành phần trong Repo | Hiện trạng đã xác minh trong mã nguồn | Hạn chế khi thương mại hóa di động | Hướng giải quyết trong Flutter App |
|---|---|---|---|
| **Luồng chính (`VideoCalling.tsx`, `SocketContext.tsx`)** | Tập trung duy nhất vào gọi video P2P 1-1 (`simple-peer`) giữa 2 tài khoản cùng cài web app. **Không có Text-to-Speech (TTS)** ở frontend (chỉ có `gTTS` trong `server/requirements.txt` không nối vào luồng live). | Người Khiếm Thính không thể dùng để nói chuyện trực tiếp ngoài đời (bác sĩ, thu ngân, tài xế, người lạ không cài app). | Đổi trọng tâm sang **Mode 1: Face-to-Face Live Interpreter** (1 máy duy nhất, VSL → Text + **Vietnamese TTS**, Hearing Speech → Phụ đề lớn) + **Quick-Phrase / Emergency Board**. |
| **WebRTC NAT Traversal (`SocketContext.tsx:243-253`)** | Chỉ cấu hình 5 server Google STUN (`stun.l.google.com:19302` .. `stun4`), **không có TURN server**. | Thất bại kết nối thường xuyên trên mạng 4G/5G CGNAT của nhà mạng Việt Nam (Viettel, VNPT, MobiFone). | Mode 3 (Video Call — Phase 2) dùng `flutter_webrtc` kèm Managed TURN (Cloudflare Calls / LiveKit / Coturn SG-VN). |
| **Luồng nhận diện VSL (`VideoCalling.tsx:45-49, 388-416`, `useVSLFrames.ts`)** | `VideoCalling.tsx` chụp ảnh từ `<canvas>` (`CAPTURE_WIDTH = 480`, `JPEG_QUALITY = 0.6`, `CAPTURE_INTERVAL_MS = 66` ms ≈ 15 FPS) gửi binary lên `/ws/vsl`. `useVSLFrames.ts:36` khóa cứng `PINNED_REGION = 'bac'` vì model `nam`/`trung` bị lỗi. `useHolisticCamera.ts` chỉ dùng để vẽ preview vì gây **train/serve skew** giữa MediaPipe Tasks và Python `mp.solutions.holistic`. | Đẩy JPEG 15 FPS liên tục tốn băng thông 4G (~225–375 KB/s), ngốn CPU server (~$1.5–4/MAU), không chạy được khi mất mạng/vào bệnh viện sóng yếu. | **Offline-First Hybrid**: Dùng chung **MediaPipe Tasks** (`PoseLandmarker` + `HandLandmarker`) ở cả training lẫn mobile + **TFLite/ONNX INT8** on-device cho 80 từ cốt lõi ($0 server GPU, chạy offline). Cloud chỉ nhận vector landmarks `v1_226` khi cần mở rộng. |
| **Speech-to-Text (`useDeepgramSTT.ts:45-62`, `src/app/api/deepgram/token/route.ts`)** | Cấu hình rất tốt cho tiếng Việt: Deepgram `nova-3`, `language: 'vi'`, `linear16` 16kHz mono, `utterance_end_ms: 1000`, `endpointing: 300`, `smart_format: true`, `punctuate: true`. Token mint qua `/api/deepgram/token` (dev trả thẳng `DEEPGRAM_KEY`, prod gọi `deepgram.auth.grantToken()`). | Chạy Deepgram cho mọi user miễn phí sẽ lỗ nặng về biên lợi nhuận (COGS); bản dev lộ API key. | **2 tầng STT**: Free tier dùng OS native `speech_to_text` ($0); Pro tier dùng Deepgram Nova-3 qua `POST /api/v1/stt/token` (token ngắn hạn 60–120s, không bao giờ trả master key). |
| **Onboarding & Enrollment (`PreloadRecognitionModal.tsx`, `CalibrationStep.tsx`, `enrollment_ws.py`)** | Modal khóa màn hình hỏi *"Bạn có phải người Khiếm Thính không?"*; `FineTuningStep` đang bị comment rỗng (`<></>` tại `PreloadRecognitionModal.tsx:218-224`); `enrollment_ws.py:374-396` có lỗi logic auto-skip nhưng vẫn gửi tiếp event `retry`; nhãn từ trong `WORD_VIDEO_MAP` bị dính không dấu cách (`xinlỗi`, `giúpđỡ`, `ănuống`). | Ma sát cao lúc mở app, dễ bị Apple từ chối (Guideline 2.1 — tính năng chưa hoàn thiện & Guideline 5.1.1(v) — ép đăng nhập/khai báo sức khỏe nhạy cảm). | **Zero-Friction Guest Mode**: mở app vào ngay màn hình Thông dịch; bỏ modal khóa; mọi nhãn hiển thị tiếng Việt có dấu cách chuẩn (`Xin lỗi`, `Giúp đỡ`); Calibration chỉ là tùy chọn trong Cài đặt. |
| **Backend AI Routers (`server/app/main.py`, `vsl_ws.py`, `vsl_ws_skeleton.py`, `enrollment.py`)** | Truyền Clerk JWT qua query string `?token=...` (rò rỉ vào access log); dùng chung singleton `_base_engines[region]` gây race condition giữa nhiều user; `vsl_ws.py` và `enrollment.py` định nghĩa **trùng route** `/api/enrollment/calibrate` và `/api/enrollment/finetune`; `vsl_ws_skeleton.py:260` gọi `engine.predict_sequence()` vốn **không tồn tại** trong `inference.py`; keepalive JPEG dùng gói rác 1-byte `[0]` mỗi 20s. | Không thể phục vụ nhiều thiết bị di động đồng thời, mất an toàn xác thực, dễ crash khi tải thực tế. | Chuẩn hóa hoàn toàn sang hợp đồng **v1** (`/ws/v1/vsl/stream`, `/api/v1/...`), xác thực Bearer Header / Auth frame, cô lập session trên server, heartbeat JSON `ping`/`pong`. |
| **Database Schema (`src/prisma/schema.prisma`)** | Chỉ có `User`, `UserArea` (`Nam`/`Trung`/`Bac`), `Friendship`, `Message`, `CallLog`, `Conversation`. | Thiếu bảng lưu gói cước/entitlement, câu nhanh cá nhân hóa, tiến trình dịch video clip. | Giữ nguyên schema xã hội cho Phase 2 (Video Call); Phase 1 lưu dữ liệu cá nhân (Quick Phrases, lịch sử hội thoại) cục bộ bằng **Drift (SQLite)** để đảm bảo riêng tư & offline-first. |

---

## 1. Tái thiết kế Sản phẩm (Product Redesign): Từ "Demo Gọi Video" sang "Thông dịch viên Đời sống Hàng ngày"

### 1.1. Định vị giá trị cốt lõi (Core Product Shift)

Sai lầm phổ biến nhất của các đề tài nhận diện ngôn ngữ ký hiệu là xây dựng một mạng xã hội gọi video: **nó đòi hỏi cả hai bên đều phải cài app và kết bạn trước**. Trong thực tế, 90% rào cản giao tiếp hàng ngày của người Khiếm Thính, nghe kém hoặc người mất khả năng nói (sau đột quỵ, phẫu thuật thanh quản) xảy ra **trực diện với người nghe không cài ứng dụng**:
- Khám bệnh tại bệnh viện, mua thuốc tại nhà thuốc.
- Thanh toán tại siêu thị, cửa hàng tiện lợi, ngân hàng, cơ quan hành chính.
- Đi xe công nghệ (Grab/Xanh SM), hỏi đường, gọi món.
- Giao tiếp nhanh với đồng nghiệp, hàng xóm, người thân không biết VSL.

**Nguyên tắc thiết kế của SignConnect Mobile**:
1. **Một thiết bị duy nhất — Mở là dùng ngay (Single-Device, Instant Launch)**: Mở app trong < 1.5 giây vào thẳng màn hình thông dịch; hỗ trợ **Guest Mode** (không bắt đăng ký tài khoản cho các tính năng cốt lõi & khẩn cấp).
2. **An toàn 100% nhờ cơ chế dự phòng đa tầng (Graceful Degradation)**: AI nhận diện VSL Phase 1 phục vụ trung thực **80 ký hiệu cốt lõi** (Chào hỏi, Y tế/Khẩn cấp, Mua sắm/Di chuyển, Gia đình/Hỏi đáp). Khi ánh sáng yếu, góc camera hẹp, hoặc từ nằm ngoài 80 ký hiệu, người dùng chuyển sang **Quick-Phrase / Emergency Board** hoặc **Type-to-Speak** chỉ bằng **1 chạm** — đảm bảo không bao giờ bị "đứng hình" giữa cuộc hội thoại thật.
3. **Thiết kế ưu tiên cộng đồng Khiếm Thính (Deaf-First UX)**: Mọi trạng thái hệ thống (đang nghe, đang nhận diện ký hiệu, AI không chắc chắn, mất mạng) phải thể hiện bằng **tín hiệu thị giác + rung xúc giác (Haptic)** thay vì chỉ dựa vào âm thanh.

---

### 1.2. Ba chế độ hoạt động (Product Modes)

#### Mode 1 (Hero / MVP — Phase 1): Face-to-Face Live Interpreter (Thông dịch Trực diện)

Đây là màn hình chính (Tab 1) khi mở ứng dụng, thiết kế tối ưu cho tương tác mặt đối mặt giữa 1 người dùng VSL và 1 người nghe:

1. **Bố cục Split-Screen & Chế độ Lật 180° (Face-to-Face Flip Mode)**:
   - **Nửa trên (Vùng dành cho Người Nghe)**: Hiển thị câu tiếng Việt đã dịch từ VSL với cỡ chữ lớn (`28sp–44sp`), nút **Lật 180°** để đặt điện thoại trên bàn (bàn khám bệnh, quầy ngân hàng) cho người đối diện đọc trực tiếp, kèm nút **Đọc to (TTS)** và **Đọc lại**.
   - **Nửa dưới (Vùng dành cho Người Khiếm Thính)**: Khung Camera thu VSL (có khung hướng dẫn giữ vai & 2 tay trong tầm nhìn + đèn báo trạng thái `Đang chờ` / `Đang ký hiệu` / `Đã nhận diện`) và hộp **Phụ đề Giọng nói Người nghe** (STT) nền tương phản cao (WCAG AAA ≥ 7:1).
   - **Chuyển nhanh Camera Trước / Sau**:
     - *Camera trước (mặc định)*: Người Khiếm Thính tự đặt/cầm máy quay mình, màn hình xoay hướng về phía họ, loa ngoài phát giọng nói TTS cho người đối diện nghe.
     - *Camera sau*: Người nghe (bác sĩ, nhân viên ngân hàng) cầm máy quay người Khiếm Thính và đọc kết quả trực tiếp trên màn hình.

2. **Luồng A — VSL → Văn bản Tiếng Việt & Giọng nói (Deaf → Hearing)**:
   - Camera thu khung hình @ **15 FPS** → **On-Device MediaPipe Tasks** tách khung xương `v1_226` → **On-Device TFLite/ONNX INT8** nhận diện tức thời (80 từ cốt lõi + `background`, hoạt động hoàn toàn offline).
   - Khi có kết nối mạng và người dùng bật chế độ nâng cao (Pro / Phase 2): stream landmarks `v1_226` lên Cloud WS (`/ws/v1/vsl/stream`) để dùng từ vựng mở rộng hoặc bộ ghép câu LLM (`sentence`).
   - **Xử lý Độ tin cậy (Confidence-Aware UX — đồng bộ Cổng An toàn Y tế với `01-ai-vsl-architecture.md`)**:
     - `confidence ≥ 0.65` và `margin ≥ 0.20`: Tự động thêm từ (đã có dấu cách tiếng Việt chuẩn, ví dụ `"xin lỗi"`, `"đau bụng"`) vào thanh câu hiện tại; nếu bật **Auto-Speak**, tự động đọc TTS sau khoảng lặng hoặc khi user nhấn nút **Phát âm**.
     - `0.40 ≤ confidence < 0.65` hoặc `margin < 0.20`: **Bắt buộc từ chối phát loa TTS tự động** (Abstain), chỉ hiển thị **3 thẻ gợi ý nhanh (Top-3 Candidate Chips)** ngay phía trên thanh điều khiển để người Khiếm Thính chạm xác nhận trong 1 nhịp — tránh đọc sai gây hiểu nhầm nghiêm trọng (đặc biệt trong bối cảnh y tế!).
     - `confidence < 0.40` hoặc lớp `background`: Bỏ qua im lặng, không xả chữ rác.
   - **Vietnamese Text-to-Speech (TTS)**:
     - Dùng `flutter_tts` (iOS `AVSpeechSynthesizer` giọng `vi-VN` Linh / Android Google TTS `vi-VN`), cho phép chỉnh tốc độ đọc (`0.8x–1.2x`), chọn giọng Nam/Nữ (nếu OS hỗ trợ), tự động đẩy âm thanh ra **Loa ngoài (Speakerphone)** với âm lượng rõ ràng.
     - **Chống lặp âm (Acoustic Echo Prevention)**: Bắt buộc tạm ngắt luồng nhận diện giọng nói STT trong lúc TTS đang phát + thêm cửa sổ bảo vệ `350ms` sau khi TTS kết thúc (`onCompletion`), tránh việc micro tự thu lại giọng TTS của chính điện thoại và hiện thành phụ đề của người đối diện.

3. **Luồng B — Giọng nói Người nghe → Phụ đề Lớn (Hearing → Deaf)**:
   - Nút **Micro (Nghe đối phương)** cỡ lớn (`56x56dp`), có thể bật chế độ **Nghe liên tục (Continuous)** hoặc **Nhấn giữ để nghe (Push-to-Listen)** khi ở môi trường ồn.
   - **Chiến lược 2 tầng tối ưu chi phí (kèm Client-Side VAD)**:
     - **Free Tier**: Dùng OS Native STT (`speech_to_text`: Apple Speech Framework / Android SpeechRecognizer) không giới hạn với chi phí server **$0**, kèm **15 phút/tháng dùng thử Deepgram Nova-3** (khi hết hạn mức server trả HTTP `402`/`429` và app tự động fallback mượt về OS STT).
     - **Plus / Pro Max Tier**: Kết nối **Deepgram Nova-3 (`language=vi`)** qua PCM `linear16` 16kHz mono (giữ nguyên bộ tham số đã chứng minh hiệu quả trong `src/hooks/useDeepgramSTT.ts`: `utterance_end_ms: 1000`, `endpointing: 300`, `interim_results: true`, `vad_events: true`, `smart_format: true`, `punctuate: true`), giúp tăng mạnh độ chính xác khi có tiếng ồn đường phố, bệnh viện hoặc nhiều giọng vùng miền.
     - **Client-Side VAD (Silero VAD / On-Device Speech Gate)**: Bắt buộc lọc khoảng lặng ngay trên thiết bị (kèm pre-roll `200ms` để không cắt mất âm tiết đầu) trước khi đẩy PCM lên Deepgram WSS, cắt giảm **~40% thời lượng im lặng** bị tính cước và giữ biên lợi nhuận gộp như dự toán trong `03-seo-aso-monetization-plan.md`.
   - Hiển thị interim text màu xám nhạt cập nhật theo thời gian thực và chuyển sang chữ đậm tương phản cao khi `isFinal = true` (kế thừa logic `createTranscriptHandler` từ `src/lib/utilities/transcriptHandler.ts`).

4. **Luồng C — Safety Net 100% Offline: Quick-Phrase / Emergency Board & Type-to-Speak**:
   - Luôn truy cập được chỉ bằng **1 chạm** từ thanh đáy hoặc nút SOS trên màn hình Interpreter, hoạt động **100% không cần mạng, không cần camera**.
   - **Bảng Câu Nhanh theo ngữ cảnh (Quick-Phrase Board)**:
     - *Khẩn cấp & Y tế (Màu đỏ tương phản cao)*: `"Tôi là người Khiếm Thính. Xin hãy nói chậm hoặc nhìn vào màn hình."`, `"Tôi bị đau ngực / khó thở — Xin gọi cấp cứu 115"`, `"Tôi bị dị ứng thuốc..."`, kèm **Thẻ Thông Tin Y Tế Khẩn Cấp (ICE Card)** (nhóm máu, bệnh nền, số điện thoại người thân).
     - *Mua sắm & Thanh toán*: `"Cái này bao nhiêu tiền?"`, `"Tôi muốn thanh toán chuyển khoản QR"`, `"Cho tôi hóa đơn"`.
     - *Di chuyển & Giao tiếp hàng ngày*: `"Xin cảm ơn"`, `"Xin lỗi, bạn có thể nhắc lại chậm hơn không?"`, `"Cho tôi xuống ở phía trước"`.
     - *Câu của tôi (Custom Phrases)*: Cho phép người dùng tự thêm, ghim lên đầu, sắp xếp theo thư mục, lưu cục bộ trong SQLite (Drift).
   - **Type-to-Speak & Full-Screen Flashcard**:
     - Gõ văn bản nhanh → chạm **Phát loa (TTS)** hoặc chạm **Phóng to toàn màn hình (Flashcard Mode)** hiển thị chữ cực lớn (tự xoay ngang, nền đen chữ vàng/trắng) để đưa cho tài xế, thu ngân hoặc bác sĩ đọc khi không gian quá ồn.

---

#### Mode 2 (MVP / v1.1): Video Clip Translator (Dịch Video Ngôn ngữ Ký hiệu)

Giải quyết nhu cầu dịch các video hướng dẫn, tin nhắn video từ người thân hoặc tự quay một đoạn ký hiệu trọn vẹn rồi gửi cho người nghe:

1. **Đầu vào**: Chọn video có sẵn từ thư viện (`MP4`/`MOV`, tối đa `60 giây` / `50 MB`) bằng System Photo Picker, hoặc quay mới trực tiếp trong app.
2. **Hai đường xử lý (Local & Cloud)**:
   - **On-Device Quick Translate (Free / Riêng tư tuyệt đối)**: Giải mã video @ 15 FPS trên máy → chạy MediaPipe Tasks + TFLite local (80 từ cốt lõi) → trả kết quả ngay không cần upload video lên mạng.
   - **Cloud High-Accuracy Translate (Pro / Từ vựng mở rộng + Ghép câu)**: Upload multipart lên `POST /api/v1/vsl/translate-video` → nhận `202 Accepted` kèm `job_id` → theo dõi tiến độ qua `GET /api/v1/vsl/jobs/{job_id}` (exponential polling hoặc SSE/WS).
3. **Đầu ra & Chia sẻ**:
   - Trình phát video kèm dòng phụ đề đồng bộ theo mốc thời gian (`start_ms`, `end_ms`), cho phép người dùng chỉnh sửa nhanh chữ trước khi xuất.
   - Xuất file phụ đề `.srt` / `.vtt`, sao chép bản ghi văn bản, hoặc **xuất file audio tiếng Việt TTS** (`.m4a`/`.mp3`) / video đã gắn phụ đề để chia sẻ qua Zalo, Messenger, TikTok.

---

#### Mode 3 (Phase 2 — Sau Public Launch, Tuần 13+): 1-1 Video Call với Phụ đề Song phương

> **Lưu ý quan trọng về App Store Review**: Tuyệt đối **KHÔNG** hiển thị tab/nút *"Video Call (Sắp ra mắt)"* trong bản phát hành Phase 1 (vi phạm Apple Guideline 2.1). Mode 3 chỉ bật khi đã hoàn thiện hạ tầng TURN + VoIP Push ở Phase 2.

1. **Kiến trúc gọi video đạt chuẩn di động**:
   - Thay `simple-peer` bằng **`flutter_webrtc`** kết hợp **Managed TURN server** (Cloudflare Calls / LiveKit / Coturn đặt tại Singapore hoặc Việt Nam) để đảm bảo tỷ lệ kết nối > 98% trên mạng 4G/5G CGNAT.
   - Tích hợp cuộc gọi đến hệ thống: **`flutter_callkit_incoming`** (Apple CallKit + PushKit VoIP trên iOS, ConnectionService + FCM High-Priority trên Android).
2. **Tái sử dụng tài sản Backend khóa luận**:
   - Có thể tái sử dụng trực tiếp hệ thống bạn bè, lịch sử cuộc gọi và tin nhắn trong `src/prisma/schema.prisma` (`User`, `Friendship`, `CallLog`, `Message`, `Conversation`) và Clerk JWT auth hiện có.
3. **Phụ đề song phương & TTS tùy chọn**:
   - Giữ cơ chế truyền sự kiện JSON qua WebRTC DataChannel (`SPEECH_TEXT`, `SIGN_LANGUAGE`, `MIC_STATE`, `CAM_STATE` như `SocketContext.tsx:321-360`), nâng cấp luồng VSL sang nhận diện on-device trước khi đẩy text qua DataChannel (không chiếm thêm băng thông upload ảnh song song với video WebRTC!).

---

## 2. Kiến trúc Flutter Hoàn chỉnh (Blueprint thư mục `mobile/`)

### 2.1. Sơ đồ Kiến trúc Tổng thể & Pipeline Thời gian thực

```mermaid
flowchart LR
    subgraph Device["Thiết bị Di động (Flutter 3.x + Impeller)"]
        CAM["CameraX (Android) / AVFoundation (iOS)\n480x640 @ 30fps preview"]
        THROT["Frame Throttler\n15 FPS (66.7ms) + Rotation/Mirror Fix"]
        MP["Native MediaPipe Tasks\nPoseLandmarker + HandLandmarker\n(Kotlin / Swift GPU Delegate)"]
        ISO["Dart Background Isolate\nMotion Segmentation + Normalize\nLinear Interp (TARGET_FRAMES=60)"]
        TFL["On-Device Classifier\nTFLite / ONNX INT8\n(80 signs + background)"]
        UI["Flutter UI (Riverpod 2.x)\nSplit/Flip View + Top-3 Chips\nQuick Board + Flashcard"]
        TTS["flutter_tts\nVietnamese Speakerphone\n+ Audio Echo Gate"]
        MIC["Audio Capture (16kHz PCM)\nOS STT (Free) / Deepgram (Pro)"]
        DB["Drift (SQLite)\nQuick Phrases, History, Vocab"]
    end

    subgraph Cloud["FastAPI AI Server (server/app/main.py) + External"]
        WS["WS /ws/v1/vsl/stream\n(mode: landmarks | jpeg)"]
        REST["REST /api/v1/*\nvocab, translate-video, stt/token"]
        DG["Deepgram Nova-3 (vi)\nWSS Live STT (Pro)"]
        RC["RevenueCat + App Store / Play Billing"]
    end

    CAM --> THROT --> MP
    MP -->|"EventChannel / FFI\n226 floats (~904 B/frame)"| ISO
    ISO -->|"Offline Primary ($0)"| TFL --> UI
    ISO -.->|"Cloud Extended / Phase 2 LLM"| WS -.-> UI
    UI --> TTS
    TTS -.->|"Echo Gate: Pause STT"| MIC
    MIC -->|"Free: OS STT"| UI
    MIC -.->|"Pro / Trial: 16kHz PCM + Silero VAD"| DG -.-> UI
    UI <--> DB
    UI <--> REST
    UI <--> RC
```

---

### 2.2. Hệ sinh thái Gói thư viện (Recommended Packages)

Tất cả các lựa chọn dưới đây được cân nhắc cho **Flutter 3.27+ / Dart 3.5+**, hỗ trợ **Impeller** mặc định trên iOS & Android và tối ưu cho khả năng duyệt store:

| Nhóm chức năng | Package / SDK khuyến nghị | Vai trò & Lý do chọn | Lưu ý thực chiến (iOS / Android) |
|---|---|---|---|
| **Camera & Native Vision** | `camera` + **Local Plugin `mediapipe_vsl`** (bọc chính chủ `com.google.mediapipe:tasks-vision` Android & `MediaPipeTasksVision` CocoaPods/SPM iOS) | Đảm bảo dùng **chính xác cùng file `.task`** (`pose_landmarker_lite.task`, `hand_landmarker.task`) như pipeline huấn luyện của `ai-architect`, triệt tiêu 100% train/serve skew. Không phụ thuộc package cộng đồng ít bảo trì. | **Không** dùng `google_mlkit_pose_detection` (thiếu 21 điểm bàn tay và khác tọa độ MediaPipe Tasks). Chạy MediaPipe ở `LIVE_STREAM` mode trực tiếp trên native buffer để tránh copy ảnh qua Dart. |
| **On-Device AI Inference** | `tflite_flutter` (hoặc `onnxruntime`) | Chạy mô hình phân loại VSL **Compact Multi-Scale TCN + Light Self-Attention** (INT8 ~1.5–2.5 MB hoặc FP16 ~3–4 MB, input `T=60`, `81` classes) ngay trong Dart Isolate với độ trễ **8–18 ms** (iOS) / **15–35 ms** (Android tầm trung). | Trên Android cần cấu hình `abiFilters` (`arm64-v8a`, `armeabi-v7a`) và đảm bảo native `.so` căn chỉnh **16 KB page size** (bắt buộc Android 15+). |
| **Text-to-Speech (TTS)** | `flutter_tts` + `audio_session` | Đọc to tiếng Việt (`vi-VN`) cho người nghe, hoạt động offline. `audio_session` quản lý quyền loa ngoài, audio focus và ngắt xung đột với micro. | Trên iOS cấu hình `AVAudioSessionCategory.playAndRecord` với `defaultToSpeaker` + `allowBluetooth`. Kiểm tra có sẵn giọng `vi-VN` khi khởi động; hướng dẫn tải gói giọng nếu Android thiếu. |
| **Speech-to-Text (STT)** | `speech_to_text` (Free OS) + `record` + **Client-side Silero VAD** (ONNX/TFLite ~1.8 MB) & `web_socket_channel` (Deepgram Nova-3) | Free tier dùng OS STT tốn $0 (kèm 15 phút/tháng dùng thử Deepgram). Plus/Pro Max thu PCM `linear16` 16kHz mono bằng `record` (`startStream`), chạy **Silero VAD on-device** cắt ~40% khoảng lặng trước khi stream tới Deepgram WSS bằng token ngắn hạn từ `/api/v1/stt/token`. | Deepgram token hết hạn sau 60–120s — chỉ gọi `/api/v1/stt/token` ngay lúc bắt đầu phiên nghe; khi nhận HTTP `402`/`429` (hết quota), tự động chuyển mượt sang OS `speech_to_text`. |
| **State Management** | `flutter_riverpod` + `riverpod_annotation` + `freezed` | An toàn kiểu lúc biên dịch (compile-time safety), quản lý xuất sắc nhiều `StreamProvider` đồng thời (Camera, Landmarks, WS, STT, TTS, IAP Entitlement) và tự động `autoDispose` giải phóng camera/mic khi rời màn hình. | Kết hợp **Dart 3 `sealed class`** cho máy trạng thái (VD: `InterpreterConnectionState`, `VslPredictionEvent`). |
| **Networking & Realtime** | `dio` + `web_socket_channel` + `connectivity_plus` | `dio` xử lý multipart upload Mode 2 (có progress callback), interceptor tự refresh JWT và retry. `web_socket_channel` hỗ trợ header `Authorization: Bearer` trên native mobile (khác với Browser WebSocket API bị cấm custom header!). | Tự cài đặt wrapper `ResilientWebSocketClient` với exponential backoff, JSON `ping`/`pong` mỗi 20s, không reconnect khi gặp close code `4001`/`4002`/`4003`. |
| **Local DB & Secure Storage** | `drift` (`drift_flutter`) + `flutter_secure_storage` + `shared_preferences` + `crypto` | `drift` (SQLite type-safe) lưu Quick Phrases, lịch sử hội thoại, từ điển 80 từ và metadata model OTA. `crypto` kiểm tra SHA-256 trước khi nạp file `.tflite`/`.onnx` tải OTA. | Lưu JWT/refresh token trong Keychain (iOS) / EncryptedSharedPreferences-Keystore (Android). |
| **Auth & Monetization** | `flutter_appauth` (OIDC PKCE tới Clerk) + `sign_in_with_apple` + `purchases_flutter` (RevenueCat) | Giữ tương thích với Clerk JWT đang dùng ở `server/` nhưng hỗ trợ **Guest Mode** không cần đăng nhập; đáp ứng Apple Guideline 4.8 (Sign in with Apple) và 3.1.1 (IAP qua RevenueCat). | RevenueCat webhook cập nhật entitlement lên backend để bảo vệ endpoint Pro (`/api/v1/stt/token`, Cloud WS mở rộng). |
| **Clip Translation & Export** | `image_picker` + `video_player` + `share_plus` + `path_provider` | `image_picker` dùng sẵn Android System Photo Picker & iOS PHPicker (không cần xin quyền đọc toàn bộ thư viện ảnh/video nhạy cảm!). | Giới hạn kích thước client-side (`≤ 60s`, `≤ 50MB`) trước khi upload lên `POST /api/v1/vsl/translate-video`. |
| **Observability & UX** | `sentry_flutter`, `go_router`, `permission_handler`, `wakelock_plus`, `flutter_localizations` (`intl`) | Theo dõi crash/ANR và latency P95; `wakelock_plus` giữ màn hình luôn sáng khi đang thông dịch trực diện. | **Tuyệt đối không** gắn ảnh camera, khung xương thô hay nội dung hội thoại nhạy cảm vào breadcrumb/log của Sentry. |

---

### 2.3. Kỹ thuật Camera Pipeline, Xử lý Gương (Mirroring), Xoay Màn hình & Tối ưu Pin/Nhiệt

Đây là phần quyết định sự khác biệt giữa "app demo giật lag/nóng máy/nhận diện sai" và "app thương mại dùng được cả ngày trên máy tầm trung Việt Nam (Samsung Galaxy A15/A25, Redmi Note 12/13, iPhone 11/SE/12)".

#### A. Luồng xử lý 3 tầng không chặn UI (Zero-Jank 60fps UI / 15fps AI)
1. **Tầng Native Vision (`Kotlin CameraX` / `Swift AVFoundation`)**:
   - Mở camera ở độ phân giải tối ưu cho AI: **`480×640` (Portrait)** hoặc **`640×480` (Landscape)** (`ResolutionPreset.medium` / `ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST`). Không bao giờ dùng 1080p/4K cho luồng AI.
   - Đẩy thẳng texture camera ra màn hình preview ở 30 FPS (zero-copy GPU).
   - Bộ điều tiết nhịp (Throttler) chỉ gửi **1 khung hình mỗi 66.7ms (15 FPS)** vào **MediaPipe Tasks** (`PoseLandmarker` lite + `HandLandmarker`, chạy trên GPU Delegate/Metal nếu ổn định, tự fallback CPU XNNPACK 2–4 luồng).
   - **Không bao giờ** chuyển YUV → JPEG rồi đẩy mảng byte lớn qua Dart UI Thread ở chế độ mặc định. Native đóng gói trực tiếp đúng **226 số `float32`** (`904 bytes/frame` ≈ `13.5 KB/s` ở 15 FPS!) truyền qua `EventChannel` (hoặc FFI pointer).
2. **Tầng Dart Background Isolate (`VslInferenceIsolate`)**:
   - Nhận mảng `Float32List(226)` liên tục, tái sử dụng ring buffer cố định (zero GC pressure).
   - Thực hiện **Motion-Gated Sign Segmentation** chuẩn hóa theo `shoulder_width` và `dt` (khắc phục lỗi vận tốc thô phụ thuộc khoảng cách camera và FPS trong `server/app/pipelines/inference.py:378-391`), cắt bỏ phần đuôi đứng yên (`idle_timeout_s = 0.35–0.40s`), sửa lỗ hổng mất tay ngắn (`max_gap = 2`), chuẩn hóa tọa độ theo trung điểm & trung vị `shoulder_width` của cửa sổ + **zero-mask lại các điểm bàn tay bị thiếu SAU KHI normalize** (tránh tạo bàn tay "ma"), tính đặc trưng hình dạng bàn tay cục bộ + vận tốc bậc 1 + cờ `has_left_hand`/`has_right_hand`, làm mượt `window_size = 3`, và nội suy tuyến tính (`linear`) về đúng **`TARGET_FRAMES = 60`**.
   - Chạy suy luận **TFLite / ONNX INT8** cục bộ (~8–18 ms trên iPhone 12+, ~15–35 ms trên Android Snapdragon 695/778G). Nếu người dùng bật chế độ Cloud (`mode: "landmarks"`), đóng gói JSON hoặc binary `912 bytes/frame` gửi qua WebSocket.
3. **Tầng UI (Main Isolate — Impeller)**:
   - Chỉ nhận sự kiện kết quả (`signing: bool`, `VslPrediction`, và tọa độ skeleton đã tối giản nếu người dùng bật khung dẫn hướng). Bọc lớp vẽ khung xương trong `RepaintBoundary`.

#### B. Xử lý Lật Gương (Front vs Rear Camera Mirroring) — Bắt buộc Chính xác Giải phẫu

Trong Ngôn ngữ Ký hiệu Việt Nam, tay thuận (trái/phải) và chiều chuyển động (từ trái sang phải, từ trong ra ngoài) làm thay đổi hoàn toàn nghĩa của từ. Một sai lầm kinh điển (từng xuất hiện trong `augment_v2.py` / `data_processer.py` khi quên swap khớp pose trái/phải) sẽ khiến độ chính xác rớt thảm hại khi chuyển camera.

Quy ước chuẩn đồng bộ giữa `01-ai-vsl-architecture.md` và Flutter client: **Tất cả landmark đưa vào TFLite local và gửi lên Cloud WS mặc định phải ở hệ tọa độ KHÔNG gương (`mirrored: false`, đúng giải phẫu trái/phải của người ký).**

| Camera | Cách hiển thị Preview cho người dùng | Ảnh đầu vào MediaPipe Native | Phép chuẩn hóa tọa độ trước khi đưa vào Model / Cloud |
|---|---|---|---|
| **Camera Trước (Front / Selfie)** | **Lật gương ngang** (`Transform.flip(flipX: true)`) để người Khiếm Thính nhìn tự nhiên như soi gương. | Nếu `ImageAnalysis` (Android) / `AVCaptureVideoDataOutput` (iOS) tắt `isVideoMirrored = false` (khuyến nghị): ảnh gốc **không bị lật**. | Giữ nguyên `(x, y, z)`, kiểm tra `handedness` từ MediaPipe Tasks (`Left` / `Right` theo ảnh không lật — lưu ý đặc thù của MediaPipe Tasks: nhãn `"Left"` trên ảnh chưa lật thường tương ứng với tay phải giải phẫu của người đối diện camera; cần hiệu chuẩn **1 lần duy nhất** bằng bộ golden-frame test khớp 100% với pipeline training của `01-ai-vsl-architecture.md`!). |
| **Camera Trước (trường hợp buffer bị mirrored từ phần cứng)** | Lật gương ngang. | Ảnh đầu vào đã bị lật ngang. | Bắt buộc áp dụng **Atomic Mirror Correction**: (1) `x' = 1.0 - x` cho mọi điểm có tọa độ khác 0; (2) **Hoán đổi toàn bộ cặp khớp Pose trái ↔ phải** `(1↔4, 2↔5, 3↔6, 7↔8, 9↔10, 11↔12, 13↔14, 15↔16, 17↔18, 19↔20, 21↔22, 23↔24)`; (3) **Hoán đổi mảng `left_hand` (21 điểm) ↔ `right_hand` (21 điểm)**. |
| **Camera Sau (Rear)** | **Không lật** (hiển thị thật như mắt người nghe nhìn người Khiếm Thính). | Ảnh gốc không lật. | Không lật `x`, không swap. Cùng chuẩn giải phẫu với Camera Trước đã un-mirror → 1 model duy nhất chạy chuẩn cho cả 2 camera! |

> **Cổng kiểm thử bắt buộc (Golden Frame Test)**: Trong bộ test CI của `mobile/`, tạo 2 ảnh kiểm thử chuẩn (1 người giơ tay PHẢI chụp camera trước, 1 người giơ tay PHẢI chụp camera sau) và assert vector `v1_226` đầu ra sau bước chuẩn hóa phải có tay phải nằm đúng cùng một slot (sai số tọa độ sau mirror < `0.02`).

#### C. Xoay Màn hình (Orientation & Sensor Rotation)
- Hỗ trợ cả **Portrait** (cầm tay di chuyển) và **Landscape** (đặt ngang trên bàn khám bệnh / quầy giao dịch).
- Truyền góc xoay vật lý (`sensorOrientation` trên Android: thường 90°/270°; `UIDeviceOrientation` trên iOS) trực tiếp vào `ImageProcessingOptions(rotationDegrees: ...)` của MediaPipe Tasks để khung xương đầu ra **luôn định hướng theo trọng lực** (đầu ở `y` nhỏ, vai ở giữa, hông ở `y` lớn).
- Khi xoay ngang trên bàn, giao diện tự động chuyển sang bố cục **Split trái–phải** hoặc **Full-width Flip** để người nghe đọc dễ dàng hơn.

#### D. Tối ưu Nhiệt độ, Pin & FPS (Adaptive Thermal Governor)
Điện thoại tầm trung chạy camera + ML liên tục 15 phút dễ quá nhiệt và bị OS ép giảm xung CPU. Ứng dụng tích hợp bộ điều tốc 4 mức:

| Trạng thái thiết bị / Phiên dùng | FPS AI mục tiêu | Skeleton Overlay | Hành vi hệ thống |
|---|---|---|---|
| **Active Signing** (có tay trong khung hình, nhiệt độ bình thường) | **15 FPS** | Tùy chọn (mặc định tắt để tiết kiệm pin, chỉ hiện khung viền vai/tay) | Chạy đầy đủ pipeline on-device / Cloud landmarks. |
| **Idle Standby** (không phát hiện tay > 3 giây) | **5–6 FPS** | Tắt | Giảm ~45–55% tải CPU/GPU khi người dùng đang đọc phụ đề của người nghe. Tự bật lại 15 FPS ngay frame đầu tiên thấy tay chuyển động. |
| **Thermal Warning** (iOS `ProcessInfo.thermalState == .serious` / Android `THERMAL_STATUS_MODERATE+`) | **10 FPS** | Bắt buộc tắt | Hiển thị thông báo nhẹ, tắt preview 30fps xuống 15fps, tắt Cloud JPEG fallback nếu đang bật. |
| **Critical Thermal / Pin < 10%** (`thermalState == .critical`) | **Tạm dừng AI Camera** | Tắt | Tự động gợi ý chuyển sang **Quick-Phrase Board & Type-to-Speak + STT** (gần như 0% tải GPU) để người dùng không bị gián đoạn cuộc hội thoại. |

#### E. Máy trạng thái Chống Lặp Âm (Audio Echo Prevention State Machine)

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> ListeningSTT : User bật Micro (Nghe người đối diện)
    Idle --> SpeakingTTS : VSL dịch xong / User chạm Quick Phrase

    ListeningSTT --> PausedForTTS : Hệ thống cần phát loa TTS
    note right of PausedForTTS
        Tạm dừng đẩy PCM lên STT
        (giữ kết nối WS sống bằng KeepAlive)
    end note

    PausedForTTS --> SpeakingTTS : AudioSession chuyển Speakerphone
    SpeakingTTS --> EchoCooldown : TTS onCompletion / onCancel
    EchoCooldown --> ListeningSTT : Sau 350ms (nếu STT đang bật trước đó)
    EchoCooldown --> Idle : Sau 350ms (nếu STT đang tắt)

    ListeningSTT --> Idle : User tắt Micro
```

---

### 2.4. Cấu trúc Thư mục Sạch (`mobile/` Blueprint)

Tổ chức theo mô hình **Feature-First Clean Architecture**, tách biệt hoàn toàn plugin native MediaPipe, lõi hạ tầng và từng tính năng sản phẩm:

```text
mobile/
├── pubspec.yaml
├── analysis_options.yaml                 # strict_casts, strict_inference, riverpod_lint
├── ios/
│   ├── Runner/
│   │   ├── Info.plist                    # Permission strings (vi + en); KHÔNG bật UIBackgroundModes (voip/audio) ở Phase 1 (tránh Apple 2.5.4; chỉ thêm ở Phase 2 Mode 3)
│   │   ├── PrivacyInfo.xcprivacy         # Apple Privacy Manifest (Required Reason APIs)
│   │   └── Localizable.strings           # vi.lproj / en.lproj
├── android/
│   └── app/
│       ├── build.gradle.kts              # flavors (dev/stg/prod), abiFilters, 16KB align
│       └── src/main/AndroidManifest.xml  # Minimal permissions, no legacy storage perms
├── packages/
│   └── mediapipe_vsl/                    # Local Flutter Plugin (Native MediaPipe Tasks)
│       ├── lib/
│       │   ├── mediapipe_vsl.dart        # Dart API: start(), stop(), landmarkStream
│       │   └── landmark_normalizer.dart  # Front/Rear mirror fix & v1_226 packer
│       ├── android/src/main/kotlin/.../
│       │   ├── MediaPipeVslPlugin.kt     # CameraX ImageAnalysis + Pose/HandLandmarker
│       │   └── MirrorCorrection.kt
│       └── ios/Classes/
│           ├── MediaPipeVslPlugin.swift  # AVFoundation + MediaPipeTasksVision
│           └── MirrorCorrection.swift
├── assets/
│   ├── models/
│   │   ├── pose_landmarker_lite.task     # Bundled MediaPipe Tasks Pose (~3 MB)
│   │   ├── hand_landmarker.task          # Bundled MediaPipe Tasks Hand (~8 MB)
│   │   └── vsl_core80_int8.tflite        # Bundled Phase 1 baseline model (~2.4 MB)
│   ├── vocab/
│   │   └── core_80_vi.json               # 80 ký hiệu cốt lõi + Quick Phrases mặc định
│   └── demo_clips/
│       └── reviewer_demo_vsl.mp4         # Clip mẫu ~5s cho Apple/Google Reviewer test
└── lib/
    ├── main_dev.dart
    ├── main_staging.dart
    ├── main_prod.dart
    ├── app/
    │   ├── app.dart                      # MaterialApp.router, Dynamic Type, High-Contrast Theme
    │   ├── router.dart                   # GoRouter (Guest Mode vào thẳng /interpreter)
    │   └── theme/
    │       ├── app_theme.dart            # WCAG AAA palette, 48dp min touch targets
    │       └── accessibility_tokens.dart
    ├── core/
    │   ├── config/env_config.dart        # API base URLs, WS URLs, RevenueCat keys
    │   ├── network/
    │   │   ├── dio_client.dart           # Auth interceptor, retry, TLS pinning
    │   │   └── resilient_ws_client.dart  # Bearer header + JSON ping/pong + backoff
    │   ├── audio/
    │   │   ├── audio_session_guard.dart  # Chống lặp âm TTS <-> STT
    │   │   └── tts_service.dart          # flutter_tts wrapper (vi-VN)
    │   ├── database/
    │   │   ├── app_database.dart         # Drift SQLite (QuickPhrases, Transcripts, Vocab)
    │   │   └── tables/
    │   ├── ml/
    │   │   ├── vsl_isolate_runner.dart   # Background Isolate: Segmenter + TFLite INT8
    │   │   ├── motion_segmenter.dart     # Normalized wrist velocity + linear interp 60f
    │   │   └── ota_model_manager.dart    # GET /api/v1/vocab + SHA-256 verification
    │   ├── hardware/
    │   │   └── thermal_governor.dart     # Adaptive 15 / 10 / 5 FPS theo nhiệt độ & idle
    │   └── auth/
    │       └── auth_repository.dart      # Guest Mode + Clerk OIDC + Sign in with Apple
    └── features/
        ├── interpreter/                  # MODE 1 (Hero / MVP)
        │   ├── domain/                   # Sealed states: VslPrediction, CaptionTurn
        │   ├── data/                     # VslStreamRepository, SttRepository (OS + Deepgram)
        │   └── presentation/
        │       ├── interpreter_screen.dart
        │       ├── controllers/interpreter_controller.dart
        │       └── widgets/
        │           ├── split_flip_panel.dart       # Nửa trên lật 180° cho người nghe
        │           ├── camera_guide_view.dart      # Preview + khung căn vai/tay
        │           ├── candidate_chips_bar.dart    # Top-3 gợi ý khi conf < 0.65 || margin < 0.20
        │           └── high_contrast_captions.dart # Phụ đề STT 24sp-48sp
        ├── quick_board/                  # SAFETY NET 100% OFFLINE
        │   ├── data/quick_phrase_repository.dart
        │   └── presentation/
        │       ├── quick_board_sheet.dart          # Danh mục Y tế/Khẩn cấp/Mua sắm/Custom
        │       ├── type_to_speak_bar.dart
        │       ├── flashcard_fullscreen.dart       # Chữ siêu lớn xoay ngang
        │       └── emergency_ice_card.dart         # Thẻ thông tin y tế khẩn cấp
        ├── clip_translator/              # MODE 2 (Video Clip -> Subtitle + Audio)
        │   ├── data/clip_translator_repository.dart
        │   └── presentation/
        │       ├── clip_translator_screen.dart
        │       └── transcript_export_sheet.dart    # .srt/.vtt + audio TTS share
        ├── dictionary/                   # Từ điển tra cứu 80+ ký hiệu (kèm video mẫu)
        ├── subscription/                 # RevenueCat Paywall, Restore, Entitlement Gate
        ├── enrollment/                   # Tùy chọn Calibration/Feedback trong Cài đặt
        ├── settings/                     # Giọng TTS, Cỡ chữ, Ngôn ngữ, Xóa tài khoản
        └── video_call/                   # MODE 3 (Phase 2 — bật bằng Feature Flag)
```

---

### 2.5. Hợp đồng API & WebSocket Chuẩn (Flutter ↔ FastAPI `server/app/main.py`)

Toàn bộ giao thức dưới đây thay thế các endpoint khóa luận cũ (`/ws/vsl`, `/ws/vsl/landmarks`, `/ws/vsl/skeleton`, `/ws/vsl/frame`, và route trùng `/api/enrollment/*`) bằng hợp đồng **v1** thống nhất với `docs/revival/01-ai-vsl-architecture.md`:

#### A. Bảng tổng hợp Endpoints v1

| Giao thức & Endpoint | Xác thực | Mục đích sử dụng từ Flutter | Tier |
|---|---|---|---|
| `WS /ws/v1/vsl/stream` | `Authorization: Bearer <jwt>` (fallback: JSON frame đầu `{"type":"auth","token":"..."}` trong 5s; **KHÔNG BAO GIỜ** truyền qua query param) | Stream landmarks `v1_226` @ 15 FPS lên server (từ vựng mở rộng, phương ngữ vùng miền, Phase 2 LLM ghép câu) hoặc fallback JPEG 480×360 Q65 (chỉ Pro/debug). | Free (giới hạn phút/ngày) & Pro |
| `POST /api/v1/vsl/translate-video` | `Bearer <jwt>` | Mode 2: Upload multipart `MP4`/`MOV` (≤ 60s, ≤ 50MB) + `region` → trả `202 Accepted` kèm `{ "job_id": "..." }`. | Free (giới hạn lượt) & Pro |
| `GET /api/v1/vsl/jobs/{job_id}` | `Bearer <jwt>` | Lấy trạng thái xử lý (`queued` / `processing` / `completed` / `failed`) và danh sách đoạn phụ đề có timestamp + bản ghi tiếng Việt. | Free & Pro |
| `GET /api/v1/vocab?region=all\|bac\|nam\|trung` | Public / Optional Bearer | Lấy danh mục 80+ ký hiệu chuẩn (`text_vi` có dấu cách, `gloss`, nhóm chủ đề, video minh họa) và thông tin gói model OTA (`model_version`, `target_frames: 60`, `fps: 15`, `feature_schema: "v1_226"`, `download_url`, `sha256`, `size_bytes`). | Tất cả (kể cả Guest) |
| `POST /api/v1/stt/token` | `Bearer <jwt>` + kiểm tra Quota/Entitlement | Cấp token tạm thời Deepgram (`TTL 60–120s`) để Flutter mở WSS trực tiếp tới Deepgram Nova-3 (`vi`) qua Client-side Silero VAD. Trả HTTP `402`/`429` khi hết hạn mức tháng để Flutter tự động fallback sang OS `speech_to_text`. Không trả master API key. | Free (15 phút/tháng trial), Plus (120 phút/tháng), Pro Max (350 phút/tháng), Top-up (+180 phút) |
| `DELETE /api/v1/account` | `Bearer <jwt>` | Xóa tài khoản, hồ sơ calibration và dữ liệu liên quan theo quy định Apple 5.1.1(v) & Google Play Data Deletion. | Đã đăng nhập |
| `GET /api/v1/health` & `GET /api/v1/models/status` | Public | Kiểm tra tình trạng cụm server & danh sách model đang sẵn sàng. | Hệ thống |

#### B. Đặc tả Luồng Thông điệp `WS /ws/v1/vsl/stream`

```mermaid
sequenceDiagram
    participant App as Flutter Client
    participant API as FastAPI /ws/v1/vsl/stream

    App->>API: WS Connect (Header: Authorization: Bearer <jwt>)
    Note over App,API: Nếu proxy chặn header: gửi {"type":"auth","token":"..."} trong 5s
    App->>API: {"type":"config","mode":"landmarks","region":"all","fps":15,"mirrored":false,"feature_schema":"v1_226","top_k":3,"use_llm_polish":false}
    API-->>App: {"type":"status","status":"ready","session_id":"sess_01J...","model_version":"v1.0.0","feature_schema":"v1_226","vocab_size":81,"target_frames":60,"fps":15}

    loop Mỗi 66.7ms (15 FPS) khi có người trong khung hình
        App->>API: {"type":"frame","ts_ms":1733443200123,"pose":[...],"left_hand":[...],"right_hand":[...],"face":null}
        opt Khi phát hiện bắt đầu/kết thúc ký hiệu
            API-->>App: {"type":"state","signing":true,"motion":1.24}
        end
        opt Khi kết thúc 1 ký hiệu & vượt ngưỡng
            API-->>App: {"type":"prediction","word":"cảm ơn","gloss":"CAM_ON","class_id":12,"confidence":0.914,"margin":0.742,"top_k":[...],"region":"all","ts_ms":1733443201850,"latency_ms":42}
        end
    end

    loop Heartbeat mỗi 20 giây (thay thế hack 1-byte JPEG cũ)
        App->>API: {"type":"ping","ts_ms":1733443220000}
        API-->>App: {"type":"pong","ts_ms":1733443220012}
    end
```

#### C. Đặc tả Payload chi tiết & Mã đóng kết nối (Close Codes)

1. **Client → Server — Khung khởi tạo (`config`)**:
```json
{
  "type": "config",
  "mode": "landmarks",
  "region": "all",
  "fps": 15,
  "mirrored": false,
  "feature_schema": "v1_226",
  "top_k": 3,
  "use_llm_polish": false
}
```
2. **Client → Server — Khung Landmark chuẩn `v1_226`**:
   - **Dạng JSON chuẩn (`type: "frame"`)** (dễ debug) hoặc **Binary Float32 little-endian** (`[ts_ms: float64] + [226 float32]` = **912 bytes/frame** để tiết kiệm > 70% băng thông trên 4G):
   ```json
   {
     "type": "frame",
     "ts_ms": 1733443200123,
     "pose": [[0.51, 0.22, -0.12, 0.98]],
     "left_hand": [[0.62, 0.48, -0.05]],
     "right_hand": [[0.39, 0.45, -0.04]],
     "face": null
   }
   ```
   - Thứ tự đóng gói cố định khi chuyển sang vector phẳng (226 `float32`, **đã un-mirror giải phẫu**):
     - `[0..99]`: 25 điểm Upper-Body Pose (index 0–24 của MediaPipe Pose) × 4 giá trị `(x, y, z, visibility)`.
     - `[100..162]`: 21 điểm Left Hand × 3 giá trị `(x, y, z)` (toàn `0.0` nếu không thấy tay trái).
     - `[163..225]`: 21 điểm Right Hand × 3 giá trị `(x, y, z)` (toàn `0.0` nếu không thấy tay phải).
     - *(Phase 1.5+ mở rộng `v1_280`: trường `face` bổ sung 18 điểm biểu cảm khuôn mặt NMM × 3 = 54 floats).*
3. **Server → Client — Kết quả nhận diện (`prediction`)**:
```json
{
  "type": "prediction",
  "word": "đau bụng",
  "gloss": "DAU_BUNG",
  "class_id": 23,
  "confidence": 0.864,
  "margin": 0.412,
  "top_k": [
    { "word": "đau bụng", "gloss": "DAU_BUNG", "confidence": 0.864 },
    { "word": "đau đầu", "gloss": "DAU_DAU", "confidence": 0.082 },
    { "word": "bệnh viện", "gloss": "BENH_VIEN", "confidence": 0.031 }
  ],
  "region": "all",
  "ts_ms": 1733443201850,
  "latency_ms": 24
}
```
4. **Server → Client — Câu hoàn chỉnh (Phase 2 LLM Polish — `sentence`) & Lỗi (`error`)**:
```json
{
  "type": "sentence",
  "text": "Tôi cần gặp bác sĩ ngay.",
  "glosses": ["TOI", "CAN", "BAC_SI", "NGAY"],
  "source": "llm"
}
```
```json
{
  "type": "error",
  "code": "AUTH_FAILED | RATE_LIMITED | INVALID_PAYLOAD | MODEL_UNAVAILABLE",
  "message": "..."
}
```
5. **Ứng xử của Flutter theo WebSocket Close Codes**:
   - `4001` (Unauthorized / Token hết hạn): Refresh JWT 1 lần rồi kết nối lại; nếu vẫn fail → chuyển về chế độ Offline On-Device + thông báo nhẹ.
   - `4002` (Invalid config/region) / `4003` (Chưa đủ điều kiện/chưa nâng cấp): **Không reconnect**, hiển thị thông báo rõ nguyên nhân.
   - `4008` (Idle Timeout) / `1006` (Mất mạng tạm thời): Chuyển mượt sang **Offline On-Device Classifier** ngay lập tức (không gián đoạn phiên dịch của người dùng!), đồng thời chạy exponential backoff (`2s → 4s → 8s → 16s`, tối đa 5 lần) khi `connectivity_plus` báo có mạng trở lại.
   - `4029` (Hết hạn mức phút Cloud miễn phí trong ngày): Giữ hoạt động On-Device 80 từ miễn phí, hiện thẻ gợi ý nâng cấp Pro nhẹ nhàng (không chặn ngang cuộc hội thoại đang diễn ra).

#### D. Response mẫu `GET /api/v1/vocab?region=all` (OTA Model & Offline Dictionary)
```json
{
  "model_version": "v1.0.0",
  "region": "all",
  "target_frames": 60,
  "fps": 15,
  "feature_schema": "v1_226",
  "vocab_size": 81,
  "download_url": "https://cdn.signconnect.vn/models/v1.0.0/vsl_core80_int8.tflite",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "size_bytes": 2416640,
  "signs": [
    {
      "id": 0,
      "gloss": "XIN_CHAO",
      "text_vi": "xin chào",
      "category": "daily",
      "regions": ["all"],
      "demo_video_url": "https://cdn.signconnect.vn/demos/xin_chao.mp4"
    }
  ]
}
```
*(Chú ý: Không phụ thuộc trực tiếp vào link HuggingFace raw như `enrollment_ws.py:56` trong bản thương mại để tránh rate-limit và độ trễ cao tại Việt Nam; dùng CDN như Cloudflare R2 / AWS CloudFront).*

---

## 3. Danh mục Kiểm tra Sẵn sàng Phát hành App Store (Apple) & Google Play

### 3.1. Apple App Store Review Guidelines — Rủi ro & Cách phòng ngừa

| Guideline Apple | Rủi ro bị từ chối (Rejection Risk) | Biện pháp bắt buộc trong SignConnect Flutter |
|---|---|---|
| **2.1 — App Completeness** | Nút bấm không hoạt động, màn hình "Coming Soon" (như `FineTuningStep` bị comment rỗng ở web), lỗi crash khi mở không có mạng, hoặc **Reviewer không biết ký hiệu VSL** nên tưởng tính năng nhận diện không chạy! | 1. Ẩn hoàn toàn Mode 3 (Video Call) khỏi UI Phase 1.<br>2. Tích hợp sẵn **chế độ "Thử nghiệm bằng Video mẫu" (Demo Clip)** ngay trong Mode 2 và hướng dẫn chi tiết trong **App Review Notes** kèm đường link video quay thực tế người ký hiệu VSL.<br>3. Kiểm tra kỹ trên iPad (nếu bật hỗ trợ iPad) và iPhone màn hình nhỏ (SE). |
| **4.2 — Minimum Functionality** | Bị đánh giá là "chỉ bọc lại trang web" hoặc quá sơ sài nếu chỉ có 1 màn hình webview/gọi API đơn giản. | Khẳng định trải nghiệm native thực thụ: **MediaPipe Tasks + TFLite INT8 offline trên máy**, native `AVSpeechSynthesizer` TTS, Haptic feedback, Split-Flip 180° vật lý, Quick-Phrase & Emergency Flashcard offline. |
| **3.1.1 & 3.1.2 — In-App Purchases & Subscriptions** | Gắn link thanh toán Momo/VNPay/Stripe web trong app iOS; thiếu nút **Khôi phục gói mua (Restore Purchases)**; màn hình Paywall không ghi rõ giá, chu kỳ gia hạn, điều khoản hủy. | 1. 100% gói Pro (Tháng/Năm) đi qua **Apple StoreKit 2** thông qua `purchases_flutter` (RevenueCat).<br>2. Màn hình Paywall hiển thị đủ: tên gói, giá theo tiền tệ Store (VND/USD), chu kỳ tự động gia hạn, nút **Restore Purchases**, link **Terms of Use (EULA)** & **Privacy Policy**.<br>3. Đảm bảo tính năng cơ bản (Quick Board, OS STT, 80 từ offline cơ bản) dùng được miễn phí đúng cam kết. |
| **4.8 & 5.1.1(v) — Sign in with Apple, Guest Mode & Xóa tài khoản** | Bắt buộc đăng nhập mới cho dùng tính năng không cần tài khoản; có nút Google Login (Clerk) nhưng thiếu **Sign in with Apple**; không có nút tự xóa tài khoản trong app. | 1. Cho phép dùng Mode 1 + Quick Board ở **Guest Mode** không cần đăng nhập.<br>2. Bật **Sign in with Apple** song song với đăng nhập Google/Email.<br>3. Đặt nút **Xóa tài khoản vĩnh viễn** ngay trong *Cài đặt → Tài khoản* (gọi `DELETE /api/v1/account` + xóa user Clerk + xóa dữ liệu Drift local). |
| **5.1.1 & 5.1.2 — Quyền riêng tư, Permission Strings & Privacy Manifest** | Chuỗi giải thích quyền mơ hồ (*"App cần camera"*); thiếu file `PrivacyInfo.xcprivacy`; quay video người dùng mà không nói rõ có lưu lên server hay không. | 1. Viết `Info.plist` purpose strings cụ thể (xem bảng dưới).<br>2. Khai báo đầy đủ `PrivacyInfo.xcprivacy` (Required Reason APIs cho `UserDefaults`, `FileTimestamp`, `DiskSpace`, `SystemBootTime`).<br>3. Minh bạch trong **App Privacy Nutrition Labels**: Camera/Audio chỉ xử lý thời gian thực để dịch, không bán dữ liệu, không dùng IDFA/tracking (không cần hiện popup ATT gây khó chịu). |
| **1.4.1 — Medical / Emergency Safety** | Bị hỏi về tuyên bố y tế nếu bảng câu nhanh y tế khiến reviewer hiểu nhầm là ứng dụng chẩn đoán/cấp cứu y khoa. | Hiển thị dòng lưu ý rõ ràng trong Onboarding & Cài đặt: *"SignConnect là công cụ hỗ trợ giao tiếp, không phải thiết bị y tế và không thay thế thông dịch viên chuyên nghiệp trong các tình huống y khoa hoặc pháp lý nghiêm trọng."* |

#### Mẫu Permission Strings đạt chuẩn Apple (`ios/Runner/Info.plist` — song ngữ `vi` & `en`)

| Key `Info.plist` | Nội dung Tiếng Việt (`vi.lproj`) | Nội dung Tiếng Anh (`en.lproj`) |
|---|---|---|
| `NSCameraUsageDescription` | SignConnect sử dụng camera để nhận diện Ngôn ngữ Ký hiệu Việt Nam (VSL) theo thời gian thực ngay trên thiết bị và chuyển thành văn bản, giọng nói giúp bạn giao tiếp trực diện. | SignConnect uses the camera to recognize Vietnamese Sign Language (VSL) in real time on-device and convert signs into Vietnamese text and speech for face-to-face communication. |
| `NSMicrophoneUsageDescription` | SignConnect sử dụng micro để chuyển giọng nói của người đối diện thành phụ đề chữ lớn giúp người Khiếm Thính đọc hiểu ngay lập tức. | SignConnect uses the microphone to transcribe the hearing speaker's voice into large real-time captions for Deaf and hard-of-hearing users. |
| `NSSpeechRecognitionUsageDescription` | SignConnect sử dụng nhận diện giọng nói trên thiết bị để tạo phụ đề tiếng Việt miễn phí ngay cả khi không dùng gói nâng cao. | SignConnect uses on-device speech recognition to generate real-time Vietnamese captions for the hearing speaker. |
| `NSPhotoLibraryUsageDescription` | SignConnect cần truy cập video bạn chọn để dịch Ngôn ngữ Ký hiệu Việt Nam trong clip thành phụ đề tiếng Việt. | SignConnect accesses only the video you select to translate Vietnamese Sign Language clips into Vietnamese subtitles. |
| `NSPhotoLibraryAddUsageDescription` | SignConnect cần quyền lưu video có phụ đề tiếng Việt mà bạn xuất ra vào thư viện Ảnh. | SignConnect saves your exported subtitled video back to your Photo Library. |

#### Chuẩn Trợ năng (Accessibility — VoiceOver / TalkBack & Deaf-Friendly Checklist)
- [ ] Mọi nút bấm, thẻ Quick Phrase, biểu tượng đều gắn `Semantics(label: ..., hint: ..., button: true)` và vùng chạm tối thiểu **`48×48 dp`** (Android) / **`44×44 pt`** (iOS).
- [ ] **Dynamic Font Sizing**: Hỗ trợ kéo cỡ chữ hệ thống lên **200%** (`MediaQuery.textScalerOf(context)`) mà không bị cắt chữ (`overflow`) hay chồng nút (dùng `Flexible`/`Expanded`/`SingleChildScrollView` có kiểm soát).
- [ ] **Độ tương phản màu WCAG AAA (≥ 7:1)** cho hộp phụ đề STT, thẻ Flashcard và nút Khẩn cấp (nền `#0B0F19`, chữ `#FFFFFF` hoặc `#FFE500`).
- [ ] **Phản hồi Đa giác quan (Visual + Haptic)**: Khi AI bắt đầu nhận ký hiệu, phát xong TTS, hoặc mất mạng → rung nhẹ (`HapticFeedback.mediumImpact()`) kèm viền sáng/badge trạng thái rõ ràng; **không bao giờ** chỉ báo lỗi bằng tiếng "bíp".
- [ ] Hỗ trợ `MediaQuery.disableAnimationsOf(context)` (Reduce Motion) cho người nhạy cảm chuyển động.

---

### 3.2. Google Play Release Readiness Checklist

| Hạng mục | Yêu cầu bắt buộc của Google Play | Hành động thực thi |
|---|---|---|
| **Data Safety Form** | Khai báo chính xác dữ liệu thu thập, mã hóa khi truyền và quyền xóa dữ liệu. | Khai báo: (a) Video/Audio được xử lý tức thời (ephemeral), mã hóa TLS 1.3/WSS khi bật chế độ Cloud, không lưu mặc định; (b) Lịch sử mua hàng qua Google Play Billing/RevenueCat; (c) Crash log ẩn danh qua Sentry. Cung cấp **Web Data Deletion URL** trên trang web Next.js (`https://signconnect.vn/xoa-tai-khoan` và `https://signconnect.vn/en/delete-account`) bên cạnh nút xóa ngay trong app. |
| **Privacy Policy** | Bắt buộc có URL công khai, truy cập được không cần đăng nhập. | Xuất bản trang `/chinh-sach-bao-mat`, `/dieu-khoan-su-dung` (và `/en/privacy`, `/en/terms`) song ngữ (Việt/Anh) ngay trên website Next.js hiện có (đồng bộ với `03-seo-aso-monetization-plan.md`); nêu rõ việc xử lý dữ liệu camera, micro, Deepgram và MediaPipe on-device. |
| **Permissions tối giản** | Tránh xin các quyền nhạy cảm dễ bị từ chối (`READ_MEDIA_VIDEO`, `READ_EXTERNAL_STORAGE`, `ACCESS_FINE_LOCATION`). | Chỉ khai báo `CAMERA`, `RECORD_AUDIO`, `INTERNET`, `VIBRATE` trong `AndroidManifest.xml`. Dùng **Android System Photo Picker** qua `image_picker` cho Mode 2 để không cần quyền `READ_MEDIA_VIDEO`. |
| **Đóng gói AAB, Signing & 16 KB Page Size** | Bắt buộc định dạng `.aab`, `targetSdkVersion` ≥ 35 (Android 15+), hỗ trợ **16 KB memory page size** cho thư viện native `.so` (MediaPipe, TFLite/ONNX). | Bật **Play App Signing**, bật R8/ProGuard (`minifyEnabled true`, `shrinkResources true`), upload mapping + native debug symbols lên Play Console & Sentry. Kiểm tra tương thích 16 KB page alignment bằng `llvm-objdump` / Android Studio APK Analyzer trước khi submit. |
| **Tài khoản Developer & Closed Testing** | Tài khoản cá nhân mới bị yêu cầu **Closed Testing tối thiểu 12 tester liên tục 14 ngày** trước khi xin mở Production. | Khuyến nghị đăng ký **Google Play Organization Account** (cần mã D-U-N-S, không bị khóa 14 ngày và tăng uy tín khi bán B2B/bệnh viện); nếu dùng tài khoản cá nhân, tận dụng luôn đợt Beta 15–30 người Khiếm Thính ở Tuần 9–10 để vượt mốc 14 ngày tự nhiên. |
| **Staged Rollout & Chất lượng Vitals** | Kiểm soát rủi ro crash trên hàng trăm dòng máy Android phân mảnh tại Việt Nam. | Phát hành theo từng nấc: **Internal → Closed Beta → Production 5% → 20% → 50% → 100%**. Chỉ nâng nấc khi Android Vitals đạt: **User-perceived crash rate < 0.5%** và **ANR rate < 0.2%**. |

---

## 4. Lộ trình Thực thi 12 Tuần (Phased Execution Roadmap)

> **Giả định đội ngũ tinh gọn**: 1–2 kỹ sư Flutter (biết cơ bản Kotlin/Swift cho plugin mỏng MediaPipe) phối hợp song song với nhánh AI (`01-ai-vsl-architecture.md`) và nhánh Web/SEO/ASO (`03-seo-aso-monetization-plan.md`).

```mermaid
flowchart LR
    P1["Giai đoạn A\nTuần 1-2\nNền tảng & Native Vision"] --> P2["Giai đoạn B\nTuần 3-5\nMode 1 Hero + Quick Board"]
    P2 --> P3["Giai đoạn C\nTuần 6-8\nMode 2 + IAP + A11y"]
    P3 --> P4["Giai đoạn D\nTuần 9-12\nBeta Cộng đồng -> Launch"]
    P4 -.-> P5["Phase 2\nTuần 13-20\nMode 3 Video Call + LLM"]
```

### Giai đoạn A — Tuần 1–2: Khởi tạo Dự án & Cầu nối Native MediaPipe Tasks

| Tuần | Công việc trọng tâm | Đầu ra (Deliverables) | Cổng kiểm soát (Gate) |
|---|---|---|---|
| **Tuần 1** | - Khởi tạo `mobile/` bằng `flutter create --org vn.signconnect --platforms ios,android mobile`.<br>- Thiết lập 3 Flavors (`dev`, `staging`, `prod`), `go_router`, `flutter_riverpod`, `drift`, `sentry_flutter`, CI GitHub Actions (lint + test + build IPA/AAB).<br>- Xây dựng bộ Theme WCAG AAA + khung i18n (`vi` mặc định, `en` đầy đủ). | Repo `mobile/` build sạch trên cả iOS & Android; CI tự chạy `flutter analyze` & unit tests. | Build chạy trên thiết bị thật Android & iOS trong < 1.5s cold start. |
| **Tuần 2** | - Viết local plugin `packages/mediapipe_vsl`: tích hợp chính chủ **MediaPipe Tasks** (`PoseLandmarker` lite + `HandLandmarker`) qua CameraX (Kotlin) và AVFoundation (Swift) ở `480×640 @ 15 FPS`.<br>- Cài đặt **Front/Rear Mirror Correction** & xuất vector `v1_226` (226 floats) qua `EventChannel`.<br>- Bổ sung màn hình **Internal Data Collector** (chỉ bật ở flavor `dev`) để nhánh AI dùng chính pipeline Flutter này thu thập dữ liệu di động 80 từ từ 20–30 người ký ở Tuần 2–5.<br>- Viết bộ **Golden-Frame Mirror Unit Test** đối chiếu với script Python của `ai-architect`. | Plugin xuất mượt 15 FPS trên máy tầm trung (Snapdragon 695 / iPhone 12) không tụt UI 60 FPS + bản build nội bộ cho team thu dữ liệu AI. | **Gate A**: Sai lệch vector `v1_226` giữa Android, iOS (Camera trước/sau) và Python MediaPipe Tasks < `0.02`. |

### Giai đoạn B — Tuần 3–5: Xây dựng Mode 1 (Face-to-Face Live Interpreter) & Safety Net Offline

| Tuần | Công việc trọng tâm | Đầu ra (Deliverables) | Cổng kiểm soát (Gate) |
|---|---|---|---|
| **Tuần 3** | - Xây dựng màn hình **Face-to-Face Live Interpreter** (Split-Screen + nút **Lật 180°** + đổi camera trước/sau + khung hướng dẫn vai/tay).<br>- Xây dựng **Quick-Phrase / Emergency Board**, **Type-to-Speak**, **Full-Screen Flashcard** và **ICE Medical Card** lưu bằng Drift SQLite (100% offline). | Người Khiếm Thính có thể giao tiếp 2 chiều cơ bản ngay cả khi tắt Wi-Fi/4G. | Mở app ở Guest Mode chạm là phát TTS & hiển thị Flashcard trong < 2 giây. |
| **Tuần 4** | - Tích hợp `flutter_tts` (`vi-VN`, chọn tốc độ/giọng, speakerphone) + **Audio Echo Prevention State Machine** (`audio_session`).<br>- Tích hợp **2 tầng STT**: Free OS `speech_to_text` và **Deepgram Nova-3** (PCM 16kHz mono qua `record` + **Client-side Silero VAD** cắt khoảng lặng + `POST /api/v1/stt/token` kèm fallback về OS STT khi nhận `402`/`429`).<br>- Hiển thị phụ đề lớn độ tương phản cao + lịch sử hội thoại lưu local. | Hội thoại 2 chiều STT ↔ TTS ổn định, không tự lặp âm khi bật loa ngoài, tiết kiệm ~40% băng thông/cước Deepgram nhờ VAD. | **Gate B1**: Test 30 lượt nói liên tiếp ở âm lượng loa 80% — **0 lần** TTS tự kích hoạt thành phụ đề STT. |
| **Tuần 5** | - Cài đặt `VslInferenceIsolate` (Motion-Gated Segmentation chuẩn hóa vai & `dt`, zero-mask bàn tay thiếu sau normalize, linear interpolation `TARGET_FRAMES=60`, chạy **TFLite/ONNX INT8** 81 lớp — ban đầu dùng model baseline/mock từ `ai-architect`, sau đó thay OTA bằng model Phase 1 đã train xong ở Tuần 7).<br>- Cài đặt `OtaModelManager` (`GET /api/v1/vocab` + verify SHA-256) và `ResilientWebSocketClient` (`/ws/v1/vsl/stream`, JSON `ping`/`pong` 20s, fallback offline tức thời).<br>- Hoàn thiện **Top-3 Candidate Chips** khi `confidence < 0.65` hoặc `margin < 0.20` (tắt auto-TTS an toàn). | Mode 1 hoàn chỉnh end-to-end: Ký hiệu VSL → Text tiếng Việt có dấu cách → Đọc TTS (offline & online). | **Gate B2**: Độ trễ end-to-end (kết thúc ký hiệu → hiện chữ & phát TTS) **P50 ≤ 550 ms, P95 ≤ 850 ms** (suy luận TFLite 8–35 ms); chạy 15 phút liên tục ≥ 15 FPS không crash/OOM. |

### Giai đoạn C — Tuần 6–8: Mode 2 (Clip Translator), Monetization, Auth & Store Compliance

| Tuần | Công việc trọng tâm | Đầu ra (Deliverables) | Cổng kiểm soát (Gate) |
|---|---|---|---|
| **Tuần 6** | - Xây dựng **Mode 2: Video Clip Translator** (chọn/quay MP4/MOV ≤ 60s/50MB bằng System Photo Picker; chạy dịch cục bộ hoặc upload `POST /api/v1/vsl/translate-video` + poll `/api/v1/vsl/jobs/{job_id}`).<br>- Trình chỉnh sửa phụ đề nhanh + xuất `.srt`/`.vtt` + xuất file audio TTS chia sẻ Zalo/Messenger.<br>- Xây dựng tab **Từ điển 80 ký hiệu VSL** kèm video mẫu từ CDN để người dùng & người thân học nhanh. | Mode 2 hoạt động ổn định cả online lẫn offline (80 từ cốt lõi) + có sẵn Clip Demo cho Store Reviewer. | Upload, dịch và chia sẻ 1 clip 30 giây thành công trên cả 4G lẫn Wi-Fi. |
| **Tuần 7** | - Tích hợp Auth (**Guest Mode** + Clerk OIDC PKCE + **Sign in with Apple**) và nút **Xóa tài khoản** (`DELETE /api/v1/account`).<br>- Tích hợp **RevenueCat (`purchases_flutter`)**: Apple StoreKit 2 + Google Play Billing, màn hình Paywall tuân thủ Guideline 3.1.2, nút **Restore Purchases**, đồng bộ entitlement mở khóa Deepgram Nova-3 & Cloud mở rộng. | Luồng mua thử (Sandbox/License Tester), gia hạn, hủy và khôi phục hoạt động 100% đúng chính sách Store. | Test thành công toàn bộ vòng đời IAP trên iOS Sandbox & Google Play Test Track. |
| **Tuần 8** | - Nạp bản model **TFLite/ONNX INT8 v1.0.0** chính thức từ nhánh AI (đã qua Gate 1 signer-disjoint ≥ 88% Top-1) và kiểm thử thực địa nội bộ (4 thiết bị × 4 điều kiện ánh sáng).<br>- **Accessibility & Thermal Polish**: Kiểm thử VoiceOver/TalkBack, Dynamic Type 200%, WCAG AAA, Haptic feedback, `ThermalGovernor` (15 → 10 → 5 FPS).<br>- Hoàn thiện `PrivacyInfo.xcprivacy`, `Info.plist` song ngữ, kiểm tra 16 KB page size trên Android 15+, xuất bản Privacy Policy & Web Account Deletion URL. | Bản Release Candidate (RC1) sẵn sàng đưa ra thử nghiệm thực địa với cộng đồng. | **Gate C**: Vượt qua 100% checklist Mục 3.1 & 3.2; mức tụt pin **≤ 12% / 30 phút** dùng camera liên tục; không cảnh báo quá nhiệt; chênh lệch accuracy Front vs Rear ≤ 3%. |

### Giai đoạn D — Tuần 9–12: Thử nghiệm Cộng đồng Khiếm Thính → Duyệt Store → Ra mắt Công khai

| Tuần | Công việc trọng tâm | Đầu ra (Deliverables) | Cổng kiểm soát (Gate) |
|---|---|---|---|
| **Tuần 9–10** | - Phát hành **TestFlight** (iOS) và **Google Play Internal / Closed Beta** cho **15–30 người dùng thật** (người Khiếm Thính, người thân, tình nguyện viên VSL tại Hà Nội & TP.HCM — phối hợp cùng chiến dịch cộng đồng ở `03-seo-aso-monetization-plan.md`).<br>- Thử nghiệm thực địa tại 3 bối cảnh thật (quán cà phê ồn, nhà thuốc/phòng khám, ngoài trời ánh sáng phức tạp).<br>- Khắc phục lỗi UX, tinh chỉnh ngưỡng `motion_start_threshold` / `confidence_threshold` và sửa mọi crash/ANR báo về Sentry. | Báo cáo thử nghiệm thực địa + bản RC2 ổn định; đáp ứng mốc 14 ngày Closed Testing (nếu dùng tài khoản Play cá nhân). | **Gate D1**: Crash-free sessions ≥ **99.5%**; độ chính xác thực địa trên 80 từ cốt lõi đạt ngưỡng phát hành của `01-ai-vsl-architecture.md`; ≥ 80% tester hoàn thành giao tiếp trực diện thành công. |
| **Tuần 11** | - Nạp bộ tài sản ASO (screenshots kể chuyện song ngữ, App Preview Video 25–30s, mô tả trung thực phạm vi 80 từ cốt lõi + STT + Quick Board từ `03-seo-aso-monetization-plan.md`).<br>- Điền App Privacy Labels, Google Play Data Safety, App Review Notes kèm video minh họa VSL & hướng dẫn dùng Demo Clip.<br>- **Submit Review** lên Apple App Store & Google Play (dự phòng 5–7 ngày xử lý nếu Apple yêu cầu bổ sung giải trình). | Cả 2 bản dựng được phê duyệt (Approved / Ready for Distribution). | **Gate D2**: 0 lỗi từ chối chưa giải quyết từ Apple/Google. |
| **Tuần 12** | - **Staged Rollout** trên Google Play (`5% → 20% → 50% → 100%`) và **Phased Release** 7 ngày trên App Store.<br>- Giám sát dashboard thời gian thực: Sentry crash-free rate, chi phí Deepgram/user Pro, tỷ lệ lỗi WS, đánh giá 1–5 sao & phản hồi người Khiếm Thính.<br>- Kích hoạt phễu Web-to-App SEO (từ điển VSL trên Next.js dẫn link tải App Store/Google Play). | Ứng dụng công khai 100% trên App Store & Google Play với bản vá nhanh v1.0.1 sẵn sàng nếu phát sinh lỗi thiết bị lạ. | **Launch Gate**: Crash-free ≥ 99.5%, latency STT/TTS ổn định, unit economics nằm trong ngân sách dự toán. |

### Giai đoạn Tiếp theo (Phase 2 — Tuần 13–20, sau khi v1.0 ổn định doanh thu & phản hồi)
- **Mode 3 — 1-1 Video Call (`flutter_webrtc` + Managed TURN + CallKit/PushKit)**: Tái sử dụng hệ thống bạn bè/lịch sử gọi trong `src/prisma/schema.prisma` và chạy VSL on-device gửi text qua DataChannel.
- **Nâng cấp AI & Ngôn ngữ**: Tích hợp bộ từ vựng mở rộng (300–500+ từ + biểu cảm khuôn mặt `v1_280`), bộ ghép câu Gloss-to-Vietnamese LLM (`type: "sentence"`), và gói mô hình phương ngữ Bắc / Trung / Nam tải OTA.
- **Cá nhân hóa tự nguyện (Opt-in Calibration / Few-Shot Adaptation)**: Phục hồi tính năng học theo phong cách người dùng nhưng ở dạng tự nguyện trong Cài đặt, thay cho modal ép buộc cũ.
