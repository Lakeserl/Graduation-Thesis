# Danh Mục 100 Ký Hiệu VSL Khởi Đầu (Phase 1) & Quy Trình Thu Thập Dữ Liệu Thực Địa (Data Collection SOP)

> **Tệp cấu hình máy đọc (Single Source of Truth)**: `server/data/vocab_100.json` (`model_version: "v1.0.0-core100"`, `vocab_size: 101` = 100 ký hiệu VSL `id 0..99` + 1 lớp `background` `id 100`, `target_frames: 60`, `fps: 15`, `interpolation: "linear"`, `feature_schema: "v1_226"`).
>
> **Đồng bộ kiến trúc**: Tài liệu này hiện thực hóa chiến lược dữ liệu Phase 1 trong `docs/revival/01-ai-vsl-architecture.md` (mở rộng danh mục 80–100 từ lõi lên mốc chuẩn **100 ký hiệu + 8 kịch bản `background`**) và khớp trực tiếp với endpoint `GET /api/v1/vocab` cùng pipeline MediaPipe Tasks trên Flutter (`docs/revival/02-flutter-mobile-architecture.md`).

---

## 1. Tại Sao Bắt Buộc Thu Thập Dữ Liệu Di Động Mới Cho 100 Ký Hiệu Lõi?

Kiểm tra trực tiếp toàn bộ `label_map` trong 3 checkpoint MOET hiện có (`server/app/models/vsl_bilstm_{bac,nam,trung}_best.pth` — tổng cộng 3.281 nhãn chuẩn hóa) đối chiếu với 100 từ giao tiếp thiết yếu nhất của người Điếc tại Việt Nam cho ra kết quả thực tế:

| Mức độ hiện diện trong checkpoint MOET (`bac`/`nam`/`trung`) | Số từ / 100 | Ví dụ cụ thể | Ý nghĩa kỹ thuật |
|---|---:|---|---|
| **Khớp nhãn đơn chính xác (`exact`)** | **32 từ** | `cấp cứu`, `đau bụng`, `sốt`, `xin lỗi`, `tạm biệt`, `cơm`, `nhà vệ sinh`, `1`/`2`/`3`/`5`/`10` | Đa số chỉ có **1 video phòng thu duy nhất** (1 góc máy, 1 người ký) — không đủ tổng quát hóa lên camera điện thoại thật. |
| **Chỉ có trong cụm ghép hoặc từ liên quan (`related`)** | **51 từ** | `thuốc` (chỉ có `hiệuthuốc`), `tôi` (`tôiyêubạn`), `ăn`/`uống` (`ănuống`), `đói` (`đóikhông?`), `nhà` (`máinhà`, `nhàsàn`) | Không thể dùng làm nhãn đơn độc lập khi nhận diện thực tế. |
| **Hoàn toàn KHÔNG có (`none`)** | **17 từ** | `bác sĩ`, `bệnh viện`, `cảm ơn`, `đau đầu`, `dị ứng`, `chóng mặt`, `chuyển khoản`, `cái gì`, `ở đâu`, `hôm nay`, `ngày mai` | **Bắt buộc thu mới 100%** trên điện thoại với người ký thật. |

> **Kết luận**: Tập MOET chỉ nên dùng để **pre-train backbone học biểu diễn khung xương** hoặc làm tài liệu đối chiếu ban đầu. Muốn app SignConnect nhận diện chính xác > 88% trên camera điện thoại thật (cầm tay, nhiều ánh sáng, nhiều thể trạng, nhiều vùng miền), **thu thập 6.000 clip VSL + 1.740 clip `background` trên điện thoại thật là bước bắt buộc có ROI cao nhất toàn dự án**.

---

## 2. Danh Mục Đầy Đủ 100 Ký Hiệu VSL Phase 1 (`server/data/vocab_100.json`)

- **Phân bổ ưu tiên**: **66 từ `P0`** (ưu tiên tuyệt đối cho giao tiếp sống còn & hàng ngày, bắt buộc đạt F1 ≥ 0.88) + **34 từ `P1`** (mở rộng ngữ cảnh tự nhiên, F1 ≥ 0.82).
- **Ký hiệu cột**: `2-Tay` (`✓` = ký bằng 2 tay, `—` = 1 tay); `NMM` (`✓` = biểu cảm khuôn mặt/đầu đóng vai trò phân biệt nghĩa quan trọng — cần đặc biệt giữ rõ mặt trong khung hình).

### Nhóm 1: Khẩn cấp & Y tế (20 từ — ID `0..19`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 0 | `cap-cuu` | `CAP_CUU` | cấp cứu | P0 | ✓ | ✓ | Thống nhất B/T/N; biểu cảm khẩn trương giúp tách khỏi `khám bệnh`. | `exact: 'cấpcứu'` (B/N/T) |
| 1 | `giup-do` | `GIUP_DO` | giúp đỡ | P0 | ✓ | — | Bắc/Nam lệch nhẹ góc lòng bàn tay nâng; thu cả 2 gộp 1 lớp. | `exact: 'giúpđỡ'` (N); `W01497B.mp4` |
| 2 | `bac-si` | `BAC_SI` | bác sĩ | P0 | ✓ | — | Bắc: bắt mạch cổ tay; Nam: thêm biến thể chữ thập + người. Thu đủ cả 2. | `none` |
| 3 | `benh-vien` | `BENH_VIEN` | bệnh viện | P0 | — | — | Vẽ chữ thập đỏ trên cánh tay trên/ngực trái; thống nhất cao B/T/N. | `none` |
| 4 | `thuoc` | `THUOC` | thuốc | P0 | ✓ | — | Ngón cái/trỏ nghiền thuốc trong lòng bàn tay kia; khác `uống` (đưa lên miệng). | `related: 'hiệuthuốc'` |
| 5 | `dau` | `DAU` | đau | P0 | ✓ | ✓ | Hai ngón trỏ hướng vào nhau nhích ngắn trước ngực kèm nhăn mặt. | `related: 'đaubụng', 'ốmđau'` |
| 6 | `dau-dau` | `DAU_DAU` | đau đầu | P0 | ✓ | ✓ | Ký `đau` vùng thái dương/trán; giữ độ cao rõ để khác `đau bụng` & `chóng mặt`. | `none` |
| 7 | `dau-bung` | `DAU_BUNG` | đau bụng | P0 | ✓ | ✓ | Tay đặt vùng bụng dưới ngực; khung hình điện thoại phải lấy tới thắt lưng. | `exact: 'đaubụng'` (B/N/T) |
| 8 | `sot` | `SOT` | sốt | P0 | — | ✓ | Mu bàn tay đặt trán; biên độ rõ để khác cử chỉ vuốt tóc (`bg_03`). | `exact: 'sốt'` (B/N/T) |
| 9 | `ho` | `HO` | ho | P1 | — | ✓ | Nắm tay đưa gần miệng/ngực rung nhẹ; không che kín mặt bằng lòng bàn tay mở. | `none` |
| 10 | `kho-tho` | `KHO_THO` | khó thở | P0 | ✓ | ✓ | Hai tay đặt trước cổ/ngực kéo ra kèm biểu cảm hụt hơi; thống nhất B/T/N. | `related: 'thở'` |
| 11 | `di-ung` | `DI_UNG` | dị ứng | P0 | ✓ | ✓ | Gãi/chấm nhẹ lên cánh tay hoặc mặt; tách biệt với gãi mặt tự nhiên (`bg_03`). | `none` |
| 12 | `chong-mat` | `CHONG_MAT` | chóng mặt | P1 | — | ✓ | Bàn tay mở xoay vòng tròn trước trán; phân biệt quỹ đạo tròn với `đau đầu`. | `none` |
| 13 | `chay-mau` | `CHAY_MAU` | chảy máu | P0 | ✓ | ✓ | Ký `đỏ` (chạm môi) rồi các ngón vuốt chảy xuống trên mu bàn tay kia. | `related: 'mạchmáu'` |
| 14 | `nguy-hiem` | `NGUY_HIEM` | nguy hiểm | P0 | ✓ | ✓ | Hai tay bắt chéo trước ngực hoặc đẩy cảnh báo dứt khoát; thu biến thể B/N. | `exact: 'nguyhiểm'` (N) |
| 15 | `cong-an` | `CONG_AN` | công an | P0 | — | — | Chạm phù hiệu vai hoặc chào vành mũ; ghi chú biến thể B/N. | `related: 'đồncôngan'` |
| 16 | `kham-benh` | `KHAM_BENH` | khám bệnh | P1 | ✓ | — | Mô phỏng ống nghe đặt lên ngực; thống nhất trên cả 3 miền. | `exact: 'khámbệnh'` (B/N/T) |
| 17 | `nha-thuoc` | `NHA_THUOC` | nhà thuốc | P1 | ✓ | — | Ký ghép `nhà` + `thuốc` hoặc `hiệu thuốc` theo vùng miền. | `related: 'hiệuthuốc'` |
| 18 | `met` | `MET` | mệt | P1 | ✓ | ✓ | Hai tay đặt ngực rủ xuống kèm vai chùng; tách biệt với hạ tay nghỉ (`bg_05`). | `related: 'mệtmỏi'` |
| 19 | `khoe` | `KHOE` | khỏe | P1 | ✓ | — | Hai nắm tay gồng nhẹ trước ngực/vai; thống nhất tốt B/T/N. | `related: 'sứckhỏe'` |

