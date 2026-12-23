# ViEvals — Software Requirements Specification (SRS)

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `DT01–DT14`, `EX01–EX15`, `EV01–EV15`, `FIN01–FIN08`, `RES01–RES12`.

---

## 1. Yêu Cầu Chức Năng Theo Phân Hệ

### 1.1. Quản Lý Project, Target & Version (`P05`, `P08`, `UX05–06`, `EX12`, `RES01`)
- **FR-PRJ-01:** Một workspace chứa nhiều `Project`; mỗi `Project` có `owner_id`, cấu hình mặc định (concurrency, timeout, retry, budget, retention, data policy, provider allowlist) và danh sách `Target`.
- **FR-PRJ-02:** Tạo project hỗ trợ tạo mới từ template chuẩn hoặc import tệp cấu hình JSON (`UX05`).
- **FR-TGT-01:** Mỗi `Target` đại diện cho một hệ thống AI (Chatbot/Agent/RAG/Workflow) và có nhiều `TargetVersion` (bất biến khi đã gắn vào Run).
- **FR-TGT-02:** Mỗi `TargetVersion` khai báo:
  - `adapter_type`: `rest` hoặc `langflow` ở MVP (`streaming`, `browser`, `custom` ở Roadmap).
  - `environment`: `test` (mặc định), `staging`, hoặc `production`. Chạy trên `production` yêu cầu bật cờ cho phép ở cấp target và xác nhận tường minh mỗi lần launch run (`EX12`).
  - `capabilities` (capability flags): `supports_multi_turn`, `supports_session_reset`, `supports_fixture_setup_teardown`, `exposes_tool_trace`, `exposes_retrieval_context`, `exposes_workflow_steps`, `supports_idempotency_key`, `has_side_effects`.
  - `endpoint_config`: URL đã cấp phép (`SEC06`), method, headers/auth secret ref, request/response JSONPath mapping, timeout.

### 1.2. Quản Lý Provider & Optional Judge (`FIN01–FIN06`, `AR18`, `RES03`, `RES05`, `SUP-R5-JUDGE`)
- **FR-PRV-01:** `ProviderProfile` dùng chung toàn hệ thống; mỗi `Project` chỉ được tham chiếu các profile nằm trong `provider_allowlist` của mình (`FIN01`, `SEC04`).
- **FR-PRV-02:** Hỗ trợ nhiều provider thông qua `ProviderAdapter` chung, bao gồm OpenAI-compatible endpoints (`AR18`, `EV13`).
- **FR-PRV-03:** Khi nhập API key trên UI, dùng ô password mask gửi thẳng tới backend qua kênh bảo mật; backend lưu vào encrypted store/secret reference và không bao giờ trả lại plaintext (`SEC03`, `RES05`).
- **FR-PRV-04:** **Health Check** (`FIN02`, `FIN03`):
  - Chạy khi: (1) thêm/cập nhật provider, (2) on-demand trên màn hình provider, và (3) tự động tại bước preflight trước run có bật Judge.
  - Nội dung kiểm tra: kết nối mạng, xác thực (auth), khả dụng của model (model availability), hoặc gửi probe request tối thiểu nếu provider không có endpoint liệt kê model.
  - **Cảnh báo phí:** Luôn hiển thị cảnh báo nếu probe request có thể phát sinh chi phí và không bao giờ gửi dữ liệu dataset thật trong health check (`RES05`).
- **FR-JDG-01:** **LLM-as-a-Judge mặc định TẮT (`off`)** (`FIN05`). Người dùng phải chủ động bật hoặc chọn evaluator profile có bật Judge.
- **FR-JDG-02:** Nếu Judge bật nhưng preflight báo key thiếu/hết hạn hoặc model unavailable: **chặn chạy LLM Judge**; người dùng chọn (a) sửa cấu hình provider/key, hoặc (b) chủ động xác nhận chạy không Judge (`FIN04`).
- **FR-JDG-03:** Khi Judge tắt mà testcase có tiêu chí semantic bắt buộc (`required`): hệ thống vẫn thu thập response và chạy deterministic evaluators; tiêu chí semantic đó mang trạng thái `NOT_EVALUATED` và case **không thể** đạt `PASS` cho tới khi QC review đủ bằng chứng hoặc chạy re-evaluation (`FIN06`, `RES03`).

