# Kiến Trúc AI & Nhận Diện Ngôn Ngữ Ký Hiệu Việt Nam (VSL) — Kế Hoạch Hồi Sinh SignConnect

> **Phạm vi tài liệu**: Kiểm toán nguyên nhân gốc rễ (Root-Cause Audit) trên mã nguồn `server/`, kế hoạch ổn định backend tức thì, giao thức WebSocket/REST chuẩn v1 đồng bộ với ứng dụng Flutter (`docs/revival/02-flutter-mobile-architecture.md`), chiến lược hồi sinh dữ liệu & mô hình theo 2 giai đoạn (MVP thương mại -> mở rộng câu tự nhiên), phân tích chi phí On-device vs Cloud theo MAU, và bộ tiêu chí đánh giá (Release Gates) trước khi phát hành lên App Store & Google Play.
>
> **Nguyên tắc kỹ thuật**: Trung thực tuyệt đối về năng lực mô hình hiện tại; ưu tiên độ tin cậy thực chiến trên camera điện thoại của người Điếc / khiếm thính / mất khả năng nói hơn các chỉ số ảo trên video phòng thu.

---

## 1. Tóm Tắt Nguyên Nhân Gốc Rễ (Root-Cause Audit — Đã Xác Minh Trực Tiếp Trong Mã Nguồn)

Kiểm tra trực tiếp toàn bộ pipeline huấn luyện, dữ liệu, trọng số `.pth`, và FastAPI server trong `server/` cho thấy **hệ thống AI hiện tại không thể nhận diện đúng trên camera thực tế** do 7 nhóm lỗi mang tính hệ thống dưới đây.

### Bảng tổng hợp các lỗi nghiêm trọng đã xác minh

| # | Hạng mục | Tệp & Dòng mã (Verified) | Hiện tượng & Tác động thực tế |
|---|---|---|---|
| **1** | **Cả 3 checkpoint `.pth` đều có `val_accuracy = 0.0`, `val_f1 = 0.0`** | `server/app/models/vsl_bilstm_{bac,nam,trung}_best.pth`, `server/kaggle_train.py#L964-L978`, `L1067`, `L1109-L1129`, `server/app/pipelines/train_v3.py#L485-L513`, `server/app/models/train_log_{bac,nam,trung}.json` | Cả 3 model production đều không tổng quát hóa được; `bac` chỉ học thuộc video phòng thu rồi ghi đè checkpoint ở epoch 80 dù `val_accuracy = 0.0`. |
| **2** | **Lệch `TARGET_FRAMES` và thuật toán nội suy giữa Train & Serve** | `server/kaggle_train.py#L37`, `L143-L152` (`60` + `cubic`) vs `server/app/pipelines/inference.py#L25`, `L186-L197`, `L213` (`120` + `linear`) & `server/app/pipelines/data_processer.py#L24`, `L285` | Model train ở chuỗi 60 frame (`cubic`) nhưng inference đưa vào chuỗi 120 frame (`linear`) — tốc độ thời gian bị kéo giãn gấp 2 lần, phá hủy đặc trưng động học của BiLSTM. |
| **3** | **Pipeline Fine-tuning / Enrollment hỏng 100% và gây Catastrophic Forgetting** | `server/app/pipelines/user_enrollment.py#L200`, `L290`, `L320`, `L402-L403`, `L29-L32`, `L391-L452`; `server/app/routers/enrollment.py#L259-L281`, `L284-L342`; `server/app/routers/enrollment_ws.py#L374-L396` | `SampleCollector` và `enrollment.py` xuất shape `(120, 201)` nhưng `FineTuneDataset` chỉ nhận `(60, 201)` -> **loại bỏ 100% mẫu** và ném `ValueError`. Kể cả sửa shape, fine-tune 50 epoch trên 3–5 từ với `CE` sẽ xóa sạch 2.700+ lớp còn lại. |
| **4** | **Thiếu hoàn toàn dữ liệu lớp `background`, méo tỷ lệ khung hình ở `aug_scale`, và lỗi Mirror** | `server/kaggle_train.py#L186-L202`, `L251-L272`, `L919-L922`; `server/app/pipelines/data_processer.py#L325-L335`, `L566`, `L734-L739`; `server/app/pipelines/augment_v2.py#L111-L124`; `server/app/pipelines/background_generator.py#L37-L38` | Lớp `background` có **0 mẫu train** -> model liên tục đoán bừa khi người dùng không ký. `aug_scale` ép độc lập `x, y` về `[0,1]` từng frame làm méo hình học. Mirror không đổi vai/khuỷu/cổ tay trái-phải và phủ định `-x` sai hệ tọa độ `[0,1]`. |
| **5** | **Lỗi phân đoạn ký hiệu (`SlidingWindowBuffer`)** | `server/app/pipelines/inference.py#L217-L224`, `L378-L391`, `L423-L448` | Vận tốc cổ tay không chuẩn hóa theo bề rộng vai (`shoulder_width`) và khoảng thời gian `dt`; giữ nguyên **0.6s đuôi đứng yên** vào chuỗi gửi đi dự đoán; ngưỡng lọc cực lỏng (`conf=0.15`, `margin=0.01`, `vote=1`). |
| **6** | **Race Condition, chặn Event Loop & lỗi đóng gói Backend** | `server/app/routers/vsl_ws.py#L21`, `L27-L35`, `L139-L161`, `L181-L189`, `L492-L543`; `server/app/routers/vsl_ws_skeleton.py#L37`, `L260`; `server/app/main.py#L39-L42`; `server/start.sh#L3`; `server/main.py#L4` | Chia sẻ singleton `_base_engines[region]` giữa mọi WebSocket (trộn frame user A & B); chạy MediaPipe + PyTorch đồng bộ trên `asyncio` event loop; trùng route `/api/enrollment/*`; `vsl_ws_skeleton.py` gọi hàm không tồn tại `engine.predict_sequence()`; `start.sh` trỏ sai `main:app` có `--reload`. |
| **7** | **Giới hạn bản chất của nguồn dữ liệu MOET & Training/Serving Skew** | `server/app/data/download_data.py#L34`, `L44`; `server/app/pipelines/data_processer.py#L26`, `L87-L88`, `L404`; `server/result_bac.json#L10-L100`; `src/hooks/useVSLFrames.ts#L51-L55` | ~4.362 video phòng thu từ `qipedc.moet.gov.vn` trải trên 2.748–3.281 lớp (đa số 1 video/từ, nhiều từ hàn lâm/danh từ riêng như `"sanhô"`, `"chùaYênTử"`, `"chimchíchchòe"` bị xóa hết dấu cách). Train dùng `mp.solutions.holistic` cũ nhưng mobile/web chạy MediaPipe Tasks. |

### Phân tích sâu từng nguyên nhân gốc rễ

#### 1.1. Bí ẩn "99.37% F1 trong log" vs "0.0% thực tế trong `.pth`"
Kiểm tra trực tiếp header của 3 tệp nhị phân trong `server/app/models/`:
- `vsl_bilstm_bac_best.pth` (20.72 MB): `epoch=80`, `val_accuracy=0.0`, `val_f1=0.0`, `num_classes=2748`, `background_class_id=2747`.
- `vsl_bilstm_nam_best.pth` (63.72 MB): `epoch=1`, `val_accuracy=0.0`, `val_f1=0.0`, `num_classes=3281`, `background_class_id=3280` (khớp `train_log_nam.json`: 1.658 train / 821 val / 821 test, dừng sớm ở epoch 16 với mọi epoch `val_acc=0.0`).
- `vsl_bilstm_trung_best.pth` (62.06 MB): `epoch=1`, `val_accuracy=0.0`, `val_f1=0.0`, `num_classes=2748`, `background_class_id=2747` (khớp `train_log_trung.json`: 1.379 train / 687 val / 687 test, mọi epoch `val_acc=0.0`).

