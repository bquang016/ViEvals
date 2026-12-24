# ViEvals Phase 4.1 — Hướng Dẫn Demo & UAT Sản Phẩm (Mock Execution MVP)

> **Phạm vi hiện tại (Phase 4.1 — Mock/Offline Only):**
> - Thực thi **100% Mock / Offline** (`$0`, 0 cuộc gọi ra API thật / cloud thật, **LLM Judge đang TẮT**).
> - Chưa có tự động chấm điểm Pass/Fail (thuộc Phase 5) và chưa có Trace Collector Langfuse (thuộc Phase 4.2).
> - Mục tiêu của bản demo này là giúp đội QA/QC tự trải nghiệm trọn vẹn luồng **import Excel -> cấu hình mock chatbot -> chạy 100 cases có nested metadata, multi-turn & `$RESET` -> theo dõi tiến độ -> pause/resume/cancel -> xem phản hồi thực tế và kiểm tra 0 thiếu / 0 trùng kết quả**.

---

## 1. QA/QC Có Thể Làm Gì Trong Phase 4.1?

1. **Import kịch bản từ Excel (`.xlsx`) không cần viết code:** Chọn đúng sheet, ánh xạ cột, nhập nested metadata (ví dụ thông tin khách hàng, địa chỉ, thiết bị), phân tách hội thoại bằng `$RESET` hoặc nối tiếp nhiều lượt (multi-turn), và publish thành Dataset Version bất biến.
2. **Tạo Mock Target (chatbot giả lập cục bộ):** Chọn cấu hình `REST` hoặc `Langflow`, chế độ `mock` (`$0`), không cần API key hay dữ liệu thật.
3. **Chạy Execution Run quy mô 100–1.000 cases:**
   - Kiểm tra trước bằng **Preflight (0 network)** để biết chính xác số case mở rộng, số turn, giới hạn request tối đa và phát hiện lỗi mapping trước khi chạy.
   - Theo dõi tiến độ real-time qua **Durable SSE** (tự động chuyển sang polling catch-up nếu mất kết nối mà không mất sự kiện).
   - Điều khiển linh hoạt: **Pause**, **Resume**, **Cancel**, và **Rerun** (tạo nhánh con mới, giữ nguyên run cũ).
4. **Kiểm tra bằng chứng từng lượt (Turn & Attempt History):** Xem nội dung phản hồi thực tế, trạng thái `parse_status`, `session_id` (xác minh `$RESET` tách session độc lập), `evidence_provenance` (`raw_wire` / `synthetic` / `unavailable`), và tải dữ liệu phản hồi offline.

---

## 2. Giới Hạn Đã Biết (Known Limits — MVP Phase 4.1)

- **Chưa có tự động chấm Pass/Fail:** Cột trạng thái trên màn hình Runs thể hiện trạng thái *thực thi* (`completed`, `error`, `blocked`, `uncertain`, `cancelled`), **không phải** điểm đánh giá chất lượng câu trả lời (Phase 5).
- **Live target bị khóa:** Chọn `run_mode = live` sẽ bị chặn ở Preflight (`LIVE_EXECUTION_LOCKED_P41`).
- **Fixture nâng cao là nợ kỹ thuật đã ghi nhận (M03):** Các fixture cơ bản không có side-effect nguy hiểm được hỗ trợ tự động. Các fixture yêu cầu *khôi phục tự trị nâng cao* hoặc có side-effect bên ngoài không chắc chắn sẽ bị chặn ở Preflight (`MANUAL_FIXTURE_ACK_REQUIRED`) và yêu cầu QA thực hiện thủ công + tick xác nhận `Manual Fixture Acknowledged`. Nếu vượt cap request, hook sẽ ghi rõ `setup_skipped`/`teardown_skipped` chứ không âm thầm bỏ qua.

---

## 3. Hướng Dẫn Thực Hành Từng Bước (Demo / UAT)

### Bước 1: Khởi động hệ thống cục bộ
Đảm bảo PostgreSQL 16, Redis 7, Backend FastAPI, Worker (`python -m vieval_worker.main`) và Frontend Vite đang chạy cục bộ, sau đó mở trình duyệt tại `http://127.0.0.1:5178` và đăng nhập bằng tài khoản cục bộ.

### Bước 2: Tạo Project & Mock Chatbot Target
1. Vào **Projects** -> tạo mới một Project (ví dụ `Demo QA Phase 4.1`).
2. Vào **Targets** -> bấm **New Target**:
   - Name: `Mock Chatbot Generic`
   - Adapter Type: `REST` (hoặc `Langflow`)
   - Environment: `test`
   - Endpoint URL: `http://127.0.0.1:19999/chat` (chạy mock cục bộ, không gọi mạng ngoài).