### 1.3. Quản Lý Dataset, Rules, Fixtures & Suites (`DT01–DT14`, `UX09–10`, `UX18`, `RES02`, `RES11`)
- **FR-DAT-01:** `TestCase` hỗ trợ 1 turn hoặc n turns (`DT01`). Input ở MVP là `text` hoặc `json` (`DT02`).
- **FR-DAT-02:** Mỗi `TestCase` có vòng đời `Draft → Ready → Archived` (`DT12`). Mặc định chỉ đưa các case `Ready` vào Run.
- **FR-DAT-03:** Dataset ở trạng thái `Draft` cho phép sửa trực tiếp; khi Publish hoặc chạy Run, hệ thống đóng băng thành `DatasetVersion` bất biến (`DT06`, `RES11`).
- **FR-DAT-04:** Mỗi turn và toàn case hỗ trợ khai báo `Expected` gồm: `expected_behavior`, `structured_assertions`, `expected_output`, và `rule_refs` (`DT10`).
- **FR-DAT-05:** Liên kết nhiều-nhiều giữa `RuleVersion` (thuộc `DocumentVersion`) và `TestCase` / `TestTurn` (`DT11`), giữ nguyên **chính xác phiên bản (`RuleVersion` & `DocumentVersion`)** và tách biệt hoàn toàn `case_rule_refs` với `turn_rule_refs` khi export/import (tuyệt đối không tự ý remap sang bản mới nhất hoặc âm thầm bỏ qua tham chiếu không hợp lệ/revoked/cross-project).
- **FR-DAT-06:** Hỗ trợ `Variable/Placeholder` (ví dụ `{{persona.name}}`, `{{fixture.order_id}}`) kèm tính năng preview giá trị đã resolve trước khi chạy (`DT07`).
- **FR-DAT-07:** `Fixture` dùng chung có hook `setup`/`teardown` gọi qua adapter nếu `supports_fixture_setup_teardown = true`; nếu target không hỗ trợ thì đánh dấu `manual_fixture_required` và hiển thị hướng dẫn thực hiện thủ công (`DT08`).
- **FR-DAT-08:** `Persona` / Test User dùng chung, có thể gán ở cấp Dataset (`DatasetVersion.default_persona_id`, khóa bất biến khi publish và sao chép khi COW Draft) hoặc override ở từng Case (`DT09`).
- **FR-DAT-09:** `Suite` gom nhóm testcase theo nghiệp vụ, `smoke`, `regression`, `guardrail`, hoặc bộ lọc tùy chỉnh qua visual filter builder (`DT13`).
- **FR-DAT-10:** Phát hiện trùng lặp chính xác (exact duplicate trên normalized input/turns) ở MVP (`DT14`).
- **FR-DAT-11:** Import/Export định dạng `.xlsx`, `.csv`, `.json`, `.jsonl` (`DT03`) với template chuẩn và mapping cột tùy chỉnh (`DT04`), chống spreadsheet formula injection có thể đảo ngược losslessly cho literal `=`/`+`/`@` do ViEvals export (nhưng vẫn chặn raw formula chưa escape). Luồng import bắt buộc: **Upload → Parse & Validate toàn bộ dòng → Preview bảng dòng hợp lệ + danh sách lỗi chi tiết + `unresolved_refs` → QC xác nhận (`ref_resolutions`) mới ghi các dòng hợp lệ** (`DT05`).
- **FR-DAT-12 (Global UX Principles `GUX01–GUX08`):** Mọi luồng nghiệp vụ QC/QA chính là **No-code First** (multi-turn builder >=10 turns, assertion builder, typed variable key-value builder, 3-step visual Import Wizard, visual Suite condition builder), đồng bộ 2 chiều Form ↔ Advanced JSON không làm mất `extra_fields` và không ghi đè JSON đang lỗi cú pháp.

---

## 2. Đặc Tả Execution Engine (`EX01–EX15`, `AR10–AR15`, `FIN07–08`, `RES06–07`)

