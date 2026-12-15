# Kế Hoạch Thương Mại Hóa, Kiếm Tiền (Monetization), SEO & ASO — SignConnect (Flutter Commercial Revival)

> **Phạm vi tài liệu:** Chiến lược định vị thị trường, mô hình kinh doanh tuân thủ IAP App Store & Google Play, Unit Economics, Kế hoạch SEO tổng thể (tuân thủ chặt chẽ quy trình tại `.agents/skills/seo-plan/SKILL.md` & template `assets/saas.md`), và Kế hoạch ASO + Ra mắt Cộng đồng tại Việt Nam cho ứng dụng di động **SignConnect** (Flutter iOS & Android).
>
> **Đồng bộ kiến trúc liên tài liệu:** Thống nhất hoàn toàn với `docs/revival/01-ai-vsl-architecture.md` và `docs/revival/02-flutter-mobile-architecture.md`:
> - **Phase 1 MVP (Ra mắt cửa hàng ứng dụng):** **80 ký hiệu VSL thiết yếu** (+ 1 lớp `background` = 81 lớp) thuộc 4 nhóm chủ đề (Đời sống/Chào hỏi, Y tế/Khẩn cấp, Mua sắm/Di chuyển, Gia đình/Hỏi đáp), chạy **on-device offline-first** bằng MediaPipe Tasks (`PoseLandmarker` + `HandLandmarker`) + TFLite/ONNX INT8 (~3–6 MB tải OTA qua `GET /api/v1/vocab`), kết hợp **Mode 1: Phiên dịch trực diện 2 chiều** (Phụ đề giọng nói trực tiếp STT, Giọng nói tự động TTS, **Bảng giao tiếp nhanh & Khẩn cấp offline Quick-Phrase + Type-to-Speak** hoạt động tin cậy 100%) và **Mode 2: Dịch Video Clip** (xử lý local + async cloud `POST /api/v1/vsl/translate-video`, xuất phụ đề `.srt`/`.txt`).
> - **Cloud Hybrid:** WebSocket `WS /ws/v1/vsl/stream` mặc định chỉ truyền tọa độ khung xương (`mode: "landmarks"`, 226 floats/frame @ 15 FPS, chi phí server ~$0.02–$0.05/MAU); chế độ `mode: "jpeg"` chỉ mở giới hạn cho gói trả phí cao hoặc debug. STT dùng OS native (`speech_to_text`, $0) cho bản Miễn phí và **Deepgram Nova-3** (token ngắn hạn qua `POST /api/v1/stt/token` có kiểm soát quota tháng; trả `402`/`429` khi hết quota để fallback mượt sang OS STT) cho gói Pro.
> - **Phase 2 (Tháng 4–12):** Mở rộng hàng trăm/nghìn ký hiệu, **Tự thêm ký hiệu cá nhân (FAISS Prototype Personalization)**, Gloss-to-Vietnamese LLM polish, và **Mode 3: Gọi video 1-1 phụ đề kép**.

---

## Mục Lục