**Tại sao xảy ra `val_accuracy = 0.0` tuyệt đối?**
- Trong `server/kaggle_train.py#L964-L978`, với các từ chỉ có **1 video duy nhất** (`single_items` — chiếm đại đa số bộ MOET), mã chia theo `i % 4`: 50% vào `train`, 25% vào `val`, 25% vào `test`. Nghĩa là **toàn bộ các từ nằm trong `val` và `test` có đúng 0 mẫu trong `train`** — về mặt toán học, xác suất dự đoán đúng một lớp chưa từng xuất hiện khi train là **0.00%**.
- Ở `server/kaggle_train.py#L1067` và `#L1109-L1110`, điều kiện lưu checkpoint là `if val_m['accuracy'] >= best_score:` (khởi tạo `best_score = 0.0`). Vì `0.0 >= 0.0` luôn đúng ở mọi epoch, `best_epoch` liên tục cập nhật từ 1 -> 80, vô hiệu hóa hoàn toàn early stopping (`epoch - best_epoch >= 30`, dòng 1132) và lưu ra `vsl_bilstm_bac_best.pth` tại epoch 80 với `val_accuracy = 0.0`.
- Lưu ý: `train_log_bac.json` ghi `best_val_f1 = 0.9937` trên `3271` lớp (36.151 train / 9.839 val) là **log cũ bị lệch phiên bản** từ lần chạy rò rỉ dữ liệu (augmented samples của cùng 1 video bị chia vào cả train và val), KHÔNG phải log của tệp `vsl_bilstm_bac_best.pth` (2.748 lớp) đang nằm trên đĩa. Ngay cả `server/result_bac.json` (93% accuracy trên 100 video) cũng chỉ đánh giá lại trên các video phòng thu gốc (`W02903.mp4`, `W03666.mp4`...) mà mô hình đã học thuộc. Do đó, việc `src/hooks/useVSLFrames.ts#L31-L36` ghim `PINNED_REGION = 'bac'` vì tin rằng chỉ `nam`/`trung` bị hỏng là nhận định sai — **cả 3 checkpoint đều không dùng được cho sản phẩm thương mại**.

#### 1.2. Sai lệch tiền xử lý & Augmentation
- **Chuỗi thời gian**: `kaggle_train.py#L37` đặt `TARGET_FRAMES = 60` và `#L151` dùng `kind='cubic'` (dễ tạo dao động Runge vượt biên khi tọa độ tay nhảy đột ngột), trong khi `inference.py#L25` đặt `TARGET_FRAMES = 120` và `#L196` dùng `kind='linear'` (dù docstring dòng 188 ghi nhầm là `"Cubic interpolation... Matches kaggle_train.py"`).
- **Méo hình học trong `aug_scale`**: `kaggle_train.py#L186-L202` (`_normalize_xy_to_01`) chuẩn hóa độc lập `x` theo `(max_x - min_x)` và `y` theo `(max_y - min_y)` trên **từng frame**. Điều này: (a) triệt tiêu hoàn toàn hệ số `factor` vừa scale, (b) làm biến dạng tỷ lệ ngang/dọc của bàn tay và cơ thể (ngón tay dài/dẹt khác thường), và (c) làm khung xương nhảy giật theo trục Y mỗi khi người dùng giơ tay cao hơn đầu.
- **Lỗi Mirror**: `data_processer.py#L325-L335` và `augment_v2.py#L111-L124` chỉ đổi vị trí 2 bàn tay (`25..45 <-> 46..66`), **bỏ quên toàn bộ khớp thân trên đối xứng** (`11↔12` vai, `13↔14` khuỷu, `15↔16` cổ tay, `17↔18`..`23↔24` và các điểm mặt `1↔4`..`9↔10`). Tệ hơn, dòng `frames[:, :, 0] = -frames[:, :, 0]` được gọi trực tiếp trên `repaired` tọa độ thô `[0, 1]` tại `data_processer.py#L566`, đẩy toàn bộ tọa độ sang `[-1, 0]` (lẽ ra phải là `1.0 - x` với điểm khác 0 trước khi normalize).
- **Lớp `background` rỗng**: `kaggle_train.py#L919-L922` và `data_processer.py#L734-L739` chèn nhãn `'background'` vào `label_map`, nhưng không hề có mẫu nào cho lớp này vì `background_generator.py#L37-L38` chỉ nhắm tới thư mục cũ `data/Dataset_Processed_v2` với ID cứng `489` và không được tích hợp vào pipeline v3.

#### 1.3. Lỗi Segmentation (`SlidingWindowBuffer`) & Fine-tuning
- `inference.py#L378-L391`: `_wrist_velocity` tính `||lw - pl||` trên tọa độ thô `[0, 1]` chưa chia cho `shoulder_width` và chưa chia cho `dt` giữa 2 frame. Khi người dùng cầm điện thoại gần (0.5m) vs đặt xa (1.5m), hoặc khi máy Android tụt từ 30 FPS xuống 10 FPS, ngưỡng `motion_start_threshold = 0.015` và `motion_stop_threshold = 0.006` lệch tới **3×–9×**.
- `inference.py#L423-L448`: Khi phát hiện dừng chuyển động, buffer tiếp tục `self._active.append(landmark)` trong suốt `idle_timeout_s = 0.6` giây rồi mới gọi `_finalize()` mà không cắt bỏ đoạn đuôi đứng yên. Với một ký hiệu kéo dài ~1.0s, gần **38% chuỗi đầu vào là trạng thái đứng yên**, gây lệch phân bố nặng so với clip train đã cắt gọn.
- `user_enrollment.py#L320`: `if seq is not None and seq.shape == (60, 201):` từ chối mọi chuỗi `(120, 201)` sinh ra bởi `SampleCollector` (dòng 200 & 290) và `enrollment.py#_landmarks_seq_to_numpy_sequence` (dòng 295 & 342). Thêm nữa, `enrollment.py#L259-L281` khởi tạo một `SampleCollector` (tải cả MediaPipe Holistic nặng) nhưng không dùng và cũng không ghi lại `profile.is_finetuned = True`; còn `enrollment_ws.py#L374-L396` bị lỗi thụt lề khiến khi auto-skip từ sẽ gửi liền cả message `next (skipped)` lẫn `retry`.

#### 1.4. Lỗi Concurrency, Kiến Trúc & Triển Khai Backend
- **State Corruption đa người dùng**: `vsl_ws.py#L21-L35`, `#L139-L161`, `#L492-L511` dùng chung đối tượng `_base_engines[region]` cho mọi kết nối WebSocket. Mỗi `VSLInferenceEngine` chứa trạng thái mutable: `self.extractor.holistic` (bộ theo dõi temporal của MediaPipe), `self.buffer` (`SlidingWindowBuffer`), `self.pred_filter`, và `self._user_profile`. Khi 2 người dùng kết nối cùng lúc: User B gọi `engine.reset()` xóa sạch ký hiệu đang ký dở của User A; frame của A và B bị trộn chung vào cùng một buffer!
- **Chặn Event Loop**: `vsl_ws.py#L181-L189` và `#L543` chạy `cv2.imdecode`, MediaPipe Holistic (`model_complexity=2`, ~35–70 ms/frame CPU) và PyTorch inference trực tiếp trong coroutine `async def`, làm treo toàn bộ các kết nối khác.
- **Trùng lặp & dead code router**: `app/main.py#L39-L42` đăng ký cả `vsl_ws.py` (định nghĩa `POST /api/enrollment/calibrate` dòng 226 & `POST /api/enrollment/finetune` dòng 276) lẫn `enrollment.py` (prefix `/api/enrollment`, định nghĩa lại đúng 2 route trên ở dòng 84 & 184) -> route của `enrollment.py` bị che khuất âm thầm. `vsl_ws_skeleton.py#L260` gọi `engine.predict_sequence(sequence)` không tồn tại trên `VSLInferenceEngine` và tạo cache `_base_engines` riêng ở dòng 37 gây nhân đôi RAM.
- **Entrypoint & đóng gói hỏng**: `server/start.sh#L3` chạy `uvicorn main:app --reload` (tương tự `server/Makefile#L39` dùng `granian main:app`) trỏ vào tệp `server/main.py` cũ vốn `from app.api.v1 import auth, users_route` (dòng 4 — module không tồn tại), thay vì `app.main:app`, và bật `--reload` trong `Dockerfile`. `server/requirements.txt` chứa hàng loạt gói thừa/xung đột (`tensorflow`, `jax`, `pygame`, `selenium`, `sounddevice`, trùng lặp `opencv-python`, `pandas`, `asyncpg`, `alembic`).

---

## 2. Kế Hoạch Ổn Định Backend Tức Thì & Giao Thức Chuẩn Cho Flutter (v1)

### 2.1. Danh sách sửa lỗi mã nguồn bắt buộc trong `server/`

Trước khi kết nối ứng dụng Flutter, cần thực hiện 8 thay đổi cốt lõi sau trên `server/`:

1. **Tách biệt hoàn toàn `ModelRegistry` (read-only, shared) khỏi `VSLSession` (per-connection, stateful)**:
   - Xóa thiết kế singleton mutable `_base_engines[region]`.
   - `ModelRegistry` chỉ tải và chia sẻ **ONNX Runtime `InferenceSession`** (hoặc PyTorch `eval()` weights read-only) + `label_map` + `gloss_to_vi` (mapping có dấu cách tiếng Việt).
   - Mỗi kết nối WebSocket khởi tạo một `VSLSession` độc lập chứa: `MotionSegmenter` riêng, `PredictionFilter` riêng, `region`, `fps`, `mirrored`, `user_id`, và `seq_counter`. Khi WS đóng, `VSLSession` bị thu hồi ngay lập tức — **không có chia sẻ trạng thái giữa các user**.
