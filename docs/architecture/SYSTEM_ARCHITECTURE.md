# ViEvals — System Architecture

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `AR01–AR22`, `EX01–EX15`, `EV01–EV15`, `SEC01–SEC09`, `DEV01–DEV03`, `RES01–RES12`.

---

## 1. Phong Cách Kiến Trúc & Cấu Trúc Monorepo (`AR01`, `AR02`, `AR03`)

ViEvals áp dụng kiến trúc **Modular Monolith + Background Workers** (`AR01`), tổ chức trong một **Monorepo** (`AR02`):

```text
ViEvals/
├── frontend/          # React + TypeScript + Vite + TailwindCSS (AR05–07, AR17)
├── backend/           # FastAPI HTTP/SSE API layer + Auth + OpenAPI (AR04, AR15–16)
│   └── core/          # Python Core độc lập hoàn toàn với FastAPI (AR03)
├── worker/            # Background Worker processes (Execution & Evaluation queues) (AR10–13)
├── infrastructure/    # Docker Compose (PostgreSQL, Redis, services) (DEV01–02)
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

### 3.2. Backend API (`AR04`, `AR15–AR16`)
- Expose REST `/api/v1` với OpenAPI 3.1 contract và error schema thống nhất (`AR16`).
- Xác thực Local Account (`SEC01`), kiểm soát project ownership (`SEC02`, `RES04`), giải mã/mã hóa secret chỉ tại tầng backend (`SEC03`, `RES05`).
- **SSE Reconnect Pattern (`AR15`):**
  - Worker ghi trạng thái bền vững xuống PostgreSQL trước, sau đó phát sự kiện nhẹ lên Redis Pub/Sub.
  - Khi SSE client mất kết nối và reconnect (gửi `Last-Event-ID`), backend đọc lại snapshot/events mới nhất từ PostgreSQL rồi mới tiếp tục stream từ Redis Pub/Sub → đảm bảo UI không bao giờ lệch trạng thái thật.

### 3.3. Tách Hai Queue & Worker (`AR10–AR13`)
- **`execution_jobs` queue:** Xử lý gọi Target AI (HTTPX async, connection pooling, timeout/retry policy riêng — `AR14`). Chạy song song giữa các hội thoại và tuần tự từng turn trong một hội thoại (`EX01`).
- **`evaluation_jobs` queue:** Xử lý chấm deterministic và (nếu bật) LLM-as-a-Judge. Hoàn toàn tách biệt để lỗi/chậm của Judge không làm tắc hay mất dữ liệu response đã thu được (`EV11`, `AR12`).
- **Triển khai MVP:** Có thể chạy chung một container/deployment unit ở MVP nhưng bắt buộc tách logic queue & concurrency pool (`AR12`).
- **Lựa chọn Queue Framework (`AR11`):** So sánh Celery vs Dramatiq vs ARQ được phân tích chi tiết tại [0001-task-queue.md](./adr/0001-task-queue.md) (`DR-02`).

---

## 4. Capability-Based Interfaces (`P02`, `P08`, `EV02`, `MET01`, `RES01`)

### 4.1. Target Adapter Interface
Mỗi adapter (MVP: `RestTargetAdapter`, `LangflowTargetAdapter`) khai báo `AdapterCapabilities`:
- `supports_multi_turn: bool`
- `supports_session_reset: bool`
- `supports_fixture_hooks: bool`
- `exposes_tool_trace: bool`
- `exposes_retrieval_context: bool`
- `exposes_workflow_steps: bool`
- `supports_idempotency_key: bool`
- `has_side_effects: bool`

### 4.2. Provider Adapter Interface (`AR18`)
Chuẩn hóa giao tiếp tới các LLM provider (OpenAI, Anthropic, Gemini, OpenAI-compatible local/internal endpoints):
- `health_check(mode: connect_only | model_list | minimal_probe) -> HealthCheckResult`
- `complete_structured(system_prompt, untrusted_payload, json_schema, timeout) -> JudgeRawOutput`
- `estimate_cost(model, input_tokens, output_tokens) -> Decimal | None` (`None` → hiển thị `Unknown`, không bao giờ trả `0` khi thiếu bảng giá — `FIN08`).

### 4.3. Evaluator Plugin Interface (`EV02`, `AR19`, `SEC07`)
- Mọi built-in và custom evaluator đều implement chung `BaseEvaluator`:
  - `evaluator_id`, `version`, `kind` (`deterministic` | `llm_judge`), `required_capabilities` (ví dụ `["exposes_retrieval_context"]`), `required_evidence` (ví dụ `["retrieved_contexts", "expected_output"]`).
  - `evaluate(context: EvaluationContext) -> CriterionResult`
- Nếu target/execution không đáp ứng `required_capabilities` hoặc thiếu `required_evidence`, evaluator **phải** trả về `N/A` hoặc `NOT_EVALUATED` kèm `reason_code`, tuyệt đối không trả `PASS` (`EV07`).
- Chỉ nạp plugin từ trusted Python modules do developer cài đặt; cấm `eval`/`exec` từ dữ liệu nhập (`SEC07`).

---

## 5. Durable Checkpoint, Job Lease & Recovery (`AR13`, `EX08`, `RES07`)

1. **PostgreSQL là Source of Truth (`AR10`):** Mọi trạng thái Run, CaseExecution, TurnExecution và EvaluationResult đều được commit vào PostgreSQL. Redis chỉ là hàng đợi vận chuyển và pub/sub thông báo.
2. **Job Lease & Heartbeat:**
   - Khi worker nhận một `TurnExecution`, worker cập nhật `status = LEASED/RUNNING`, `lease_owner`, `lease_expires_at` trong PostgreSQL và gia hạn lease định kỳ.
   - Tiến trình **Stale Job Sweeper** kiểm tra định kỳ các job có `lease_expires_at < NOW()`.
3. **Chính sách xử lý Stale Job (`RES07`):**
   - Nếu `target.has_side_effects == false` hoặc `supports_idempotency_key == true` và còn lượt retry: đưa về `RETRY_WAIT` để worker khác xử lý an toàn.
   - Nếu `target.has_side_effects == true` và không có idempotency key: **KHÔNG replay mù**; đánh dấu turn là `UNCERTAIN` (`stale_job = true`), dừng các turn phụ thuộc phía sau (`BLOCKED`) và hiển thị cảnh báo cần QC/AI Engineer xác minh.
4. **Không mất committed result (`FIN13`):** Kết quả từng turn được commit ngay sau khi nhận response (trước khi ack message trên Redis), bảo đảm worker crash không làm mất kết quả các turn trước đó.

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
