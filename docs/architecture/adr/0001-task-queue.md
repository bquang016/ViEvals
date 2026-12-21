# ADR-0001: Lựa Chọn Task Queue Framework Cho Background Workers (Celery vs Dramatiq vs ARQ)

- **Trạng thái:** Proposed — **Pending User Approval (`DR-02`)**
- **Tham chiếu quyết định:** `AR10`, `AR11`, `AR12`, `AR13`, `AR14`, `EX01–EX08`, `FIN12–13`, `RES07`
- **Lưu ý Phase 0:** Chỉ phân tích kiến trúc từ tài liệu chính thức, **chưa cài đặt package**.

---

## 1. Bối Cảnh & Yêu Cầu Kỹ Thuật

ViEvals cần một hệ thống hàng đợi tác vụ nền dựa trên **Redis** (`AR10`) với **PostgreSQL là source of truth cho run state** (`AR10`, `AR13`), đáp ứng đặc thù:
1. **I/O-bound cao:** Phần lớn thời gian worker chờ HTTPX async gọi Target AI (REST/Langflow) và LLM-as-a-Judge (`AR14`), mục tiêu 100–1.000 case/run (`P09`, `FIN12`).
2. **Hai hàng đợi tách biệt:** `execution_jobs` và `evaluation_jobs` dùng chung Python core (`AR12`).
3. **Độ tin cậy khi crash & Side-effect safety (`AR13`, `EX05`, `RES07`):** Không làm mất committed result (`FIN13`), không tự ý replay mù các thao tác có side-effect chưa rõ trạng thái.
4. **Hỗ trợ Pause / Resume / Cancel và kiểm soát concurrency mượt mà** trên Windows (dev native) lẫn Linux/Docker (`DEV01`).

---

## 2. So Sánh 3 Phương Án Từ Tài Liệu Chính Thức

| Tiêu chí | **Celery** | **Dramatiq** | **ARQ** |
| :--- | :--- | :--- | :--- |
| **Mô hình thực thi** | Process-based (prefork) là chủ đạo; sync-first. | Thread-based + middleware; sync-first (hỗ trợ bridge async). | **Native `asyncio`** 100%, chạy nhiều coroutine trên event loop không fork. |
| **Hỗ trợ `HTTPX async` & FastAPI (`AR04`, `AR14`)** | Kém tự nhiên — phải bọc `asyncio.run()` hoặc event loop riêng trong từng task, dễ phát sinh rò rỉ connection pool. | Trung bình — chạy qua thread pool hoặc cầu nối async; hợp lý nhưng không tối ưu bằng native async cho hàng trăm HTTP connections đồng thời. | **Xuất sắc** — chia sẻ trực tiếp `httpx.AsyncClient` connection pool và async SQLAlchemy trong `ctx` khởi tạo một lần của worker. |
| **Broker hỗ trợ** | RabbitMQ (tốt nhất), Redis, SQS. | RabbitMQ, Redis (đều first-class). | Chỉ hỗ trợ **Redis** (phù hợp trực tiếp `AR10`). |
| **Mặc định Crash Safety / Ack** | Mặc định `acks_late=False` (at-most-once — mất message nếu crash). Bật `acks_late=True` trên Redis phải tinh chỉnh kỹ `visibility_timeout` tránh redelivery trùng lặp. | **At-least-once mặc định** — chỉ ack sau khi task hoàn tất; crash tự động redeliver. | **Pessimistic execution** — job giữ nguyên trên Redis cho tới khi xong/lỗi; crash thì worker mới nhận lại. |
| **Cơ chế Retry** | Declarative (`autoretry_for`, `retry_backoff`) hoặc `self.retry()`. | Declarative qua `Retries` middleware (`max_retries`, exponential backoff, `retry_when`). | Imperative trong code (`raise Retry(defer=...)`), kiểm soát chính xác từng lỗi & điều kiện side-effect (`EX05`). |
| **Tương thích Windows dev (`DEV01`)** | Prefork không hỗ trợ chính thức trên Windows (phải dùng `--pool=solo` hoặc threads). | Chạy tốt trên Windows nhờ thread-based workers. | **Chạy tốt trên Windows & Linux** nhờ thuần `asyncio`, không phụ thuộc `fork()`. |
| **Độ phức tạp vận hành & Bảo trì** | Nặng nhất; hệ sinh thái lớn nhưng cấu hình Redis edge-cases phức tạp cho quy mô MVP. | Gọn, sạch, ổn định; cộng đồng vừa phải, phù hợp tải sync/CPU nhẹ. | Rất gọn nhẹ, cùng hệ sinh thái Pydantic (`python-arq/arq`), duy trì ổn định (periodic maintenance). |

---

## 3. Phân Tích Tradeoffs Với Yêu Cầu ViEvals

### Tại sao **không ưu tiên Celery** cho MVP?
- ViEvals đã chốt **PostgreSQL là source of truth cho run state & lease** (`AR10`, `AR13`) và dùng **HTTPX async** (`AR14`). Celery mang theo rất nhiều phức tạp không cần thiết (result backend, prefork trên Windows, bài toán `visibility_timeout` trên Redis khi bật `acks_late=True`), trong khi lại không tương thích tự nhiên với `asyncio`.

### So sánh trực tiếp **ARQ vs Dramatiq**
- **ARQ** vượt trội rõ rệt về **hiệu năng I/O concurrency** (100–1.000 case gọi HTTP/LLM song song bằng một `httpx.AsyncClient` pool duy nhất, tốn rất ít RAM) và khả năng **kiểm soát retry tường minh theo luật side-effect (`EX05`, `RES07`)** bằng `raise Retry(defer=...)` kết hợp kiểm tra bảng `turn_executions` trên PostgreSQL.
- **Rủi ro của ARQ:**
  1. Tốc độ ra tính năng mới của `python-arq` chậm hơn (chế độ ổn định/bảo trì định kỳ).
  2. Chỉ hỗ trợ Redis (nếu sau này muốn chuyển RabbitMQ sẽ phải đổi adapter queue).
  3. Ít tính năng orchestration sẵn (như canvas/chains của Celery), nhưng ViEvals **đã thiết kế orchestration state machine trên PostgreSQL** nên đây không phải điểm yếu.
- **Dramatiq** là phương án dự phòng rất vững chắc nếu nhóm muốn ưu tiên mô hình thread-based đơn giản, có middleware `Retries`/`TimeLimit` sẵn và muốn giữ tùy chọn chuyển sang RabbitMQ ở Phase 9.

---

## 4. Khuyến Nghị (Pending Approval)

- **Khuyến nghị chính:** Chọn **ARQ** cho MVP (Phase 1–7) với một lớp mỏng `JobQueueAdapter` trong `backend/core/` để cô lập framework queue khỏi domain logic.
- **Lý do cốt lõi:** Tương thích 100% với FastAPI + `HTTPX async` + async SQLAlchemy, chạy mượt trên cả Windows native dev lẫn Docker Linux, pessimistic execution phù hợp mô hình durable PostgreSQL checkpoint/lease (`AR13`), và tiêu thụ tài nguyên thấp nhất khi chạy mock 1.000 case (`FIN12`).
- **Phương án thay thế nếu người dùng ưu tiên sync/thread hoặc RabbitMQ về sau:** **Dramatiq**.
- **Quyết định cần người dùng chốt (`DR-02`):** Phê duyệt **ARQ** hay **Dramatiq** trước khi mở Phase 1.