### Nhóm 2: Chào hỏi, Đại từ & Giao tiếp cốt lõi (20 từ — ID `20..39`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 20 | `xin-chao` | `XIN_CHAO` | xin chào | P0 | — | — | Vẫy bàn tay ngang vai/trán; khác `tạm biệt` (gập ngón) & `năm` (giữ tĩnh). | `related: 'chào'` (`W00489.mp4`) |
| 21 | `cam-on` | `CAM_ON` | cảm ơn | P0 | — | — | Nam: chạm cằm đưa ra trước; Bắc: chụm ngón/gập cổ tay. Bắt buộc thu cả 2. | `none` |
| 22 | `xin-loi` | `XIN_LOI` | xin lỗi | P0 | — | ✓ | Xoa tròn trước ngực hoặc chạm cằm/trán kèm ánh mắt hối lỗi; thu B/N. | `exact: 'xinlỗi'` (`W03990.mp4`) |
| 23 | `tam-biet` | `TAM_BIET` | tạm biệt | P0 | — | — | Đóng mở các ngón tay hướng đối diện; tách biệt rõ với `xin chào`. | `exact: 'tạmbiệt'` (B/N/T) |
| 24 | `toi` | `TOI` | tôi | P0 | — | — | Ngón trỏ chỉ thẳng giữa ngực bản thân; thống nhất 100% toàn quốc. | `related: 'tôiyêubạn'` |
| 25 | `ban` | `BAN` | bạn | P0 | — | — | Chỉ thẳng về người đối diện (ngôi 2) hoặc móc 2 ngón trỏ; chuẩn hóa nghĩa ngôi 2. | `exact: 'bạn'` (N); `W00110B.mp4` |
| 26 | `anh` | `ANH` | anh | P1 | — | — | Bắc/Nam có biến thể khác nhau; gắn nhãn vùng rõ trong `manifest.csv`. | `related: 'anhchịem'` |
| 27 | `chi` | `CHI` | chị | P1 | — | — | Khác biệt nhẹ vị trí má/cằm giữa Bắc & Nam; thu đa vùng. | `exact: 'chị'` (N) |
| 28 | `em` | `EM` | em | P1 | — | — | Dùng ngón út hoặc bàn tay hạ thấp chỉ nhỏ tuổi hơn; thu B/N. | `related: 'anhchịem', 'emgái'` |
| 29 | `chung-toi` | `CHUNG_TOI` | chúng tôi | P1 | — | — | Ngón trỏ quét vòng cung từ vai này sang vai kia; khác `tôi` (chỉ 1 điểm). | `related: 'chúngtôi(đạitừ)'` |
| 30 | `nguoi-diec` | `NGUOI_DIEC` | người Điếc | P0 | — | — | Ngón trỏ chạm tai rồi chạm miệng/cằm (tôn trọng bản sắc Người Điếc). | `related: 'tuầnlễngườiĐiếcthếgiới'` |
| 31 | `ngon-ngu-ky-hieu` | `NGON_NGU_KY_HIEU` | ngôn ngữ ký hiệu | P0 | ✓ | — | Hai bàn tay xoay luân phiên trước ngực; cực hữu ích khi giới thiệu với người nghe. | `related: 'ngônngữ'` |
| 32 | `noi-cham-lai` | `NOI_CHAM_LAI` | nói chậm lại | P0 | ✓ | ✓ | Vuốt chậm lên cẳng tay hoặc hạ 2 lòng bàn tay chậm rãi; kiểm tra biến thể B/N. | `related: 'chậmchạp'` |
| 33 | `lap-lai` | `LAP_LAI` | lặp lại | P0 | ✓ | ✓ | Bàn tay khum xoay gập chạm lòng bàn tay kia; phân biệt với `mua` & `cần`. | `none` |
| 34 | `viet-ra` | `VIET_RA` | viết ra | P0 | ✓ | — | Tay thuận mô phỏng cầm bút viết lên lòng bàn tay kia; thống nhất 100%. | `related: 'chữviết', 'tậpviết'` |
| 35 | `doc` | `DOC` | đọc | P1 | ✓ | — | Hai ngón chữ V quét dọc trên lòng bàn tay mở kia; khác `hai` (giữ tĩnh). | `related: 'đọcsách'` |
| 36 | `ten` | `TEN` | tên | P0 | ✓ | — | Hai cặp ngón trỏ+giữa chạm chéo nhau; kiểm tra biến thể B/N. | `related: 'tênlàgì?'` |
| 37 | `dien-thoai` | `DIEN_THOAI` | điện thoại | P0 | — | — | Bàn tay chữ Y (cái+út) đưa sát tai-má; tránh nhầm với cầm máy thật (`bg_04`). | `exact: 'điệnthoại'` (B/N/T) |
| 38 | `goi` | `GOI` | gọi | P0 | — | — | Đưa bàn tay vẫy gọi vào hoặc vỗ nhẹ cánh tay; tách biệt rõ với `đến`. | `exact: 'gọi'` (B/N/T) |
| 39 | `doi` | `DOI` | đợi | P0 | ✓ | — | Hai bàn tay ngửa rung nhẹ các ngón trước ngực hoặc giơ giữ yên; thu B/N. | `exact: 'đợi'` (N) |

