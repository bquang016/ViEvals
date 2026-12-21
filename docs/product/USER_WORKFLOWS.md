# ViEvals — User Workflows (Luồng Nghiệp Vụ Người Dùng)

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `P07`, `UX01–UX20`, `DT03–DT14`, `EX01–EX15`, `EV01–EV15`, `HV01–HV06`, `FIN01–FIN08`, `SUP-R5-JUDGE`.

---

## 1. Luồng Quản Lý Provider, Health Check & Chốt Judge Config (`FIN01–04`, `RES05`, `SUP-R5-JUDGE`)

```mermaid
sequenceDiagram
    actor QC as QC / AI Engineer
    participant UI as Web UI (Password Mask)
    participant API as FastAPI Backend
    participant SEC as Secret Store (Encrypted)
    participant PRV as LLM Provider API

    QC->>UI: Chọn Provider / OpenAI-compatible + nhập API Key (masked) + Model
    UI->>API: POST /api/v1/providers (key gửi qua HTTPS/local secure channel)
    API->>SEC: Mã hóa & lưu secret, tạo secret_ref
    API-->>UI: Trả ProviderProfile (chỉ có masked_key, không trả plaintext)
    QC->>UI: Nhấn "Health Check"
    UI-->>QC: Hiển thị cảnh báo nếu probe có thể phát sinh phí nhỏ (không gửi dataset)
    QC->>UI: Xác nhận chạy Health Check
    UI->>API: POST /api/v1/providers/{id}/health-check
    API->>SEC: Giải mã tạm thời trong memory backend
    API->>PRV: Kiểm tra connect + auth + model availability (hoặc minimal probe)
    PRV-->>API: Trạng thái OK / Error + latency
    API-->>UI: Trả health_status (healthy / auth_failed / model_unavailable / unreachable)
    QC->>UI: Chốt Judge Config cho Project/Evaluator Profile (chỉ cho phép khi healthy)
```

---

## 2. Luồng Import & Đóng Băng Dataset (`DT03–DT06`, `DT12`, `UX09–10`)

```mermaid
flowchart TD
    A["1. Chọn file (.xlsx / .csv / .json / .jsonl)"] --> B["2. Chọn Template chuẩn hoặc Map cột tùy chỉnh"]
    B --> C["3. Backend Parse & Validate TOÀN BỘ dòng (schema, multi-turn, rule refs, exact duplicate)"]
    C --> D{"Có dòng lỗi?"}
    D -- "Không" --> E["Hiển thị Preview tất cả dòng hợp lệ"]
    D -- "Có" --> F["Hiển thị Preview: tách rõ Dòng hợp lệ & Bảng chi tiết lỗi từng dòng"]
    F --> G{"QC xác nhận import các dòng hợp lệ?"}
    G -- "Hủy / Sửa file" --> A
    G -- "Xác nhận" --> E
    E --> H["Lưu vào Dataset (Draft) — mặc định case ở trạng thái Draft/Ready theo cột"]
    H --> I["QC chỉnh sửa inline trên Data Grid, nhóm theo hội thoại, gán Persona/Fixture/Suite"]
    I --> J["Publish Dataset -> Tạo DatasetVersion BẤT BIẾN (DT06)"]
```

---

## 3. Luồng Chuẩn Bị Run (Preflight) & Thực Thi Realtime (`UX12–13`, `EX08–12`, `FIN03–08`)

1. **Cấu hình Run (`UX12`):**
   - QC chọn `Project`, `DatasetVersion` (hoặc `Suite` — mặc định lọc case `Ready`), `Target` + `TargetVersion`, chế độ `LIVE` hoặc `OFFLINE`.
   - Kiểm tra biến/placeholder và xem **Preview Resolved Inputs** (`DT07`).
   - Nếu target thuộc môi trường `production`: hiển thị hộp thoại xác nhận tường minh rủi ro production (`EX12`).
   - Chọn `EvaluatorProfile` và trạng thái **LLM-as-a-Judge** (mặc định **TẮT** — `FIN05`).
   - Cấu hình `max_concurrency`, `repeat_count`, `timeout`, `max_retries`, `execution_budget`, `evaluation_budget`, `total_budget_cap` (optional).
2. **Preflight Validation (`FIN03–04`, `FIN07–08`, `RES06`, `SUP-R5-JUDGE`, `R08`):**
   - Kiểm tra `provider_allowlist` & `data_policy` của project (`SEC04`).
   - Tính ước tính chi phí: nếu không tính được → hiển thị **`Unknown`**, cảnh báo không kiểm soát được hard monetary cap, bắt buộc đặt `max_requests` và tick explicit opt-in (`FIN08`, `RES06`).
   - Nếu **Judge BẬT**: chạy tự động preflight health check cho Judge provider/model (`FIN03`, có fee warning trước khi gửi probe).
     - Nếu key/model lỗi → **Chặn chạy LLM Judge** (`FIN04`). QC chọn: (a) sửa cấu hình provider, hoặc (b) chủ động xác nhận chuyển sang chạy **không Judge** (chấp nhận tiêu chí semantic bắt buộc thành `NOT_EVALUATED`).
   - Preflight thành công cấp **`preflight_token` (TTL 10 phút) + `config_fingerprint`**; nếu QC sửa bất kỳ trường nào sau đó, phải chạy preflight lại (`R08`).