3. Lưu để tạo **Target Version v1**.

### Bước 3: Import Excel mẫu có Nested Metadata, Multi-turn & `$RESET`
1. Vào **Datasets** -> tạo mới Dataset (ví dụ `QA 100 Cases Multi-Turn`).
2. Mở tab **Import / Workbook Prep (P4.0)**:
   - Tải lên file `.xlsx` mẫu có tối thiểu 100 cases (hoặc tạo nhanh các case nhiều lượt với cột metadata lồng nhau như `{"customer": {"tier": "gold", "geo": {"city": "Hanoi"}}}` và dòng chứa `$RESET` ở lượt muốn mở phiên mới).
   - Chọn đúng **Sheet**, kiểm tra bản **Preview** để chắc chắn:
     - Các dòng có `$RESET` tạo hội thoại/phiên mới độc lập (ngay cả khi cùng `user_id`).
     - Các dòng liền kề không có `$RESET` nối tiếp cùng hội thoại (`Turn 1 -> Turn 2`).
     - Nested metadata được giữ nguyên cấu trúc.
   - Bấm **Commit Import**, sau đó bấm **Publish Dataset Version** để đóng băng phiên bản v1 bất biến.

### Bước 4: Chạy Run 100 Cases & Quan Sát Tiến Độ
1. Vào **Runs** -> bấm **New Run**.
2. Trên form **No-code**:
   - Chọn **Dataset Version** vừa publish.
   - Chọn **Target Version** (`Mock Chatbot Generic v1`).
   - Chọn **Run Mode**: `mock`.
   - Cấu hình `Concurrency Limit = 5`, `Max Safe Retries = 2`, `Repeats = 1`.
3. Bấm **Run Preflight**: kiểm tra `Can Create = true`, `Zero Network Verified = true`, số `Expanded Cases = 100` và `Estimated Max Requests`.
4. Bấm **Create & Start Run**:
   - Chọn dòng Run vừa tạo để mở panel chi tiết.
   - Quan sát thanh tiến độ và mục **Durable Run Event Stream** cập nhật liên tục theo `run_event_seq` (`#1`, `#2`, ... tới `run_finished`).

### Bước 5: Thử Nghiệm Pause / Resume & Cancel (Trên Run Phù Hợp)
1. **Thử Pause -> Resume:** Tạo một Run 100 cases (hoặc có độ trễ mock), bấm **Pause** khi đang `running`. Xác nhận trạng thái chuyển `paused`, không có turn mới nào được nhận thêm. Sau đó bấm **Resume** -> Run tiếp tục chạy từ checkpoint đến khi `completed` với đủ 100/100 cases.
2. **Thử Cancel:** Tạo một Run khác, bấm **Cancel** khi đang chạy. Xác nhận trạng thái chuyển `cancelled`, các turn đã hoàn tất trước đó vẫn được giữ nguyên kết quả, các turn đang chờ chuyển `cancelled`, và `completed_turns + cancelled_turns == total_turns` (không còn turn bị kẹt ở trạng thái `running`/`queued`/`retry_wait`).

### Bước 6: Kiểm Tra Phản Hồi Thực Tế & Xác Minh 0 Thiếu / 0 Trùng
1. Mở Run 100 cases đã `completed`, kiểm tra bảng tóm tắt:
   - `Completed Cases == Total Cases` (`100 / 100`)
   - `Completed Turns == Total Turns`
   - `Error / Blocked / Uncertain / Cancelled == 0`
2. Bấm vào một case **multi-turn**:
   - Xác minh Turn 1 có `prior_turns=0`, Turn 2 (không có `$RESET`) có cùng `session_id` và `prior_turns=1`.
   - Với case có `$RESET` ở Turn 2: xác minh Turn 2 có `session_id` **khác** Turn 1 và `prior_turns=0`, Turn 3 (không `$RESET`) giữ cùng `session_id` với Turn 2 và `prior_turns=1`.
   - Kiểm tra mục **Response Preview** và **Attempt History** (chỉ 1 attempt thành công duy nhất cho mỗi turn bình thường, 0 trùng lặp).
3. Kiểm tra `Durable Run Event Stream`: mọi sự kiện tăng dần liên tục từ `#1` đến `last_event_seq` (`run_finished`), tải lại trang (F5) vẫn khôi phục đủ trạng thái từ PostgreSQL.