### Nhóm 3: Hỏi đáp, Phản hồi & Cảm xúc (15 từ — ID `40..54`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 40 | `co` | `CO` | có | P0 | — | ✓ | Gật đầu kèm cử chỉ tay khẳng định; biến thể Bắc/Nam khác rõ -> thu cả 2. | `related: 'có…không?'` |
| 41 | `khong` | `KHONG` | không | P0 | — | ✓ | Lắc tay/chụm ngón mở ra kèm lắc đầu; biến thể Bắc/Nam khác -> thu cả 2. | `related: 'khôngcó'` |
| 42 | `dung` | `DUNG` | đúng | P0 | — | — | Giơ ngón cái hoặc chụm ngón trỏ gật dứt khoát; thống nhất cao. | `related: 'đúngkhông?'` |
| 43 | `dong-y` | `DONG_Y` | đồng ý | P0 | ✓ | ✓ | Ngón trỏ chạm trán rồi hạ khớp với tay kia (hoặc ký đúng + gật đầu). | `none` |
| 44 | `hieu` | `HIEU` | hiểu | P0 | — | ✓ | Ngón trỏ bật thẳng lên cạnh thái dương kèm gật đầu; tách khỏi `không hiểu`. | `exact: 'hiểu'` (N) |
| 45 | `khong-hieu` | `KHONG_HIEU` | không hiểu | P0 | — | ✓ | Ký `hiểu` kèm lắc đầu/nhíu mày hoặc xòe tay lắc phủ định cạnh trán. | `exact: 'khônghiểu'` (N) |
| 46 | `can` | `CAN` | cần | P0 | — | — | Ngón trỏ cong hình móc gật xuống dứt khoát; phân biệt với `muốn` (2 tay). | `related: 'cầnkhông?'` |
| 47 | `muon` | `MUON` | muốn | P0 | ✓ | — | Hai bàn tay khum kéo về phía thân người; thống nhất tốt B/T/N. | `exact: 'muốn'` (N) |
| 48 | `cai-gi` | `CAI_GI` | cái gì | P0 | ✓ | ✓ | Hai bàn tay ngửa mở lắc nhẹ kèm nhíu mày nghi vấn (WH-question NMM). | `none` |
| 49 | `o-dau` | `O_DAU` | ở đâu | P0 | — | ✓ | Ngón trỏ lắc qua lại trước ngực kèm nét mặt hỏi; khác góc tay với `không`. | `none` |
| 50 | `khi-nao` | `KHI_NAO` | khi nào | P1 | ✓ | ✓ | Ngón trỏ tay thuận xoay vòng chạm đầu ngón trỏ tay kia kèm biểu cảm hỏi. | `related: 'baogiờ?'` |
| 51 | `tai-sao` | `TAI_SAO` | tại sao | P1 | — | ✓ | Chạm trán kéo ra thành chữ Y hoặc xoay cổ tay hỏi; thu cả biến thể `vì sao?`. | `related: 'vìsao?'` |
| 52 | `vui` | `VUI` | vui | P1 | ✓ | ✓ | Hai bàn tay lướt hướng lên trước ngực kèm nụ cười; khác `mệt` (rủ xuống). | `related: 'vuimừng'` |
| 53 | `buon` | `BUON` | buồn | P1 | ✓ | ✓ | Hai bàn tay xòe đưa chậm từ trước mặt xuống dưới kèm nét mặt buồn. | `related: 'buồnthảm'` |
| 54 | `so` | `SO` | sợ | P1 | ✓ | ✓ | Hai tay giật nhẹ/rung trước ngực kèm mở to mắt; hữu ích khi gặp nguy hiểm. | `related: 'losợ', 'hoảngsợ'` |

### Nhóm 4: Mua sắm, Tiền bạc & Số đếm cơ bản (15 từ — ID `55..69`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 55 | `bao-nhieu-tien` | `BAO_NHIEU_TIEN` | bao nhiêu tiền | P0 | ✓ | ✓ | Ký `tiền` + bật mở các ngón `bao nhiêu?` kèm nhíu mày hỏi. | `related: 'baonhiêu?'` |
| 56 | `mua` | `MUA` | mua | P0 | ✓ | — | Tay thuận đặt trên lòng bàn tay kia rồi đưa ra phía trước. | `related: 'muabán'` |
| 57 | `tra-tien` | `TRA_TIEN` | trả tiền | P0 | ✓ | — | Ngón trỏ gạt ra khỏi lòng bàn tay hướng người bán; thống nhất B/T/N. | `related: 'trả(đt)'` |
| 58 | `chuyen-khoan` | `CHUYEN_KHOAN` | chuyển khoản | P0 | ✓ | — | Ký hiện đại (quét QR / đẩy từ điện thoại); chốt chuẩn với phiên dịch viên VSL. | `none` |
| 59 | `tien-mat` | `TIEN_MAT` | tiền mặt | P0 | ✓ | — | Mô phỏng đếm tờ tiền giấy trên tay; tách khỏi `chuyển khoản` & `hóa đơn`. | `related: 'tờtiền'` |
| 60 | `hoa-don` | `HOA_DON` | hóa đơn | P1 | ✓ | — | Vẽ khung tờ giấy chữ nhật nhỏ + `tiền`; thống nhất 3 miền. | `exact: 'hóađơn'` (B/N/T) |
| 61 | `dat` | `DAT` | đắt | P1 | ✓ | ✓ | Tay đẩy cao lên khỏi lòng bàn tay kia kèm biểu cảm cao giá; ngược `rẻ`. | `related: 'đắtđỏ'` |
| 62 | `re` | `RE` | rẻ | P1 | ✓ | — | Bàn tay vuốt xuống thấp trên lòng bàn tay kia; ngược hướng `đắt`. | `none` |
| 63 | `nhieu` | `NHIEU` | nhiều | P1 | ✓ | ✓ | Hai bàn tay chụm bật mở rộng các ngón nhiều lần; ngược `ít`. | `related: 'nhiềuhơn'` |
| 64 | `it` | `IT` | ít | P1 | — | ✓ | Ngón cái-trỏ gần chạm nhau thể hiện khoảng nhỏ; giữ rõ trước ngực. | `exact: 'ít'` (B/N/T) |
| 65 | `mot` | `MOT` | một | P0 | — | — | Giơ 1 ngón trỏ thẳng đứng trước ngực; khác `tôi`/`bạn` (chỉ ngang). | `exact: '1'` |
| 66 | `hai` | `HAI` | hai | P0 | — | — | Giơ 2 ngón trỏ+giữa chữ V cố định ≥ 0.4s; khác `đọc` (chuyển động 2 tay). | `exact: '2'` |
| 67 | `ba` | `BA` | ba | P0 | — | — | Có 2 kiểu giơ 3 ngón ở VN (cái-trỏ-giữa vs trỏ-giữa-áp út); thu cả 2 kiểu. | `exact: '3'` |
| 68 | `nam` | `NAM` | năm | P0 | — | — | Xòe 5 ngón tay giữ tĩnh trước ngực; khác `xin chào` (vẫy) & `dừng lại` (đẩy). | `exact: '5'` |
| 69 | `muoi` | `MUOI` | mười | P0 | — | — | Nắm tay giơ ngón cái lắc nhẹ hoặc xòe cả 2 bàn tay (B/N); thu cả 2 biến thể. | `exact: '10'` |