2. **Sửa `MotionSegmenter` (thay `SlidingWindowBuffer` trong `inference.py`)**:
   - Chuẩn hóa vận tốc cổ tay theo bề rộng vai $W_{\text{shoulder}}$ và khoảng thời gian thực $\Delta t$ (tính từ `ts_ms` của client, giới hạn $[1/60\text{s}, 0.5\text{s}]$):
     $$v_t = \frac{\max\left(\|\mathbf{p}^{L}_t - \mathbf{p}^{L}_{t-1}\|_2,\; \|\mathbf{p}^{R}_t - \mathbf{p}^{R}_{t-1}\|_2\right)}{W_{\text{shoulder}, t} \cdot \Delta t}$$
   - Ngưỡng chuẩn hóa bất biến khoảng cách & FPS: `v_start = 0.65` (shoulder-widths/sec), `v_stop = 0.25`, `idle_timeout_s = 0.35–0.45s` (giảm độ trễ cảm nhận).
   - **Cắt bỏ đuôi đứng yên (Idle-tail trimming)**: Lưu chỉ số `last_active_idx` (frame cuối cùng có $v_t \ge v_{\text{stop}}$). Khi hết `idle_timeout_s`, chỉ lấy `active[:last_active_idx + 2]` (giữ 1–2 frame đệm tự nhiên, bỏ toàn bộ đoạn đứng yên kéo dài phía sau).
   - Nâng bộ lọc tin cậy lên mức sản phẩm: `confidence_threshold = 0.65` (sau temperature scaling calibration), `margin_threshold = 0.20`, kết hợp lớp `background` thật và kiểm tra entropy.
3. **Thống nhất tiền xử lý toàn hệ thống (`server/app/pipelines/preprocess.py` dùng chung 1 nguồn sự thật)**:
   - Một module duy nhất dùng cho Training, Evaluation, ONNX/TFLite Export, Cloud Serving, và Enrollment:
     - `FPS = 15`, `TARGET_FRAMES = 60`, `INTERPOLATION = 'linear'`.
     - Loại bỏ hoàn toàn bản copy-paste lệch nhau giữa `kaggle_train.py`, `data_processer.py`, `inference.py`, `user_enrollment.py`, `enrollment.py`.
4. **Đẩy toàn bộ tác vụ nặng ra ngoài `asyncio` Event Loop**:
   - Inference ONNX Runtime / PyTorch: chạy qua `BoundedInferencePool` (`ThreadPoolExecutor(max_workers=N)` với micro-batching hoặc `asyncio.to_thread`, đặt giới hạn hàng đợi `max_pending_frames = 2` per session — drop frame cũ nếu client gửi nhanh hơn tốc độ xử lý để tránh tích tụ độ trễ).
   - MediaPipe Tasks (chỉ dùng cho chế độ fallback JPEG hoặc Mode 2 video upload): chạy trong worker pool riêng (mỗi worker giữ pool đối tượng `PoseLandmarker` + `HandLandmarker` với `running_mode=IMAGE` hoặc gắn 1-1 với job, không dùng chung tracker giữa 2 user!).
   - Mode 2 dịch video (`POST /api/v1/vsl/translate-video`): xử lý bất đồng bộ qua **ARQ / Celery + Redis** (đã có `redis` trong `docker-compose.yml`), không chạy trực tiếp trong HTTP request handler.
5. **Dọn dẹp Router, sửa Auth & loại bỏ Dead Code**:
   - Xóa `server/main.py` cũ và `server/app/routers/vsl_ws_skeleton.py` lỗi (`predict_sequence` không tồn tại).
   - Xóa các endpoint enrollment trùng lặp trong `vsl_ws.py`; gom toàn bộ API mới vào namespace `/api/v1/*` và `/ws/v1/*`.
   - **Bảo mật WebSocket Auth**: Đọc JWT từ HTTP Header `Authorization: Bearer <jwt>` (Flutter `IOWebSocketChannel.connect(uri, headers: ...)` hỗ trợ chuẩn) hoặc fallback qua frame JSON đầu tiên `{"type": "auth", "token": "<jwt>"}` (timeout 5s). **Cấm truyền JWT qua query string `?token=`** để tránh lộ token trong log Nginx/Cloudflare/ALB.
   - Tạm đóng/deprecated luồng fine-tune classifier 50 epoch (`user_enrollment.py`) ở Phase 1 để tránh catastrophic forgetting; thay bằng **Prototype Enrollment (ArcFace + kNN/cosine)** ở Phase 2 (xem mục 3.2).
6. **Sửa `start.sh`, `Dockerfile`, `requirements.txt`**:
   - `start.sh`: đổi sang `exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}" --workers "${UVICORN_WORKERS:-2}" --proxy-headers` (tuyệt đối KHÔNG `--reload` trong production).
   - Chia `requirements-serve.txt` siêu gọn (`fastapi`, `uvicorn[standard]`, `onnxruntime`, `numpy`, `pydantic`, `redis`, `arq`, `clerk-backend-api`, `httpx`, `python-multipart`, cộng `mediapipe` + `opencv-python-headless` cho video worker) và `requirements-train.txt` riêng (PyTorch, scikit-learn, pandas, scipy, wandb). Giảm dung lượng Docker image từ ~5 GB xuống < 700 MB.

---

### 2.2. Giao thức Chuẩn v1 giữa Flutter Mobile & FastAPI Backend (Đồng Bộ 100% Với `02-flutter-mobile-architecture.md`)

#### Quyết định truyền tải: Landmarks vs JPEG Frames vs On-Device Hybrid

| Tiêu chí | **On-Device Primary** (MediaPipe Tasks + TFLite/ONNX trên điện thoại) | **Cloud Landmarks (`mode: "landmarks"`)** | **Cloud JPEG (`mode: "jpeg"`)** |
|---|---|---|---|
| **Vai trò trong SignConnect** | **Mặc định Phase 1 (80 ký hiệu + `background`)** | **Cloud chính** (mở rộng từ vựng, Phase 2 LLM/FAISS, telemetry opt-in) | **Fallback đặc biệt** (debug / máy quá yếu, giới hạn Pro) |
| **Băng thông uplink @ 15 FPS** | **0 KB/s** (offline 100%) | **~14–28 KB/s** (~0.9 KB binary Float32 hoặc ~1.8 KB JSON/frame) | **~225–375 KB/s** (480×360 Q65 = 15–25 KB/frame -> ~13–22 MB/phút) |
| **Độ trễ End-to-End sau khi kết thúc ký hiệu** | **80–150 ms** (+ 350–450 ms idle gate) | **180–320 ms** (+ idle gate) | **450–900 ms** (+ idle gate, dễ nghẽn trên 4G) |
| **Quyền riêng tư (App Store / Deaf trust)** | **Tuyệt đối** — hình ảnh khuôn mặt không rời máy | **Cao** — chỉ gửi tọa độ khung xương ẩn danh | **Thấp** — truyền hình ảnh camera lên server |
| **Chi phí hạ tầng Server / MAU** | **$0.00** (chỉ tốn CDN tải model ~4–6 MB) | **~$0.02 – $0.05 / MAU** (CPU ONNX) | **~$1.50 – $4.00 / MAU** (MediaPipe server-side ngốn ~1–2 vCPU/stream) |

> **Chìa khóa triệt tiêu Training/Serving Skew**: Lý do web prototype trước đây (`src/hooks/useVSLFrames.ts#L51-L55`) phải gửi JPEG lên server là vì tập huấn luyện dùng `mp.solutions.holistic` cũ của Python còn trình duyệt dùng MediaPipe Tasks. Khi hồi sinh cho Flutter, **bắt buộc dùng chính xác cùng bộ tệp `.task` của MediaPipe Tasks** (`pose_landmarker_lite.task` hoặc `full.task` + `hand_landmarker.task` cùng phiên bản) cho cả pipeline trích xuất dữ liệu huấn luyện lẫn Flutter iOS/Android. Khi đó sai lệch tọa độ bằng 0 và toàn bộ lợi ích On-device + Cloud Landmarks được khai mở.

#### Kiến trúc luồng xử lý Hybrid (Mermaid)

