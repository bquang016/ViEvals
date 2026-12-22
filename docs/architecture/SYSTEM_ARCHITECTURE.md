# ViEvals — System Architecture

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `AR01–AR22`, `EX01–EX15`, `EV01–EV15`, `SEC01–SEC09`, `DEV01–DEV03`, `RES01–RES12`.

---

## 1. Phong Cách Kiến Trúc & Cấu Trúc Monorepo (`AR01`, `AR02`, `AR03`)

ViEvals áp dụng kiến trúc **Modular Monolith + Background Workers** (`AR01`), tổ chức trong một **Monorepo** (`AR02`):

```text
ViEvals/
├── core/              # Python Core độc lập hoàn toàn với FastAPI/Starlette (vieval-core, AR03)
├── backend/           # FastAPI HTTP/SSE API layer + Auth + OpenAPI + Alembic (AR04, AR15–16)
├── worker/            # Background Worker processes (Execution & Evaluation queues) (AR10–13)
├── frontend/          # React + TypeScript + Vite + TailwindCSS (AR05–07, AR17)
├── infrastructure/    # Docker Compose (PostgreSQL, Redis, services) (DEV01–02)
├── scripts/           # OpenAPI schema export & fail-fast manual quality gates (DEV07)
└── docs/              # PRD, SRS, Architecture, ERD, API Contract, ADRs, Evaluation (DEV08, FIN18)
```

### Nguyên tắc ranh giới cứng (`AR03`)
- **`core/` (Python Core Package)** chứa toàn bộ domain models, target adapters, provider adapters, execution orchestrator logic, deterministic & LLM evaluators, metrics calculator, và storage abstraction.
- `core/` **KHÔNG ĐƯỢC** import `fastapi`, `starlette`, hay bất kỳ HTTP server framework nào. Nhờ đó `core/` có thể chạy trực tiếp từ **CLI**, **pytest**, **Jupyter/script nội bộ**, **FastAPI backend**, và **Background Workers**.

---

## 2. Sơ Đồ Kiến Trúc Tổng Thể

```mermaid
flowchart TB
    subgraph Client["Desktop Browser (UX20)"]
        FE["React + TS + Vite + Tailwind\nTanStack Query + Zustand (AR05–06)"]
    end

    subgraph API["FastAPI Backend (AR04, AR15–16)"]
        REST["REST /api/v1 + OpenAPI"]
        SSE["SSE Event Streamer\n(Reconnect + DB Sync)"]
        AUTH["Local Auth & Ownership Guard\n(SEC01–02)"]
    end

    subgraph Core["Python Core — Framework-Agnostic (AR03)"]
        DOM["Domain Services & Snapshots"]
        TAD["Target Adapters\n(REST / Langflow via HTTPX Async)"]
        PAD["Provider Adapters\n(Multi-provider / OpenAI-compatible)"]
        EVAL["Hybrid Evaluator Engine\n(Deterministic + Optional Judge)"]
        MET["Metrics & Calibration Engine"]
        STO["Storage Abstraction\n(Filesystem -> S3 later)"]
    end

    subgraph Workers["Background Workers (AR10–13)"]
        EXW["Execution Worker\n(Queue: execution_jobs)"]
        EVW["Evaluation Worker\n(Queue: evaluation_jobs)"]
    end

    subgraph Data["Persistence & Queue (AR08–10, AR20)"]
        PG[("PostgreSQL\n(Single Source of Truth)")]
        RD[("Redis\n(Task Queue + Pub/Sub SSE)")]
        FS[("Artifact Storage\n(Raw Responses, Traces, Exports)")]
    end

    FE -- "REST JSON (Generated TS Client)" --> REST
    FE -- "SSE (Last-Event-ID)" --> SSE
    REST --> AUTH --> DOM
    SSE --> RD
    SSE --> PG

    DOM --> PG
    DOM --> RD
    DOM --> STO --> FS

    RD --> EXW
    RD --> EVW
    EXW --> TAD
    EXW --> PG
    EXW --> STO
    EVW --> EVAL
    EVAL --> PAD
    EVW --> PG
    EVW --> STO
```

---

## 3. Ranh Giới Module & Trách Nhiệm

### 3.1. Frontend (`AR05–AR07`, `AR17`)
- **Stack:** React + TypeScript + Vite + TailwindCSS.
- **State:** TanStack Query quản lý server state (caching, invalidation); Zustand quản lý UI/workspace client state (tabs, theme, filter tạm thời).
- **API Client:** Sinh tự động TypeScript types & client từ OpenAPI spec của Backend kèm auth & error wrapper chuẩn hóa (`AR17`).
- **Component Library:** Đánh dấu Pending (`DR-05`), chốt riêng với Antigravity tham khảo Mobbin (`AR07`, `FIN19`).