### 2.1. Mô Hình Thực Thi & Cô Lập (`EX01–EX03`, `EX11`, `EX13`, `EX15`)
- **Song song & Tuần tự (`EX01`):** Worker chạy song song nhiều `CaseExecution` (theo giới hạn `max_concurrency`), nhưng trong một `CaseExecution` các `TurnExecution` chạy **tuần tự nghiêm ngặt** (`turn_index = 1, 2, ..., n`).
- **Session Isolation (`EX02`):** Mỗi `CaseExecution` (và mỗi lần `repeat_index` hoặc `rerun`) khởi tạo một `session_id` độc lập. Tuyệt đối không dùng chung session giữa hai case hay hai lần rerun.
- **Repeats (`EX03`):** `repeat_count` cấu hình được (mặc định `1`). Nếu `repeat_count = k`, hệ thống tạo `k` bản ghi `CaseExecution` riêng biệt (`repeat_index = 1..k`) để tính stability metrics (`MET08`).
- **Run Snapshot Bất Biến (`EX11`, `RES11`):** Khi khởi tạo Run, hệ thống khóa snapshot gồm: `dataset_version_id`, `target_version_id`, `target_config_snapshot`, `evaluator_profile_snapshot`, `judge_config_snapshot`, `rule_version_ids`, và `resolved_variables_hash`.
- **Thu Thập Evidence (`EX13`):** Ghi nhận `raw_response`, `latency_ms`, `http_status`, `normalized_trace` (`tool_calls`, `retrieved_contexts`, `workflow_steps`, `usage_metadata`). Nếu target không cung cấp trường nào thì ghi rõ trạng thái `missing_reason` thay vì bỏ trống mập mờ.
- **Live vs Offline Run (`EX15`):**
  - `LIVE`: Gọi target adapter thật (hoặc mock adapter khi test).
  - `OFFLINE`: Import hoặc tham chiếu tập response đã lưu sẵn; bỏ qua bước gọi target và đi thẳng vào Evaluation Queue.

### 2.2. State Machines (Máy Trạng Thái)

#### A. Run State Machine
```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> PREFLIGHT: Submit launch
    PREFLIGHT --> DRAFT: Preflight failed / User edits config
    PREFLIGHT --> QUEUED: Preflight passed & snapshot locked
    QUEUED --> RUNNING: Worker claims first job
    RUNNING --> PAUSING: User clicks Pause
    PAUSING --> PAUSED: All in-flight turns settled or marked UNCERTAIN
    PAUSED --> RUNNING: User clicks Resume (safe checkpoint)
    RUNNING --> CANCELLING: User clicks Cancel
    PAUSED --> CANCELLED: User clicks Cancel
    CANCELLING --> CANCELLED: In-flight settled; partial results persisted
    RUNNING --> BUDGET_STOPPED: Budget / request limit reached (no new jobs scheduled)
    BUDGET_STOPPED --> COMPLETED_PARTIAL: In-flight settled
    RUNNING --> COMPLETED: All case executions & evaluations finalized
    RUNNING --> FAILED: Unrecoverable system/infrastructure error
```

#### B. CaseExecution & TurnExecution State Machine
```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> LEASED: Worker acquires durable lease
    LEASED --> RUNNING: Turn starts
    RUNNING --> RETRY_WAIT: Transient error & retry safe
    RETRY_WAIT --> LEASED: Backoff elapsed
    RUNNING --> COMPLETED: Target responded & committed
    RUNNING --> ERROR: Retries exhausted or non-retryable error
    RUNNING --> UNCERTAIN: Worker crashed / lease expired with unknown side-effect
    PENDING --> BLOCKED: Previous dependent turn ERROR or precondition failed
    PENDING --> CANCELLED: Run cancelled or budget stopped before scheduling
    UNCERTAIN --> ERROR: Manual/operator verification marks failed
    UNCERTAIN --> COMPLETED: Operator reconciles with external evidence
```

### 2.3. Quy Tắc Retry, Idempotency, Business Side-Effect vs Session State (`EX04`, `EX05`, `AR13`, `RES07`, `R02`, `R03`)
- **Không tuyên bố exactly-once đối với target ngoài:** Hệ thống đảm bảo at-least-once orchestration qua Transactional Outbox + atomic lease & fencing token (`lease_epoch`) trong PostgreSQL (`R02`); mọi job trùng lặp gặp trạng thái terminal (`COMPLETED`/`ERROR`/`CANCELLED`/`BLOCKED`) đều bỏ qua ngay.
- **Phân biệt 2 loại trạng thái (`R03`):**
  1. **Business Side-Effect (`has_business_side_effects`):** Thao tác làm thay đổi dữ liệu nghiệp vụ thật (tạo đơn hàng, hủy đặt chỗ, gửi thông báo ngoài).
  2. **Conversation / Session State (`has_conversation_state`):** Trạng thái hội thoại phía target (lịch sử chat, slot filling).