```mermaid
flowchart LR
    subgraph Mobile["Flutter App (iOS & Android)"]
        CAM["Camera 15 FPS\n(Front/Rear + Auto Un-mirror)"] --> MP["MediaPipe Tasks Native\n(PoseLandmarker + HandLandmarker)"]
        MP --> NORM["Feature Pack v1_226\n(25x4 Pose + 21x3 LH + 21x3 RH)"]
        NORM --> SEG["On-Device MotionSegmenter\n(SW + dt norm, idle-trim)"]
        SEG -->|"Offline / Core 80 signs"| TFL["TFLite / ONNX INT8\n(3-6 MB, <150ms)"]
        TFL --> UI["Caption UI + flutter_tts"]
        NORM -.->|"Online Extended / Phase 2 LLM"| WS["WS /ws/v1/vsl/stream\n(mode=landmarks)"]
    end

    subgraph Cloud["FastAPI AI Backend (server/)"]
        WS --> AUTH["Clerk JWT Auth\n(Header / First Frame)"]
        AUTH --> SESS["Per-Connection VSLSession\n(Isolated State)"]
        SESS --> POOL["Bounded ONNX Worker Pool\n(ModelRegistry Read-Only)"]
        POOL -->|"Phase 2"| FAISS["FAISS Prototype Index\n+ Gloss->VI LLM"]
        FAISS --> WS
        POOL --> WS
        REST1["POST /api/v1/vsl/translate-video"] --> Q["Redis / ARQ Queue"]
        Q --> VW["Video Worker\n(MediaPipe Tasks + ONNX)"]
        REST2["GET /api/v1/vocab"] --> CDN["Model OTA Manifest + SHA256"]
        REST3["POST /api/v1/stt/token"] --> DG["Deepgram Nova-3 Temp Token"]
    end
```

#### Danh mục Endpoint Chuẩn v1 (Canonical API Contract)

1. **`WS /ws/v1/vsl/stream`** — Nhận diện VSL thời gian thực (Cloud Landmarks / Fallback JPEG)
   - **Xác thực**:
     - Ưu tiên HTTP Header: `Authorization: Bearer <clerk_jwt>`.
     - Fallback (nếu môi trường không gửi được header): trong vòng **5 giây** sau `onopen`, client gửi frame đầu tiên `{"type": "auth", "token": "<clerk_jwt>"}`. Quá hạn hoặc sai token -> đóng mã `4001`.
   - **Khởi tạo phiên (Client -> Server)**:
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
     - Quy ước tọa độ bắt buộc (`mirrored`): Client Flutter **chủ động hiệu chỉnh hướng camera trước** sao cho tọa độ gửi đi luôn ở dạng **không lật gương về mặt giải phẫu** (tay trái thật của người ký ở `left_hand`, vai trái ở index 11) và đặt `"mirrored": false`. Nếu thiết bị không tự hiệu chỉnh được thì gửi `"mirrored": true` để server thực hiện flip $x \leftarrow 1 - x$ và **đổi chỗ đầy đủ cả cặp pose lẫn 2 bàn tay**.
   - **Phản hồi sẵn sàng (Server -> Client)**:
     ```json
     {
       "type": "status",
       "status": "ready",
       "session_id": "sess_01J...",
       "model_version": "v1.0.0",
       "feature_schema": "v1_226",
       "vocab_size": 81,
       "target_frames": 60,
       "fps": 15
     }
     ```
   - **Gửi khung hình Landmarks (Client -> Server @ 15 FPS)**:
     - JSON chuẩn (dễ debug) hoặc Binary Float32 little-endian (`[ts_ms: float64] + [226 float32]` = 912 bytes/frame để tối ưu băng thông):
     ```json
     {
       "type": "frame",
       "ts_ms": 1733443200123,
       "pose": [[0.51, 0.22, -0.12, 0.98], "... (25 điểm upper-body)"],
       "left_hand": [[0.62, 0.48, -0.05], "... (21 điểm hoặc null)"],
       "right_hand": [[0.39, 0.45, -0.04], "... (21 điểm hoặc null)"],
       "face": null
     }
     ```
     - *Ghi chú schema*: `v1_226` = `25 × 4` (pose `x, y, z, visibility`) + `21 × 3` (left hand) + `21 × 3` (right hand) = **226 floats**. Ở Phase 1.5+, trường `face` bổ sung 18 điểm Facial Non-Manual Markers × 3 = 54 floats -> schema `v1_280`.
   - **Heartbeat chuẩn**: Client gửi `{"type": "ping", "ts_ms": ...}` mỗi 20s; Server trả `{"type": "pong", "ts_ms": ...}` (bỏ hoàn toàn hack gửi 1 byte rác JPEG ở `useVSLFrames.ts#L139-L142`).
   - **Sự kiện kết quả (Server -> Client)**:
     - Trạng thái phát hiện chuyển động (giúp UI hiển thị vòng sáng đang ký):
       `{"type": "state", "signing": true, "motion": 1.24}`
     - Kết quả nhận diện ký hiệu (chỉ phát khi vượt ngưỡng confidence + margin và không phải `background`):
       ```json
       {
         "type": "prediction",
         "word": "cảm ơn",
         "gloss": "CAM_ON",
         "class_id": 12,
         "confidence": 0.914,
         "margin": 0.742,
         "top_k": [
           {"word": "cảm ơn", "gloss": "CAM_ON", "confidence": 0.914},
           {"word": "xin lỗi", "gloss": "XIN_LOI", "confidence": 0.172},
           {"word": "chào", "gloss": "CHAO", "confidence": 0.041}
         ],
         "region": "all",
         "ts_ms": 1733443201850,
         "latency_ms": 42
       }
       ```
     - Kết quả ghép câu tự nhiên (Phase 2, khi `use_llm_polish: true`):
       `{"type": "sentence", "text": "Tôi cần gặp bác sĩ ngay.", "glosses": ["TOI", "CAN", "BAC_SI", "NGAY"], "source": "llm"}`
     - Lỗi có mã cấu trúc:
       `{"type": "error", "code": "AUTH_FAILED" | "RATE_LIMITED" | "INVALID_PAYLOAD" | "MODEL_UNAVAILABLE", "message": "..."}`
   - **Mã đóng kết nối WebSocket chuẩn (Close Codes — đồng bộ với Flutter `02` mục 2.5.C.5)**:
     - `4001` (`Unauthorized` / Token hết hạn): JWT không hợp lệ hoặc hết hạn trong cửa sổ 5s xác thực -> client refresh JWT 1 lần rồi kết nối lại, nếu vẫn fail thì chuyển về Offline On-Device.
     - `4002` (`Invalid Config/Region`): Tham số `region`, `mode`, hoặc `feature_schema` không hợp lệ -> client không reconnect, báo lỗi cấu hình.
     - `4003` (`Forbidden / Entitlement Required`): Tài khoản chưa đủ quyền truy cập tính năng yêu cầu (ví dụ bật `mode: "jpeg"` hoặc `use_llm_polish: true` ở gói Free) -> không reconnect.
     - `4008` (`Idle Timeout`): Không nhận được frame hay `ping` sau 30s -> client tự chuyển mượt sang Offline On-Device và exponential backoff khi cần kết nối lại.
     - `4029` (`Quota Exceeded / Rate Limited`): Vượt hạn mức phút Cloud WS miễn phí trong ngày hoặc vượt giới hạn tần suất frame -> client tiếp tục chạy On-Device 80 từ miễn phí mà không làm gián đoạn cuộc hội thoại.

2. **`POST /api/v1/vsl/translate-video`** & **`GET /api/v1/vsl/jobs/{job_id}`** — Mode 2: Dịch Video Clip
   - Auth: `Authorization: Bearer <clerk_jwt>`.
   - `POST` nhận `multipart/form-data`: `file` (MP4/MOV, giới hạn Phase 1: ≤ 60 giây, ≤ 50 MB), `region` (`all|bac|nam|trung`), `use_llm_polish` (`bool`). Trả ngay `202 Accepted` với `{"job_id": "job_...", "status": "queued"}`.
   - `GET /api/v1/vsl/jobs/{job_id}` trả trạng thái `queued | processing | completed | failed` và kết quả:
     `{"job_id": "...", "status": "completed", "segments": [{"start_ms": 400, "end_ms": 1550, "word": "xin chào", "gloss": "XIN_CHAO", "confidence": 0.93}], "transcript": "xin chào tôi cần giúp đỡ", "polished_text": "Xin chào, tôi cần giúp đỡ."}`.

3. **`GET /api/v1/vocab?region=all|bac|nam|trung`** — Danh mục từ vựng & OTA Model Manifest
   - Trả về metadata để Flutter tải gói model offline về máy và kiểm tra tính toàn vẹn:
     ```json
     {
       "model_version": "v1.0.0",
       "region": "all",
       "target_frames": 60,
       "fps": 15,
       "feature_schema": "v1_226",
       "vocab_size": 81,
       "download_url": "https://cdn.signconnect.vn/models/v1.0.0/vsl_core80_int8.tflite",
       "sha256": "...",
       "size_bytes": 4194304,
       "signs": [
         {"id": 0, "gloss": "XIN_CHAO", "text_vi": "xin chào", "category": "daily", "regions": ["all"], "demo_video_url": "..."}
       ]
     }
     ```