### 3.2. Backend API (`AR04`, `AR15–AR16`, `DR-03A`, `R09`)
- Expose REST `/api/v1` với OpenAPI 3.1 contract và error schema thống nhất (`AR16`).
- Xác thực Local Account bằng **HttpOnly Session Cookie + Argon2id + CSRF protection** (`DR-03A`, `SEC01`), kiểm soát project ownership (`SEC02`, `RES04`), giải mã/mã hóa secret chỉ tại tầng backend (`DR-03B`, `SEC03`, `RES05`).
- **SSE Durable Sequence / Watermark Pattern (`AR15`, `R09`):**
  - Mọi chuyển trạng thái Run/Case/Turn đều ghi bền vững vào bảng **`run_events`** trong PostgreSQL với số thứ tự tăng đơn điệu (`event_seq`) trong cùng transaction cập nhật trạng thái.
  - Redis Pub/Sub **chỉ đóng vai trò tín hiệu đánh thức (wake-up notification signal)** để giảm polling DB; không bao giờ là nguồn dữ liệu duy nhất.
  - Khi SSE client kết nối hoặc reconnect (gửi `Last-Event-ID` kèm `HttpOnly` session cookie để xác thực & kiểm tra project ownership):
    1. Backend đọc **snapshot watermark** hiện tại + replay toàn bộ `run_events` có `event_seq > Last-Event-ID` từ PostgreSQL.
    2. Sau đó subscribe tín hiệu Redis và đọc tiếp từ PostgreSQL theo `last_sent_seq` → loại bỏ hoàn toàn nguy cơ mất trạng thái do race condition giữa snapshot và stream.

### 3.3. Tách Hai Queue & Worker (`AR10–AR13`, `DR-02`, `R02`)
- **Framework đã chốt (`DR-02`):** **Dramatiq + Redis** (chi tiết tại [0001-task-queue.md](./adr/0001-task-queue.md)).
- **`execution_jobs` queue:** Xử lý gọi Target AI (HTTPX async với lifecycle quản lý chặt trong worker, connection pooling, timeout/retry policy do ứng dụng kiểm soát — `AR14`, `DR-02`). Chạy song song giữa các hội thoại và tuần tự từng turn trong một hội thoại (`EX01`).
- **`evaluation_jobs` queue:** Xử lý chấm deterministic và (nếu bật) LLM-as-a-Judge. Hoàn toàn tách biệt để lỗi/chậm của Judge không làm tắc hay mất dữ liệu response đã thu được (`EV11`, `AR12`).
- **Triển khai MVP:** Có thể chạy chung một container/deployment unit ở MVP nhưng bắt buộc tách logic queue & concurrency pool (`AR12`).
- **Docker Networking (`R06`):** Trong Docker Compose, service bên trong container bind `0.0.0.0:<PORT>` để container port-mapping hoạt động, nhưng **host publish bắt buộc ràng buộc `127.0.0.1:<PORT>:<PORT>`** ở chế độ local-first để không expose ra LAN/WAN mặc định.

---

## 4. Capability-Based Interfaces (`P02`, `P08`, `EV02`, `MET01`, `RES01`, `R03`)

### 4.1. Target Adapter Interface
Mỗi adapter (MVP: `RestTargetAdapter`, `LangflowTargetAdapter`) khai báo `AdapterCapabilities`:
- `supports_multi_turn: bool`
- `supports_session_reset: bool`
- `supports_session_continuity_check: bool` *(kiểm tra `session_id` trả về/xác nhận phiên liên tục — `R03`)*
- `supports_fixture_hooks: bool`
- `exposes_tool_trace: bool`
- `exposes_retrieval_context: bool`
- `exposes_workflow_steps: bool`
- `supports_idempotency_key: bool`
- `has_business_side_effects: bool` *(tách rõ khỏi `has_conversation_state` — `R03`)*
- `has_conversation_state: bool`

### 4.2. Provider Adapter Interface (`AR18`)
Chuẩn hóa giao tiếp tới các LLM provider (OpenAI, Anthropic, Gemini, OpenAI-compatible local/internal endpoints):
- `health_check(mode: connect_only | model_list | minimal_probe) -> HealthCheckResult`
- `complete_structured(system_prompt, untrusted_payload, json_schema, timeout) -> JudgeRawOutput`
- `estimate_cost(model, input_tokens, output_tokens) -> Decimal | None` (`None` → hiển thị `Unknown`, không bao giờ trả `0` khi thiếu bảng giá — `FIN08`).

### 4.3. Evaluator Plugin Interface (`EV02`, `AR19`, `SEC07`, `R01`)
- Mọi built-in và custom evaluator đều implement chung `BaseEvaluator`:
  - `evaluator_id`, `version`, `kind` (`deterministic` | `llm_judge`), `required_capabilities`, `required_evidence`.
  - `evaluate(context: EvaluationContext) -> CriterionResult`