- **Quy tắc Retry & Unknown Timeout Outcome (`EX04`, `EX05`, `R03`):**
  - Lỗi kết nối chắc chắn chưa gửi payload (DNS/connect error) hoặc HTTP `429`/`503` có xác nhận chưa xử lý được retry với exponential backoff + jitter (tối đa `max_retries`, app-owned — không dùng auto-retry mù của broker).
  - **Timeout không rõ kết quả (read timeout / connection reset sau khi đã gửi body):**
    - Nếu `has_business_side_effects == true` và `supports_idempotency_key == false`: **TUYỆT ĐỐI KHÔNG replay mù** → chuyển turn sang `UNCERTAIN`, đánh dấu `stale_job_flag`, các turn phụ thuộc phía sau chuyển `BLOCKED`.
    - Nếu `supports_idempotency_key == true`: chỉ retry khi gửi đúng **stable `idempotency_key` + `request_fingerprint`** của turn đó.
    - Nếu `has_business_side_effects == false` nhưng `has_conversation_state == true`: kiểm tra khả năng mất đồng bộ phiên; không retry mù nếu có nguy cơ gửi trùng turn vào cùng session (ưu tiên tạo session mới sạch từ safe checkpoint nếu ở Turn 1, hoặc đánh dấu `UNCERTAIN` nếu ở Turn > 1).
- **Fixture Setup/Teardown & Session Continuity (`DT08`, `R03`):**
  - Trước Turn 1 của mỗi `CaseExecution`, chạy `fixture.setup` qua adapter nếu `supports_fixture_hooks == true`; nếu không, đánh dấu `manual_required` và hiển thị hướng dẫn thủ công. Khi kết thúc (kể cả `ERROR`/`CANCELLED`), chạy `fixture.teardown` dạng best-effort và ghi `fixture_status`.
  - Giữa các turn liên tiếp trong cùng hội thoại, adapter xác minh **session continuity** (nếu `supports_session_continuity_check == true`); nếu target tự reset session hoặc trả `session_id` khác ngoài ý muốn → đánh dấu `session_continuity_status = 'broken'`, chuyển turn hiện tại sang `UNCERTAIN`/`ERROR` và các turn phụ thuộc phía sau sang `BLOCKED`.

### 2.4. Phụ Thuộc Turn & Trạng Thái `BLOCKED` (`EX06`, `EX07`, `R03`)
- Nếu Turn `t` kết thúc với `ERROR` hoặc `UNCERTAIN`: tất cả Turn `t+1..n` phụ thuộc trong cùng hội thoại chuyển ngay sang `BLOCKED` với lý do `UPSTREAM_TURN_ERROR` hoặc `UPSTREAM_TURN_UNCERTAIN`. Các hội thoại khác vẫn tiếp tục bình thường (`EX06`).
- Nếu Turn `t` có response hợp lệ nhưng đánh giá bị `FAIL`: Turn `t+1` vẫn tiếp tục chạy nếu điều kiện tiên quyết của Turn `t+1` vẫn thỏa (và session continuity còn nguyên vẹn); nếu mất điều kiện tiên quyết (ví dụ thiếu `order_id` trích từ Turn `t` để đưa vào placeholder Turn `t+1`), Turn `t+1` chuyển `BLOCKED` với lý do `PRECONDITION_NOT_MET` (`EX07`).

### 2.5. Pause, Resume, Cancel, Recovery & Rerun (`EX08`, `EX14`, `AR13`, `RES07`, `RES11`, `R03`, `R05`)
- **Pause:** Chuyển Run sang `PAUSING`, ngừng cấp phát turn mới vào outbox/queue; đợi các turn in-flight hoàn tất (hoặc hết grace timeout chuyển `UNCERTAIN`), sau đó chuyển `PAUSED`.
- **Resume:** Tiếp tục từ các `PENDING` turns ở safe checkpoint (chỉ các conversation chưa bị `BROKEN`/`UNCERTAIN`). Các turn đã `COMPLETED` giữ nguyên; các turn `UNCERTAIN` không tự chạy lại nếu chưa được xác minh.
- **Cancel:** Ngừng cấp phát mới, lưu toàn bộ kết quả đã commit (`COMPLETED`/`ERROR`/`BLOCKED`/`UNCERTAIN`), các turn chưa chạy chuyển `CANCELLED`.
- **Rerun (`EX14`, `RES11`):** Cho phép tạo Run mới tham chiếu `parent_run_id` cho nhóm `FAIL`, `ERROR`, `BLOCKED`, `selected`, hoặc `all`. Rerun luôn tạo `session_id` mới và không bao giờ ghi đè kết quả của Run gốc.
- **Run Snapshot Freeze & Offline Provenance (`EX11`, `EX15`, `R05`):**
  - Mọi Run đóng băng đầy đủ `dataset_version_id`, `target_version_id` (nullable với `OFFLINE`), `rule_version_ids`, `evaluator_profile_snapshot`, `suite_selection_snapshot`, `resolved_inputs_hash`, `persona_versions`, `fixture_versions`, và `provider_model_config` *(chỉ non-secret refs, tuyệt đối không snapshot plaintext secret)*.
  - `OFFLINE` Run không yêu cầu live target; bắt buộc lưu `offline_provenance` (`imported_file_sha256`, `field_mapping`, `provenance_label`).