4. **`POST /api/v1/stt/token`** — Cấp Temporary Token cho Deepgram Nova-3 (Nghe -> Phụ đề tiếng Việt)
   - Auth: `Authorization: Bearer <clerk_jwt>` kết hợp kiểm tra Entitlement (đồng bộ từ RevenueCat webhook) & hạn mức phút tháng trên Redis/Postgres:
     - **Free**: 15 phút dùng thử/tháng (sau đó dùng OS native STT miễn phí $0).
     - **Plus**: 120 phút/tháng | **Pro Max**: 350 phút/tháng | **Family**: 400 phút/tháng (pool 4 thành viên) | **Top-up Add-on**: +180 phút.
   - Khi còn hạn mức: Server gọi Deepgram API tạo key ngắn hạn (TTL **60–120 giây**, chỉ cấp quyền `usage:write` / streaming), trả `{ "token": "...", "expires_in_s": 90, "quota_remaining_s": ... }` — tuyệt đối không nhúng master `DEEPGRAM_API_KEY` vào APK/IPA Flutter. Client chạy **Client-side Silero VAD** cắt khoảng lặng (~40% lưu lượng im lặng không gửi lên Deepgram) và gửi heartbeat cập nhật thời lượng sử dụng thực tế.
   - Khi hết hạn mức hoặc chưa có quyền: trả HTTP **`402 Payment Required`** (hết gói/chưa nâng cấp) hoặc **`429 Too Many Requests`** (hết hạn mức tháng) kèm `{"code": "STT_QUOTA_EXCEEDED", "quota_remaining_s": 0, "fallback": "os_stt"}` để Flutter tự động chuyển mượt sang OS STT không gián đoạn giao tiếp.

5. **`DELETE /api/v1/account`** — Xóa Tài Khoản & Dữ Liệu Người Dùng (Bắt Buộc Apple 5.1.1(v) & Google Play Data Deletion)
   - Auth: `Authorization: Bearer <clerk_jwt>`.
   - Thực hiện xóa sạch (hard-delete/purge) toàn bộ dữ liệu liên quan `user_id` trên backend: hồ sơ calibration (`user_profiles`), dữ liệu enrollment/prototype cá nhân, job dịch video tạm & bản ghi quota trên Postgres/Redis, đồng thời gọi Clerk Backend API thu hồi phiên & xóa liên kết người dùng. Trả `200 OK` `{"status": "deleted", "user_id": "..."}` (kèm trang web `/xoa-tai-khoan` gọi cùng quy trình cho Google Play Data Safety).

6. **`GET /api/v1/health`** & **`GET /api/v1/models/status`**
   - Kiểm tra trạng thái sẵn sàng (liveness/readiness probe cho Docker/Kubernetes), trả về phiên bản model, số phiên WS đang hoạt động, độ dài hàng đợi Redis/ARQ.

---

### 2.3. Quy hoạch Hạ tầng CPU / GPU Theo Quy Mô Người Dùng (Hybrid Architecture)

Nhờ **Phase 1 chạy On-device là chính** (chỉ đẩy lên Cloud cho chế độ Landmarks mở rộng, Mode 2 dịch video clip, và Phase 2 LLM/FAISS), nhu cầu server cực kỳ tinh gọn:

| Quy mô | Kết nối WS đồng thời (Peak) | Hạ tầng đề xuất | Ước tính chi phí hạ tầng / tháng |
|---|---|---|---|
| **MVP / Beta (≤ 1.000 MAU)** | 5–15 WS landmarks + 1–2 video jobs/phút | 1× VPS **4 vCPU / 8 GB RAM** (CPU-only, ONNX Runtime INT8 + Redis + FastAPI) + Cloudflare R2/CDN (miễn phí egress cho OTA model) | **~$35 – $60 / tháng** |
| **Growth (10.000 MAU)** | 50–150 WS landmarks + 5–15 video jobs/phút | 2× API nodes (**4 vCPU / 8 GB RAM** autoscaling) + 1× Video Worker (**8 vCPU / 16 GB RAM** hoặc 1× L4/T4 Spot GPU nếu lượng video clip lớn) + Managed Redis | **~$220 – $450 / tháng** |
| **Scale Phase 2 (50.000+ MAU)** | 300–800 WS landmarks + FAISS + LLM | Kubernetes HPA (CPU nodes cho ONNX + FAISS) + GPU Inference Pool (NVIDIA L4/A10G cho batch CSLR & video) | **~$1.200 – $2.500 / tháng** |

> **Cảnh báo sizing**: Nếu dùng **Cloud JPEG** làm mặc định thay vì On-device/Landmarks, mỗi 100 kết nối đồng thời sẽ cần ~100–150 vCPU (hoặc 8–10 GPU) chỉ để giải mã ảnh và chạy MediaPipe — đẩy hóa đơn lên **$2.500 – $6.000 / tháng ngay ở 10.000 MAU**, phá vỡ hoàn toàn bài toán kinh doanh của app tiêu dùng.

---

## 3. Chiến Lược Hồi Sinh Dữ Liệu & Mô Hình Thực Chiến Trên Camera Điện Thoại

### 3.1. Giai Đoạn 1 (Phase 1 — Shippable MVP Cho App Store & Google Play)

Mục tiêu của Phase 1 **KHÔNG PHẢI** nhận diện 3.000 từ từ điển hàn lâm với độ chính xác 0%, mà là **nhận diện cực kỳ ổn định, đáng tin cậy trên camera điện thoại thật đối với 80 ký hiệu thiết yếu nhất trong đời sống hàng ngày** (kết hợp cùng STT nghe-ra-chữ và bảng Quick-Phrase/TTS để người dùng luôn giao tiếp được 100% trong mọi hoàn cảnh).

#### A. Bộ từ vựng khởi đầu thực tế: 80 Ký Hiệu Cốt Lõi + 1 Lớp `background` = 81 Lớp

Tất cả nhãn được quản lý qua bảng ánh xạ chuẩn (`gloss_id -> text_vi` giữ nguyên dấu cách và dấu thanh tiếng Việt, xóa bỏ vĩnh viễn lỗi `replace(" ", "")`):

| Nhóm tình huống | Số lượng | Ví dụ ký hiệu cốt lõi (ưu tiên tần suất cao & khác biệt hình thái rõ) |
|---|---|---|
| **1. Chào hỏi, Giao tiếp & Tự giới thiệu** | 20 từ | `xin chào`, `cảm ơn`, `xin lỗi`, `tạm biệt`, `tôi`, `bạn`, `có`, `không`, `đồng ý`, `hiểu`, `không hiểu`, `nói chậm lại`, `lặp lại`, `tôi là người Điếc`, `xin viết ra`, `đợi một chút`, `tốt`, `xấu`, `thích`, `cần` |
| **2. Y tế, Bệnh viện & Khẩn cấp (Ưu tiên cao nhất)** | 20 từ | `cấp cứu`, `giúp đỡ`, `bác sĩ`, `bệnh viện`, `thuốc`, `đau`, `đau đầu`, `đau bụng`, `sốt`, `ho`, `khó thở`, `dị ứng`, `chóng mặt`, `gọi người thân`, `công an`, `nguy hiểm`, `chảy máu`, `mệt`, `khỏe`, `uống nước` |
| **3. Mua sắm, Thanh toán, Ăn uống & Đi lại** | 20 từ | `bao nhiêu tiền`, `đắt`, `rẻ`, `mua`, `trả tiền`, `chuyển khoản`, `tiền mặt`, `hóa đơn`, `ăn`, `uống`, `cơm`, `nước`, `nhà vệ sinh`, `ở đâu`, `đi`, `đến`, `dừng lại`, `gần`, `xa`, `địa chỉ` |
| **4. Gia đình, Thời gian, Số lượng & Hỏi đáp** | 20 từ | `bố`, `mẹ`, `con`, `vợ`, `chồng`, `gia đình`, `nhà`, `hôm nay`, `ngày mai`, `hôm qua`, `bây giờ`, `sáng`, `tối`, `ai`, `cái gì`, `khi nào`, `tại sao`, `mấy giờ`, `nhiều`, `ít` |
| **5. Lớp phủ định thật (`background`)** | 1 lớp | Trạng thái không ký (ngồi yên, nghỉ tay, cử chỉ tự nhiên, cầm đồ, chuyển tiếp giữa 2 ký hiệu) |

- **Xử lý vùng miền (Bắc / Nam / Trung) ở Phase 1**:
  - Hợp tác với phiên dịch viên VSL chọn bộ 80 từ có độ thống nhất cao trên toàn quốc (`region = 'all'`).
  - Với ~10–15 từ có biến thể Bắc/Nam khác hẳn nhau (ví dụ: `bạn`, `cảm ơn`, `không`, `bố/ba`), thu thập **cả 2 biến thể làm sub-cluster** và ánh xạ cùng về 1 nghĩa tiếng Việt (hoặc tách lớp `CAM_ON_BAC` / `CAM_ON_NAM` khi train rồi gộp xác suất khi hiển thị) để người dùng ở bất kỳ miền nào cũng ký được ngay mà không phải chọn nhầm model vùng.