### Nhóm 5: Ăn uống & Nhu cầu hàng ngày (15 từ — ID `70..84`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 70 | `an` | `AN` | ăn | P0 | — | — | Chụm đầu ngón tay đưa vào trước miệng 1–2 nhịp; thống nhất toàn quốc. | `related: 'ănuống'` (`W00042.mp4`) |
| 71 | `uong` | `UONG` | uống | P0 | — | — | Bàn tay cong chữ C nghiêng về phía miệng; khác cầm ly thật (`bg_04`). | `related: 'ănuống'` |
| 72 | `com` | `COM` | cơm | P0 | ✓ | — | Tay trái khum cầm bát, tay phải mô phỏng cầm đũa và cơm; thống nhất 100%. | `exact: 'cơm'` (B/N/T) |
| 73 | `nuoc` | `NUOC` | nước | P0 | — | — | Ngón tay chữ W chạm cằm hoặc ký sóng nước; thu đủ biến thể B/N. | `related: 'chainước'` |
| 74 | `doi-bung` | `DOI_BUNG` | đói | P0 | — | ✓ | Bàn tay chữ C vuốt dọc từ cổ xuống giữa bụng; khác `đau bụng` (2 tay). | `related: 'đóikhông?'` |
| 75 | `khat` | `KHAT` | khát | P0 | — | ✓ | Ngón trỏ vuốt dọc từ cằm xuống cổ họng; thống nhất cao B/T/N. | `related: 'khátnước'` |
| 76 | `no` | `NO` | no | P1 | — | — | Bàn tay úp nâng lên sát dưới cằm/ngực trên; ngược hướng với `đói`. | `exact: 'no'` (N) |
| 77 | `ngon` | `NGON` | ngon | P1 | — | ✓ | Chạm đầu ngón tay lên môi/má xoay nhẹ kèm nét mặt hài lòng. | `related: 'ngonmiệng'` |
| 78 | `cay` | `CAY` | cay | P1 | — | ✓ | Bàn tay quạt nhanh trước miệng kèm biểu cảm cay; rất cần khi gọi món. | `none` |
| 79 | `nong` | `NONG` | nóng | P1 | — | ✓ | Bàn tay khum trước miệng xoay hất ra ngoài; phân biệt quỹ đạo với `cay`. | `related: 'nóngtính'` |
| 80 | `lanh` | `LANH` | lạnh | P1 | ✓ | ✓ | Hai nắm tay thu sát ngực rung nhẹ như run lạnh; thống nhất 100%. | `related: 'đônglạnh'` |
| 81 | `nha-ve-sinh` | `NHA_VE_SINH` | nhà vệ sinh | P0 | — | — | Ký chữ `T` hoặc `WC` lắc nhẹ cổ tay; thu biến thể B/N phổ biến nhất. | `exact: 'nhàvệsinh'` (B/N/T) |
| 82 | `ngu` | `NGU` | ngủ | P1 | ✓ | ✓ | Hai bàn tay chập đặt nghiêng bên má hoặc kéo khép trước mặt; thống nhất cao. | `related: 'giấcngủ'` |
| 83 | `nghi-ngoi` | `NGHI_NGOI` | nghỉ ngơi | P1 | ✓ | — | Hai tay khoanh chéo đặt nhẹ lên vai/ngực; khác `nguy hiểm` (nhanh, căng) & `bg_06`. | `exact: 'nghỉngơi'` (B/N/T) |
| 84 | `lam-viec` | `LAM_VIEC` | làm việc | P1 | ✓ | — | Hai nắm tay gõ nhịp cổ tay lên nhau 2 lần; thống nhất 3 miền. | `exact: 'làmviệc'` (B/N/T) |

### Nhóm 6: Gia đình, Di chuyển & Địa điểm (15 từ — ID `85..99`)

| ID | `slug` | `gloss` | `text_vi` | Ưu tiên | 2-Tay | NMM | Lưu ý vùng miền & phân biệt thị giác | Đối chiếu MOET |
|---:|---|---|---|:---:|:---:|:---:|---|---|
| 85 | `gia-dinh` | `GIA_DINH` | gia đình | P0 | ✓ | — | Hai bàn tay vẽ vòng tròn khép kín trước ngực (hoặc `nhà` + vòng tròn). | `related: 'ngàygiađìnhViệtNam28/6'` |
| 86 | `bo` | `BO` | bố | P0 | — | — | Gộp `bố / ba / cha`; biến thể B/N tại trán/cằm -> thu đủ cả 2. | `exact: 'bố', 'cha'` (`W00481.mp4`) |
| 87 | `me` | `ME` | mẹ | P0 | — | — | Gộp `mẹ / má`; chạm cằm/má theo biến thể B/N -> thu đủ cả 2. | `related: 'má(giống:mẹ)'` (`W00482.mp4`) |
| 88 | `con` | `CON` | con | P0 | — | — | Bàn tay úp hạ ngang tầm trẻ nhỏ hoặc mô phỏng bế; tách khỏi `em`. | `related: 'trẻcon/connít'` |
| 89 | `vo` | `VO` | vợ | P1 | ✓ | — | Ký `nữ` + đeo nhẫn / chắp 2 tay; tách bước mở đầu khỏi `chồng`. | `related: 'anhvợ'` |
| 90 | `chong` | `CHONG` | chồng | P1 | ✓ | — | Ký `nam` + đeo nhẫn / chắp 2 tay; đối xứng rõ với `vợ`. | `related: 'chịchồng'` |
| 91 | `nha` | `NHA` | nhà | P0 | ✓ | — | Hai bàn tay chụm tạo mái nhà tam giác trước ngực/vai; thống nhất 100%. | `related: 'về5(vềnhà)'` |
| 92 | `dia-chi` | `DIA_CHI` | địa chỉ | P0 | ✓ | — | Ký ghép vị trí/nhà + chỉ điểm hoặc chữ A vuốt ngực; kiểm tra biến thể B/N. | `exact: 'địachỉ'` (N) |
| 93 | `di` | `DI` | đi | P0 | — | — | Hai ngón bước đi hoặc ngón trỏ đưa ra xa; ngược chiều hoàn toàn với `đến`. | `exact: 'đi'` (B/N/T) |
| 94 | `den` | `DEN` | đến | P0 | — | — | Ngón trỏ kéo từ xa tiến về phía thân; ngược chiều trực tiếp với `đi`. | `none` |
| 95 | `dung-lai` | `DUNG_LAI` | dừng lại | P0 | ✓ | — | Cạnh bàn tay thuận chặt dứt khoát xuống lòng bàn tay ngửa kia. | `exact: 'dừnglại'` (B/N/T) |
| 96 | `gan` | `GAN` | gần | P1 | ✓ | — | Hai bàn tay tiến sát lại gần nhau; ngược hướng hoàn toàn với `xa`. | `related: 'gầngũi'` |
| 97 | `xa` | `XA` | xa | P1 | ✓ | ✓ | Hai bàn tay tách rời kéo xa nhau (hoặc tay thuận vươn dài ra trước). | `related: 'xaxôi'` |
| 98 | `hom-nay` | `HOM_NAY` | hôm nay | P0 | ✓ | — | Hai bàn tay hạ nhẹ ngay trước thân (trục thời gian hiện tại); thống nhất cao. | `none` |
| 99 | `ngay-mai` | `NGAY_MAI` | ngày mai | P1 | — | — | Ngón cái/tay đặt bên má gập vươn ra phía trước (tương lai); thu B/N. | `none` |

### Hướng dẫn phân biệt các cặp ký hiệu dễ nhầm lẫn & Xử lý biến thể Bắc / Trung / Nam

1. **10 cặp dễ nhầm lẫn (Confusable Pairs — bắt buộc kiểm tra confusion matrix riêng khi train)**:
   - `xin chào` (vẫy ngang) vs `tạm biệt` (gập-mở ngón) vs `năm` (xòe 5 ngón tĩnh) vs `dừng lại` (chặt cạnh bàn tay 2 tay).
   - `đau đầu` (2 tay chụm nhích vùng thái dương) vs `chóng mặt` (1 tay xoay vòng rộng trước trán) vs `sốt` (mu bàn tay áp tĩnh vào trán).
   - `đau bụng` (2 tay vùng bụng + nhăn mặt) vs `đói` (1 tay chữ C vuốt dọc xuống) vs `no` (1 tay úp nâng lên sát ngực trên).
   - `đi` (hướng ra xa) vs `đến` (kéo về thân) vs `gọi` (vẫy gọi lặp nhịp).
   - `gần` (2 tay tiến sát) vs `xa` (2 tay tách rời); `đắt` (đẩy lên cao) vs `rẻ` (vuốt xuống thấp); `nhiều` (bật mở 2 tay) vs `ít` (khép khoảng nhỏ).
   - `tôi` (chỉ ngang vào ngực) vs `bạn` (chỉ ngang ra trước) vs `một` (giơ thẳng đứng 1 ngón trỏ).
   - `hiểu` (bật ngón + gật) vs `không hiểu` (lắc tay/đầu phủ định); `có` vs `không` vs `ở đâu`.
   - `nguy hiểm` (bắt chéo/đẩy nhanh, mặt căng) vs `nghỉ ngơi` (khoanh nhẹ lên vai, chậm) vs `mệt` (rủ vai xuống).
   - `cay` (quạt nhanh trước miệng) vs `nóng` (khum hất ra ngoài từ miệng).
   - `uống` (tay không cầm đồ, đưa hình chữ C lên miệng) vs `bg_04` (cầm chai/ly thật uống nước).
