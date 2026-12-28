# ViEvals — Hướng Dẫn UAT & Sử Dụng Phase 4.2: Trace Integration & Evidence Collection

> **Phạm vi:** Hướng dẫn kiểm thử nghiệm thu (UAT) cho **Phase 4.2 (`VIEVALS-P04.2`)** theo **OJT-Aligned MVP Roadmap v1.3**.
> **Chính sách an toàn:** 100% Mock / Offline (`$0` chi phí, **0 live cloud calls**, **LLM Judge TẮT**). Không kết nối Langfuse thật hay API công ty khi chưa có phê duyệt riêng.

---

## 1. Phase 4.2 giải quyết bài toán gì cho QA/QC?

Ở Phase 4.1, QA/QC đã chạy được dataset kiểm thử trên Mock Chatbot và xem **Đầu vào (Input)**, **Kỳ vọng (Expected)** và **Phản hồi thực tế (Actual Output)**.
Ở **Phase 4.2**, hệ thống bổ sung thêm lớp **Bằng chứng Trace (Observed Trace Evidence)** tách biệt hoàn toàn với **Kỳ vọng** và **Chấm điểm (Phase 5)**:

- **Độc lập Target Adapter (`R01–R02`):** Trace Connector (ví dụ *Langfuse Mock* hoặc *Generic JSON Mock*) tách riêng khỏi Target Chatbot. Các target không dùng Langfuse (như *IT Helpdesk JSON Target*) vẫn chạy bình thường.
- **Tương quan chặt theo phiên & lượt (`R03`):** Ghép trace theo `trace_id` → `request_correlation_id` → `(session_id, turn_index, attempt_no)`. **Tuyệt đối không suy diễn từ `user_id`**, tránh lẫn trace giữa 2 hội thoại khác nhau của cùng 1 người dùng qua `$RESET`.
- **Chọn trường không cần code (`R04–R05`):** QA chọn các trường cần theo dõi bằng checkbox (*Phản hồi quan sát*, *Card Items*, *Suggestions*, *Observed Trace Flow*, *Last Turn Tools*, *Turn Facts*, *Prompt Chars* — số ký tự prompt, **không phải tokens**), có thể thêm đường dẫn **JSONPath nâng cao** và chuyển đổi hai chiều **No-code ↔ JSON** không mất dữ liệu. Mỗi lần lưu tạo một phiên bản Profile mới bất biến (`v1`, `v2`, ...).
- **Lưu song song Raw + Normalized bất biến (`R07`, `R12`, `IA420-03`):** Mọi payload trace thô (kể cả JSON bị lỗi cú pháp do ký tự điều khiển, whitespace gốc hoặc bundle import có bản ghi bị loại) đều được bảo toàn nguyên vẹn byte-for-byte dưới dạng artifact có SHA-256 (không thể tắt bằng cờ cấu hình); các trường nhạy cảm (`api_key`, `authorization`, `password`, `token`, chuỗi `Bearer`/`sk-...`) luôn bị che dấu bắt buộc (`[REDACTED]`).
- **Lấy lại Trace không gọi lại Chatbot (`R08`, `AC06`, `IA420-04`):** Khi trace về trễ hoặc bị thiếu, QA có thể bấm **"Lấy lại Trace (không gọi lại bot)"** cho từng lượt hoặc toàn run. Trạng thái đếm lượt poll và cấu hình override được lưu bền vững trong PostgreSQL kèm epoch fencing nên sống sót qua worker restart/mất Redis mà không lặp vô hạn hay để job cũ ghi đè bằng chứng mới; thao tác **không replay chatbot**, idempotent và luôn giữ nguyên lịch sử bằng chứng cũ.
- **Nhập Trace Offline (`R10`):** Hỗ trợ dán/nhập file JSON hoặc JSONL trace từ bên ngoài, xem trước số dòng khớp/không khớp/mơ hồ/lỗi cú pháp trước khi lưu.

---

## 2. Quy Trình UAT Từng Bước Cho QA/QC (Tiếng Việt)

### Bước 1: Tạo Trace Connector & Cấu hình trích xuất (No-code)
1. Mở mục **Execution Runs** ở thanh bên trái.
2. Bấm nút **Cấu hình Trace** ở thanh công cụ phía trên.
3. Ở tab **1. Trace Connector**:
   - Nhập tên (VD: `Mock Langfuse Connector`), chọn loại **Langfuse Mock Connector ($0)** (hoặc **Generic JSON Mock** nếu kiểm thử target không dùng Langfuse).
   - Chọn chiến lược tương quan **Ưu tiên trace_id → session_id + lượt**, số lần thăm dò tối đa `3`.
   - Bấm **Tạo Trace Connector**.