- Phân biệt rõ: không đáp ứng `required_capabilities`/scope → trả **`N/A`**; đáp ứng scope nhưng thiếu `required_evidence` hoặc Judge tắt → trả **`NOT_EVALUATED`** kèm `reason_code`, tuyệt đối không trả `PASS` (`EV07`, `R01`).
- Chỉ nạp plugin từ trusted Python modules do developer cài đặt; cấm `eval`/`exec` từ dữ liệu nhập (`SEC07`).

---

## 5. Durable Queue, Transactional Outbox, Atomic Lease & Fencing Token (`AR13`, `EX08`, `RES07`, `R02`, `R03`)

1. **PostgreSQL là Source of Truth + Transactional Outbox / Reconciliation (`AR10`, `R02`):**
   - Khi tạo `Run`, lên lịch `TurnExecution` tiếp theo, hoặc kích hoạt `EvaluationRun`, backend/worker ghi bản ghi vào bảng **`outbox_events`** trong **cùng PostgreSQL transaction** với thay đổi trạng thái.
   - **Outbox Relay / Reconciliation Sweeper** đọc `outbox_events` chưa phát (`published_at IS NULL`) và đẩy message sang Dramatiq/Redis; đồng thời định kỳ đối soát các `PENDING`/`RETRY_WAIT` records quá hạn chưa có message để đảm bảo không bao giờ mất job nếu Redis gián đoạn ngay sau khi PG commit.
2. **Atomic Lease & Fencing Token (`lease_epoch`) (`R02`):**
   - Worker nhận job từ Redis **phải kiểm tra trạng thái DB trước**: nếu `turn_executions.status` đã ở trạng thái terminal (`COMPLETED`, `ERROR`, `CANCELLED`, `BLOCKED`), bỏ qua ngay (duplicate message safety).
   - Worker chiếm quyền chạy bằng câu lệnh **atomic `UPDATE`**:
     `UPDATE turn_executions SET status='RUNNING', lease_owner=:w, lease_expires_at=NOW()+:ttl, lease_epoch=lease_epoch+1 WHERE id=:id AND status IN ('PENDING','RETRY_WAIT') RETURNING lease_epoch;`
   - Mọi thao tác ghi kết quả cuối (`COMPLETED`/`ERROR`/`UNCERTAIN`) **bắt buộc kiểm tra `WHERE id=:id AND lease_epoch=:claimed_epoch`** (fencing token) — đảm bảo worker cũ bị treo/mất lease không bao giờ ghi đè kết quả của worker mới.
   - Không tuyên bố `exactly-once` đối với target ngoài; hệ thống đảm bảo **at-least-once orchestration + idempotent state transitions trong DB**.
3. **Chính sách Stale Job & Side-Effect Safety (`RES07`, `R03`):**
   - Tiến trình Stale Job Sweeper phát hiện `lease_expires_at < NOW()`:
     - Nếu `has_business_side_effects == false` **và** không làm hỏng conversation state (hoặc có thể mở session mới sạch từ checkpoint), hoặc `supports_idempotency_key == true` với cùng `idempotency_key` + `request_fingerprint`: chuyển `RETRY_WAIT` nếu còn lượt retry.
     - Nếu `has_business_side_effects == true` mà không có idempotency key, hoặc timeout sau khi đã gửi payload chưa rõ kết quả: **KHÔNG replay mù**; đánh dấu turn là `UNCERTAIN` (`stale_job_flag = true`), chuyển các turn phụ thuộc phía sau sang `BLOCKED` và yêu cầu xác minh.
4. **Không mất committed result (`FIN13`):** Kết quả từng turn (cùng bản ghi `turn_attempts` và `outbox_events` cho turn kế tiếp/evaluation) được commit atomic trong PostgreSQL trước khi ack message Dramatiq.

---

## 6. Storage Abstraction, Trace Normalization & Observability (`AR20–AR22`, `SEC09`)

- **Artifact Storage (`AR20`):**
  - PostgreSQL lưu metadata, cấu trúc JSON nhỏ, verdict, metrics và đường dẫn `artifact_uri`.
  - Filesystem cục bộ (thông qua interface `ArtifactStore`) lưu payload lớn: raw HTTP responses, full traces, file import gốc và file Excel export. Thiết kế sẵn để thay thế bằng S3-compatible object storage ở Phase 9.
- **Trace Normalization (`AR21`):**
  - Lưu song song `raw_trace_uri` (nguyên bản từ target) và `normalized_trace` (cấu trúc chuẩn hóa gồm danh sách `spans`: `span_id`, `parent_span_id`, `kind` [`llm`, `tool`, `retrieval`, `workflow_step`], `name`, `start_time`, `end_time`, `attributes`, `status`), định hướng tương thích OpenTelemetry Semantic Conventions.
- **Observability (`AR22`):**
  - Structured JSON logs trên cả Backend và Worker bắt buộc gắn `correlation_id`, `run_id`, `case_execution_id`, `turn_index`.
  - Metrics vận hành cơ bản (queue depth, worker active jobs, adapter latency/error count) phục vụ chẩn đoán lỗi; xuất OpenTelemetry đầy đủ ở Phase 9.