#### B. Quy trình thu thập video di động đa người ký (Multi-Signer Mobile Protocol)

Video phòng thu từ MOET (`qipedc.moet.gov.vn`) **chỉ được dùng làm dữ liệu pre-training bổ trợ (pretrain backbone)** hoặc tham chiếu hình ảnh minh họa (kiểm tra bản quyền/trích nguồn trước khi dùng làm video mẫu công khai), **KHÔNG dùng làm tập train chính duy nhất**.

- **Mục tiêu số lượng Phase 1 (tối thiểu để đạt > 88% thực chiến)**:
  - **20–30 người ký thật** (tuyển từ Hội Người Điếc Hà Nội / TP.HCM / Đà Nẵng + sinh viên/giảng viên VSL; trả thù lao minh bạch & ký phiếu đồng ý sử dụng dữ liệu huấn luyện).
  - Mỗi ký hiệu: **≥ 40–60 clip gốc** từ ít nhất **15 người ký khác nhau** (tổng **~3.500–5.000 clip ký hiệu**).
  - Lớp `background` thật: **~1.500–2.000 clip** (~25–30% tổng dataset), gồm 4 nguồn thật quay bằng điện thoại:
    1. *Idle / Micro-motion* (ngồi nhìn camera, chớp mắt, gật đầu, tay để dưới khung hình).
    2. *Everyday non-sign gestures* (gãi đầu, chỉnh kính, vuốt tóc, uống nước, cầm điện thoại, vẫy ruồi).
    3. *Hard-negative epenthesis* (đoạn tay giơ lên chuẩn bị ký hoặc hạ tay xuống sau khi ký xong — cắt trực tiếp từ khoảng đệm trước/sau các clip VSL thật).
    4. *Out-of-vocabulary (OOV) signs* (100+ ký hiệu VSL khác ngoài 80 từ core để dạy mô hình biết từ chối thay vì đoán ép).
- **Đa dạng hóa điều kiện camera điện thoại (bắt buộc trong hướng dẫn quay)**:
  - Quay trực tiếp bằng **app thu thập Flutter nội bộ** (chính camera pipeline & MediaPipe Tasks của app thật!) ở **15 FPS** (hoặc 30 FPS downsample đều về 15 FPS).
  - Thiết bị: pha trộn iOS (iPhone 11–16) & Android tầm trung (Samsung A-series, Xiaomi Redmi, Oppo).
  - Bối cảnh & góc máy: đặt điện thoại trên bàn (góc hất lên 15°–25°), cầm 1 tay, đứng/ngồi, nền nhà/quán cà phê/ngoài trời, ánh sáng ấm/lạnh/ngược sáng nhẹ, áo dài tay vs ngắn tay, màu áo tiệp màu da.
  - Chuẩn khung hình: nửa thân trên (đỉnh đầu -> thắt lưng) nằm gọn trong khung, camera trước được un-mirror chuẩn giải phẫu ngay lúc thu.

#### C. Chiến lược chia dữ liệu Signer-Disjoint (Chống rò rỉ 100%)

- **Nguyên tắc bất di bất dịch**: Chia theo **`signer_id`** (70% người ký vào Train, 15% vào Validation, 15% vào Test).
  - Ví dụ với 24 người ký: 17 người Train, 3–4 người Val, 3–4 người Test — đảm bảo phân bố vùng miền và tay thuận (trái/phải) cân bằng giữa 3 tập.
  - **Cấm tuyệt đối** chia ngẫu nhiên theo clip hoặc theo `i % 4`, và cấm đặt bất kỳ bản augmentation nào vào Val/Test.
  - Lưu Checkpoint chỉ khi `val_macro_f1 > best_val_f1 + 1e-4` (dùng dấu `>` chặt, khởi tạo `best_val_f1 = -1.0`, tuyệt đối không dùng `>=` từ `0.0`).

#### D. Biểu diễn đặc trưng (Feature Representation) & Augmentation Chuẩn Hóa

1. **Canonical Wire Schema `v1_226`** (từ MediaPipe Tasks `PoseLandmarker` + `HandLandmarker`):
   - Upper-body Pose: 25 điểm × 4 `(x, y, z, visibility)` = 100.
   - Left Hand: 21 điểm × 3 `(x, y, z)` = 63.
   - Right Hand: 21 điểm × 3 `(x, y, z)` = 63.
   - *Mở rộng Phase 1.5 (`v1_280`)*: thêm **18 điểm Facial Non-Manual Markers (NMMs)** từ `FaceLandmarker` (6 điểm lông mày, 4 điểm mí mắt, 6 điểm viền/khóe miệng, đỉnh mũi, cằm) × 3 = 54 floats để phân biệt câu hỏi, phủ định, và sắc thái cảm xúc vốn là thành phần ngữ pháp bắt buộc trong VSL.
2. **Feature Engineering bên trong bước tiền xử lý (tính tự động ở cả train & on-device TFLite/ONNX)**:
   - **Tọa độ chuẩn hóa thân trên**: Dịch gốc về trung điểm 2 vai, chia cho trung vị `shoulder_width` của cửa sổ (giảm nhiễu jitter theo từng frame hơn chia từng frame riêng lẻ, nhưng vẫn bất biến khoảng cách camera).
   - **Tọa độ bàn tay cục bộ (Hand-local shape)**: Với mỗi bàn tay, lấy tọa độ 20 khớp ngón tay trừ đi cổ tay (`hand[i] - hand[0]`) chia cho chiều dài bàn tay (`||hand[9] - hand[0]||`) -> giúp mô hình nhận diện chính xác hình dạng bàn tay (handshape) dù tay ở gần hay xa vai.
   - **Động học (Kinematics)**: Vận tốc bậc 1 ($\Delta x_t = x_t - x_{t-1}$) cho cổ tay, đầu ngón tay và khớp khuỷu -> tăng mạnh khả năng phân biệt ký hiệu chuyển động ngược chiều (ví dụ `đến` vs `đi`, `mua` vs `bán`).
   - **Mặt nạ thiếu bàn tay (Hand presence flags)**: 2 bit cờ `has_left_hand`, `has_right_hand` thay vì để toàn số `0.0` dễ nhầm với tâm vai `(0, 0, 0)`! (Lỗi âm thầm cực lớn trong code cũ: sau khi dịch tâm về vai, điểm `(0,0,0)` của bàn tay bị mất detect bị dịch thành `(-center)/sw` — tạo ra một bàn tay "ma" bay lơ lửng góc trên trái màn hình! Cần **zero-mask lại các landmark bị missing SAU KHI normalize**!).
3. **Sửa toàn diện Online Augmentation**:
   - **Xóa bỏ `_normalize_xy_to_01`** trong `aug_scale` -> scale đồng nhất cả X và Y quanh tâm vai `(cx, cy)` với hệ số `[0.85, 1.15]` mà không làm méo aspect ratio.
   - **Sửa Mirror có chọn lọc**: Flip `x -> 1.0 - x` (trên tọa độ raw trước normalize, giữ nguyên điểm missing = 0), đổi đầy đủ **toàn bộ cặp đối xứng Pose** `(1,4),(2,5),(3,6),(7,8),(9,10),(11,12),(13,14),(15,16),(17,18),(19,20),(21,22),(23,24)` VÀ **đổi 2 bàn tay** `left_hand <-> right_hand`. Lưu ý: Chỉ áp dụng mirror cho các ký hiệu đối xứng hoặc thuận tay trái/phải hợp lệ trong VSL (cẩn thận với ký hiệu mang hướng địa lý/chữ cái đánh vần).
   - **Camera-angle & Missing-frame Augmentation**: Xoay 3D nhẹ (yaw/pitch/roll ±12°) mô phỏng điện thoại đặt thấp/nghiêng, drop ngẫu nhiên 1–3 frame tay liên tiếp (mô phỏng motion blur camera điện thoại), time-warp `[0.75, 1.35]`, random crop biên đầu/cuối ±10% (mô phỏng lỗi cắt biên của `MotionSegmenter`).

#### E. Kiến Trúc Mô Hình Phase 1 (Tối Ưu Cho Di Động)

Thay vì `VSLBiLSTM` 3 lớp nặng nề (~6M+ tham số, khó lượng tử hóa INT8, tốc độ chậm trên NPU di động), đề xuất **Compact Multi-Scale TCN + Light Self-Attention (hoặc Mobile ST-GCN Lite)**:
- **Đầu vào**: `(B, T=60, D_feat)` (với `v1_226` + hand-local + velocity + presence mask -> khoảng 350–400 chiều, chiếu qua Linear + LayerNorm về `d_model = 192`).
- **Backbone**:
  - 4 khối **Depthwise Separable Multi-Scale Temporal Conv (kernel 3, 5, 9)** với Squeeze-and-Excitation + Residual (nắm bắt tốt cả chuyển động nhanh của ngón tay lẫn quỹ đạo dài của cánh tay).
  - 2 lớp **Lightweight Transformer Encoder** (4 heads, `d_model=192`, FFN 384) + Attentive Statistics Pooling (mean + std pooling theo thời gian).