2. **Chiến lược biến thể vùng miền Bắc / Trung / Nam**:
   - Không chia thành 3 model rời rạc thiếu dữ liệu như luận văn cũ. Trong Phase 1, huấn luyện **1 model thống nhất (`region = "all"`)** chứa đủ mẫu của cả Bắc, Trung, Nam.
   - Với ~12 từ có 2 hình thái Bắc/Nam hoàn toàn khác nhau (`cảm ơn`, `bác sĩ`, `có`, `không`, `bố`, `mẹ`, `mười`, `ba`, `nước`, `anh`, `chị`, `nhà vệ sinh`): gắn tag `dialect_variant` (`bac` / `nam` / `trung`) trong `manifest.csv`. Khi huấn luyện dùng **Sub-Center ArcFace ($K=2$ hoặc $K=3$ tâm con cho mỗi lớp)** — cho phép 1 lớp `CAM_ON` tự học 2 cụm hình học Bắc & Nam riêng biệt mà không bị nhiễu trung bình, đồng thời vẫn trả về duy nhất `"cảm ơn"` cho người dùng!

---

## 3. Lớp `background` Thật (`class_id = 100`) — 8 Kịch Bản Bắt Buộc

Để giải quyết triệt để lỗi **0 mẫu `background`** ở bản cũ và đạt chuẩn **False Positive Rate ≤ 1 lần / 10 phút**, mỗi người ký bắt buộc quay đủ **87 clip `background` thật** chia theo 8 kịch bản trong `server/data/vocab_100.json`:

| Mã kịch bản | `slug` | Mô tả thực địa khi quay | Clip / signer | Thời lượng | Hard Negative? |
|---|---|---|---:|---:|:---:|
| `bg_01` | `idle-seated-standing` | Ngồi/đứng nhìn màn hình đọc phụ đề, chớp mắt, gật đầu nhẹ, tay nghỉ thấp | 10 | 2.0–4.0s | Không |
| `bg_02` | `holding-adjusting-phone` | Cầm/xoay điện thoại đưa cho người nghe đọc, chỉnh chân đế/khoảng cách | 10 | 1.5–3.5s | **Có** |
| `bg_03` | `face-hair-glasses-touch` | Gãi mặt, vuốt tóc, chỉnh kính, chỉnh khẩu trang (đối trọng `sốt`/`đau đầu`/`dị ứng`) | 12 | 1.5–3.5s | **Có** |
| `bg_04` | `drinking-everyday-objects` | Uống nước thật bằng ly/chai, cầm bút, lấy ví/thẻ, bấm điện thoại | 10 | 2.0–4.0s | **Có** |
| `bg_05` | `epenthesis-raise-lower-hands` | Giơ tay chuẩn bị ký rồi đổi ý hạ xuống, chuyển tư thế nghỉ giữa 2 câu | 12 | 1.0–2.5s | **Có** |
| `bg_06` | `casual-body-gestures` | Khoanh tay, chống cằm, vươn vai, phủi áo, chỉ trỏ ngẫu nhiên | 10 | 1.5–3.5s | **Có** |
| `bg_07` | `oov-out-of-vocab-signs` | Ký 15 ký hiệu VSL **ngoài bộ 100 từ** (màu sắc, con vật, tỉnh thành, thể thao) | 15 | 1.5–3.5s | **Có** |
| `bg_08` | `walking-background-passerby` | Rung lắc nhẹ khi di chuyển, có người đi ngang phía sau, che khuất 1 phần tay | 8 | 2.0–4.0s | **Có** |
| **Tổng** | | **8 kịch bản (`class_id = 100`)** | **87 clip** | | |

---

## 4. Quy Trình Thu Thập Dữ Liệu Thực Địa (Field-Ready SOP)

### 4.1. Số Lượng & Độ Đa Dạng Người Ký (Signer Pool)

- **Mục tiêu chuẩn**: **20 người ký** *(mức tối thiểu tuyệt đối không được thấp hơn: **15 người ký**; khuyến nghị tuyển 22 người để dự phòng 2 người rút lui hoặc rớt QA)*.
- **Cơ cấu đa dạng bắt buộc (với 20 người ký)**:
  - **Trình độ VSL**: Tối thiểu **12 Người Điếc bản ngữ** (từ Hội Người Điếc Hà Nội, CLB Người Điếc TP.HCM, Đà Nẵng, Trung tâm CED) + **4 phiên dịch viên / giảng viên VSL** + **4 người học / người thân dùng VSL hàng ngày**.
  - **Vùng miền**: **8 Bắc / 8 Nam / 4 Trung**.
  - **Nhân trắc & nhân khẩu học**: Tỷ lệ nam/nữ ~50/50; độ tuổi trải rộng 18–58; đa dạng bề rộng vai & chiều cao; có ít nhất **2 người thuận tay trái**; ít nhất **4 người đeo kính**.
  - **Trang phục**: Khuyến khích mặc trang phục đời thực đa dạng (áo thun ngắn tay, áo sơ mi dài tay, áo khoác tối màu, áo màu sáng/be gần màu da). Tránh mọi người mặc cùng đồng phục nền xanh/trắng như phòng thu!
- **Đạo đức & Pháp lý**:
  - Ký **Phiếu Đồng Ý Sử Dụng Dữ Liệu Huấn Luyện AI (Informed Consent Form)** bằng tiếng Việt dễ hiểu kèm **video giải thích bằng VSL** (nêu rõ dữ liệu video chỉ dùng để trích xuất khung xương & huấn luyện AI, không đăng tải công khai khuôn mặt trừ khi có mục đồng ý riêng cho video từ điển mẫu).
  - Trả thù lao minh bạch theo buổi hoàn thành QA (**300.000₫ – 500.000₫ / buổi ~90 phút**, tương đương 6–10 triệu VNĐ cho toàn bộ 20 người ký — cực kỳ rẻ so với giá trị tạo ra một mô hình thương mại hoạt động thật!).

### 4.2. Ma Trận Số Lần Quay (Takes), Tổng Số Clip & Thời Lượng Thực Tế

Mỗi người ký thực hiện **3 takes / từ × 100 từ = 300 clip VSL** + **87 clip `background`** = **387 clip / người ký**:

| Take | Thiết lập camera & khoảng cách | Ánh sáng & Bối cảnh | Tốc độ ký | Mục đích chống Overfitting |
|---|---|---|---|---|
| **Take 1** (`t01`) | Camera trước (`front`), đặt tripod/bàn, khoảng cách **trung bình (~0.9m)** | Trong nhà ánh sáng đều, nền gọn | Bình thường (1.0×) | Chuẩn hóa hình học sạch & tốc độ tự nhiên |
| **Take 2** (`t02`) | Camera trước (`front`), **cầm 1 tay hoặc đặt bàn góc hất lên 15°–20°**, gần (~0.6m) hoặc xa (~1.3m) | Đổi phòng/ánh sáng vàng hoặc đèn trần mạnh | Hơi nhanh (~1.2×) hoặc chậm (~0.85×) | Khớp chính xác tư thế dùng Face-to-Face ngoài đời |
| **Take 3** (`t03`) | **Camera sau (`rear`)** (nhờ cộng tác viên cầm) HOẶC đổi góc nghiêng ngang ±15° | Ngoài trời, quán cà phê, hành lang, hoặc ngược sáng nhẹ | Bình thường / tự nhiên | Xóa bias camera trước & luyện khả năng chịu nền phức tạp |

#### Bảng tính tổng khối lượng toán học

| Quy mô đội ngũ | Clip VSL (100 từ × 3 takes) | Clip / từ | Clip `background` (87/signer) | **Tổng clip sạch** | Tỷ lệ `background` | Thời lượng quay thực địa (gồm nghỉ) | Dung lượng thô (720p H.264) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Tối thiểu (15 signers)** | 4.500 | 45 | 1.305 | **5.805** | 22,5% | ~20–22 giờ (~1.3h/signer) | ~10–14 GB |
| **Mục tiêu (20 signers)** | 6.000 | 60 | 1.740 | **7.740** | 22,5% | ~26–30 giờ (~1.4h/signer) | ~14–18 GB |

*(Mỗi clip dài trung bình 3.0s video + ~5s chuyển prompt = ~8s/clip -> 387 clip ≈ 52 phút quay liên tục; bắt buộc chia thành **2 phiên × 35–40 phút** có 15 phút nghỉ giữa giờ để người ký không mỏi tay và không làm suy giảm chất lượng biên độ ký hiệu!)*

### 4.3. Các Quy Tắc Quay Bắt Buộc (Critical Recording Rules)

1. **Đệm trung tính 1.0–1.5 giây đầu & cuối (Neutral Buffer)**:
   - Trước khi bấm/đếm ký: 2 tay ở vị trí nghỉ tự nhiên (buông dưới bụng/đặt đùi) tối thiểu **1.0 giây**.
   - Thực hiện ký hiệu rõ ràng, tự nhiên trong **0.8 – 2.5 giây**.
   - Hạ 2 tay về vị trí nghỉ giữ yên **1.0 giây** rồi kết thúc clip.
   - *Lý do*: Cho phép pipeline tự động tìm biên chuyển động (`MotionSegmenter`) chính xác VÀ cho phép cắt đoạn đầu/đuôi làm thêm hard-negative `epenthesis` khi cần.
2. **Bố cục khung hình di động (Framing)**:
   - Quay theo hướng **dọc (Portrait 9:16 — 720×1280)** cho 85% số clip và **ngang (Landscape 16:9 — 1280×720)** cho 15% số clip (để app hoạt động tốt cả khi xoay ngang đặt trên bàn quầy giao dịch).
   - Khung hình phải thấy trọn từ **trên đỉnh đầu 10 cm xuống tới ngang thắt lưng**, hai khuỷu tay khi mở ngang không bị cắt khỏi mép khung.
3. **Quy tắc Mirror (Triệt tiêu nhầm lẫn trái/phải)**:
   - Nhiều điện thoại iOS/Android lưu video camera trước ở dạng **đã lật gương** (mirror), trong khi một số app camera lưu **không lật gương**.
   - **Bắt buộc**: Đầu mỗi buổi quay của mỗi thiết bị, quay 1 clip kiểm chuẩn **3 giây (`CAL_HAND_TEST.mp4`)**: người ký giơ **duy nhất bàn tay PHẢI thật** lên và nói/viết `"RIGHT"`. Script kiểm tra tự động xác nhận video có bị mirror hay không để ghi đúng trường `is_mirrored_video` (`true`/`false`) vào `manifest.csv`.
   - Khi trích xuất landmark cho training: nếu `is_mirrored_video == true`, **bắt buộc `cv2.flip(frame, 1)` TRƯỚC KHI chạy MediaPipe Tasks** -> toàn bộ landmark lưu ra luôn ở hệ tọa độ **giải phẫu không lật gương (`un-mirrored`)**, khớp 100% với Flutter app (`docs/revival/02-flutter-mobile-architecture.md` mục 2.3).
4. **Thông số Video Gốc & Đồng Nhất Phiên Bản MediaPipe Tasks (Version Parity)**:
   - **Lưu trữ Master Archive**: MP4 (H.264, `yuv420p`, CRF 22–24, **30 FPS cố định — CFR**, tuyệt đối tắt chế độ HDR 10-bit Dolby Vision trên iPhone vì OpenCV/MediaPipe dễ bị lệch màu hoặc chậm giải mã!).
   - **Trích xuất Landmark cho Training**:
     - Lấy mẫu đều **15 FPS** (lấy các frame chỉ số chẵn `0, 2, 4, ...` từ nguồn 30 FPS — không dùng VFR).
     - Chạy **MediaPipe Tasks** (`PoseLandmarker` + `HandLandmarker`) với **CHÍNH XÁC cùng tệp `.task` & phiên bản** sẽ đóng gói vào Flutter app (ví dụ: `pose_landmarker_lite.task` hoặc `pose_landmarker_full.task` + `hand_landmarker.task` của `mediapipe-tasks-vision 0.10.x`, khóa cứng SHA-256 trong `extraction_meta.json`).
     - **CẤM dùng `mp.solutions.holistic` cũ** (nguyên nhân gốc gây training/serving skew trong dự án trước).
     - Xuất raw landmark vector **`v1_226`** (`25×4` pose `[x,y,z,vis]` + `21×3` left hand + `21×3` right hand) -> đưa qua module duy nhất `server/app/pipelines/preprocess.py` (`TARGET_FRAMES = 60`, `linear`).

---

## 5. Cấu Trúc Thư Mục, Quy Ước Tên Tệp & Schema `manifest.csv`

### 5.1. Cấu trúc thư mục chuẩn (Dataset Root: `data/vsl_mobile_v1/`)

```text
data/vsl_mobile_v1/
├── vocab_100.json                     # Bản sao khóa phiên bản từ server/data/vocab_100.json
├── extraction_meta.json               # Phiên bản MediaPipe Tasks, SHA-256 tệp .task, ngày chạy
├── manifest.csv                       # Bảng metadata gốc cho toàn bộ clip đã quay
├── signers.csv                        # Hồ sơ ẩn danh 20 signers (signer_id, region, handedness, age_band, split)
├── raw_videos/                        # Video master 720p @ 30fps (chỉ lưu nội bộ/encrypted S3, KHÔNG commit git)
│   ├── S001/
│   │   ├── S001_CAL_HAND_TEST.mp4
│   │   ├── S001_cap-cuu_id000_t01_front_bac.mp4
│   │   ├── S001_cap-cuu_id000_t02_front_bac.mp4
│   │   ├── ...
│   │   └── S001_bg-03-face-hair-glasses-touch_id100_t01_front_bac.mp4
│   └── S002/ ...
├── landmarks_v1_226/                  # Chuỗi raw (T_15fps, 226) float32 .npy (chưa normalize để online aug sạch)
│   ├── S001/
│   │   └── S001_cap-cuu_id000_t01_front_bac.npy
│   └── ...
├── splits/
│   ├── train_manifest.csv             # Chỉ gồm signers thuộc tập Train (14 signers)
│   ├── val_manifest.csv               # Chỉ gồm signers thuộc tập Val (3 signers)
│   └── test_manifest.csv              # Chỉ gồm signers thuộc tập Test (3 signers)
├── qa_reports/
│   ├── qa_summary.json                # Thống kê pass/reject từng signer & từng từ
│   └── rejected_clips.csv             # Danh sách clip bị loại kèm mã lỗi để quay bù
└── consent_forms/                     # Bản scan/PDF phiếu đồng ý (lưu offline mã hóa, tách khỏi data train)
```