4. Chuyển sang tab **2. Chọn trường trích xuất (No-code)**:
   - Bật/tắt các trường mặc định (`response_text`, `card_items`, `suggestions`, `observed_trace_flow`, `last_turn_tools`, `turn_facts`, `prompt_chars`).
   - *(Tùy chọn)* Nhập thêm trường tùy biến bằng JSONPath (VD: `combo_price` → `$.output.card_items[0].nested.price`) rồi bấm **Thêm trường**.
   - *(Tùy chọn)* Bấm **JSON nâng cao** để kiểm tra JSON cấu hình đồng bộ 2 chiều lossless.
   - Bấm **Lưu phiên bản Profile mới** (hệ thống tạo `v1`; lưu lần sau sẽ tự tăng lên `v2` mà không ảnh hưởng các run cũ).

### Bước 2: Tạo Run có gắn Trace Connector (hoặc không gắn Trace)
1. Bấm **Tạo lần chạy mới**, chọn **Dataset Version đã xuất bản** và **Mock Target**.
2. Mở mục **Tùy chọn nâng cao**:
   - Chọn **Trace Connector** và **Cấu hình trích xuất Trace** vừa tạo (hoặc để trống *"Không thu thập trace"* để xác minh target không có trace vẫn chạy bình thường — `AC07`).
3. Bấm **Kiểm tra trước khi chạy (Preflight)** → **Tạo & Bắt đầu chạy**.

### Bước 3: Kiểm tra Bằng chứng Trace trong Chi tiết lượt chạy
1. Mở tab chi tiết của Run vừa chạy. Kiểm tra nhãn tổng hợp trên thanh tiêu đề (VD: `Trace: 3/3 đã có · 0 thiếu`) và nhãn `Chưa chấm điểm · Judge tắt`.
2. Chọn một Test Case ở cột trái, xem từng lượt ở cột phải:
   - Mục **Bằng chứng Trace (Observed — tách biệt Kỳ vọng & Chấm điểm)** hiển thị trạng thái rõ ràng (*Đã thu thập trace* / *Thiếu một phần bằng chứng* / *Không tìm thấy trace* / *Lỗi thu thập trace*).
   - Các trường đã trích xuất hiển thị dạng thẻ dễ đọc; trường thiếu bắt buộc được gắn nhãn **Bằng chứng còn thiếu** (`missing_evidence_flags` chuẩn bị cho `L01` ở Phase 5).
   - Mở mục thu gọn **Chẩn đoán Trace nâng cao** để xem `trace_id`, `provenance`, `raw_trace_sha256`, `correlation_proof` (`user_id_inference_used: false`), số trường đã che dấu (`redacted`), link tải raw trace, và danh sách **Lịch sử bằng chứng bất biến**.

### Bước 4: Lấy lại Trace (Re-fetch) & Nhập Trace JSON Offline
1. Bấm **Lấy lại Trace (không gọi lại bot)** trên một lượt hoặc **Lấy lại Trace thiếu** trên thanh tiêu đề Run. Xác minh số lần gọi chatbot (`attempt_count`) không thay đổi và lịch sử bằng chứng cũ vẫn được bảo toàn.
2. Bấm **Nhập Trace JSON** trên thanh tiêu đề Run, dán JSON/JSONL trace hợp lệ có `sessionId` và `turn_index` khớp với lượt cần bổ sung → bấm **Xem trước đối chiếu** → bấm **Xác nhận nhập Trace**.

---

## 3. Giới Hạn Hiện Tại & Điều Chưa Làm Ở Phase 4.2 (Known Limitations)

- **Chưa gọi Langfuse/Cloud thật (`$0` policy):** Cờ `allow_live_calls=True` bị khóa cứng (`LIVE_TRACE_LOCKED_P42`) cho đến khi có phê duyệt ngân sách/quyền truy cập riêng (`DR-04`, `FIN25`).
- **Chưa chấm điểm PASS/FAIL hay bật LLM Judge:** Phase 4.2 chỉ thu thập và chuẩn hóa bằng chứng; chấm điểm deterministic & optional LLM Judge thuộc **Phase 5**.
- **Nợ kỹ thuật giữ nguyên từ các phase trước:** Phase 2 provider OCC atomicity (`update_provider`/`rotate_provider_key_encryption`) và Phase 4.1 deferred *advanced autonomous durable fixture recovery* giữ nguyên phạm vi đã ghi nhận.