### 2.6. Giới Hạn Thực Thi, Atomic Budget Reserve & Preflight TTL (`EX09`, `EX10`, `FIN07`, `FIN08`, `RES06`, `R08`)
- **Preflight TTL & Config Fingerprint (`R08`):**
  - Bước `/runs/preflight` tạo `preflight_token` có **TTL ngắn (10 phút)** gắn chặt với `config_fingerprint` (hash của exact config + `judge_enabled` + `production_confirmed` + `unknown_cost_opt_in` + budget caps).
  - Khi gọi `POST /runs`, hệ thống bắt buộc kiểm tra `preflight_token` còn hạn và khớp chính xác `config_fingerprint`; mọi thay đổi cấu hình sau preflight đều buộc phải preflight lại.
  - Health check probe có khả năng phát sinh phí bắt buộc hiển thị **fee warning** và nhận xác nhận trước khi gọi; Judge mặc định TẮT (`FIN05`).
- **Atomic Budget Reserve & Settle (`R08`):**
  - Sử dụng bảng `run_budget_ledgers` trên PostgreSQL với row-level lock / atomic `UPDATE` để reserve trước cho 3 hạn mức (`execution_budget_cap_usd`, `evaluation_budget_cap_usd`, `total_budget_cap_usd`) và `max_requests` trước khi dispatch turn/evaluation.
  - Khi request hoàn tất, thực hiện **settle**: cộng `actual_*_usd`, hoàn phần chênh lệch reserve dư, hoặc tăng `unknown_cost_requests_count` nếu provider/target không trả usage/đơn giá.
- **Khi chạm budget & In-flight Exposure (`RES06`, `R08`):**
  - Ngừng cấp phát job mới ngay lập tức (`BUDGET_STOPPED`). Ghi nhận minh bạch rằng **các request đang in-flight vẫn có thể phát sinh thêm chi phí thực tế**.
  - Khi chi phí là **`Unknown`** (`FIN08`): luôn hiển thị **`Unknown`** (tuyệt đối không hiển thị `0`), không hứa hẹn hard monetary cap, cảnh báo rõ và yêu cầu explicit opt-in (`unknown_cost_opt_in: true`) kèm `max_requests` bắt buộc.

---

## 3. Yêu Cầu Phi Chức Năng (Non-Functional Requirements)

| Nhóm | Yêu cầu cụ thể | Tham chiếu |
| :--- | :--- | :--- |
| **Quy mô & Hiệu năng** | Hỗ trợ ổn định 100–1.000 case/run trong mock stress test; không mất kết quả đã commit khi worker restart. | `P09`, `FIN12`, `FIN13` |
| **Độ tin cậy dữ liệu** | PostgreSQL là single source of truth cho run state, checkpoint và lịch sử bất biến. | `AR08`, `AR10`, `RES11` |
| **Realtime UX** | SSE cập nhật tiến độ run hỗ trợ tự động reconnect và đồng bộ lại state từ PostgreSQL qua `Last-Event-ID`/snapshot. | `AR15`, `UX13` |
| **Khả năng tách lớp** | Python core độc lập hoàn toàn khỏi FastAPI, chạy được qua CLI hoặc import trực tiếp trong script/test. | `AR03` |
| **Bảo mật & Riêng tư** | Local-first, không lộ plaintext API key, mask PII mặc định, chặn SSRF/redirect trái phép, chỉ dùng trusted plugin. | `P13`, `SEC01–09` |
| **Ngôn ngữ & Thiết bị** | Tiếng Việt mặc định, hỗ trợ tiếng Anh (`i18n`); tối ưu cho Desktop (`>= 1280px`). | `P11`, `UX20` |
| **Quan sát hệ thống** | Structured JSON logs có `run_id`, `case_execution_id`, `turn_index`, `correlation_id`. | `AR22` |