### 5.2. Quy ước đặt tên tệp (Filename Convention)

- **Clip ký hiệu VSL (`id 0..99`)**:
  `{signer_id}_{slug}_id{class_id:03d}_t{take:02d}_{camera_facing}_{dialect}.mp4`
  - Ví dụ: `S004_cap-cuu_id000_t01_front_bac.mp4`, `S012_cam-on_id021_t03_rear_nam.mp4`
- **Clip `background` (`id 100`)**:
  `{signer_id}_{bg_id}-{bg_slug}_id100_t{take:02d}_{camera_facing}_{dialect}.mp4`
  - Ví dụ: `S004_bg03-face-hair-glasses-touch_id100_t05_front_bac.mp4`

### 5.3. Schema chuẩn của `manifest.csv`

| Tên cột | Kiểu dữ liệu | Giá trị hợp lệ / Ví dụ | Mô tả |
|---|---|---|---|
| `clip_id` | `string` (PK) | `S004_cap-cuu_id000_t01_front_bac` | Mã định danh duy nhất (= tên file bỏ phần mở rộng) |
| `signer_id` | `string` | `S001` .. `S020` | Mã ẩn danh người ký (**khóa bắt buộc cho Signer-Disjoint Split**) |
| `class_id` | `int` | `0..99` hoặc `100` | Khớp 100% với `id` trong `server/data/vocab_100.json` (`100` = `background`) |
| `slug` | `string` | `cap-cuu` / `face-hair-glasses-touch` | Slug ASCII không dấu |
| `gloss` | `string` | `CAP_CUU` / `BACKGROUND` | Nhãn chuẩn hóa |
| `text_vi` | `string` | `cấp cứu` / `background` | Văn bản tiếng Việt hiển thị chuẩn có dấu cách |
| `bg_scenario_id` | `string` | `""` hoặc `bg_01`..`bg_08` | Chỉ điền khi `class_id == 100` |
| `take` | `int` | `1`, `2`, `3` (hoặc `1..15` với `bg`) | Số thứ tự lần quay |
| `dialect_variant` | `string` | `bac` \| `nam` \| `trung` \| `all` | Phương ngữ người ký thực hiện |
| `handedness` | `string` | `right` \| `left` | Tay thuận của người ký |
| `camera_facing` | `string` | `front` \| `rear` | Camera trước hoặc sau |
| `is_mirrored_video` | `bool` | `true` \| `false` | Xác định từ `CAL_HAND_TEST.mp4` của thiết bị đó |
| `device_model` | `string` | `iPhone_13`, `Samsung_A54`, `Redmi_Note_12` | Thiết bị dùng để quay |
| `lighting` | `string` | `indoor_bright` \| `indoor_dim` \| `outdoor` \| `backlit` | Điều kiện ánh sáng thực tế |
| `orientation` | `string` | `portrait` \| `landscape` | Hướng khung hình |
| `raw_video_path` | `string` | `raw_videos/S004/S004_cap-cuu_...mp4` | Đường dẫn tương đối tới MP4 gốc |
| `landmark_path` | `string` | `landmarks_v1_226/S004/S004_cap-cuu_...npy` | Đường dẫn tới tệp `.npy` `(T, 226)` |
| `duration_s` | `float` | `2.87` | Thời lượng video (giây) |
| `n_frames_15fps` | `int` | `43` | Số frame sau downsample 15 FPS |
| `qa_status` | `string` | `pass` \| `reject` | Kết quả chạy script QA tự động |
| `qa_reject_reason` | `string` | `""` hoặc mã lỗi (xem mục 6.1) | Lý do loại (nếu `reject`) |
| `split` | `string` | `train` \| `val` \| `test` | Kế thừa 100% từ `signers.csv[signer_id]` |

---

## 6. Kiểm Soát Chất Lượng Tự Động (Automated QA) & Chia Tập Signer-Disjoint

### 6.1. 7 Luật Loại Bỏ Tự Động (Automated QA Rejection Rules)

Chạy script QA ngay cuối mỗi buổi quay (mất < 2 phút/signer trên laptop) để yêu cầu quay bù ngay trước khi giải tán:

| # | Mã lỗi (`qa_reject_reason`) | Điều kiện loại (Reject) | Áp dụng cho | Lý do kỹ thuật |
|---:|---|---|---|---|
| 1 | `ERR_FPS_OR_CORRUPT` | Không đọc được MP4, hoặc FPS gốc < 24 FPS, hoặc clip quá ngắn (`n_frames_15fps < 12`, tức < 0.8s) / quá dài (`> 120`, tức > 8.0s) | Tất cả | Bảo đảm tín hiệu thời gian sạch cho `TARGET_FRAMES = 60` |
| 2 | `ERR_POSE_MISSING` | Tỷ lệ frame mất vai trái/phải (`visibility < 0.5` hoặc tọa độ = 0 ở index 11, 12) **> 15%** | Tất cả | Thiếu vai làm hỏng hoàn toàn bước chuẩn hóa tâm vai & bề rộng vai |
| 3 | `ERR_SHOULDER_SCALE` | Trung vị `shoulder_width` < `0.10` (đứng quá xa) hoặc > `0.68` (quá sát mặt, cắt khuỷu tay) | Tất cả | Nằm ngoài vùng hoạt động hợp lý của camera điện thoại |
| 4 | `ERR_HANDS_MISSING` | Tỷ lệ frame **mất cả 2 bàn tay > 65%** (với từ 1 tay) hoặc **> 45%** (với từ 2 tay, `two_handed == true`) | Chỉ VSL (`0..99`) | Ký hiệu ra ngoài khung hình hoặc nhòe chuyển động quá nặng |
| 5 | `ERR_EDGE_CLIPPED` | Quá 25% số frame hoạt động có cổ tay/đầu ngón tay chạm sát viền khung (`x < 0.02` hoặc `x > 0.98` hoặc `y < 0.02` hoặc `y > 0.98`) | Chỉ VSL (`0..99`) | Bàn tay bị cắt mép làm mất đặc trưng hình dạng bàn tay |
| 6 | `ERR_LOW_MOTION` | Đỉnh vận tốc cổ tay chuẩn hóa $\max(v_t) < 0.35\text{ sw/s}$ trong toàn clip (trừ các số tĩnh `65..69` kiểm tra bằng `has_hand_frames >= 10`) | Chỉ VSL (`0..99`) | Người ký quên ký, đứng yên hoặc bấm quay trễ sau khi đã ký xong |
| 7 | `ERR_DUPLICATE_OR_MIRROR` | Hash khung hình trùng clip khác của cùng signer HOẶC thiếu `CAL_HAND_TEST.mp4` xác thực mirror của thiết bị | Tất cả | Chặn trùng lặp mẫu & chặn lỗi lật gương âm thầm |

- **Kiểm duyệt nhãn con người (Human Spot-Check)**: Phiên dịch viên VSL xem nhanh ngẫu nhiên **15% số clip mỗi signer** (đặc biệt toàn bộ các từ `P0` Y tế/Khẩn cấp và các từ khác biệt vùng miền) để đảm bảo không ký nhầm từ hoặc ký sai nghĩa.

### 6.2. Chia Tập Signer-Disjoint (70% Train / 15% Val / 15% Test — Zero Leakage)