3. **Khởi chạy & Giám sát (`UX13`, `EX08`, `AR15`, `R02`, `R09`):**
   - Hệ thống xác minh `preflight_token`, khóa `RunSnapshot` bất biến (chỉ non-secret refs — `R05`), ghi `outbox_events` trong cùng transaction để đẩy job sang Dramatiq/Redis (`R02`).
   - UI kết nối SSE `/api/v1/runs/{run_id}/events` (xác thực qua `HttpOnly` cookie + `project_id` ownership — `R09`) hiển thị realtime tiến độ, trạng thái từng hội thoại, chi phí thực tế (hoặc `Unknown`), log theo `correlation_id`.
   - QC có thể nhấn `Pause`, `Resume` (từ safe checkpoint), hoặc `Cancel` (lưu kết quả đã commit).
   - Khi mạng rớt, UI tự reconnect SSE gửi `Last-Event-ID`; backend đồng bộ snapshot watermark + replay `run_events` (`event_seq > Last-Event-ID`) từ PostgreSQL rồi mới nghe tín hiệu Redis (`R09`).

---

## 4. Luồng Đánh Giá Hybrid & Re-Evaluation (`EV01–EV15`, `FIN06`, `RES03`, `RES11`)

```mermaid
flowchart LR
    RESP["Bot Response + Trace đã commit"] --> DET["Pha 1: Deterministic Evaluators (EV08)"]
    DET --> JCHK{"Judge đang BẬT?"}
    JCHK -- "Tắt (Mặc định)" --> SEM1{"Có required semantic criterion?"}
    SEM1 -- "Có" --> NE["Ghi NOT_EVALUATED (Case KHÔNG được PASS) -> Chờ QC / Re-eval"]
    SEM1 -- "Không" --> AGG["Tổng hợp Verdict (Criterion -> Turn -> Case)"]
    JCHK -- "Bật" --> LLM["Pha 2: LLM-as-a-Judge (JSON Schema + Injection Defense)"]
    LLM --> JERR{"Timeout / JSON lỗi sau retry?"}
    JERR -- "Có" --> EE["Ghi EVALUATION_ERROR (Giữ nguyên Bot Response)"]
    JERR -- "Không" --> AGG
    AGG --> RE["Tùy chọn: Re-evaluation sau này (tạo bản ghi đánh giá mới, không ghi đè lịch sử)"]
```

---

## 5. Luồng Blind Review & Calibration (`UX15`, `HV01–HV06`, `RES10–11`)

1. **Tạo Review Queue (`HV03`):**
   - Hệ thống lấy mẫu theo 2 kênh tách biệt:
     - **Kênh Calibration/Audit (Random + Stratified theo nghiệp vụ):** dùng để tính Agreement và ước lượng chất lượng Judge.
     - **Kênh Triage (Ưu tiên Critical / FAIL / `NOT_EVALUATED`):** dùng để QC xử lý sự cố; **báo cáo thống kê tách riêng** để không làm sai lệch tỷ lệ Agreement của mẫu ngẫu nhiên.
2. **Chấm Độc Lập — Blind Review (`HV01`, `UX15`):**
   - Màn hình hiển thị: Input (toàn bộ hội thoại), Expected, Rule refs, Actual Response, Trace.
   - **Ẩn hoàn toàn** `AI verdict`, `AI score`, và `AI reason`.
   - QC chọn verdict (`PASS`/`FAIL`/`N/A`), nhập lý do và nhấn **Submit Review**.
3. **Đối Chiếu & Lịch Sử Bất Biến (`HV02`, `RES11`):**
   - Sau khi Submit, UI mới mở khóa `AI verdict` và `AI reason` để QC đối chiếu.
   - Hệ thống lưu `HumanReview` thành bản ghi độc lập; nếu QC chỉnh sửa lại sau đó, tạo phiên bản review mới có `audit_log` và không bao giờ ghi đè `AI verdict` gốc.
4. **Báo Cáo Calibration (`HV04–HV06`):**
   - Tính Agreement, Confusion Matrix, False Pass (số lượng & tỷ lệ), False Fail (số lượng & tỷ lệ) kèm mẫu số rõ ràng.
   - Tách riêng tập **Calibration** (dùng để chỉnh prompt/rubric Judge) và tập **Held-out** (chỉ dùng kiểm chứng cuối).

---

## 6. Luồng So Sánh 2 Run & Rerun (`UX14`, `UX17`, `EX14`, `MET12`)

- **Kết quả & Drawer (`UX14`):** QC lọc bảng kết quả theo `FAIL`, `ERROR`, `BLOCKED`, `NOT_EVALUATED`, `EVALUATION_ERROR`; mở drawer xem chi tiết expected vs actual, trace, lý do AI và nhận xét QC.
- **Rerun (`EX14`):** Chọn nhóm `FAIL`/`ERROR`/`BLOCKED`/selected/all → tạo Run mới liên kết `parent_run_id` với session mới hoàn toàn.
- **So sánh 2 Run (`UX17`, `MET12`):**
  - Chọn Run A (baseline) và Run B (candidate).
  - Hệ thống kiểm tra tính tương đương của `dataset_version_id`, `rule_version_ids`, `evaluator_profile_snapshot`, `judge_config`, và `target_config`.
  - Nếu có bất kỳ sai khác nào về điều kiện/version: hiển thị **Cảnh báo Không Tương Đương** rõ ràng ở đầu báo cáo.
  - Liệt kê từng case theo nhóm: `Regression` (`PASS → FAIL`), `Improvement` (`FAIL → PASS`), `Unchanged`, và `Status Changed` (`ERROR`/`BLOCKED`/`NOT_EVALUATED`).