- **Đầu ra**: **Cosine Classifier / Sub-center ArcFace Head** (`81` lớp) + Temperature Scaling (hiệu chỉnh xác suất để `confidence` phản ánh đúng xác suất thật).
- **Kích thước & Tốc độ mục tiêu**:
  - ~1.2M – 2.2M tham số.
  - Export **FP16 (~3–4 MB)** và **INT8 (~1.5–2.5 MB)** sang **TFLite** (hoặc **ONNX Runtime Mobile**).
  - Thời gian suy luận 1 cửa sổ 60 frame: **8–18 ms trên iPhone 12+ (CoreML/Metal)** và **15–35 ms trên Android tầm trung Snapdragon 695/778G (XNNPACK/NNAPI)**.

---

### 3.2. Giai Đoạn 2 (Phase 2 — Mở Rộng 500–3.000+ Ký Hiệu & Câu Tiếng Việt Tự Nhiên)

Khi Phase 1 đã có người dùng thật và vòng phản hồi dữ liệu (opt-in flywheel từ người dùng đóng góp clip):

1. **Backbone Biểu Diễn Khung Xương Cấp Cao**:
   - Nâng cấp lên **ST-GCN++ / CTR-GCN** kết hợp **Pose-Stream Transformer** đa luồng (Joint stream + Bone stream + Motion stream + Face NMM stream `v1_280`).
   - Pre-train tự giám sát (Masked Pose Modeling / Contrastive Skeleton Pretraining) trên toàn bộ video MOET (~4.362 clip) + bộ dữ liệu mở ngôn ngữ ký hiệu quốc tế (WLASL, MS-ASL, AUTSL — học hình học bàn tay và động học khớp phổ quát), sau đó fine-tune trên dữ liệu VSL di động đa người ký.
2. **Metric Learning (ArcFace / SupCon) + FAISS Retrieval — Giải Quyết Long-Tail & Cá Nhân Hóa Không Quên Từ**:
   - Thay vì phân loại softmax thuần trên 3.000 lớp (rất yếu khi nhiều lớp chỉ có 3–5 mẫu), huấn luyện encoder tạo vector nhúng $e \in \mathbb{R}^{256}$ chuẩn hóa $L_2$ bằng **ArcFace + Supervised Contrastive Loss (SupCon)**.
   - Lưu centroid (và các sub-prototype vùng miền) của từng ký hiệu vào **FAISS (`IndexFlatIP` / `HNSW`)** (với 3.000 lớp × 3 prototype × 256 float32 chỉ tốn **~9 MB RAM**, tìm kiếm < 1 ms!).
   - **Thay thế hoàn toàn pipeline Fine-tuning 50 epoch hỏng hóc**: Khi người dùng mới enroll 3–5 từ khó hoặc thêm ký hiệu riêng (tên riêng, biệt danh gia đình), hệ thống chỉ chạy encoder trích xuất embedding của 3 lần ký -> tính prototype cá nhân và chèn vào **User Overlay Index** (ưu tiên tìm kiếm kết hợp với Base Index). **Thời gian cá nhân hóa < 2 giây, 0% Catastrophic Forgetting, không cần GPU fine-tune trên server!**
3. **Nhận Diện Ký Hiệu Liên Tục (CSLR) & Xử Lý Co-Articulation**:
   - Ở Phase 1, người dùng cần dừng nhẹ ~0.4s giữa các từ để `MotionSegmenter` cắt biên.
   - Ở Phase 2, thu thập dữ liệu **câu liên tục** (3–8 ký hiệu/câu với biến đổi co-articulation và epenthesis tự nhiên), huấn luyện mô hình **Streaming Conformer / ST-GCN + CTC Loss** (kèm Temporal Action Segmentation head) cho phép nhận diện luồng ký hiệu liên tiếp không cần nghỉ giữa từng từ.
4. **Pipeline Gloss-to-Vietnamese LLM + TTS**:
   - Ngữ pháp VSL khác tiếng Việt nói (thứ tự thời gian–địa điểm–chủ ngữ–động từ–phủ định/nghi vấn cuối câu; ít hư từ).
   - Chuỗi gloss thô (ví dụ: `HOM_QUA TOI BENH_VIEN BAC_SI KHAM KHONG_CO`) đi qua lớp **Gloss-to-Vietnamese LLM** (Gemini 2.5 Flash-Lite hoặc GPT-4o-mini, prompt cố định kèm few-shot ngữ pháp VSL và luật **chống bịa đặt thông tin y tế/số liệu**) -> `"Hôm qua tôi đi bệnh viện nhưng chưa được bác sĩ khám."`
   - Chế độ an toàn: luôn hiển thị cả **chuỗi từ gốc (glosses)** nhỏ phía trên và **câu tiếng Việt đã làm mượt** cỡ lớn bên dưới để người dùng/người nghe đối chiếu, đặc biệt trong ngữ cảnh bệnh viện/ngân hàng.
   - Phát giọng nói qua **native `flutter_tts` offline** (độ trễ ~50 ms, $0) ở bản Free/cơ bản và tùy chọn **Neural Vietnamese TTS** (giọng tự nhiên Bắc/Nam) ở bản Pro.

---

### 3.3. Phân Tích On-Device vs Cloud & Chi Phí Theo MAU (Unit Economics Alignment)

Để đồng bộ hoàn toàn với cấu trúc gói cước và kiểm soát biên lợi nhuận trong `docs/revival/03-seo-aso-monetization-plan.md` (tỷ giá tham chiếu `1 USD = 25.500 VNĐ`, Deepgram Nova-3 Streaming `$0.0077/phút` giá list / `$0.0048/phút` PAYG, kết hợp **Client-side Silero VAD cắt ~40% khoảng lặng hội thoại** -> mỗi 100 phút hội thoại chỉ tốn **~60 phút billed**), bảng dưới ước tính chi phí AI biến đổi trực tiếp trên mỗi **MAU** ở mức sử dụng trung bình (60% quota) và kịch trần (100% quota):

| Thành phần AI | Free Tier (Offline-First) | Plus (79.000₫/tháng — 120p STT) | Pro Max (149.000₫/tháng — 350p STT) | Ghi chú kỹ thuật & cơ sở tính |
|---|---|---|---|---|
| **VSL Recognition (Phase 1 Core 80 từ)** | **$0.00 / MAU** (On-device MediaPipe Tasks + TFLite INT8) | **$0.00 – $0.03 / MAU** (On-device chính + Cloud Landmarks ưu tiên) | **$0.02 – $0.08 / MAU** (On-device + Cloud Landmarks & fallback giới hạn) | 1 vCPU chạy ONNX INT8 xử lý ~30–50 stream landmarks đồng thời (~$0.0004/phút). *(Cloud JPEG mặc định sẽ vọt lên $1.50–$4.00/MAU — loại bỏ!)* |
| **Hearing Speech -> Captions (STT tiếng Việt)** | **$0.00 / MAU** OS native STT *(+ tối đa $0.04–$0.07 cho 15p dùng thử Deepgram = 9p billed sau VAD)* | **$0.21 – $0.55 / MAU** *(TB 72p raw → 43,2p billed; kịch trần 120p raw → 72p billed sau 40% VAD)* | **$0.60 – $1.62 / MAU** *(TB 210p raw → 126p billed; kịch trần 350p raw → 210p billed sau 40% VAD)* | Hết quota -> `POST /api/v1/stt/token` trả `402`/`429`, Flutter chuyển mượt về OS STT ($0) không làm gián đoạn giao tiếp. |
| **Gloss-to-Vietnamese LLM (Phase 2)** | **$0.00 / MAU** (Rule-based template) | **$0.01 – $0.05 / MAU** (≤ 1.000 câu/tháng) | **$0.02 – $0.10 / MAU** (≤ 2.000 câu/tháng) | Gemini 2.5 Flash-Lite / GPT-4o-mini (~$0.0002/câu); cache cụm phổ biến. |
| **Text-to-Speech (TTS tiếng Việt)** | **$0.00 / MAU** (`flutter_tts` OS offline) | **$0.00 / MAU** (`flutter_tts` OS offline) | **$0.00 – $0.12 / MAU** (tùy chọn Cloud Neural TTS) | `flutter_tts` đủ nhanh (~50 ms) và offline 100% cho MVP. |
| **Hạ tầng nền, OTA CDN & Video Clip (Mode 2)** | **~$0.02 / MAU** (~510₫) | **~$0.08 – $0.12 / MAU** | **~$0.12 – $0.25 / MAU** | Cloudflare R2 miễn phí egress cho file `.tflite` 3–4 MB; ARQ video worker dùng chung CPU. |
| **TỔNG COGS AI + INFRA / MAU** | **~$0.02 / MAU** *(~510₫, chưa tính trial 15p)* | **~$0.36 – $0.88 / MAU** *(~9.200 – 22.500₫)* | **~$0.94 – $2.26 / MAU** *(~24.000 – 57.500₫)* | Sau VAT 10% & 15% phí Store (Net ≈ 77,27% Gross = **61.045₫** Plus / **115.136₫** Pro Max) → **Gross Margin 63%–85% (Plus)** và **50%–79% (Pro Max)**, dương ngay cả khi user dùng 100% quota! |