Tuyệt đối **KHÔNG** lặp lại lỗi chia theo `i % 4` (`server/kaggle_train.py#L964-L978`) hay chia bản augmentation giữa Train và Val (`train_log_bac.json`).

1. **Phân chia ở cấp độ `signer_id` (`signers.csv`)**:
   - Với **20 signers**:
     - **Train (`70%`)**: **14 signers** (gồm ~6 Bắc, 5 Nam, 3 Trung; có ít nhất 1 người thuận tay trái; ~4.200 clip VSL + 1.218 clip `background` = **5.418 clip gốc**).
     - **Validation (`15%`)**: **3 signers** (1 Bắc, 1 Nam, 1 Trung; hoàn toàn khác người ở Train; ~900 clip VSL + 261 clip `background` = **1.161 clip gốc**, **0 bản augmentation**).
     - **Test (`15%`)**: **3 signers** (1 Bắc, 1 Nam, 1 Trung; khóa kín chỉ đánh giá cuối cùng cho Release Gate 1; ~900 clip VSL + 261 clip `background` = **1.161 clip gốc**, **0 bản augmentation**).
   - *(Với 15 signers tối thiểu: **11 Train / 2 Val / 2 Test**, vẫn đảm bảo mỗi tập Val/Test có cả signer Bắc & Nam).*
2. **Kiểm chứng toán học bắt buộc trong code training (CI Assertion)**:
   ```python
   assert train_signers.isdisjoint(val_signers),  "LEAKAGE: signer overlap train/val!"
   assert train_signers.isdisjoint(test_signers), "LEAKAGE: signer overlap train/test!"
   assert val_signers.isdisjoint(test_signers),   "LEAKAGE: signer overlap val/test!"
   assert all(not s["is_augmented"] for s in val_samples + test_samples), "LEAKAGE: augmented sample in eval!"
   assert len({s["class_id"] for s in val_samples}) == 101, "Missing class in val!"
   assert len({s["class_id"] for s in test_samples}) == 101, "Missing class in test!"
   ```
3. **Online Augmentation chỉ chạy trên tập Train**: Áp dụng trực tiếp trên chuỗi raw `(T, 226)` trước bước chuẩn hóa (scale đồng nhất X/Y bỏ `_normalize_xy_to_01`, xoay 3D nhẹ ±12°, time-warp `[0.75, 1.35]`, random drop 1–3 frame tay, random crop biên ±10%, và mirror có swap đầy đủ cặp Pose + Hand cho các từ hợp lệ).

---

## 7. Lịch Thực Thi 2 Tuần (14 Ngày) Cho Solo Founder / Team Nhỏ (1–3 Người)

Lịch trình dưới đây thiết kế thực tế để **1 founder + 1 cộng tác viên/phiên dịch viên VSL** có thể hoàn tất trọn vẹn **20 signers (~7.740 clip sạch)** trong đúng 14 ngày với ngân sách gọn nhẹ:

| Giai đoạn | Ngày | Việc cần làm cụ thể | Đầu ra kiểm chứng (Deliverable) |
|---|---|---|---|
| **Chuẩn bị & Kiểm chuẩn** | **Ngày 1–2** | - Họp 2 giờ với 1 phiên dịch viên VSL (Bắc) + 1 phiên dịch viên (Nam) rà soát 100 từ trong `vocab_100.json`, quay **100 video mẫu tham chiếu** (1 clip chuẩn/từ làm prompt cho người ký xem lại nếu quên).<br>- Chuẩn bị app/tool thu thập đơn giản (hiện chữ lớn + video mẫu + đếm ngược 3-2-1 + tự đặt tên file chuẩn) và in 25 bản Informed Consent.<br>- Liên hệ tuyển 22 người ký qua Hội/CLB Người Điếc địa phương & nhóm sinh viên VSL (xếp lịch 2–3 người/ngày). | `vocab_100.json` đã chốt cùng phiên dịch viên; 100 clip prompt mẫu; lịch hẹn 20–22 signers. |
| **Pilot Test (Chạy thử)** | **Ngày 3** | - Quay thử trọn bộ **2 signers đầu tiên** (`S001` Bắc, `S002` Nam).<br>- Chạy toàn bộ pipeline: `CAL_HAND_TEST` -> MediaPipe Tasks `.task` -> `landmarks_v1_226` -> script QA 7 luật.<br>- Tinh chỉnh lại hướng dẫn khoảng cách/ánh sáng/tốc độ nếu tỷ lệ reject > 10%. | 774 clip đầu tiên qua QA > 92%; sửa xong toàn bộ lỗi quy trình trước khi quay đại trà. |
| **Thu thập đợt 1 (10 signers)** | **Ngày 4–8** | - Quay **2 signers / ngày** (sáng 1 người, chiều 1 người; mỗi người 2 phiên × 40 phút + nghỉ 15 phút).<br>- Bắt buộc xoay vòng thiết bị (iPhone + Android tầm trung) và bối cảnh (trong nhà sáng, trong nhà đèn vàng, hành lang/ngoài trời cho Take 3).<br>- Cuối mỗi ngày (20h): đồng bộ ổ cứng/cloud + chạy script QA -> báo quay bù ngay hôm sau nếu clip lỗi. | Hoàn tất `S001..S012` (**12 signers** = ~4.644 clip sạch; đã đạt 80% mức tối thiểu). |
| **Thu thập đợt 2 (8 signers)** | **Ngày 9–12** | - Quay tiếp **2 signers / ngày** (`S013..S020`), ưu tiên bổ sung đủ chỉ tiêu vùng Trung, người thuận tay trái, người lớn tuổi (40–58 tuổi), và bối cảnh ánh sáng khó (ngược sáng, quán cà phê đông người).<br>- Phiên dịch viên VSL thực hiện spot-check 15% clip hàng ngày. | Hoàn tất đủ **20 signers** (**7.740 clip sạch** gồm 6.000 VSL + 1.740 `background`). |
| **Quay bù, Chốt Split & Bàn Giao Training** | **Ngày 13–14** | - **Ngày 13**: Quay bù các clip bị QA reject hoặc các từ có tỷ lệ lỗi cao (đảm bảo **mọi từ trong 100 từ đều có ≥ 54 clip sạch** từ ≥ 18 signers).<br>- **Ngày 14**: Chạy trích xuất `landmarks_v1_226` toàn bộ dataset với phiên bản MediaPipe Tasks đã khóa SHA-256 -> tạo `signers.csv` & `splits/{train,val,test}_manifest.csv` -> chạy bộ assertion kiểm tra **Zero Leakage** -> đóng gói dataset lên kho lưu trữ huấn luyện (private HuggingFace / S3). | Dataset `vsl_mobile_v1` hoàn chỉnh, 0% leakage, sẵn sàng đưa vào huấn luyện mô hình Compact TCN-Transformer (`01-ai-vsl-architecture.md` mục 3.1.E) ngay Tuần 3! |

### Checklist nhanh trước khi bắt đầu training trên `vsl_mobile_v1`
- [ ] `server/data/vocab_100.json` và `data/vsl_mobile_v1/vocab_100.json` khớp SHA-256 100%.
- [ ] `extraction_meta.json` ghi rõ chính xác phiên bản & SHA-256 của `pose_landmarker_*.task` và `hand_landmarker.task` trùng khớp với gói Flutter `mobile/packages/mediapipe_vsl`.
- [ ] Tất cả 101 lớp (`0..99` + `100` `background`) đều hiện diện trong cả `train`, `val`, và `test`.
- [ ] Tập `val` và `test` chứa **0** người ký trùng với `train` và **0** clip augmented.
- [ ] Không có clip nào bị sai hướng mirror (đã kiểm chứng qua `CAL_HAND_TEST.mp4` trên từng thiết bị).