1. [Định Vị Thị Trường & Phân Khúc Người Dùng Tại Việt Nam](#1-định-vị-thị-trường--phân-khúc-người-dùng-tại-việt-nam)
2. [Chiến Lược Kiếm Tiền Đạo Đức & Có Lãi (IAP Compliant + Unit Economics)](#2-chiến-lược-kiếm-tiền-đạo-đức--có-lãi-iap-compliant--unit-economics)
3. [Kế Hoạch SEO Tổng Thể (Theo Chuẩn `seo-plan` Skill & SaaS Web-to-App Funnel)](#3-kế-hoạch-seo-tổng-thể-theo-chuẩn-seo-plan-skill--saas-web-to-app-funnel)
4. [Chiến Lược ASO (App Store & Google Play) & Ra Mắt Cộng Đồng](#4-chiến-lược-aso-app-store--google-play--ra-mắt-cộng-đồng)

---

## 1. Định Vị Thị Trường & Phân Khúc Người Dùng Tại Việt Nam

### 1.1. Quy Mô Thị Trường (TAM / SAM / SOM) — Số Liệu Thực Tế Việt Nam

Theo các thống kê y tế quốc gia, Điều tra quốc gia về người khuyết tật (Tổng cục Thống kê — GSO) và báo cáo từ Tổ chức Y tế Thế giới (WHO):
- **TAM (Tổng thị trường tiềm năng):**
  - Khoảng **2,5 triệu người khiếm thính / suy giảm thính lực** các mức độ tại Việt Nam (trong đó hơn **1 triệu người** khuyết tật nghe nặng/điếc bẩm sinh và khoảng **60%** đang trong độ tuổi lao động; mỗi năm có thêm **1.500–2.000 trẻ** khiếm thính bẩm sinh chào đời).
  - Hàng trăm nghìn người gặp rào cản ngôn ngữ nói (mất tiếng tạm thời/vĩnh viễn sau đột quỵ, phẫu thuật thanh quản/tuyến giáp, bại não nhẹ, rối loạn phổ tự kỷ không lời — nhóm **AAC: Augmentative and Alternative Communication**).
  - Khoảng **5–7 triệu người thân**, đồng nghiệp, giáo viên giáo dục đặc biệt, nhân viên y tế/dịch vụ tiếp xúc trực tiếp với cộng đồng người Điếc/khiếm thính.
- **SAM (Thị trường có thể phục vụ trực tiếp trên smartphone iOS/Android tại Việt Nam):**
  - Khoảng **450.000 – 700.000 người dùng** (người Điếc/khiếm thính dùng smartphone tại đô thị & tỉnh thành lớn + người mất giọng cần công cụ giao tiếp AAC + người thân & học viên học VSL).
  - Khối **B2B / Dịch vụ công**: ~1.500+ bệnh viện công/tư, ~10.000+ chi nhánh ngân hàng, bộ phận Một cửa cấp quận/huyện/xã và các doanh nghiệp lớn có ngân sách ESG/DEI.
- **SOM (Mục tiêu khả thi 12–24 tháng đầu):**
  - **Tháng 12:** 15.000 – 25.000 lượt cài đặt tích lũy (MAU 4.000 – 7.000), tỷ lệ chuyển đổi trả phí B2C 4%–6% (~200 – 400 thuê bao Pro) + 3 – 5 hợp đồng thí điểm B2B/CSR.
  - **Tháng 24:** 60.000 – 100.000 lượt cài đặt (MAU 18.000 – 30.000), ~1.000 – 1.800 thuê bao B2C + 15 – 30 đơn vị B2B/CSR.

### 1.2. Chân Dung 5 Phân Khúc Khách Hàng Trọng Tâm

| Phân khúc | Nhu cầu cốt lõi (Jobs-to-be-Done) | Điểm đau hiện tại | Giá trị cốt lõi SignConnect mang lại | Kênh tiếp cận chính | Khả năng chi trả |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Người Điếc & Khiếm thính sử dụng VSL** (16–50 tuổi, đi học/đi làm) | Giao tiếp **mặt đối mặt ngay lập tức** với người nghe không biết thủ ngữ (đi khám bệnh, mua đồ, đi xe công nghệ, làm giấy tờ, trao đổi với sếp/đồng nghiệp) mà không phải gõ chữ chậm chạp hay chờ thông dịch viên. | App phiên âm nước ngoài đắt (tính bằng USD), yếu tiếng Việt; chưa có app dịch VSL chạy được offline trên điện thoại; phải gõ Notes rất bất tiện khi đang vội. | **Chế độ Phiên dịch trực diện 2 chiều**: ký hiệu 80 từ cốt lõi → giọng nói tiếng Việt + giọng người nghe → chữ lớn tương phản cao + Bảng câu khẩn cấp chạm 1 nút. | Hội Người Điếc (HAD, TP.HCM, Đà Nẵng, Cần Thơ), TikTok/YouTube Deaf Creators, nhóm Facebook cộng đồng Điếc. | Nhạy cảm giá; cần bản **Free an toàn trọn đời** + gói Plus giá Việt Nam (50k–79k/tháng) & chương trình trợ giá. |
| **2. Người mất giọng / khuyết tật nói (AAC)** (sau đột quỵ, phẫu thuật thanh quản, tự kỷ không lời) | Cần công cụ phát âm tiếng Việt tự nhiên tức thì khi gặp bác sĩ, người nhà, nhân viên giao hàng. | Các app AAC quốc tế (Proloquo2Go, Speech Assistant) có giá $50–$250 hoặc không có giọng tiếng Việt tự nhiên / bộ câu phù hợp văn hóa VN. | Bảng **Quick-Phrase phân nhóm** (Y tế, Gia đình, Mua bán, Khẩn cấp) + **Type-to-Speak TTS** hoạt động 100% offline + chế độ nghe giọng người đối diện hiện phụ đề. | Hội nhóm bệnh nhân sau đột quỵ, khoa Tai-Mũi-Họng, phục hồi chức năng, SEO Google ("app nói thay cho người câm/mất tiếng"). | Trung bình – Khá (thường do con cái/gia đình chi trả gói Năm). |
| **3. Gia đình & Người thân của người Điếc** (phụ huynh có con điếc, con cái có cha mẹ giảm thính lực) | Giao tiếp mượt mà với người thân và tra cứu nhanh ký hiệu VSL hằng ngày để học cùng con. | Thiếu nguồn học VSL thân thiện trên di động; website QIPEDC khó tra cứu nhanh trên điện thoại khi đang trò chuyện. | **Gói Gia đình (4 thành viên, dùng chéo iOS & Android)** + **Từ điển 80+ ký hiệu có video** & chế độ phụ đề lớn cho người lớn tuổi nặng tai. | Google Search (SEO từ điển VSL), trường chuyên biệt, hội phụ huynh trẻ khiếm thính. | Tốt — sẵn sàng trả gói Năm / Gia đình vì mục đích chăm sóc người thân. |
| **4. Người học VSL, Sinh viên Giáo dục Đặc biệt, Tình nguyện viên** | Tra cứu từ vựng VSL chuẩn kèm phương ngữ Bắc/Trung/Nam và luyện tập ký hiệu có AI phản hồi. | Video YouTube rời rạc, khó tìm đúng từ, không có AI kiểm tra xem mình ký đúng động tác chưa. | Kho **Từ điển Thủ ngữ Web-to-App** chuẩn hóa + chế độ **Luyện ký hiệu với Camera AI** (kiểm tra độ khớp với 80 ký hiệu chuẩn Phase 1). | Google SEO (`/tu-dien-thu-ngu`), trường ĐH Sư phạm (Khoa Giáo dục Đặc biệt), TikTok giáo dục. | Thấp – Trung bình (nhưng tạo lưu lượng organic, đánh giá 5 sao và lan truyền cực tốt). |
| **5. Khách hàng B2B & CSR** (Bệnh viện, Ngân hàng, Hành chính công, Doanh nghiệp ESG, NGO như CED/UNICEF) | Phục vụ khách hàng Điếc/khiếm thính tại quầy giao dịch đúng chuẩn hòa nhập (DEI/Accessibility) hoặc tài trợ công cụ cho cộng đồng để làm báo cáo CSR/ESG. | Không thể thuê thông dịch viên VSL túc trực 24/7 ở mọi quầy tiếp đón/phòng khám; nhân viên lúng túng khi gặp bệnh nhân/khách hàng Điếc. | **Gói Quầy Giao Dịch (Kiosk/Tablet License)** cài sẵn trên iPad/Android tại quầy lễ tân (có bảng câu chuyên ngành Y tế/Ngân hàng) + **Gói Tài trợ Suất Pro (CSR)** kèm báo cáo tác động đo đếm được. | B2B Direct Outreach, LinkedIn, PR báo chí, các cuộc thi khởi nghiệp tác động xã hội (Techfest, Impact Investment). | **Cao & ổn định** — nguồn doanh thu bù đắp R&D AI và tài trợ ngược lại cho bản Free. |

### 1.3. Tuyên Ngôn Định Vị & Nguyên Tắc Đạo Đức Bắt Buộc (Ethical Guardrails)

Khác với bản đồ án web ban đầu (định vị hẹp là *"Video Calling for the Deaf"* trong `src/app/layout.tsx` dòng 24), SignConnect phiên bản thương mại định vị lại thành:

> **Tuyên ngôn định vị:** *SignConnect là **Trợ lý giao tiếp trực diện hằng ngày** dành cho người Điếc, khiếm thính và gặp khó khăn về ngôn ngữ nói tại Việt Nam — kết hợp dịch **Ngôn ngữ ký hiệu Việt Nam (VSL)** cơ bản chạy offline, **Phụ đề giọng nói tiếng Việt thời gian thực**, và **Bảng phát âm khẩn cấp 1 chạm** để bạn tự tin giao tiếp với bất kỳ ai, ngay cả khi họ không cài ứng dụng.*

**5 Ranh giới đạo đức & truyền thông TUYỆT ĐỐI tuân thủ (chống "AI hype" gây hại cộng đồng):**
1. **Minh bạch năng lực Phase 1:** Công bố rõ ứng dụng hiện hỗ trợ **80 ký hiệu VSL thiết yếu** (và mở rộng dần theo lộ trình), hoạt động tốt nhất ở điều kiện đủ sáng, khung hình nửa thân trên rõ ràng. **Tuyệt đối không** dùng các khẩu hiệu sai sự thật như *"Dịch 100% mọi ngôn ngữ ký hiệu"*, *"Thay thế hoàn toàn thông dịch viên"*, hay *"Nhận diện 3.000 từ liên tục ngay lập tức"*.
2. **Không dùng AI đơn độc trong tình huống y tế/pháp lý sinh tử:** Luôn có cảnh báo nhẹ (disclaimer) rằng bản dịch AI chỉ mang tính hỗ trợ giao tiếp hằng ngày; với chẩn đoán y khoa chuyên sâu hoặc thủ tục pháp lý, người dùng nên kết hợp Bảng câu mẫu xác nhận văn bản (Quick-Phrase/Type-to-Speak) hoặc thông dịch viên VSL được chứng nhận.
3. **Tôn trọng văn hóa Điếc & phương ngữ vùng miền:** Dùng ngôn từ chuẩn mực (*"Người Điếc"* / *"Người khiếm thính"* / *"Ngôn ngữ ký hiệu Việt Nam — VSL"*; tránh ngôn từ miệt thị hoặc hàm ý "chữa khỏi điếc"). Ghi nhận sự đa dạng phương ngữ **Bắc – Trung – Nam** (như dữ liệu và checkpoint gốc đã phân tách `bac`/`trung`/`nam` trong `server/app/models/vsl_bilstm_{bac,nam,trung}_best.pth` và `server/app/pipelines/data_processer.py`), không áp đặt một biến thể duy nhất là "đúng".
4. **Quyền riêng tư hình ảnh khuôn mặt & tay:** Nhấn mạnh ưu thế **xử lý trực tiếp trên thiết bị (on-device)** cho 80 ký hiệu cốt lõi — video camera **không gửi lên máy chủ** trong chế độ mặc định. Nếu người dùng bật chế độ Cloud (`mode: "landmarks"`), chỉ gửi tọa độ khung xương số học, không lưu video trừ khi người dùng chủ động bật opt-in đóng góp dữ liệu.
5. **Nguyên tắc *"Nothing About Us Without Us"*:** Mọi bản cập nhật từ điển, giao diện và chiến dịch truyền thông đều có sự góp ý và trả thù lao xứng đáng cho cộng tác viên/cố vấn là người Điếc.

---

## 2. Chiến Lược Kiếm Tiền Đạo Đức & Có Lãi (IAP Compliant + Unit Economics)

### 2.1. Triết Lý "Accessibility-First Freemium"

Một sai lầm chí mạng khi thương mại hóa ứng dụng trợ năng (accessibility) là khóa các tính năng an toàn cơ bản sau paywall — vừa gây phản ứng dữ dội từ cộng đồng, vừa dễ bị Apple/Google đánh giá kém trong mục thiết kế vì người dùng.

**Quy tắc vàng của SignConnect:**
- **KHÔNG BAO GIỜ thu phí tính năng an toàn tối thiểu:** Bảng câu khẩn cấp/giao tiếp nhanh offline, Gõ-để-nói (TTS), Phụ đề giọng nói cơ bản trên thiết bị (OS STT), và dịch 80 ký hiệu VSL cốt lõi offline (hoặc giới hạn hợp lý nếu dùng cloud) luôn khả dụng ở gói Miễn phí.
- **Thu phí cho giá trị nâng cao & chi phí đám mây thực tế:** Lọc ồn AI Deepgram Nova-3 cho môi trường ồn/bệnh viện/cuộc họp, mở rộng từ vựng cloud & ghép câu tự nhiên (Phase 2 LLM), tự dạy ký hiệu cá nhân (Custom Signs), dịch Video Clip MP4/MOV, xuất phụ đề, lưu lịch sử hội thoại, và giấy phép sử dụng cho Gia đình / Doanh nghiệp (B2B).

### 2.2. Cấu Trúc Gói Cước (VND & USD — Tối Ưu Tâm Lý Giá Việt Nam)

| Hạng mục / Tính năng | **Miễn phí (Free Forever)** | **SignConnect Plus (Cá nhân)** | **SignConnect Pro Max (Chuyên sâu)** | **Gói Gia Đình (4 thành viên)** | **B2B / Quầy Giao Dịch & CSR** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Giá Việt Nam (đã gồm VAT)** | **0₫** | **79.000₫/tháng**<br>**599.000₫/năm** *(49.9k/tháng, giảm 37%)* | **149.000₫/tháng**<br>**1.190.000₫/năm** *(99.2k/tháng, giảm 33%)* | **179.000₫/tháng**<br>**1.390.000₫/năm** *(~29k/người/tháng)* | **Kiosk Quầy:** 2.400.000₫/quầy/năm<br>**Tài trợ CSR:** 390.000₫/suất Pro/năm (tối thiểu 50 suất) |
| **Giá Quốc tế (USD)** | **$0** | **$4.99/tháng**<br>**$39.99/năm** | **$9.99/tháng**<br>**$79.99/năm** | **$11.99/tháng**<br>**$89.99/năm** | **$149/quầy/năm**<br>Hợp đồng riêng (Invoice) |
| **Kênh thanh toán** | Không cần thẻ | IAP App Store & Google Play (RevenueCat) | IAP App Store & Google Play (RevenueCat) | 1 gói chủ IAP (StoreKit / Play Billing via RevenueCat) + Backend 4-seat invite/entitlement pool *(iOS hỗ trợ thêm Apple Family Sharing)* | Hợp đồng B2B + Hóa đơn VAT (không qua IAP) |
| **Bảng câu nhanh & Khẩn cấp + Gõ-để-nói (Offline TTS)** | Không giới hạn (100% offline) | Không giới hạn + Tự tạo bộ câu tùy chỉnh & sao lưu cloud | Không giới hạn + Bộ câu chuyên ngành (Họp, Công sở) | Đồng bộ bộ câu chung cho cả nhà | Bộ câu chuyên biệt theo Bệnh viện / Ngân hàng / Một cửa |
| **Phụ đề giọng nói cơ bản (OS On-device STT)** | Không giới hạn ($0 chi phí) | Không giới hạn | Không giới hạn | Không giới hạn | Không giới hạn |
| **Phụ đề lọc ồn AI cao cấp (Deepgram Nova-3 Streaming)** | 15 phút dùng thử/tháng (để trải nghiệm) | **120 phút/tháng** *(tự chuyển mượt về OS STT khi hết; có thể mua thêm)* | **350 phút/tháng** + ưu tiên độ trễ thấp | **400 phút/tháng** dùng chung (pool 4 người) | **1.000 phút/quầy/tháng** (hoặc theo hợp đồng) |
| **Dịch VSL 80 ký hiệu cốt lõi (On-device Offline)** | Không giới hạn *(hoặc 15 phút/ngày nếu chạy cloud fallback)* | Không giới hạn (On-device + Cloud Landmarks ưu tiên) | Không giới hạn + Cloud Fallback thiết bị cũ (`jpeg` giới hạn) | Không giới hạn cho 4 thành viên | Không giới hạn + hỗ trợ 3 phương ngữ Bắc/Trung/Nam |
| **Từ điển VSL & Luyện tập ký hiệu với AI** | Tra cứu 80 từ cốt lõi | Toàn bộ kho từ điển + chế độ luyện tập & chấm điểm | Toàn bộ + **Tự thêm ký hiệu cá nhân** (Phase 2 — FAISS Prototype) | Toàn bộ + theo dõi tiến độ học cùng con | Đào tạo nhân viên quầy + tài liệu truyền thông DEI |
| **Dịch Video Clip (`POST /api/v1/vsl/translate-video`)** | 1 clip/tuần (≤ 15 giây) | 15 clip/tháng (≤ 60 giây) + xuất file `.srt`/`.txt` | 50 clip/tháng + xuất phụ đề & audio thuyết minh | 40 clip/tháng (dùng chung) | Tích hợp API / xử lý hàng loạt |
| **Gloss-to-Vietnamese LLM (Phase 2)** | Không | Có (tối đa 1.000 câu/tháng) | Có (tối đa 2.000 câu/tháng) | Có (tối đa 2.000 câu/tháng) | Có (SLA riêng) |
| **Lịch sử hội thoại & Xuất biên bản** | Lưu 24 giờ trên máy | Lưu không giới hạn (mã hóa trên máy / đồng bộ tùy chọn) | Lưu không giới hạn + Xuất PDF/TXT | Lưu riêng tư theo từng tài khoản | Chế độ tự động xóa sau mỗi lượt khách (bảo mật bệnh viện/ngân hàng) |

**Gói mua lẻ (Consumable IAP Add-on):**
- **Gói Nạp +180 phút Phụ đề lọc ồn AI (Deepgram Nova-3):** **49.000₫** ($2.99), không hết hạn trong 90 ngày — dành cho người dùng Plus đột xuất cần họp dài/đi viện mà không muốn nâng lên Pro Max.

**Chính sách Trợ giá Cộng đồng (Community Access Program):**
- Người Điếc có giấy xác nhận khuyết tật hoặc sinh viên thuộc các chi hội đối tác được nhận **giảm 50% hoặc miễn phí 6–12 tháng gói Plus** (tài trợ từ nguồn CSR B2B) thông qua **Apple App Store Offer Codes** và **Google Play Promo Codes** — hoàn toàn tuân thủ quy định IAP của cả 2 cửa hàng.

### 2.3. Tuân Thủ Nghiêm Ngặt Chính Sách App Store & Google Play (IAP & Thuế Việt Nam)

1. **Apple App Store Guidelines (3.1.1 & 3.1.2):**
   - Toàn bộ gói B2C (Plus, Pro Max, Family, Add-on 180 phút) mở khóa tính năng số bên trong ứng dụng iOS **BẮT BUỘC** bán qua **StoreKit 2** (tích hợp bằng SDK `purchases_flutter` của RevenueCat).
   - **KHÔNG** đặt link thanh toán ngoài (VNPay, MoMo, chuyển khoản) hoặc nút "Mua rẻ hơn trên web" bên trong ứng dụng iOS để tránh bị Apple từ chối (rejection) hoặc khóa tài khoản Developer.
   - Màn hình paywall hiển thị rõ: tên gói, giá tiền bằng VND, chu kỳ tự động gia hạn, thông báo hủy ít nhất 24 giờ trước kỳ mới, nút **Khôi phục giao dịch (Restore Purchases)** nổi bật, và link tới **Điều khoản sử dụng (EULA)** + **Chính sách bảo mật**.
   - **Gói B2B (Bệnh viện / Ngân hàng / CSR):** Phân phối hợp pháp qua **Apple Business Manager (Unlisted / Custom Apps)** hoặc kích hoạt mã tổ chức (Enterprise Seat License đã ký hợp đồng ngoài, tuân thủ ngoại lệ Guideline 3.1.3(c) *Enterprise Services* — không bán trực tiếp cho cá nhân trong app).
2. **Google Play Billing & Chính sách 15% (bao gồm lưu ý Gói Gia Đình):**
   - Sử dụng **Google Play Billing Library v6+** (qua RevenueCat) cho mọi thuê bao B2C trên Android.
   - **Lưu ý tuân thủ Gói Gia Đình (4 thành viên):** Khác với Apple Family Sharing (hỗ trợ chia sẻ thuê bao tự động gia hạn trên iOS), **Google Play Family Library KHÔNG hỗ trợ chia sẻ các gói thuê bao tự động gia hạn (auto-renewing Play Billing subscriptions)**. Do đó, để vận hành hợp lệ trên Android và hỗ trợ gia đình dùng chéo iOS + Android, Gói Gia Đình áp dụng kiến trúc **1 thuê bao chủ (Primary Subscriber) thanh toán 100% qua StoreKit / Google Play Billing (RevenueCat)** kết hợp **hệ thống mời 3 thành viên còn lại vào 4-seat entitlement & quota pool trên backend SignConnect** (không thu tiền ngoài Store).
   - Chủ động đăng ký chương trình giảm phí xuống **15%** trên cả hai nền tảng ngay trước khi phát hành thương mại:
     - **Apple App Store Small Business Program:** Phí hoa hồng giảm từ 30% → **15%** cho nhà phát triển có doanh thu ròng dưới $1.000.000 USD/năm.
     - **Google Play 15% Service Fee Tier:** Áp dụng **15%** cho toàn bộ thuê bao định kỳ (subscriptions) và doanh thu $1M đầu tiên mỗi năm (phải chủ động đăng ký/opt-in trong Play Console).
3. **Thuế GTGT & Nghĩa vụ thuế tại Việt Nam:**
   - Theo Luật Thuế GTGT số 48/2024/QH15 và quy định quản lý thuế nền tảng số xuyên biên giới, Apple & Google đóng vai trò Merchant of Record thu hộ/kê khai thuế tiêu dùng (~10% VAT trong giá niêm yết tại Việt Nam).
   - Nhà phát triển tại Việt Nam cần cập nhật đầy đủ **Mã số thuế cá nhân / CCCD 12 số (hoặc MST Doanh nghiệp)** trong **Google Payments Profile** và **App Store Connect Tax Center** để tránh bị giữ tiền thanh toán (payout hold) hoặc khấu trừ thuế sai mức.
   - **Công thức tính doanh thu thực nhận (Net Proceeds) sau VAT 10% & Phí Store 15%:**
     $$\text{Net Proceeds} = \frac{\text{Giá niêm yết (Gross)}}{1{,}10} \times (1 - 0{,}15) \approx 77{,}27\% \times \text{Gross}$$
     *(Lưu ý: Nếu hoạt động theo hộ kinh doanh/cá nhân cư trú VN, cần dự phòng thêm ~2%–7% thuế TNCN/doanh thu tùy ngưỡng doanh thu năm theo tư vấn kế toán thuế thực tế).*

### 2.4. Phân Tích Unit Economics Chi Tiết (VND & USD)

> **Giả định tham chiếu:** Tỷ giá `1 USD = 25.500 VND`. Dựa trên cấu hình thực tế của codebase hiện tại (`src/hooks/useDeepgramSTT.ts` dòng 45–62 đang dùng **Deepgram Nova-3 Streaming** `linear16` 16kHz tiếng Việt):
> - **Deepgram Nova-3 Streaming:** Giá niêm yết chuẩn **$0.0077/phút** (~196₫/phút); giá khuyến mãi/Pay-As-You-Go **$0.0048/phút** (~122₫/phút); gói Growth cam kết ~$0.0042/phút.
> - **Kỹ thuật tiết kiệm chi phí bắt buộc (Cost Guardrails):**
>   1. **Client-side Silero VAD (Voice Activity Detection):** Chỉ gửi âm thanh khi có tiếng nói, cắt bỏ khoảng lặng hội thoại → giảm **~40% số phút phải trả tiền** cho Deepgram (120 phút hội thoại thực tế chỉ tốn **72 phút** billed).
>   2. **Hybrid STT Routing:** Mặc định dùng OS Native STT ($0); chỉ gọi Deepgram Nova-3 khi người dùng bật chế độ "Lọc ồn AI / Độ chính xác cao" trong hạn mức quota gói.
>   3. **On-device VSL First:** 80 ký hiệu MVP chạy TFLite/ONNX trên điện thoại ($0 GPU). Chỉ khi dùng Cloud WS (`mode: "landmarks"`, 226 floats/frame) mới phát sinh chi phí CPU/GPU cực thấp (~**$0.0004/phút** khi batching nhiều phiên trên 1 server nhỏ).
>   4. **Gloss-to-Vietnamese LLM (Phase 2):** Dùng mô hình siêu nhẹ (ví dụ Gemini 2.5 Flash-Lite / tương đương ~150 input + 40 output tokens/câu) ≈ **$0.0002/câu** (~5₫/câu).
>   5. **Hạ tầng nền (Auth, DB, Telemetry, RevenueCat Free tier < $2.5k MTR):** ~$0.02/Free MAU (~510₫) và ~$0.08–$0.12/Pro MAU (~2.040₫–3.060₫).

#### Bảng 1: Biên Lợi Nhuận Gộp (Gross Margin) Theo Từng Gói & Mức Sử Dụng

| Gói & Kịch bản sử dụng | Giá niêm yết (Gross) | Sau VAT 10% | Phí Store 15% | **Doanh thu ròng (Net)** | COGS *(Deepgram List $0.0077)* | **Gross Margin *(List)*** | COGS *(Deepgram PAYG $0.0048)* | **Gross Margin *(PAYG)*** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Free User** *(OS STT + On-device VSL, 0p Deepgram)* | 0₫ | 0₫ | 0₫ | **0₫** | 510₫ | *(Chi phí thu hút)* | 510₫ | *(Chi phí thu hút)* |
| **Plus Tháng** *(Dùng TB 60% quota = 72p raw → 43,2p billed)* | 79.000₫ | 71.818₫ | 10.773₫ | **61.045₫** ($2.39) | 12.420₫ | **79,7%** | 9.225₫ | **84,9%** |
| **Plus Tháng** *(Dùng kịch trần 100% = 120p raw → 72p billed)* | 79.000₫ | 71.818₫ | 10.773₫ | **61.045₫** ($2.39) | 22.501₫ | **63,1%** | 17.177₫ | **71,9%** |
| **Plus Năm / tháng** *(Dùng TB 60% quota)* | 49.917₫ | 45.379₫ | 6.807₫ | **38.572₫** ($1.51) | 12.420₫ | **67,8%** | 9.225₫ | **76,1%** |
| **Plus Năm / tháng** *(Dùng kịch trần 100% quota)* | 49.917₫ | 45.379₫ | 6.807₫ | **38.572₫** ($1.51) | 22.501₫ | **41,7%** | 17.177₫ | **55,5%** |
| **Pro Max Tháng** *(Dùng TB 60% quota = 210p raw → 126p billed)* | 149.000₫ | 135.455₫ | 20.318₫ | **115.136₫** ($4.52) | 33.308₫ | **71,1%** | 23.990₫ | **79,2%** |
| **Pro Max Tháng** *(Dùng kịch trần 100% = 350p raw → 210p billed)* | 149.000₫ | 135.455₫ | 20.318₫ | **115.136₫** ($4.52) | 57.554₫ | **50,0%** | 42.024₫ | **63,5%** |
| **Pro Max Năm / tháng** *(Dùng TB 60% quota)* | 99.167₫ | 90.152₫ | 13.523₫ | **76.629₫** ($3.01) | 33.308₫ | **56,5%** | 23.990₫ | **68,7%** |
| **Pro Max Năm / tháng** *(Dùng kịch trần 100% quota)* | 99.167₫ | 90.152₫ | 13.523₫ | **76.629₫** ($3.01) | 57.554₫ | **24,9%** | 42.024₫ | **45,2%** |
| **Top-up +180 phút Cloud STT** *(100% sử dụng = 108p billed)* | 49.000₫ | 44.545₫ | 6.682₫ | **37.864₫** ($1.48) | 21.461₫ | **43,3%** | 13.474₫ | **64,4%** |

> **Cảnh báo tài chính quan trọng (Lý do bắt buộc có Quota Cloud STT & On-device First):**
> Nếu cho phép gói 79.000₫/tháng dùng **không giới hạn** Deepgram Nova-3, chỉ cần một người dùng nặng chạy 600 phút/tháng (360 phút billed sau VAD), chi phí API ở giá list đã là **~80.900₫** — vượt xa doanh thu ròng 61.045₫ (**lỗ -32,5%**). Tương tự, nếu chạy VSL bằng `mode: "jpeg"` gửi ảnh lên server GPU (~$1.5–$4/MAU = 38k–102k₫), gói Free sẽ lỗ ngay lập tức. Do đó, kiến trúc **On-device VSL + OS Native STT mặc định + Quota Deepgram rõ ràng** là điều kiện sinh tử để mô hình freemium có lãi bền vững.

#### Bảng 2: Blended Unit Economics & Điểm Hòa Vốn (Break-Even) Giai Đoạn Năm 1

Giả sử tỷ lệ chuyển đổi Free → Paid đạt **5%** (tức 1 người trả phí gánh chi phí hạ tầng cho 19 người dùng Free), cơ cấu gói Paid gồm 55% Plus Tháng, 30% Plus Năm, 15% Pro Max:
- **Blended Net ARPU (mỗi Paid User/tháng):** `0,55 × 61.045 + 0,30 × 38.572 + 0,15 × 115.136` ≈ **62.417₫/tháng** (~$2.45).
- **COGS trực tiếp của 1 Paid User (TB 60% quota, giá list):** ~15.550₫/tháng.
- **Chi phí gánh 19 Free Users (19 × 510₫ + chi phí dùng thử 15p Deepgram ban đầu phân bổ):** ~11.500₫/tháng.
- **Lợi nhuận đóng góp ròng (Contribution Margin / Paid User):** `62.417 - 15.550 - 11.500` ≈ **35.367₫/tháng** (~$1.39/Paid User, tương đương **56,7% Blended Margin** — và đạt **>65%** nếu áp giá Deepgram PAYG/Growth hoặc bán thêm gói Quốc tế $4.99–$9.99).
- **Chi phí cố định hạ tầng & công cụ tối thiểu (Fixed OpEx Phase 1):** ~**$350/tháng (~8.925.000₫/tháng)** (gồm 1–2 VPS/Cloud Run cho FastAPI + Redis + Postgres, domain/Vercel Pro, Apple Developer $99/năm + Google Play $25, Sentry/PostHog free-tier).
- **Điểm hòa vốn hạ tầng (Infra Break-even):**
  - Chỉ thuần B2C tại VN: `8.925.000 / 35.367` ≈ **253 thuê bao trả phí** (~5.060 MAU với 5% conversion).
  - Kết hợp B2B/CSR: Chỉ cần **2 hợp đồng tài trợ CSR 50 suất/năm** (~39.000.000₫/năm doanh thu trực tiếp, biên gộp >75%) + **~100 thuê bao B2C** là đủ trang trải 100% chi phí máy chủ & API năm đầu!

---

## 3. Kế Hoạch SEO Tổng Thể (Theo Chuẩn `seo-plan` Skill & SaaS Web-to-App Funnel)

> **Tuân thủ phương pháp luận `.agents/skills/seo-plan/SKILL.md`:**
> - **Industry Template áp dụng:** `assets/saas.md` (SaaS / Software Application kết hợp phễu chuyển đổi Web-to-App Mobile).
> - **Ghi chú công cụ dữ liệu:** Hiện không kết nối DataForSEO MCP trong phiên này; các chỉ số Domain Authority (DR/DA) và ước lượng lượng tìm kiếm (Search Volume) dưới đây được đánh dấu rõ là **ước tính tham chiếu** cần hiệu chỉnh lại bằng Google Search Console, Ahrefs/Semrush hoặc DataForSEO ngay Tuần 2 của Phase 1.
> - **Cấu trúc đầu ra:** Hợp nhất đầy đủ 5 cấu phần chuẩn của `seo-plan` (`SEO-STRATEGY`, `COMPETITOR-ANALYSIS`, `SITE-STRUCTURE`, `CONTENT-CALENDAR`, `IMPLEMENTATION-ROADMAP`) ngay trong tài liệu chiến lược duy nhất `docs/revival/03-seo-aso-monetization-plan.md`.

### 3.1. Discovery & Đánh Giá Thực Trạng Website Hiện Tại (Current Site Assessment)

Chúng tôi đã kiểm tra trực tiếp mã nguồn Next.js 16 hiện có trong repository (`package.json`, `next.config.ts`, `src/app/layout.tsx`, `src/app/page.tsx`, `public/`). Website hiện tại là **đồ án web gọi video**, mang nhiều lỗi SEO kỹ thuật nghiêm trọng cần tái cấu trúc để trở thành **cỗ máy kéo traffic organic đổ về App Store & Google Play**:

| Hạng mục kiểm tra | Thực trạng trong codebase hiện tại | Tác động SEO / Chuyển đổi | Hướng xử lý bắt buộc |
| :--- | :--- | :--- | :--- |
| **Rendering & Hydration** | `src/app/page.tsx` dòng 1 gắn `'use client'` cho toàn bộ trang chủ. | Chậm LCP, lãng phí JS bundle, phụ thuộc client render cho nội dung chính. | Chuyển toàn bộ trang marketing/từ điển sang **React Server Components (SSR/SSG/ISR)**. |
| **Bloat JS ở Root Layout** | `src/app/layout.tsx` dòng 35–46 bọc toàn bộ site bằng `ClerkProvider`, `StoreProvider`, `MediaDevicesProvider`, `SocketProvider`, `GatewayListener` **và nạp `jquery/3.7.1` trực tiếp trong `<head>`**! | Phá nát Core Web Vitals (TBT/INP/LCP) cho khách vãng lai chỉ vào đọc blog/từ điển; jQuery hoàn toàn thừa trong React 19 + Next.js 16. | Tách Route Groups: `src/app/(marketing)/` (0 Clerk, 0 Socket.IO, 0 Redux, 0 jQuery) và `src/app/(webapp)/` (nếu giữ bản web demo). Xóa bỏ jQuery. |
| **Ngôn ngữ & Metadata** | `src/app/layout.tsx` dòng 24–26 dùng title tiếng Anh *"Sign Connect - Video Calling for the Deaf"* và `<html lang="en">` (dòng 41), trong khi toàn bộ nội dung `src/app/page.tsx` là **tiếng Việt**. | Google hiểu sai ngôn ngữ trang, mất thứ hạng cho mọi truy vấn tiếng Việt; định vị "Video Calling" sai với sản phẩm mới. | Đổi gốc sang `<html lang="vi">`, xây dựng i18n route `/en/...` có `hreflang="vi-VN"` & `hreflang="en"`, viết lại Title/Meta theo định vị "Ứng dụng phiên dịch Ngôn ngữ ký hiệu Việt Nam (VSL)". |
| **Cấu trúc thẻ Heading** | `src/app/page.tsx` có **2 thẻ `<h1>`** (dòng 14 cho logo `"Sign Connect"` và dòng 37 cho Hero heading). | Loãng tín hiệu chủ đề chính (on-page hierarchy lỗi). | Logo nav đổi thành `<span>`/`<a>`; giữ duy nhất 1 thẻ `<h1>` chứa từ khóa mục tiêu trên mỗi trang. |
| **Tuyên bố chưa chính xác** | `src/app/page.tsx` dòng 98 quảng bá *"Mã hóa đầu cuối"* và dòng 88 *"nhận diện ngôn ngữ ký hiệu theo thời gian thực"* mà không có badge tải app hay minh bạch phạm vi MVP. | Rủi ro mất niềm tin E-E-A-T và vi phạm đạo đức quảng cáo với cộng đồng. | Cập nhật copywriting trung thực (80 ký hiệu VSL cốt lõi offline + STT + Quick-Phrase) và chèn CTA tải App Store / Google Play + QR code. |
| **Hạ tầng Technical SEO & Deep Link** | Thư mục `public/` và `src/app/` **thiếu hoàn toàn** `robots.ts`, `sitemap.ts`, OpenGraph/Twitter Cards, Schema JSON-LD, `apple-app-site-association`, `.well-known/assetlinks.json`. | Bot không lập chỉ mục có hệ thống; chia sẻ Facebook/Zalo không có ảnh preview; link web không mở trực tiếp app Flutter. | Triển khai đầy đủ ngay Phase 1 (Tuần 1–4). |

**Mục tiêu kinh doanh của kênh SEO (Web-to-App Engine):**
- Giảm chi phí thu hút người dùng (CAC) xuống gần **0₫** thông qua lưu lượng tìm kiếm tự nhiên.
- Biến website Next.js hiện có thành **3 phễu thu hút organic**: (1) **Từ điển Thủ ngữ Việt Nam miễn phí có video** (Programmatic SEO chất lượng cao), (2) **Trang giải pháp & so sánh sản phẩm** (chuyển đổi cao 4–7%), và (3) **Bộ công cụ/Bảng giao tiếp khẩn cấp & Bài viết hướng dẫn cho gia đình/bệnh viện** → điều hướng trực tiếp sang App Store & Google Play.

---

### 3.2. Phân Tích Đối Thủ Cạnh Tranh (Competitive Analysis — Top 5)

| Đối thủ | Loại hình & Phạm vi | Ước tính DA/DR *(tham chiếu)* | Chiến lược nội dung & Technical/Schema | Tín hiệu E-E-A-T | Điểm yếu & Khoảng trống (Keyword/Content Gaps) SignConnect khai thác |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **1. QIPEDC (`qipedc.moet.gov.vn`)** | Cổng học liệu & Từ điển VSL của Bộ GD&ĐT (Web) | ~65–75 *(subdomain `.gov.vn`)* | Kho ~3.000–4.300 video từ vựng VSL chuẩn hóa; tuy nhiên giao diện web cũ, tải chậm trên mobile, thiếu Schema `DefinedTerm`/`VideoObject`, không tối ưu SEO long-tail hay ví dụ hội thoại. | Rất cao (cơ quan nhà nước, chuyên gia giáo dục đặc biệt). | **Không có app thương mại di động** trên App Store/Google Play; không có AI dịch ngược từ camera; trải nghiệm tra cứu trên điện thoại kém. SignConnect thắng bằng trải nghiệm mobile-first + AI luyện ký hiệu + trang từ điển tối ưu SEO/CWV. |
| **2. Google Live Transcribe (Phiên âm trực tiếp)** | App phụ đề giọng nói miễn phí (chỉ Android) | ~95+ *(Google)* | Trang sản phẩm tối giản trên `android.com` & Google Play; Schema `SoftwareApplication` chuẩn. Không làm content marketing chuyên sâu cho thị trường VN. | Rất cao (thương hiệu Google). | **Không hỗ trợ iOS (iPhone/iPad)**; **không có dịch VSL (ngôn ngữ ký hiệu)**; không có bảng Quick-Phrase TTS chuyên biệt cho người mất giọng/bệnh viện VN. Cơ hội lớn cho trang so sánh `/so-sanh/signconnect-vs-google-live-transcribe`. |
| **3. Ava – Best Live Captions (`ava.me`)** | App phụ đề thời gian thực đa nền tảng (iOS/Android) | ~55–65 | SEO SaaS rất tốt bằng tiếng Anh (blog accessibility, trang giải pháp trường học/doanh nghiệp, pricing table, `SoftwareApplication` + `FAQPage` schema). | Cao tại Mỹ/Châu Âu (case study, nhà sáng lập người Điếc). | **Giá USD đắt** với thu nhập VN ($15–$29/tháng cho gói nâng cao), **không có nội dung SEO tiếng Việt**, không nhận diện VSL. SignConnect đánh thẳng vào bản địa hóa tiếng Việt + VSL + giá 79k₫/tháng. |
| **4. Hand Talk Translator (`handtalk.me`)** | App dịch văn bản/giọng nói ra nhân vật 3D ký hiệu (Libras/ASL) | ~55–60 | Content marketing mạnh bằng tiếng Bồ Đào Nha & tiếng Anh, blog về văn hóa Điếc, B2B plugin cho website. | Cao (nhiều giải thưởng quốc tế, hợp tác cộng đồng Điếc Brazil). | **Không hỗ trợ tiếng Việt & VSL**; chỉ dịch 1 chiều (chữ → avatar 3D), **không nhận diện người dùng ký hiệu qua camera**. |
| **5. Kênh/App học VSL & AAC nhỏ lẻ tại VN** *(CED, các kênh YouTube/TikTok VSL, app từ điển lẻ)* | Giáo dục cộng đồng & tra cứu từ vựng rời rạc | ~15–35 | Chủ yếu video YouTube/Facebook/TikTok rời rạc; website ít cập nhật, thiếu cấu trúc Pillar-Cluster, không có Schema chuẩn hay công cụ tương tác web. | Cao về mặt cộng đồng/chuyên môn thực địa, yếu về kỹ thuật số. | Không có nền tảng phần mềm đồng bộ Web + App AI. Thay vì đối đầu, đây là **đối tác lý tưởng** để đồng sáng tạo nội dung (backlink báo chí/NGO + thẩm định E-E-A-T). |

**Kết luận khoảng trống lớn nhất (Blue Ocean SEO tại Việt Nam):**
Gần như **chưa có đơn vị nào tại Việt Nam** làm bài bản cả 3 mảng: (1) Trang đích SaaS/App tiếng Việt tối ưu chuyển đổi cho từ khóa tìm app trợ năng người Điếc/mất tiếng, (2) Từ điển VSL tương tác tối ưu tốc độ mobile + Schema Video/DefinedTerm + phân biệt Bắc/Trung/Nam, và (3) Trang so sánh trực diện (Comparison Pages) + Trang giải pháp B2B (Bệnh viện/Ngân hàng thân thiện người khiếm thính).

---

### 3.3. Nghiên Cứu Từ Khóa & Cụm Ý Định Tìm Kiếm (Keyword Research & Intent Clusters)

| Cụm chủ đề (Cluster) | Ý định tìm kiếm (Intent) | Từ khóa tiếng Việt mục tiêu | Từ khóa tiếng Anh mục tiêu | Trang đích (Target URL) | Độ ưu tiên |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **C1. App dịch ngôn ngữ ký hiệu (Core Product)** | Transactional / Commercial | `app dịch ngôn ngữ ký hiệu`, `ứng dụng dịch ngôn ngữ ký hiệu tiếng Việt`, `dịch ngôn ngữ ký hiệu bằng AI`, `phần mềm dịch thủ ngữ`, `app dịch thủ ngữ trên điện thoại` | `Vietnamese sign language translator app`, `VSL translator iOS Android`, `AI sign language interpreter Vietnam` | `/` (Trang chủ), `/tinh-nang/dich-ngon-ngu-ky-hieu`, `/tai-ung-dung`, `/en/` | **P0** |
| **C2. App cho người khiếm thính & mất tiếng (Accessibility / AAC)** | Commercial / Transactional | `app cho người khiếm thính`, `ứng dụng hỗ trợ người điếc`, `app chuyển giọng nói thành văn bản cho người điếc`, `app nói thay cho người câm`, `phần mềm hỗ trợ người mất giọng sau đột quỵ` | `app for deaf people in Vietnam`, `Vietnamese live captions app iOS`, `Vietnamese AAC communication app` | `/tinh-nang/phu-de-giong-noi`, `/tinh-nang/bang-giao-tiep-khan-cap`, `/giai-phap/nguoi-mat-giong-aac` | **P0** |
| **C3. Từ điển thủ ngữ Việt Nam (Programmatic SEO Funnel)** | Informational → App Install | `từ điển ngôn ngữ ký hiệu Việt Nam`, `từ điển thủ ngữ`, `ngôn ngữ ký hiệu chữ cái`, `ký hiệu "cảm ơn" / "xin lỗi" / "đau bụng" / "cấp cứu" trong ngôn ngữ ký hiệu`, `thủ ngữ miền Bắc miền Nam` | `Vietnamese sign language dictionary`, `how to sign thank you in VSL`, `Hanoi vs HCMC sign language` | `/tu-dien-thu-ngu` (Hub), `/tu-dien-thu-ngu/[slug]` (80–300+ trang chuẩn) | **P0–P1** |
| **C4. So sánh & Thay thế (High-Converting 4–7% CVR)** | Commercial Investigation | `so sánh app phụ đề cho người khiếm thính`, `thay thế Google Live Transcribe trên iPhone`, `app phiên âm tiếng Việt tốt nhất cho người điếc`, `SignConnect vs Ava`, `SignConnect vs QIPEDC` | `Google Live Transcribe alternative iOS Vietnamese`, `best deaf communication app Vietnam` | `/so-sanh/signconnect-vs-google-live-transcribe`, `/so-sanh/signconnect-vs-ava`, `/so-sanh/top-ung-dung-cho-nguoi-khiem-thinh` | **P1** |
| **C5. Giải pháp B2B & CSR (Bệnh viện, Ngân hàng, Trường học)** | B2B Commercial | `hỗ trợ bệnh nhân khiếm thính tại bệnh viện`, `dịch vụ thân thiện người khuyết tật`, `giải pháp giao tiếp cho khách hàng khiếm thính ngân hàng`, `dự án CSR hỗ trợ người điếc` | `deaf accessibility solution Vietnam hospitals`, `CSR deaf inclusion Vietnam` | `/giai-phap/benh-vien-y-te`, `/giai-phap/ngan-hang-hanh-chinh`, `/giai-phap/tai-tro-csr` | **P1** |
| **C6. Học VSL & Văn hóa Người Điếc (Top-of-Funnel & E-E-A-T)** | Informational | `cách học ngôn ngữ ký hiệu Việt Nam cho người mới`, `văn hóa người Điếc`, `cách giao tiếp với người khiếm thính đúng cách`, `thuê thông dịch viên ngôn ngữ ký hiệu` | `learn Vietnamese sign language`, `Deaf culture in Vietnam`, `communicate with deaf person Vietnam` | `/tai-nguyen/blog/...`, `/tai-nguyen/huong-dan/...` | **P2** |

---

### 3.4. Kiến Trúc Website & Phễu Web-to-App (Site Structure — Adapted từ `assets/saas.md`)

Tận dụng ngay nền tảng **Next.js 16 (App Router)** sẵn có trong repo, tách sạch `src/app/(marketing)/` (SSR/ISR siêu nhẹ cho SEO) khỏi app cũ:

```text
https://signconnect.vn/  (Tiếng Việt — Ngôn ngữ gốc, hreflang="vi-VN")
├── /                                        # Trang chủ: Value Prop + Demo Video + QR/Store Badges + Social Proof
├── /tinh-nang/                              # Product Features Hub
│   ├── /dich-ngon-ngu-ky-hieu               # VSL -> Text & TTS (minh bạch 80 ký hiệu MVP offline + lộ trình)
│   ├── /phu-de-giong-noi                    # Live Captions (OS STT + Deepgram Nova-3 lọc ồn)
│   ├── /bang-giao-tiep-khan-cap             # Quick-Phrase & Type-to-Speak Offline (AAC)
│   ├── /dich-video-ky-hieu                  # Mode 2: Dịch Video Clip & Xuất phụ đề .srt
│   └── /bao-mat-quyen-rieng-tu              # On-device privacy (không upload video mặc định)
├── /giai-phap/                              # Solutions Hub (B2C Personas + B2B/CSR)
│   ├── /nguoi-diec-khiem-thinh              # Use case: Đi làm, đi khám, giao tiếp hằng ngày
│   ├── /nguoi-mat-giong-aac                 # Use case: Sau đột quỵ, phẫu thuật thanh quản
│   ├── /gia-dinh-va-phu-huynh               # Use case: Cha mẹ có con khiếm thính
│   ├── /benh-vien-y-te                      # B2B: Quầy tiếp đón & phòng khám
│   ├── /ngan-hang-hanh-chinh                # B2B: Ngân hàng & Bộ phận Một cửa
│   └── /tai-tro-csr                         # CSR/ESG: Tài trợ suất Pro cho Hội Người Điếc
├── /bang-gia                                # Pricing Table (Free / Plus / Pro Max / Family / B2B + FAQ)
├── /tu-dien-thu-ngu/                        # ★ WEB-TO-APP ORGANIC GROWTH ENGINE ★
│   ├── /chu-de/y-te-khan-cap                # Cluster hub theo chủ đề
│   ├── /chu-de/giao-tiep-hang-ngay          # Cluster hub
│   ├── /chu-de/mua-sam-di-chuyen            # Cluster hub
│   ├── /chu-de/gia-dinh-hoi-dap             # Cluster hub
│   └── /[slug]                              # VD: /tu-dien-thu-ngu/cam-on, /tu-dien-thu-ngu/dau-bung
│                                            # (Video/GIF minh họa + Mô tả tay + Bắc/Trung/Nam + CTA "Thử ký hiệu này trên App")
├── /so-sanh/                                # Comparison & Alternative Pages (4–7% CVR per saas.md)
│   ├── /signconnect-vs-google-live-transcribe
│   ├── /signconnect-vs-ava
│   ├── /signconnect-vs-qipedc
│   └── /top-ung-dung-cho-nguoi-khiem-thinh
├── /tai-nguyen/                             # Resources Hub
│   ├── /blog/[slug]                         # Kiến thức văn hóa Điếc, hướng dẫn giao tiếp, cập nhật AI
│   ├── /huong-dan/[slug]                    # Pillar Guides (Học VSL cơ bản, Quyền lợi người khuyết tật)
│   ├── /bang-giao-tiep-mau                  # Công cụ web miễn phí: In/Xem thẻ giao tiếp khẩn cấp tại bệnh viện
│   └── /bao-cao-do-chinh-xac-ai             # Benchmark minh bạch (Original Data cho GEO & E-E-A-T!)
├── /tai-ung-dung                            # Smart Download Router (tự nhận diện iOS/Android/Desktop QR)
├── /ve-chung-toi                            # Câu chuyện sáng lập + Hội đồng Cố vấn Người Điếc (E-E-A-T)
├── /chinh-sach-bao-mat                      # Bắt buộc cho App Store & Google Play Review
├── /dieu-khoan-su-dung                      # EULA & Điều khoản thuê bao IAP
├── /xoa-tai-khoan                           # Trang yêu cầu xóa tài khoản/dữ liệu trên Web (bắt buộc cho Google Play Data Safety, đồng bộ DELETE /api/v1/account)
├── /lien-he                                 # Form liên hệ B2B/CSR & Cộng đồng
└── /en/                                     # Phiên bản tiếng Anh chọn lọc (Home, Features, Pricing, VSL Guide, Download, /en/privacy, /en/terms, /en/delete-account)
```

#### Cơ chế Liên kết nội bộ (Internal Linking) & Cổng Kiểm Soát Chất Lượng Sitemap (Quality Gates)
- **Mô hình Hub-and-Spoke Web-to-App:**
  - Mọi trang `/tu-dien-thu-ngu/[slug]` trỏ ngược về `/tu-dien-thu-ngu/chu-de/[topic]` (breadcrumb + related signs) **và** nhúng 1 hộp CTA theo ngữ cảnh: *"Muốn luyện ký hiệu '[Tên từ]' bằng Camera AI offline? Tải SignConnect miễn phí trên iOS & Android"* (kèm Deep Link mở thẳng từ đó trong app Flutter!).
  - Mọi bài Blog/Hướng dẫn đều liên kết ngữ cảnh về 1–2 trang `/tinh-nang/...` hoặc `/bang-gia` (tối đa 3–5 internal links tự nhiên/1.000 từ).
- **Sitemap Quality Gates (Chống Thin Content / Programmatic SEO spam):**
  - Chỉ đưa `/tu-dien-thu-ngu/[slug]` vào `sitemap.xml` và cho phép `index, follow` **KHI VÀ CHỈ KHI** trang đó đạt đủ 5 tiêu chí:
    1. Có video/GIF minh họa thực tế rõ nét (tự quay bởi người Điếc cộng tác — không hotlink trái phép từ QIPEDC).
    2. Có mô tả bước thực hiện bằng chữ tiếng Việt chuẩn (hình dạng bàn tay, vị trí, hướng di chuyển, biểu cảm khuôn mặt NMM ≥ 150 từ).
    3. Có gắn thẻ biến thể vùng miền rõ ràng (Bắc / Trung / Nam / Chung).
    4. Có tối thiểu 2 câu ví dụ giao tiếp thực tế và 4–6 ký hiệu liên quan cùng chủ đề.
    5. Đã qua bước duyệt của cố vấn VSL (hiển thị badge *"Đã kiểm duyệt bởi [Tên cố vấn VSL]"*).
  - **Phase 1 chỉ xuất bản đúng 80–100 trang từ điển chất lượng cao** (khớp 100% với 80 ký hiệu MVP trong app) — tuyệt đối không xả rác 3.000 trang trống rỗng lên Google!

---

### 3.5. Chiến Lược Nội Dung, E-E-A-T & Lịch Xuất Bản (Content Strategy & Calendar)

#### Quy mô trang mục tiêu trong 12 tháng
- **Core Product, Solutions, Pricing & Legal Pages:** ~20 trang (P0).
- **Comparison & Alternative Pages:** 6–8 trang (P1 — nhóm chuyển đổi cao nhất 4–7% theo `assets/saas.md`, luôn giữ thái độ khách quan, trung thực, ghi rõ ngày cập nhật, không nói xấu đối thủ).
- **Programmatic VSL Dictionary (`/tu-dien-thu-ngu/[slug]`):** 80 trang ở Phase 1–2 → mở rộng lên 250–300 trang ở Phase 3–4 (đồng bộ theo từng đợt mở rộng model AI).
- **Blog, Guides & Original Benchmarks:** 2 bài/tuần trong 6 tháng đầu (~48 bài/năm), tập trung chất lượng thay vì số lượng.

#### Kế hoạch Xây dựng E-E-A-T (Sống còn cho mảng Trợ năng & Y tế liên quan)
- **Experience (Trải nghiệm thực tế):** Video test thực địa tại bệnh viện, quán cà phê, quầy ngân hàng bởi chính người dùng Điếc; công bố **Trang Báo cáo Độ chính xác AI (`/tai-nguyen/bao-cao-do-chinh-xac-ai`)** nêu rõ điều kiện ánh sáng, tốc độ nhận diện, và tỷ lệ chính xác đo được trên điện thoại tầm trung.
- **Expertise (Chuyên môn):** Mời 2–3 **Cố vấn Người Điếc / Thông dịch viên VSL chứng nhận** đứng tên kiểm duyệt nội dung y tế & từ điển; mỗi trang có khung Author/Reviewer Bio kèm liên kết profile/tổ chức.
- **Authoritativeness (Thẩm quyền):** Trích dẫn số liệu gốc (GSO, WHO, Luật Người khuyết tật VN, QIPEDC); tìm kiếm bài viết/backlink từ báo chí uy tín (VnExpress, Thanh Niên, Sức khỏe & Đời sống, Báo điện tử Chính phủ) và các NGO/trường ĐH Sư phạm.
- **Trustworthiness (Độ tin cậy):** Minh bạch giá VND/USD, chính sách hoàn tiền/hủy gói IAP, chính sách bảo mật dữ liệu sinh trắc/camera on-device, thông tin pháp nhân/liên hệ rõ ràng.

#### Lịch Nội Dung Ưu Tiên (Content Calendar Summary)

| Giai đoạn | Ưu tiên | Danh mục nội dung xuất bản | Tần suất | Mục tiêu chuyển đổi |
| :--- | :---: | :--- | :--- | :--- |
| **Tháng 1 (Tuần 1–4)** | **P0** | Trang chủ mới, 5 trang Tính năng, Trang Bảng giá, Trang Tải ứng dụng, Về chúng tôi, Chính sách bảo mật (`/chinh-sach-bao-mat`), Điều khoản sử dụng (`/dieu-khoan-su-dung`), Trang Xóa tài khoản (`/xoa-tai-khoan` & `/en/delete-account`), 20 trang Từ điển VSL cốt lõi nhóm Y tế/Khẩn cấp. | Xuất bản đợt đầu | Lập chỉ mục nền tảng, sẵn sàng phục vụ link kiểm duyệt App Store/Play Store. |
| **Tháng 2–3 (Tuần 5–12)** | **P0–P1** | Hoàn thiện đủ **80 trang Từ điển VSL MVP** (khớp 100% app); 4 trang So sánh (`/so-sanh/...`); 3 trang Giải pháp B2C; 12 bài Blog nền tảng (hướng dẫn dùng phụ đề trên iOS/Android, cách giao tiếp với người Điếc, bảng câu khẩn cấp tại bệnh viện). | 10 trang từ điển/tuần + 1–2 bài blog/tuần | Bắt đầu có top 10 cho từ khóa long-tail từ điển & so sánh. |
| **Tháng 4–6 (Tuần 13–24)** | **P1** | 3 trang Giải pháp B2B/CSR (Bệnh viện, Ngân hàng, CSR); Báo cáo Benchmark AI v1.0; mở rộng thêm 100 trang Từ điển VSL (nhóm công sở/ngân hàng/hành chính); 2 Case Study cộng đồng; phiên bản tiếng Anh `/en/` (10 trang cốt lõi). | 2 bài chuyên sâu/tuần + 8 trang từ điển/tuần | Tăng trưởng traffic web-to-app, sinh lead B2B/CSR đầu tiên. |
| **Tháng 7–12 (Tháng 7–12)** | **P2** | Mở rộng 300+ trang Từ điển VSL (kèm phân tích biến thể Bắc/Trung/Nam); báo cáo thường niên *"Thực trạng tiếp cận công nghệ của Người Điếc tại Việt Nam"*; PR số & bài phân tích chuyên gia; làm mới (refresh) toàn bộ trang so sánh & bảng giá theo quý. | 1–2 bài thought leadership/tuần | Xây dựng Authority & trích dẫn trên AI Search (GEO). |

---

### 3.6. Nền Tảng Kỹ Thuật SEO, Schema Markup & Tối Ưu AI Search (Technical Foundation & GEO)

#### 1. Hạ tầng & Core Web Vitals Targets
- **Hosting & CDN:** Deploy Next.js 16 trên Vercel (Edge Region Singapore `sin1`) hoặc Cloudflare Workers/Pages; media video từ điển lưu trên **Cloudflare R2** (0₫ phí egress) xuất định dạng WebM/MP4 nhẹ (≤ 800 KB/clip 3–5 giây) + ảnh poster WebP/AVIF.
- **Tách kiến trúc Next.js:** Gỡ bỏ hoàn toàn `jquery/3.7.1`, `ClerkProvider`, `SocketProvider`, `MediaDevicesProvider`, `StoreProvider` khỏi `src/app/(marketing)/layout.tsx`.
- **Mục tiêu Core Web Vitals (Mobile 4G Việt Nam):**
  - **LCP (Largest Contentful Paint):** `< 2.0s` (target `< 1.5s`)
  - **INP (Interaction to Next Paint):** `< 150ms`
  - **CLS (Cumulative Layout Shift):** `< 0.05`
  - **Lighthouse Mobile Performance & Accessibility:** `≥ 95/100` (bắt buộc tuân thủ WCAG 2.1 AA: tương phản màu ≥ 4.5:1, alt text chuẩn, phụ đề trên mọi video website, hỗ trợ điều hướng bàn phím).

#### 2. Web-to-App Deep Linking & Attribution
- Khai báo `public/.well-known/apple-app-site-association` (iOS Universal Links) và `public/.well-known/assetlinks.json` (Android App Links) để link `/tu-dien-thu-ngu/[slug]` hoặc `/tai-ung-dung` mở thẳng vào màn hình tương ứng trong app Flutter nếu đã cài.
- Chèn **Apple Smart App Banner** (`<meta name="apple-itunes-app" content="app-id=YOUR_APP_ID, app-argument=https://signconnect.vn/...">`) trên Safari iOS.
- Gắn tham số chiến dịch chuẩn (`pt`/`ct` cho Apple App Analytics và `utm_source=web_seo&utm_medium=dictionary&utm_campaign=[slug]` cho Google Play Install Referrer) để đo chính xác tỷ lệ cài đặt xuất phát từ từng bài SEO!

#### 3. Kế hoạch Schema Markup (JSON-LD) Theo Từng Loại Trang

| Loại trang | Schema Types bắt buộc | Thuộc tính trọng yếu |
| :--- | :--- | :--- |
| **Trang chủ (`/`)** | `Organization`, `WebSite`, `SoftwareApplication` | `operatingSystem: "iOS, Android"`, `applicationCategory: "UtilitiesApplication"`, `offers` (Free + Plus 79.000₫), `downloadUrl`, `sameAs` (App Store, Google Play, TikTok, YouTube). |
| **Trang Tính năng & Bảng giá** | `SoftwareApplication`, `Offer`, `FAQPage` | `featureList`, bảng giá VND/USD tường minh, các câu hỏi thường gặp về giới hạn 80 ký hiệu MVP, quyền riêng tư & hủy gói IAP. |
| **Trang Từ điển (`/tu-dien-thu-ngu/[slug]`)** | `DefinedTerm`, `VideoObject`, `BreadcrumbList`, `HowTo` | `name`, `description`, `inDefinedTermSet`, `VideoObject` (`thumbnailUrl`, `uploadDate`, `duration`, `contentUrl`), các bước tạo hình bàn tay. |
| **Trang So sánh (`/so-sanh/...`)** | `Article`, `FAQPage`, `BreadcrumbList` | `dateModified`, `author` (có bio chuyên gia), FAQ trả lời câu hỏi so sánh trực tiếp. |
| **Blog / Hướng dẫn / Case Study** | `BlogPosting` / `Article`, `Person` (Author & Reviewer), `BreadcrumbList` | `reviewedBy` (Cố vấn VSL/Người Điếc — tín hiệu E-E-A-T cực mạnh). |

**Mẫu JSON-LD chuẩn cho Trang chủ (`SoftwareApplication` + `Organization`):**
```json
{
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "@id": "https://signconnect.vn/#organization",
      "name": "SignConnect",
      "url": "https://signconnect.vn",
      "logo": "https://signconnect.vn/images/logo-512.png",
      "description": "Ứng dụng trợ lý giao tiếp và phiên dịch Ngôn ngữ ký hiệu Việt Nam (VSL) dành cho người Điếc, khiếm thính và gặp khó khăn về ngôn ngữ nói."
    },
    {
      "@type": "SoftwareApplication",
      "@id": "https://signconnect.vn/#app",
      "name": "SignConnect: Dịch Thủ Ngữ VSL",
      "operatingSystem": "iOS 15.0+, Android 10.0+",
      "applicationCategory": "UtilitiesApplication",
      "inLanguage": ["vi", "en"],
      "featureList": [
        "Dịch 80 ký hiệu Ngôn ngữ ký hiệu Việt Nam (VSL) cốt lõi chạy offline trên thiết bị",
        "Phụ đề giọng nói tiếng Việt thời gian thực (OS STT và lọc ồn AI Deepgram Nova-3)",
        "Bảng giao tiếp nhanh và khẩn cấp 1 chạm phát âm tiếng Việt (Quick-Phrase & Type-to-Speak offline)"
      ],
      "offers": [
        { "@type": "Offer", "name": "Miễn phí", "price": "0", "priceCurrency": "VND" },
        { "@type": "Offer", "name": "SignConnect Plus (Tháng)", "price": "79000", "priceCurrency": "VND" },
        { "@type": "Offer", "name": "SignConnect Plus (Năm)", "price": "599000", "priceCurrency": "VND" }
      ],
      "publisher": { "@id": "https://signconnect.vn/#organization" }
    }
  ]
}
```

#### 4. Checklist Sẵn Sàng Cho AI Search / GEO (Theo `assets/saas.md`)
- [ ] Tạo tệp `public/llms.txt` tóm tắt có cấu trúc về SignConnect, phạm vi VSL MVP, bảng giá VND/USD, chính sách bảo mật on-device và đường dẫn các trang tài nguyên chính.
- [ ] Trình bày **bảng so sánh tính năng** và **bảng giá** bằng thẻ HTML `<table>` chuẩn (không nhúng dạng ảnh) để Google AI Overviews, ChatGPT Search và Perplexity trích xuất chính xác.
- [ ] Công bố **dữ liệu gốc (Original Benchmark Data)** tại `/tai-nguyen/bao-cao-do-chinh-xac-ai` (tỷ lệ nhận diện 80 ký hiệu theo điều kiện sáng, độ trễ ms trên iPhone/Android tầm trung) để trở thành nguồn được AI trích dẫn hàng đầu về VSL tại Việt Nam.
- [ ] Mỗi trang tính năng & so sánh có đoạn tóm tắt 40–60 từ trả lời trực diện câu hỏi chính ở đầu trang (Direct Answer Block) kèm `FAQPage` schema.
- [ ] Theo dõi định kỳ hằng tháng mức độ xuất hiện thương hiệu SignConnect cho 20 truy vấn cốt lõi trên Google AI Overviews, ChatGPT và Perplexity.

---

### 3.7. Lộ Trình Triển Khai SEO 4 Giai Đoạn (Implementation Roadmap — Chuẩn `seo-plan`)

#### Phase 1: Foundation — Nền Tảng (Tuần 1–4)
- Tách Route Group `src/app/(marketing)/` trong Next.js 16; gỡ jQuery, Clerk, Socket.IO khỏi các trang public SEO; sửa `<html lang="vi">` và lỗi trùng `<h1>`.
- Cấu hình `app/robots.ts`, `app/sitemap.ts` (động theo quality gates), OpenGraph/Twitter metadata, `canonical`, `hreflang`, `apple-app-site-association`, `assetlinks.json`.
- Xuất bản 13 trang cốt lõi (Trang chủ, 5 Tính năng, Bảng giá, Tải app, Về chúng tôi, Bảo mật `/chinh-sach-bao-mat`, Điều khoản `/dieu-khoan-su-dung`, Xóa tài khoản `/xoa-tai-khoan` + bản `/en/privacy`, `/en/terms`, `/en/delete-account`, Liên hệ) + 20 trang Từ điển VSL nhóm Y tế/Khẩn cấp đầu tiên.
- Triển khai Schema JSON-LD nền tảng (`Organization`, `WebSite`, `SoftwareApplication`, `DefinedTerm`, `VideoObject`).
- Thiết lập đo lường: **Google Search Console**, **GA4 / PostHog**, sự kiện click Store Badge & App Install Referrer attribution.

#### Phase 2: Expansion — Mở Rộng Nội Dung & Từ Điển (Tuần 5–12)
- Xuất bản trọn bộ **80 trang Từ điển VSL cốt lõi** (khớp 100% tập từ vựng Phase 1 của app Flutter) với video do cộng tác viên Điếc quay và kiểm duyệt.
- Ra mắt **4 trang So sánh sản phẩm** (`/so-sanh/...`) và **3 trang Giải pháp B2C** (Người Điếc, Người mất giọng AAC, Gia đình).
- Khởi chạy Blog với 12 bài viết nền tảng (tối ưu cụm từ khóa "app cho người khiếm thính", "phụ đề tiếng Việt cho người điếc trên iPhone").
- Hoàn thiện mạng lưới internal linking giữa Từ điển → Tính năng → Bảng giá → Tải ứng dụng; kiểm tra CWV trên thiết bị Android 4G thật.

#### Phase 3: Scale — Tăng Tốc, B2B & Link Building (Tuần 13–24)
- Mở rộng Từ điển VSL lên **180–200 trang** (bổ sung chủ đề Ngân hàng, Hành chính, Công sở theo lộ trình AI Phase 2) và ra mắt 10 trang tiếng Anh `/en/`.
- Xuất bản 3 trang Giải pháp B2B/CSR + **Báo cáo Benchmark Độ chính xác AI v1.0** + Công cụ in thẻ giao tiếp khẩn cấp miễn phí (`/tai-nguyen/bang-giao-tiep-mau`).
- Triển khai Digital PR & Link Building tự nhiên: hợp tác trao đổi liên kết/trích dẫn với các chi hội Người Điếc, CED, câu lạc bộ sinh viên Giáo dục Đặc biệt, báo chí công nghệ & y tế.
- Tối ưu GEO (xuất bản `llms.txt`, tối ưu bảng so sánh & FAQ cho AI Overviews).

#### Phase 4: Authority — Xây Dựng Uy Tín Dẫn Đầu (Tháng 7–12)
- Mở rộng Từ điển lên **300+ ký hiệu** có đối chiếu biến thể vùng miền Bắc – Trung – Nam.
- Phát hành nghiên cứu/báo cáo thường niên *"Bản đồ tiếp cận giao tiếp cho Người Điếc Việt Nam"* (thu hút backlink báo chí & NGO tự nhiên).
- Triển khai Schema nâng cao (`HowTo`, `Course` nếu ra mắt lộ trình học VSL cơ bản, `Review`/`AggregateRating` đồng bộ điểm thật từ App Store/Google Play).
- Kiểm toán và làm mới nội dung hằng quý (Content Refresh dựa trên dữ liệu CTR & thứ hạng Google Search Console), tối ưu chuyển đổi Web → App Store Install.

---

### 3.8. Bảng Chỉ Tiêu KPI SEO, Tiêu Chí Thành Công & Quản Trị Rủi Ro

#### Bảng KPI Mục Tiêu (Chuẩn `seo-plan/SKILL.md`)

| Chỉ số (Metric) | Baseline (Hiện tại) | 3 Tháng | 6 Tháng | 12 Tháng |
| :--- | :--- | :--- | :--- | :--- |
| **Organic Traffic (Sessions/tháng)** | ~0 *(chưa triển khai SEO)* | 1.500 – 2.500 | 6.000 – 10.000 | 20.000 – 35.000 |
| **Keyword Rankings (Top 10 / Top 3)** | 0 | 25 Top 10 / 5 Top 3 *(long-tail VSL)* | 80 Top 10 / 20 Top 3 | 220+ Top 10 / 60+ Top 3 *(gồm từ khóa core)* |
| **Domain Authority (DR/DA ước tính)** | 0–5 *(domain mới)* | 12–15 | 20–25 | 30–38 *(nhờ PR báo chí & đối tác NGO/ĐH)* |
| **Indexed Pages (Đạt Quality Gate)** | 1 *(chỉ trang chủ CSR)* | 100 – 115 trang | 210 – 240 trang | 360 – 420 trang |
| **Core Web Vitals (Mobile Pass Rate)** | Chưa đạt *(jQuery + CSR)* | ≥ 90% URL đạt Good *(LCP < 2.0s)* | ≥ 95% URL đạt Good | ≥ 95% URL đạt Good *(LCP < 1.5s)* |
| **Web → App Store / Play Click-through** | 0 | 250 – 450 clicks/tháng *(CVR 15–18%)* | 1.000 – 1.800 clicks/tháng | 3.500 – 6.000 clicks/tháng |
| **Organic B2B / CSR Leads** | 0 | 1–2 leads | 5–8 leads | 15–25 leads/năm |

#### Tiêu Chí Thành Công, Nguồn Lực, Phụ Thuộc & Quản Trị Rủi Ro SEO
- **Nguồn lực cần thiết:** 1 kỹ sư Frontend (tái cấu trúc Next.js 2 tuần đầu), 1 người phụ trách SEO/Content kiêm Cộng đồng (bán thời gian/toàn thời gian), 1–2 cộng tác viên Người Điếc quay & kiểm duyệt video từ điển (trả phí theo gói video, ước tính 5–8 triệu₫/100 clip ngắn).
- **Phụ thuộc (Dependencies):** Cần chốt tên miền chính thức (`signconnect.vn` hoặc tương đương), ID ứng dụng Apple App Store & Google Play (cho Universal Links/Smart Banner), và danh sách chính xác 80 ký hiệu Phase 1 từ team AI (`GET /api/v1/vocab`).
- **Quản trị rủi ro:**
  1. *Rủi ro Google phạt Thin/Scaled Content trên từ điển:* Áp dụng nghiêm Sitemap Quality Gates (chỉ index trang có video gốc + mô tả ≥ 150 từ + ví dụ + kiểm duyệt).
  2. *Rủi ro bản quyền video từ điển:* **Tuyệt đối không** đăng lại video tải từ `qipedc.moet.gov.vn` lên website thương mại; 100% video hiển thị công khai trên web/app phải tự quay với giấy đồng thuận hình ảnh (Model Release) của cộng tác viên Điếc.
  3. *Rủi ro người dùng web không tải app:* Đặt công cụ tương tác trực tiếp (xem nhanh ký hiệu + thẻ khẩn cấp mẫu) trên web nhưng giữ trải nghiệm AI Camera nhận diện + Phụ đề giọng nói trực tiếp độc quyền trên ứng dụng Flutter để tạo động lực cài đặt rõ ràng.

---

## 4. Chiến Lược ASO (App Store & Google Play) & Ra Mắt Cộng Đồng

### 4.1. Bộ Metadata ASO Tối Ưu (Đã Kiểm Tra Chính Xác Giới Hạn Ký Tự)

#### A. Apple App Store (iOS)

| Trường dữ liệu | Bản Tiếng Việt (`vi` — Thị trường chính) | Bản Tiếng Anh (`en-US` / `en-GB`) | Quy tắc ASO áp dụng |
| :--- | :--- | :--- | :--- |
| **App Name** *(≤ 30 ký tự)* | `SignConnect: Dịch Thủ Ngữ VSL` *(29/30 ký tự)* | `SignConnect: VSL Interpreter` *(28/30 ký tự)* | Đặt thương hiệu + từ khóa có lực tìm kiếm cao nhất ngay tiêu đề. |
| **Subtitle** *(≤ 30 ký tự)* | `Phụ Đề & Nói Cho Người Điếc` *(27/30 ký tự)* | `Vietnamese Sign & Live Caption` *(30/30 ký tự)* | Không lặp lại từ đã xuất hiện ở App Name; nêu rõ giá trị 2 chiều. |
| **Keyword Field** *(≤ 100 ký tự, không dấu cách sau dấu phẩy, không lặp Name/Subtitle)* | `ngôn ngữ ký hiệu,khiếm thính,phiên dịch,giao tiếp,chuyển giọng nói,văn bản,học,từ điển,trợ thính,aac` *(100/100 ký tự)* | `deaf,hard of hearing,speech to text,tts,sign language,vietnam,dictionary,aac,accessibility,translate` *(100/100 ký tự)* | Apple tự động ghép chéo từ giữa Name + Subtitle + Keywords; tối đa hóa độ phủ từ khóa dài. |
| **Promotional Text** *(≤ 170 ký tự — đổi không cần update app)* | `Giao tiếp hằng ngày tự tin hơn: dịch 80 ký hiệu VSL thiết yếu ngay cả khi offline, phụ đề giọng nói tiếng Việt cỡ lớn & bảng phát âm khẩn cấp 1 chạm.` *(150/170 ký tự)* | `Communicate effortlessly in Vietnam: offline core VSL-to-speech (80 signs), real-time Vietnamese live captions & 1-tap emergency quick-phrase speaker.` *(150/170 ký tự)* | Nhấn mạnh lợi ích thiết thực + trung thực phạm vi 80 ký hiệu MVP. |
| **Danh mục (Category)** | Chính: **Tiện ích (Utilities)** · Phụ: **Y tế (Medical)** hoặc **Giáo dục (Education)** | Primary: **Utilities** · Secondary: **Education** | Tránh nhóm Y tế làm danh mục chính để giảm kiểm duyệt y khoa khắt khe không cần thiết; chọn Utilities + Education rất tự nhiên cho công cụ giao tiếp & VSL. |

#### B. Google Play Store (Android)

| Trường dữ liệu | Bản Tiếng Việt (`vi-VN`) | Bản Tiếng Anh (`en-US`) | Quy tắc ASO áp dụng |
| :--- | :--- | :--- | :--- |
| **App Title** *(≤ 30 ký tự)* | `SignConnect: Dịch Thủ Ngữ VSL` *(29/30 ký tự)* | `SignConnect: VSL Interpreter` *(28/30 ký tự)* | Đồng nhất thương hiệu đa nền tảng, không spam dấu chấm than/emoji. |
| **Short Description** *(≤ 80 ký tự)* | `Dịch ngôn ngữ ký hiệu VSL ra giọng nói, phụ đề giọng nói & bảng giao tiếp nhanh.` *(80/80 ký tự)* | `Vietnamese Sign Language to speech, live Vietnamese captions & quick phrases.` *(77/80 ký tự)* | Bao phủ 3 tính năng trụ cột ngay trên màn hình kết quả tìm kiếm. |
| **Full Description** *(≤ 4.000 ký tự)* | Cấu trúc 5 khối: (1) Hook vấn đề thực tế tại VN, (2) 4 tính năng cốt lõi bằng bullet ngắn gọn, (3) **Mục "Minh bạch về AI Phase 1"** (nêu rõ 80 ký hiệu VSL thiết yếu chạy offline, cách đặt camera đủ sáng, đang mở rộng liên tục), (4) Cam kết quyền riêng tư on-device, (5) Thông tin gói Miễn phí & Plus/Pro Max. | Tương đương bằng tiếng Anh tự nhiên (phục vụ Việt kiều, gia đình đa văn hóa, chuyên gia giáo dục đặc biệt, tổ chức NGO quốc tế tại VN). | Google Play lập chỉ mục toàn bộ Full Description: lặp tự nhiên cụm `ngôn ngữ ký hiệu Việt Nam`, `người khiếm thính`, `phụ đề giọng nói`, `thủ ngữ` ở mật độ 2–3%. |

### 4.2. Kể Chuyện Qua Ảnh Chụp Màn Hình (Screenshot Storytelling — 6 Khung Hình)

Thiết kế khung ảnh **chữ cực lớn, tương phản cao (chuẩn WCAG AAA), đọc hiểu trong 2 giây** mà không cần phóng to:

1. **Screenshot 1 (Hero Value — Giao tiếp trực diện 2 chiều):** Chia đôi màn hình thực tế: Nửa trên người dùng ký hiệu `"Đau bụng"` / `"Cảm ơn"` → hiện phụ đề lớn + sóng loa phát tiếng Việt; Nửa dưới dòng phụ đề chữ to từ bác sĩ/thu ngân trả lời. *Headline:* **"Ký hiệu ra giọng nói. Nghe bằng phụ đề lớn."**
2. **Screenshot 2 (An toàn 100% — Bảng câu khẩn cấp & Gõ-để-nói Offline):** Hiển thị lưới nút lớn màu sắc rõ ràng (`Tôi là người Điếc`, `Tôi cần đi cấp cứu`, `Tính tiền giúp tôi`, `Xin hãy nói chậm lại`). *Headline:* **"Chạm 1 nút để nói — Chạy 100% không cần mạng."**
3. **Screenshot 3 (Phụ đề giọng nói tiếng Việt siêu rõ):** Chế độ chữ phóng đại toàn màn hình + nút bật **Lọc ồn AI** (Deepgram Nova-3) ở quán cà phê/bệnh viện. *Headline:* **"Phụ đề tiếng Việt thời gian thực — Rõ từng câu."**
4. **Screenshot 4 (Minh bạch kho 80 ký hiệu VSL & Phương ngữ):** Màn hình Từ điển trực quan phân 4 nhóm (Đời sống, Y tế, Mua sắm, Gia đình) kèm thẻ vùng miền Bắc/Trung/Nam. *Headline:* **"80 ký hiệu VSL thiết yếu — Kèm từ điển video."**
5. **Screenshot 5 (Riêng tư On-Device):** Minh họa biểu tượng ổ khóa + chip điện thoại *"Xử lý AI ngay trên máy — Không gửi video lên máy chủ"*. *Headline:* **"Riêng tư tuyệt đối — Hoạt động cả khi Offline."**
6. **Screenshot 6 (Dịch Video Clip & Luyện tập):** Minh họa chọn video ký hiệu ngắn → xuất phụ đề `.srt` nhanh chóng + badge *"Đồng phát triển cùng cộng đồng Người Điếc Việt Nam"*. *Headline:* **"Dịch video ký hiệu & Luyện tập mỗi ngày."**

### 4.3. Kịch Bản Video Xem Trước Ứng Dụng (App Preview Video — 25 Giây, Silent-First)

> **Nguyên tắc thiết kế bắt buộc:** Đối tượng chính là Người Điếc/khiếm thính và 85% người dùng lướt App Store ở chế độ tắt tiếng → video **PHẢI truyền đạt trọn vẹn 100% không cần âm thanh**, phụ đề nền đen chữ vàng/trắng lớn, tốc độ ký hiệu rõ ràng không cắt cảnh quá nhanh.

- **0:00 – 0:04 (Hook):** Cảnh thực tế tại quầy thuốc/quán cà phê. Người Điếc mở SignConnect chỉ trong 1 chạm. Phụ đề lớn: *"Giao tiếp dễ dàng với bất kỳ ai"*.
- **0:04 – 0:11 (VSL → TTS):** Người dùng ký hiệu rõ ràng 2 ký hiệu cốt lõi (VD: `"Xin chào"`, `"Mua nước"` / `"Đau đầu"`). Màn hình app hiện khung khớp mượt mà → hiện chữ tiếng Việt + hiệu ứng sóng âm loa phát ra cho nhân viên mỉm cười hiểu ngay.
- **0:11 – 0:17 (Hearing Speech → Live Captions):** Nhân viên nói trả lời → màn hình SignConnect lập tức hiển thị phụ đề tiếng Việt cỡ lớn, tương phản cao.
- **0:17 – 0:21 (Offline Safety Net):** Chạm 1 nút trên Bảng Câu Nhanh (*"Tôi bị dị ứng thuốc..."*) → máy lập tức đọc to, kèm biểu tượng Offline.
- **0:21 – 0:25 (CTA & Trust):** Màn hình kết: Logo SignConnect + *"Miễn phí các tính năng thiết yếu · Chạy offline · Tải ngay hôm nay"*.

### 4.4. Tối Ưu Chuyển Đổi Store (CRO), Đánh Giá & Bản Địa Hóa

- **Custom Product Pages (Apple) & Custom Store Listings (Google Play):** Tạo 3 biến thể trang tải riêng theo nguồn traffic:
  1. *Biến thể mặc định:* Nhấn mạnh dịch VSL + Phụ đề giọng nói cho Người Điếc.
  2. *Biến thể AAC/Y tế* (từ quảng cáo/SEO *"app cho người mất giọng/đột quỵ"*): Đẩy Screenshot Bảng giao tiếp nhanh & Gõ-để-nói lên vị trí số 1.
  3. *Biến thể Gia đình & Học VSL* (từ SEO `/tu-dien-thu-ngu`): Đẩy Screenshot Từ điển & Luyện tập AI lên vị trí số 1.
- **Chiến lược Ratings & Reviews (Mục tiêu ≥ 4.6★):**
  - Chỉ gọi native prompt `in_app_review` sau khi người dùng hoàn thành **ít nhất 3 phiên giao tiếp thành công** (hoặc dùng app ở ngày thứ 3 trở lên) và không có crash/lỗi nhận diện trong phiên đó.
  - Đặt nút **"Góp ý / Báo ký hiệu nhận sai"** ngay trong app để dẫn phản hồi lỗi về đội ngũ kỹ thuật xử lý nhanh thay vì dồn thành đánh giá 1 sao trên Store.
  - Phản hồi 100% đánh giá trên App Store/Google Play trong vòng 24 giờ bằng tiếng Việt lịch sự, ghi rõ phiên bản cập nhật sẽ sửa lỗi.
- **A/B Testing (Apple Product Page Optimization & Google Play Store Listing Experiments):** Test 2 phương án Icon (biểu tượng bàn tay ký hiệu kết hợp sóng âm tối giản, tương phản cao) và thứ tự Screenshot #1 vs #2 ngay tháng thứ 2 sau khi đủ lượng hiển thị.

---

### 4.5. Kế Hoạch Ra Mắt Cùng Cộng Đồng Người Điếc Việt Nam (Community-Led GTM)

Đối với sản phẩm phục vụ cộng đồng đặc thù như Người Điếc, **niềm tin cộng đồng quyết định 80% sự sống còn** — quảng cáo trả phí thông thường sẽ thất bại nếu cộng đồng cho rằng đây chỉ là một ứng dụng "làm màu" của người nghe.

#### Giai đoạn 1: Đồng Sáng Tạo & Closed Beta (Tuần 1–6 trước khi mở bán)
- **Hội đồng Cố vấn & TestFlight/Internal Testing:** Liên hệ chính thức với **Chi hội Người Điếc Hà Nội (HAD)**, **CLB Người Điếc TP.HCM**, **Đà Nẵng**, **Cần Thơ**, và các trung tâm giáo dục hòa nhập (như **CED — Trung tâm Nghiên cứu Giáo dục Người Khiếm thính**).
- Tuyển **30–50 tình nguyện viên Người Điếc** (phân bổ đều Bắc – Trung – Nam, nhiều độ tuổi, nhiều dòng máy Android tầm trung & iPhone) tham gia kiểm thử 80 ký hiệu MVP trong điều kiện ánh sáng đời thực.
- **Chính sách đền đáp công bằng:** Trả thù lao quay dữ liệu/test minh bạch + tặng **gói Pro trọn đời (Founding Community Member)** cho nhóm tester đầu tiên + ghi tên tri ân (nếu họ đồng ý) trong mục *Về chúng tôi*.

#### Giai đoạn 2: Chiến Dịch Ra Mắt Trên TikTok, YouTube & Facebook (Tháng 2–3)
- **Hợp tác có trả phí với 5–10 Deaf Creators & Thông dịch viên VSL trên TikTok/YouTube** (những kênh chia sẻ đời sống người Điếc và dạy thủ ngữ có tương tác thật cao).
- **Format nội dung "Thử thách thực tế trung thực" (Radical Honesty):**
  - Series video ngắn 45–60s: *"Một ngày đi khám bệnh / gọi món / đi ngân hàng không cần thông dịch viên cùng SignConnect"*.
  - **Bí quyết tạo viral và niềm tin:** Cố ý giữ lại cả khoảnh khắc ký hiệu lạ chưa có trong 80 từ AI và cách người dùng chuyển mượt sang nút **Bảng câu nhanh / Gõ-để-nói** trong 1 giây! Người xem sẽ tin tuyệt đối thay vì nghi ngờ video dàn dựng.
- **Group Facebook & Zalo Cộng đồng:** Tạo cộng đồng *"SignConnect — Góp ý & Bình chọn Ký hiệu Mới"* để chính người dùng bỏ phiếu chọn 20–30 ký hiệu tiếp theo sẽ được huấn luyện mỗi tháng (tạo vòng lặp giữ chân retention và cảm giác sở hữu chung).

#### Giai đoạn 3: Mở Rộng PR Báo Chí & Kênh B2B/CSR (Tháng 4–12)
- **Góc độ PR nhân văn & công nghệ thực chất:** Gửi thông cáo báo chí kèm số liệu thực nghiệm và câu chuyện người dùng thật tới *VnExpress (Số Hóa / Sức Khỏe)*, *Thanh Niên*, *Tuổi Trẻ*, *Sức khỏe & Đời sống*, và các chương trình truyền hình nhân văn (VTV *Việc Tử Tế*, *Cặp Lá Yêu Thương*).
- **Chương trình Pilot B2B Miễn phí 3 tháng:** Tặng gói **Kiosk Quầy Giao Dịch** cho 3 bệnh viện tuyến đầu / chuỗi phòng khám và 2 chi nhánh ngân hàng lớn trong 90 ngày đầu để thu thập Case Study thực tế, làm đòn bẩy bán hợp đồng năm và gói tài trợ CSR/ESG cho năm thứ 2.

---

### Tóm Tắt 5 Hành Động Thương Mại Hóa Ưu Tiên Ngay Tuần 1–4

1. **Đăng ký pháp lý & tài khoản Store ngay lập tức:** Apple Developer ($99/năm) + nộp đơn **Small Business Program (15%)**, Google Play Console ($25) + đăng ký **15% Service Fee Tier**, khai báo MST Việt Nam.
2. **Thiết lập RevenueCat (`purchases_flutter`) & Hybrid Cost Guardrail:** Chốt sẵn 4 SKU IAP (Plus Tháng 79k₫, Plus Năm 599k₫, Pro Max Tháng 149k₫, Top-up 180p 49k₫) gắn chặt với giới hạn quota Deepgram Nova-3 + Silero VAD để đảm bảo biên lợi nhuận gộp >65%.
3. **Tái cấu trúc ngay website Next.js hiện có (`src/app/(marketing)/`):** Gỡ jQuery/Clerk/Socket khỏi trang public, đổi sang tiếng Việt chuẩn SEO, đưa lên bộ trang cốt lõi + 20 trang Từ điển VSL đầu tiên (có video tự quay) + link chính sách bảo mật phục vụ Apple/Google Review.
4. **Kết nối 2 chi hội Người Điếc đầu tiên (Hà Nội & TP.HCM):** Ký thỏa thuận hợp tác kiểm thử Closed Beta 80 ký hiệu MVP và quay video từ điển gốc (kèm giấy đồng thuận hình ảnh).
5. **Hoàn thiện bộ tài sản ASO (6 Screenshots + Video 25s silent-first + Metadata vi/en)** bám sát tuyệt đối năng lực thật của Phase 1 trước khi bấm nút gửi duyệt lên App Store & Google Play.