**Kết luận kiến trúc về Privacy, Latency & Offline Reliability**:
- **Offline Reliability**: Bệnh viện (tầng hầm, phòng chụp chiếu), xe buýt, vùng nông thôn thường mất sóng 4G. Chạy **On-device VSL + OS TTS + Quick-Phrase Board** đảm bảo ứng dụng **không bao giờ "câm lặng"** khi mất mạng — yếu tố sống còn để người Điếc tin dùng hàng ngày và vượt qua khâu kiểm duyệt tiện ích của Apple App Store.
- **Privacy**: Không quay lưu hay tải video mặt người dùng lên server trong chế độ giao tiếp trực tiếp mặc định, giảm thiểu rủi ro tuân thủ quyền riêng tư (App Privacy Nutrition Labels / Google Play Data Safety).

---

## 4. Cổng Đánh Giá & Tiêu Chí Phát Hành (Evaluation Gates & Release Criteria)

**Không được phát hành lên TestFlight công khai hoặc App Store / Google Play nếu bất kỳ cổng (Gate) nào dưới đây không đạt.**

### Gate 1 — Chất Lượng Mô Hình Offline (Tập Test Signer-Disjoint Sạch)
Đánh giá trên tối thiểu **4 người ký hoàn toàn mới** chưa từng xuất hiện trong Train/Val (≥ 15 clip/từ + ≥ 300 clip `background` thật):

| Chỉ số | Ngưỡng tối thiểu (TestFlight Beta) | Ngưỡng bắt buộc (Public Store Release) | Ghi chú đo lường |
|---|---|---|---|
| **Top-1 Accuracy (80 lớp VSL)** | ≥ 82.0% | **≥ 88.0%** | Trung bình trên tập signer-disjoint |
| **Top-3 Accuracy (80 lớp VSL)** | ≥ 92.0% | **≥ 95.0%** | Cho phép UI hiện gợi ý chọn nhanh Top-3 |
| **Macro-F1 (80 lớp + `background`)** | ≥ 0.80 | **≥ 0.86** | Không lớp thiết yếu nào (đặc biệt nhóm Y tế/Khẩn cấp) có F1 < 0.75 |
| **Background Precision / Recall** | Recall ≥ 92% | **Recall ≥ 96%** | Chặn triệt để lỗi tự nhảy chữ khi không ký |
| **Expected Calibration Error (ECE)** | ≤ 0.08 | **≤ 0.05** | Đảm bảo ngưỡng `confidence >= 0.65` đáng tin cậy |

### Gate 2 — Kiểm Thử Thực Chiến Trên Camera Điện Thoại Thật (Field Test)
Kiểm thử trên tối thiểu **4 thiết bị mục tiêu**: iPhone SE (2022) / iPhone 12, iPhone 15, Android tầm trung (Snapdragon 695/778G, RAM 6–8 GB), và Android phổ thông (MediaTek Helio G99/Dimensity 6080) trong **4 kịch bản ánh sáng**: (1) Trong nhà ánh sáng trắng, (2) Ánh sáng vàng/thiếu sáng ~50 lux, (3) Ngoài trời/quán cà phê nền đông người, (4) Ngược sáng cửa sổ.

| Tiêu chí | Ngưỡng bắt buộc (Public Release) |
|---|---|
| **Độ chính xác nhận diện thực chiến (End-to-End Live)** | **≥ 82%** trên 20 từ Y tế/Khẩn cấp & **≥ 80%** trên toàn bộ 80 từ (người ký mới, không calibrate) |
| **Tỷ lệ báo giả (False Positive Rate khi không ký)** | **≤ 1 lần / 10 phút** đứng/ngồi tự nhiên, nói chuyện, cầm điện thoại hoặc gãi mặt trước camera |
| **Độ trễ End-to-End (từ lúc kết thúc ký hiệu -> hiện chữ & phát TTS)** | **P50 ≤ 550 ms**, **P95 ≤ 850 ms** (bao gồm `idle_timeout` 350–400 ms + suy luận + TTS onset) |
| **Tốc độ xử lý khung hình (Sustained FPS)** | **≥ 15 FPS ổn định** trong phiên liên tục 15 phút (không tụt dưới 12 FPS do thermal throttling) |
| **Tiêu thụ Pin & Nhiệt độ** | Mức tiêu hao pin **≤ 12% / 30 phút** dùng camera liên tục; máy không báo cảnh báo quá nhiệt |
| **Kiểm tra Mirror Front vs Rear Camera** | Chênh lệch Accuracy giữa camera trước và camera sau **≤ 3%** (xác nhận không bị lỗi đảo tay trái/phải) |

### Gate 3 — Độ Ổn Định Backend & An Toàn Giao Tiếp (Safety & Concurrency)
1. **Load Test Concurrency (`WS /ws/v1/vsl/stream`)**:
   - Chạy tối thiểu **50 kết nối WebSocket đồng thời** gửi luồng landmarks 15 FPS liên tục trong 10 phút (kèm kịch bản ngắt/kết nối lại ngẫu nhiên).
   - **Zero cross-session leakage** (kiểm chứng tự động bằng 2 chuỗi ký hiệu đối lập gửi song song từ 2 client — 100% dự đoán khớp đúng chủ phiên).
   - **P95 server inference latency ≤ 80 ms**; không rò rỉ RAM (RSS ổn định sau 10 phút, tăng < 5%).
2. **Bảo mật & Tuân thủ**:
   - 0 JWT xuất hiện trong access log URL (`Authorization` header / first-frame auth).
   - 100% endpoint v1 trả lỗi chuẩn hóa, không crash khi nhận payload lỗi/thiếu tay/NaN/frame 0 byte.
3. **Cổng An Toàn Ngữ Nghĩa (Abstain / Safety Fallback)**:
   - Khi `confidence < 0.65` hoặc `margin < 0.20`: hệ thống **bắt buộc từ chối phát loa TTS tự động** (chỉ hiện gợi ý Top-3 nhỏ để người Điếc chạm xác nhận hoặc chuyển ngay sang bảng Quick-Phrase / gõ chữ phát loa).
   - **Triết lý an toàn y tế**: *Thà yêu cầu ký lại hoặc chạm 1 nút trên Quick-Phrase còn hơn tự động đọc sai `"đau bụng"` thành `"dị ứng"` trước mặt bác sĩ!*

---

## 5. Tóm Tắt Thứ Tự Triển Khai Đề Xuất (AI Track)

1. **Tuần 1–2 (Ổn định Backend & Khóa Contract)**: Thực thi mục 2.1 & 2.2 (`server/` sạch, session isolation, `preprocess.py` thống nhất `60` frames + `linear` + `15 FPS`, schema `v1_226`, endpoints `/ws/v1/vsl/stream`, `/api/v1/vocab`, `/api/v1/stt/token`, `/api/v1/vsl/translate-video`).
2. **Tuần 2–5 (Thu Thập Dữ Liệu Di Động 80 Từ + `background`)**: Dùng app thu thập nội bộ tích hợp đúng MediaPipe Tasks; tuyển 20–30 người ký VSL; áp dụng QC tự động & kiểm duyệt nhãn bởi phiên dịch viên VSL.
3. **Tuần 5–7 (Huấn Luyện, Hiệu Chỉnh & Export On-Device)**: Pre-train trên MOET + train Compact TCN-Transformer trên tập di động signer-disjoint -> Temperature Scaling -> export TFLite/ONNX INT8 (~3–4 MB) -> tích hợp vào Flutter và chạy Gate 1 & Gate 2.
4. **Tuần 8–10 (Field Testing Với Cộng Đồng Người Điếc & Chỉnh Ngưỡng)**: Thu thập lỗi thực tế (hard negatives, ánh sáng yếu, góc cầm tay), cải thiện mô hình vòng 2 đến khi vượt 100% Gate 1–3 trước khi nộp duyệt App Store / Google Play.
5. **Sau Launch (Phase 2)**: Mở rộng 300 -> 1.000+ ký hiệu bằng ST-GCN + ArcFace + FAISS (kèm Prototype Personalization không quên từ), thu thập dữ liệu câu liên tục (CSLR + Face NMM `v1_280`) và bật Gloss-to-Vietnamese LLM.
