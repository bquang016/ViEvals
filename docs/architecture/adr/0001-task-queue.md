# ADR-0001: Lựa Chọn Task Queue Framework Cho Background Workers (Celery vs Dramatiq vs ARQ)

- **Trạng thái:** **Accepted (`DR-02` — Đã chốt ở Phase 0.1: Dramatiq + Redis)**
- **Tham chiếu quyết định:** `AR10`, `AR11`, `AR12`, `AR13`, `AR14`, `EX01–EX08`, `FIN12–13`, `RES07`, `R02`, `R03`
- **Lưu ý Phase 0 / 0.1:** Tài liệu phân tích kiến trúc từ tài liệu chính thức, **chưa cài đặt package** và **chưa chạy benchmark thực tế**. Mọi thông số hiệu năng sẽ chỉ được công bố sau khi chạy mock stress test 100 & 1.000 case ở Phase 4 (`FIN12`).

---

## 1. Bối Cảnh & Yêu Cầu Kỹ Thuật

ViEvals cần một hệ thống hàng đợi tác vụ nền dựa trên **Redis** (`AR10`) với **PostgreSQL là source of truth cho run state, lease, fencing token và transactional outbox** (`AR10`, `AR13`, `R02`), đáp ứng các yêu cầu:
1. **Hai hàng đợi tách biệt:** `execution_jobs` và `evaluation_jobs` dùng chung Python core (`AR12`).
2. **Độ tin cậy khi crash & Side-effect safety (`AR13`, `EX05`, `RES07`, `R02`, `R03`):** Không làm mất committed result (`FIN13`), không tự ý replay mù các thao tác có business side-effect hoặc timeout chưa rõ kết quả.
3. **App-owned retry & state machine:** Quyết định retry, backoff, `UNCERTAIN`, `BLOCKED`, `PAUSE`/`CANCEL` phải do **tầng ứng dụng + PostgreSQL** kiểm soát, không phó mặc cho auto-retry mù của broker/middleware.
4. **Tương thích tốt cả Windows dev native lẫn Linux/Docker (`DEV01`)** và giữ khả năng mở rộng broker về sau.

---

## 2. So Sánh 3 Phương Án Từ Tài Liệu Chính Thức

| Tiêu chí | **Celery** | **Dramatiq** *(Đã chọn)* | **ARQ** |
| :--- | :--- | :--- | :--- |
| **Mô hình thực thi** | Process-based (prefork) chủ đạo; sync-first. | Thread-based + kiến trúc middleware gọn; sync-first (hỗ trợ chạy async qua event loop/bridge được kiểm soát). | Native `asyncio` trên single event loop. |
| **Broker hỗ trợ** | RabbitMQ (tốt nhất), Redis, SQS. | **Redis và RabbitMQ** (đều first-class). | Chỉ hỗ trợ Redis. |
| **Mặc định Crash Safety / Ack** | Mặc định `acks_late=False` (at-most-once). Bật `acks_late=True` với Redis cần tinh chỉnh kỹ `visibility_timeout`. | **At-least-once mặc định** — chỉ ack sau khi actor hoàn tất; không ack sớm trước khi chạy. | Pessimistic execution (giữ job tới khi xong/lỗi). |
| **Cơ chế Middleware & Retry** | Cấu hình nặng; nhiều edge-cases trên Redis. | Kiến trúc middleware rõ ràng; **có thể tắt hoặc giới hạn `Retries` middleware mặc định** để nhường quyền kiểm soát retry/side-effect cho app layer (`R02`, `R03`). | Imperative (`raise Retry(defer=...)`), phụ thuộc chặt vào hệ sinh thái nhỏ hơn. |
| **Tương thích Windows dev (`DEV01`)** | Prefork không hỗ trợ chính thức trên Windows. | Chạy được trên Windows nhờ mô hình thread-based. | Chạy được trên Windows nhờ `asyncio`. |
| **Độ chín & Rủi ro dài hạn** | Hệ sinh thái lớn nhưng phức tạp vận hành không cần thiết cho MVP. | Ổn định, kiến trúc tối giản, dễ cô lập sau `JobQueueAdapter`, có đường nâng cấp RabbitMQ nếu cần ở tương lai. | Tốc độ phát triển tính năng chậm (maintenance mode), khóa chặt vào Redis. |

---

## 3. Quyết Định Đã Chốt (`DR-02`)

**Chọn: Dramatiq + Redis** làm Task Queue Framework cho nền tảng Background Workers của ViEvals.

### Nguyên tắc kiến trúc bắt buộc khi tích hợp Dramatiq (`R02`, `R03`)
1. **App-Owned Retry Policy:** Không dùng auto-retry mù của Dramatiq `Retries` middleware cho các actor gọi Target AI có khả năng phát sinh business side-effect hoặc timeout chưa rõ kết quả. Actor bắt lỗi tại tầng ứng dụng, đối chiếu trạng thái trong PostgreSQL + `has_side_effects` + `supports_idempotency_key` + `request_fingerprint` rồi mới chủ động lên lịch retry an toàn hoặc chuyển `UNCERTAIN`/`ERROR`.
2. **PostgreSQL là Source of Truth + Transactional Outbox (`R02`):** Redis/Dramatiq chỉ là lớp vận chuyển tín hiệu thực thi. Mọi job dispatch đều đi qua cơ chế Transactional Outbox hoặc DB-to-Redis Reconciliation; worker nhận job phải lấy **atomic lease + fencing token (`lease_epoch`)** từ PostgreSQL và bỏ qua ngay nếu bản ghi đã ở trạng thái terminal (`COMPLETED`/`ERROR`/`CANCELLED`/`BLOCKED`).
3. **Cô lập qua `JobQueueAdapter`:** `backend/core/` không phụ thuộc trực tiếp vào decorator của Dramatiq; lớp `worker/` bọc actor mỏng gọi vào `core/`.

---

## 4. Điểm Cần Xác Minh Thực Nghiệm Khi Triển Khai (Phase 1 & Phase 4)

Các hạng mục kỹ thuật sau **chưa được giả định mặc định** mà phải kiểm chứng bằng integration test khi vào code:
1. **Tích hợp `HTTPX async` (`AR14`) trong Dramatiq thread worker:** Xác minh chiến lược cầu nối async (ví dụ `asyncio` worker loop dùng chung per-process hoặc per-thread pool với `httpx.AsyncClient` lifecycle đóng/mở sạch, không rò rỉ connection pool hay event loop closed error).
2. **Cấu hình Dramatiq Middlewares:** Xác minh tập middleware chính xác (tắt/giới hạn `Retries` mặc định để app-owned retry nắm quyền, kiểm soát `TimeLimit`, `ShutdownNotifications`, và Redis broker `heartbeat`/dead-message behavior khi worker hard-kill).
3. **Đo tải thực tế (không suy đoán ở Phase 0):** Chạy mock stress test **100 case** và **1.000 case** ở Phase 4 (`FIN12`, `FIN13`) để đo throughput, độ ổn định thread/connection pool và xác minh không mất committed result.
