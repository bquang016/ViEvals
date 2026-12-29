# ViEvals — Phase 7 Reporting Dashboard & Custom Report Template / Excel Export Design

> **Task:** `VIEVALS-P07.2-REPORTING-DESIGN`  
> **Trạng thái:** Design Review Only *(chưa triển khai code nghiệp vụ P7.3, chưa tạo/apply migration)*  
> **Cơ sở:** Roadmap v2.0 (`ADD-P72-ROADMAP-V20`), baseline đã tích hợp trên `dev` (`9f2e772918eb5249f04d09ab975b3868b440a1cd`, từ P7.1 accepted `84bd8dde8fda1d292138c6be0022ff7c59d5ee4f`).  
> **Nguyên tắc bất biến:** Zero target/Judge calls khi xem báo cáo hoặc xuất Excel; bảo toàn toàn bộ snapshot bất biến, lịch sử AI/QC và quy tắc Blind Review của Phase 6.

---

## 1. Khảo Sát Dữ Liệu Persisted & Ranh Giới Tái Sử Dụng (R06)

Toàn bộ tầng Reporting & Export của Phase 7 đọc **chỉ-đọc (read-only)** từ dữ liệu đã lưu trong PostgreSQL và artifact cục bộ (tái sử dụng `backend/src/vieval_backend/models.py`, `vieval_core.trace_collector.evaluate_jsonpath`, `vieval_core.artifacts.LocalFilesystemArtifactStore`):

| Bảng ORM (`models.py`) | Cột trọng yếu dùng cho Reporting / Export | Ghi chú bất biến & Provenance |
| :--- | :--- | :--- |
| `runs` | `id`, `project_id`, `name`, `run_mode`, `status`, `dataset_version_id`, `target_version_id`, `config_snapshot_json`, `snapshot_hash`, `total_cases`, `total_turns`, `completed_cases`, `completed_turns`, `error_turns`, `blocked_turns`, `uncertain_turns`, `cancelled_turns`, `started_at`, `completed_at` | `config_snapshot_json` chứa frozen dataset/target/trace/integration metadata (bao gồm `sheet_name`, `section_name`, frozen turns). |
| `case_executions` | `id`, `run_id`, `test_case_id`, `external_case_key`, `conversation_key`, `repeat_index`, `session_id`, `status`, `started_at`, `completed_at` | Đơn vị định danh cấp **case** (1 case × 1 `repeat_index`). |
| `turn_executions` | `id`, `run_id`, `case_execution_id`, `test_turn_id`, `turn_index`, `status`, `attempt_count`, `resolved_input_json`, `request_metadata_json`, `response_preview`, `parse_status`, `http_status`, `latency_ms`, `usage_metadata_json`, `cost_usd`, `cost_classification`, `raw_response_artifact_id`, `trace_ref_id`, `trace_status`, `error_code`, `error_message`, `blocked_reason` | Đơn vị định danh cấp **turn**. `latency_ms`, `usage_metadata_json`, `cost_usd` có thể `NULL` (khi `NULL` hiển thị `Unknown`, **không** quy về `0`). |
| `turn_trace_evidences` | `turn_execution_id`, `is_current`, `status`, `provenance`, `matched_trace_id`, `normalized_evidence_json`, `missing_evidence_flags_json`, `redaction_summary_json`, `error_code` | Chỉ đọc bản ghi `is_current = TRUE`. `normalized_evidence_json` đã qua mandatory secret redaction (`SEC05`). |
| `evaluation_jobs` | `id`, `run_id`, `evaluator_profile_id`, `evaluation_attempt_no`, `is_current`, `status`, `judge_enabled`, `judge_model_id`, `same_model_disclosure`, `summary_json` | Mặc định chọn job `is_current = TRUE`; hỗ trợ chọn `evaluation_job_id` cụ thể để tái lập báo cáo lịch sử. |
| `evaluation_results` | `evaluation_job_id`, `case_execution_id`, `turn_execution_id`, `scope` (`criterion`/`turn`/`case`), `criterion_code`, `evaluator_kind` (`deterministic`/`llm_judge`/`hybrid`), `requirement_level`, `verdict`, `numeric_score`, `reason`, `reason_code`, `evidence_json`, `provenance_json` | Tách biệt rõ nguồn `rule` (`deterministic`), `llm_judge`, và `hybrid` tổng hợp. |
| `review_queue_items` & `human_reviews` | `queue_item_id`, `case_execution_id`, `reviewer_user_id`, `reviewer_name`, `review_kind` (`blind_original`/`qc_final`/`revision`), `is_original_blind`, `human_verdict`, `reason`, `notes`, `submitted_at`, `evidence_snapshot_hash` | Lịch sử QC bất biến (append-only). **Blind protection:** nếu `review_status == "pending"` và người xem đang ở chế độ blind review, không tiết lộ AI verdict cho item chưa submit. |
| `dataset_versions` / `test_cases` / `test_turns` | `external_case_key`, `title`, `business_domain`, `variables_json`, `case_expected_json`, `turn_index`, `input_payload_json`, `expected_behavior`, `expected_output_json`, `preconditions_json` | Ưu tiên đọc từ frozen snapshot của `Run.config_snapshot_json` trước, fallback sang `test_cases`/`test_turns` của immutable `DatasetVersion`. |

### Known Limitations kế thừa từ P7.1 (giữ trung thực, không che giấu)
- **F-03 (Backlog):** `collect_trace_for_turn` chưa giải mã/truyền `secret_plaintext` cho live trace connector ngoài cần xác thực (Langfuse Basic auth / Langflow có API key).
- **BUG-018 (External):** Hoạt động của collector FoodGo/Langflow ngoài không thuộc phạm vi xác minh của ViEvals Reporting; nếu lượt chạy không có trace, báo cáo ghi rõ `trace_status` (`missing`/`not_configured`/`error`).

---

## 2. Thiết Kế Reporting Dashboard (R07, AC04)

### 2.1. Phạm vi & Chế độ xem
1. **Project Reporting Overview:** tổng hợp các lần chạy (`runs`) trong dự án hiện tại (không làm Regression Diff so sánh 2 run và không làm Project Quality/Release Gate `L05` theo `ADD-P72-ROADMAP-V20`).
2. **Run Report Detail:** phân tích chi tiết 1 lần chạy theo 2 mức độ (**Cấp Case** và **Cấp Turn**) kèm drill-down trực tiếp vào drawer chi tiết từng case/turn (tái sử dụng `TraceDetailsDrawer` & `TurnEvaluationSection`).

### 2.2. Nguồn Verdict (`verdict_source`) & Quy tắc phân tách
Người dùng chọn tường minh nguồn đánh giá trên thanh lọc báo cáo (không trộn lẫn mập mờ):

| `verdict_source` | Ý nghĩa | Nguồn dữ liệu |
| :--- | :--- | :--- |
| `hybrid_ai` *(mặc định khi có eval)* | Kết quả AI tổng hợp (Rule + LLM Judge nếu bật) | `evaluation_results` (`scope = case/turn`, `is_current = TRUE`) |
| `rule_only` | Chỉ các tiêu chí deterministic bằng code | `evaluation_results` lọc `evaluator_kind = 'deterministic'` |
| `llm_judge` | Chỉ các tiêu chí do LLM Judge chấm | `evaluation_results` lọc `evaluator_kind = 'llm_judge'` (trả `NOT_EVALUATED` nếu Judge tắt) |
| `qc_final` | Quyết định cuối cùng có ưu tiên QC: lấy `human_reviews` mới nhất (`qc_final`/`revision`/`blind_original`), nếu chưa review thì giữ trạng thái `NOT_EVALUATED` (hoặc hiển thị song song AI verdict ở cột riêng với nhãn nguồn rõ ràng) | `human_reviews` (join `review_queue_items`) + hiển thị tách biệt `ai_verdict` |

### 2.3. Công thức Metric & Mẫu số tường minh (`MET07–MET09`, `RES12`)

Mọi thẻ chỉ số trên Dashboard bắt buộc hiển thị **giá trị + tử số/mẫu số (`k / n`)**:

- **Phân loại trạng thái (Mutual Exclusive theo từng đơn vị case/turn):**
  - `PASS`, `FAIL`, `ERROR` (gồm execution `error` và `EVALUATION_ERROR`), `BLOCKED`, `NOT_EVALUATED`, `N/A`, `UNCERTAIN`.
- **Pass Rate:**
  $$\text{Pass Rate} = \frac{\text{PASS}}{\text{PASS} + \text{FAIL}} \times 100\%$$
  - Nếu `PASS + FAIL == 0` → trả về **`N/A`** (tuyệt đối không trả `0%` hay `100%`).
- **Evaluation Coverage:**
  $$\text{Coverage} = \frac{\text{PASS} + \text{FAIL}}{\text{Total Planned Items}} \times 100\%$$
- **Category / Domain Breakdown:** nhóm theo `business_domain` (hoặc `section_name` trong frozen metadata, fallback `"Chưa phân loại"` / `"Uncategorized"`), xuất đủ cột `Total`, `PASS`, `FAIL`, `ERROR`, `NOT_EVALUATED`, `N/A`, `Pass Rate`, `Coverage`.
- **Latency Percentiles (`P50`, `P95`, `P99`):**
  - Tính theo phương pháp **nearest-rank** trên tập `turn_executions.latency_ms IS NOT NULL` (đơn vị `ms`).
  - Luôn trả kèm `latency_sample_count` và `total_turns`; nếu `latency_sample_count == 0` → trả `null` (UI hiển thị `—`).
- **Reliability Metrics:**
  - `completion_rate = completed_turns / total_turns`
  - `runtime_error_rate = error_turns / total_turns`
  - `blocked_rate = blocked_turns / total_turns`
  - `retry_rate = count(attempt_count > 1) / total_turns`
- **Tokens & Cost (Trung thực — `FIN08`, `RES06`):**
  - `known_cost_turns = count(cost_usd IS NOT NULL)`
  - Nếu `known_cost_turns == 0` → `total_cost_usd = null`, `cost_status = "unknown"` (UI hiển thị **"Chưa xác định (Unknown)"**, tuyệt đối không hiển thị `$0.00`).
  - Nếu `0 < known_cost_turns < total_turns` → `cost_status = "partial"` (hiển thị tổng đã biết + chú thích `known_cost_turns / total_turns`).
  - Tương tự cho `total_tokens` từ `usage_metadata_json` (`prompt_tokens`, `completion_tokens`, `total_tokens`).
- **Trace Coverage:**
  - Phân bố số lượt theo `turn_executions.trace_status`: `collected`, `imported_offline`, `partial`, `missing`, `error`, `not_configured`.
  - `trace_coverage_rate = (collected + imported_offline) / total_turns`.

---

## 3. Thiết Kế Custom Report Template Engine & Excel `.xlsx` Export (R08, AC05)

### 3.1. Ma trận tính năng `T01–T12`

| Mã | Yêu cầu | Thiết kế kỹ thuật |
| :--- | :--- | :--- |
| **T01** | CRUD & Clone template | Quản lý `report_templates` theo `project_id` (tạo mới, sửa, xóa mềm `is_archived`, nhân bản `clone`). |
| **T02** | Tiêu đề, mặc định & tái sử dụng | Mỗi template có `name`, `description`, `is_default` (tối đa 1 default active/project qua partial unique index), tái sử dụng cho mọi run trong project. |
| **T03** | Chọn trường, đổi tên cột, sắp xếp thứ tự | Danh sách `columns: list[ReportColumnSpec]` có thứ tự rõ ràng (`order`), `header_label` tùy biến, bật/tắt `enabled`, hỗ trợ di chuyển lên/xuống trên UI. |
| **T04** | Ánh xạ trường nguồn persisted | Hỗ trợ các namespace chuẩn hóa: `case.*`, `turn.*`, `input.*`, `expected.*`, `metadata.*`, `response.*`, `trace.*`, `evaluation.*`, `review.*`, `static.*` (giá trị cố định/fallback). |
| **T05** | Trích xuất Nested JSON Path | Tái sử dụng `evaluate_jsonpath` an toàn (deterministic, 0 `eval`/`exec`) cho đường dẫn lồng nhau (VD `trace.normalized_evidence.card_items`, `metadata.custom_precond`, `input.message`). |
| **T06** | Granularity: `turn` vs `case` | `row_granularity = "turn"` (1 dòng/lượt, mặc định cho preset mentor) hoặc `"case"` (1 dòng/case, gom lịch sử hội thoại theo format có cấu trúc). |
| **T07** | Bộ lọc dòng (`filters`) | Lọc theo `verdict_in`, `verdict_source`, `domains_in`, `trace_statuses_in`, `reviewed_only`, `repeat_index`. |
| **T08** | Live Preview trước khi xuất | `POST /api/v1/runs/{run_id}/report/preview` trả về tối đa 20 dòng mẫu + tổng số dòng khớp + cảnh báo thiếu nguồn dữ liệu, 0 ghi DB, 0 gọi target/Judge. |
| **T09** | Reproducible Export Snapshot | Mỗi lần xuất tạo bản ghi bất biến trong `report_exports` kèm `frozen_template_json`, `template_hash`, `filters_json`, `evaluation_job_id`, `row_count`, `artifact_ref_id`, `file_sha256`. |
| **T10** | Built-in Mentor 13-Column Preset | Seed sẵn preset cấu hình (`preset_key = "mentor_13_columns"`) thuần JSON — **Core engine tuyệt đối không hardcode logic riêng cho mentor hay FoodGo**. |
| **T11** | An toàn & Định dạng Excel `.xlsx` | Dùng `openpyxl` (`write_only=True` cho quy mô 100–1.000+ dòng): hỗ trợ Unicode tiếng Việt, `wrap_text=True` cho multiline/JSON, serialize JSON gọn (`ensure_ascii=False`), **chống Formula Injection** (prefix `'` trước chuỗi bắt đầu bằng `=`, `+`, `-`, `@`, `\t`, `\r`), áp dụng mandatory secret masking (`SEC05`), kiểm tra quyền theo project (`get_owned_project`). |
| **T12** | Phạm vi ngoài (Non-goals) | Không hỗ trợ người dùng viết công thức Excel tùy ý, không xây trình thiết kế layout/multi-sheet WYSIWYG, tuyệt đối **0 gọi target/Judge** lúc preview hay export. |

### 3.2. Preset Mentor 13 Cột (Đúng Thứ Tự & Ánh Xạ Nguồn — Không Hardcode Core)

Preset được lưu dưới dạng `ReportTemplateConfig` chuẩn với `row_granularity = "turn"` và đúng 13 cột theo thứ tự sau:

| # | Tên cột (`header_label`) | `source_path` ưu tiên (fallback theo thứ tự) | Quy tắc Null / Missing |
| :-: | :--- | :--- | :--- |
| 1 | `user_id` | `metadata.user_id` → `metadata.external_user_id` → `case.variables.user_id` | Trống `""` (ghi chú provenance `missing` trong preview) |
| 2 | `section_name` | `metadata.section_name` → `case.business_domain` → `metadata.sheet_section` | Trống `""` |
| 3 | `custom_precond` | `turn.preconditions_raw` → `metadata.custom_precond` → `metadata.custom_preconds` | Trống `""` |
| 4 | `custom_nlp_sample` | `input.message` → `input.query` → `input.text` → `turn.resolved_input_json` | Serialize JSON nếu là object |
| 5 | `custom_nlp_expected_dialog` | `expected.expected_behavior` → `expected.expected_output` | Trống `""` nếu không có expected |
| 6 | `sheet_name` | `metadata.sheet_name` → `case.provenance.sheet_name` | Trống `""` |
| 7 | `actual_chatbot_response` | `response.response_preview` → `trace.normalized_evidence.observed_response` | Trống `""` (kèm `error_code` nếu turn lỗi và bật cờ `show_error_fallback`) |
| 8 | `card_render_object` | `trace.normalized_evidence.card_items` → `trace.selected_fields.card_items.value` | Serialize JSON (`ensure_ascii=False`) nếu có, trống `""` nếu thiếu |
| 9 | `custom_actual_chatbot_suggestion` | `trace.normalized_evidence.suggestions` → `trace.selected_fields.suggestions.value` | Serialize JSON/multiline nếu có, trống `""` nếu thiếu |
| 10 | `trace_id` | `trace.matched_trace_id` → `turn.trace_ref_id` | Trống `""` (tuyệt đối không bịa ID) |
| 11 | `eval_final_status` | `verdict.resolved_status` (theo `verdict_source`: `qc_final` ưu tiên `human_reviews.human_verdict`, fallback `evaluation_results.verdict`, chưa chấm → `NOT_EVALUATED`) | Không bao giờ tự chuyển thành `PASS` |
| 12 | `eval_pic` | `review.reviewer_name` (nếu có human review) → `"AI (" + evaluation.evaluator_kind + ")"` (nếu chỉ có AI) | Trống `""` nếu chưa đánh giá |
| 13 | `eval_final_reason` | `review.reason` (nếu có human review) → `evaluation.reason` (nếu có AI) → `turn.error_message` (nếu lỗi thực thi) | Trống `""` |

### 3.3. Quy tắc xử lý trạng thái Null / Missing / Invalid / Unknown
- **Giá trị `null` hoặc đường dẫn JSONPath không tồn tại:** trả về chuỗi rỗng `""` trong ô Excel (không ghi `"None"` hay `"null"`), đồng thời trả `missing_cell_count` theo từng cột trong metadata preview để QA nhận diện trường thiếu.
- **Dữ liệu object/array:** serialize bằng `json.dumps(val, ensure_ascii=False, indent=2)` (cắt ngưỡng an toàn 32,000 ký tự theo giới hạn 32,767 ký tự/ô của Excel kèm hậu tố `...[truncated]`).
- **Formula Injection Defense:** mọi chuỗi sau khi chuẩn hóa bắt đầu bằng `=`, `+`, `-`, `@`, `\t`, `\r` đều được chèn dấu `'` ở đầu trước khi ghi vào ô `.xlsx` (trừ giá trị số thuần `int`/`float`).
- **Secret Redaction:** chạy lại bộ masking chuẩn (`SEC05`) trên toàn bộ giá trị chuỗi/JSON trước khi xuất preview hoặc file `.xlsx`.

---

## 4. Đề Xuất ERD, Schema, Migration & API Contract (R09, AC05 — Chưa Apply)

### 4.1. Sơ đồ ERD mở rộng (Phase 7)

```mermaid
erDiagram
    projects ||--o{ report_templates : "owns"
    users ||--o{ report_templates : "creates"
    runs ||--o{ report_exports : "exports"
    report_templates ||--o{ report_exports : "template_ref"
    evaluation_jobs ||--o{ report_exports : "evaluation_snapshot"
    artifact_refs ||--o{ report_exports : "xlsx_file"

    report_templates {
        uuid id PK
        uuid project_id FK
        varchar name
        text description
        varchar preset_key "nullable (e.g. mentor_13_columns)"
        varchar row_granularity "turn | case"
        varchar default_verdict_source "hybrid_ai | rule_only | llm_judge | qc_final"
        jsonb config_json "columns, filters, formatting options"
        varchar config_hash "sha256"
        boolean is_default
        boolean is_archived
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    report_exports {
        uuid id PK
        uuid project_id FK
        uuid run_id FK
        uuid template_id FK "nullable if ad-hoc"
        uuid evaluation_job_id FK "nullable"
        varchar export_format "xlsx"
        varchar row_granularity "turn | case"
        varchar verdict_source
        jsonb frozen_template_json
        varchar template_hash
        jsonb filters_json
        integer row_count
        uuid artifact_ref_id FK
        varchar file_sha256
        uuid created_by FK
        timestamptz created_at
    }
```

### 4.2. Đề xuất Migration `0012_phase7_reporting_export.py` *(chỉ đề xuất, chưa tạo file)*
- Tạo 2 bảng mới `report_templates` và `report_exports` với FK `ON DELETE CASCADE` theo `project_id`/`run_id` và `ON DELETE SET NULL` cho `template_id`/`evaluation_job_id`.
- Partial unique index trên `report_templates (project_id) WHERE is_default = TRUE AND is_archived = FALSE` để đảm bảo mỗi dự án có tối đa 1 template mặc định.
- Index hỗ trợ truy vấn nhanh: `(project_id, is_archived, updated_at DESC)` trên `report_templates` và `(run_id, created_at DESC)` trên `report_exports`.

### 4.3. Đề xuất REST API Contract (`/api/v1`)

Tất cả endpoint bắt buộc `get_current_auth` + `get_owned_project` (và `require_session_csrf` cho POST/PATCH/DELETE):

| Method & Path | Mục đích | Ghi chú an toàn |
| :--- | :--- | :--- |
| `GET /api/v1/projects/{project_id}/reports/summary` | Danh sách run gần đây kèm chỉ số tổng hợp đã lưu | Read-only, 0 gọi target/Judge |
| `GET /api/v1/runs/{run_id}/report` | Tổng hợp đầy đủ 1 run (Pass Rate, Coverage, Category breakdown, P50/P95/P99, Reliability, Cost/Tokens, Trace coverage) | Query: `verdict_source`, `evaluation_job_id`, `grain` (`case`/`turn`) |
| `GET /api/v1/runs/{run_id}/report/rows` | Bảng drill-down có phân trang (`limit`, `offset`, `verdict`, `category`, `trace_status`, `search`) | Tôn trọng Blind Review lock nếu item đang pending |
| `GET /api/v1/projects/{project_id}/report-templates` | Liệt kê template của dự án + built-in presets (gồm `mentor_13_columns`) | Scoped theo `project_id` |
| `POST /api/v1/projects/{project_id}/report-templates` | Tạo mới template tùy biến | Validate schema `ReportTemplateConfig` (`extra="forbid"`) |
| `GET / PATCH / DELETE /api/v1/report-templates/{template_id}` | Xem / sửa / lưu trữ mềm template | Audit log (`SEC08`) |
| `POST /api/v1/report-templates/{template_id}/clone` | Nhân bản template (từ preset hoặc template khác) | Tạo bản sao độc lập |
| `POST /api/v1/runs/{run_id}/report/preview` | Xem trước tối đa 20 dòng theo `template_id` hoặc `inline_config` + `filters` | 0 ghi DB, 0 gọi target/Judge |
| `POST /api/v1/runs/{run_id}/report/export` | Tạo file `.xlsx`, lưu vào `ArtifactStore` & ghi bản ghi bất biến `report_exports` | Trả về `export_id`, `artifact_ref_id`, `download_url`, `row_count`, `file_sha256` |
| `GET /api/v1/runs/{run_id}/report/exports` | Lịch sử các bản xuất bất biến của run (kèm link tải `/api/v1/artifacts/{artifact_id}`) | Kiểm tra quyền sở hữu project |

---

## 5. Wireframe UI Tiếng Việt No-Code First (R09, AC05)

Tái sử dụng 100% UI Kit hiện có (`Card`, `DataTable`, `SelectMenu`, `SemanticBadge`, `Button`, `Drawer`, `ModalDialog`, `Input`, `FormField`, `UiIcon`) trong tab workspace **`Báo cáo & xuất dữ liệu`** (hoặc truy cập trực tiếp từ nút **Xem báo cáo** trên màn hình **Chạy kiểm thử**):

### 5.1. Màn hình Báo cáo lần chạy (Reporting Dashboard)
```text
+---------------------------------------------------------------------------------------------------+
| Báo cáo kiểm thử — Run: FoodGo Live 15 lượt         [Nguồn: AI tổng hợp v] [Cấp: Turn v] [Xuất Excel] |
+---------------------------------------------------------------------------------------------------+
| [Tỷ lệ đạt (Pass Rate)]  [Độ phủ (Coverage)]   [Độ trễ P50 / P95 / P99]   [Trace]      [Chi phí]   |
|  80.0% (12 / 15)          100% (15 / 15)        1.2s / 2.8s / 3.4s         14 / 15      Chưa rõ    |
|  PASS:12 FAIL:3 ERR:0     N/A:0 NOT_EVAL:0      Mẫu: 15 lượt               93.3%        (Unknown)  |
+---------------------------------------------------------------------------------------------------+
| Phân bổ theo danh mục (Category)                                                                  |
| Danh mục        | Tổng | PASS | FAIL | Lỗi | Chưa chấm | Tỷ lệ đạt | Độ phủ                       |
| Đặt món         |   8  |   7  |   1  |  0  |     0     |   87.5%   | 100%                         |
| Tra cứu đơn     |   7  |   5  |   2  |  0  |     0     |   71.4%   | 100%                         |
+---------------------------------------------------------------------------------------------------+
| Chi tiết kết quả (Drill-down)   [Tìm kiếm...] [Trạng thái v] [Danh mục v] [Trace v]               |
| Case / Turn | Danh mục | Kết quả (AI) | QC-Final | Độ trễ | Trace | Hành động                     |
| FG-001 #1   | Đặt món  | PASS         | PASS     | 1.1s   | Có    | [Xem chi tiết / Trace Drawer] |
+---------------------------------------------------------------------------------------------------+
```

### 5.2. Modal / Drawer Cấu hình Mẫu báo cáo & Xuất Excel (No-Code Field Editor)
```text
+---------------------------------------------------------------------------------------------------+
| Xuất báo cáo Excel & Quản lý mẫu                                                              [X] |
+---------------------------------------------------------------------------------------------------+
| Mẫu báo cáo: [Preset Mentor (13 cột) v]   [+ Tạo mẫu mới] [Nhân bản] [Đặt mặc định]               |
| Mức dòng:    (o) Theo lượt (Turn)   ( ) Theo ca (Case)    Nguồn kết quả: [Ưu tiên QC-Final v]     |
| Bộ lọc:      Trạng thái [Tất cả v]   Danh mục [Tất cả v]  [ ] Chỉ dòng đã review QC               |
+----------------------------------------------+----------------------------------------------------+
| Danh sách cột (kéo/mũi tên để đổi thứ tự)    | Xem trước trực tiếp (20 dòng đầu — 0 gọi bot)      |
| 1. [x] user_id         <- metadata.user_id   | user_id | section_name | actual_chatbot_response   |
| 2. [x] section_name    <- metadata.section.. | u_001   | Đặt món      | Dạ quán có bún bò...       |
| ...                                          | u_001   | Đặt món      | Bạn muốn thêm đồ uống...   |
| 13. [x] eval_final_reason <- review.reason   |                                                    |
| [+ Thêm cột tùy chọn (chọn nguồn / JSONPath)]| Tổng: 15 dòng khớp · 0 cột lỗi đường dẫn           |
+----------------------------------------------+----------------------------------------------------+
| Lịch sử xuất gần đây: export_20261229_1800.xlsx (15 dòng · SHA 9a4f...) [Tải lại]   [Xuất .xlsx]  |
+---------------------------------------------------------------------------------------------------+
```

---

## 6. Kế Hoạch Triển Khai, Kiểm Thử & UAT cho P7.3–P7.4 (R10, AC06)

### 6.1. Lộ trình thực thi P7.3 → P7.4
- **P7.3 — Implementation (Reporting & Custom Export Engine):**
  1. `core/src/vieval_core/reporting.py`: pure-Python metric calculator (Pass Rate, Coverage, P50/P95/P99, Reliability, honest `Unknown` cost, Trace coverage), generic `ReportTemplateConfig` resolver, formula-injection sanitizer, streaming `openpyxl` `.xlsx` writer, và built-in `mentor_13_columns` preset builder (không hardcode core).
  2. `backend/alembic/versions/0012_phase7_reporting_export.py` + ORM models `ReportTemplate`, `ReportExport` + `report_service.py` + `routers/reports.py` + OpenAPI TS regeneration.
  3. `frontend/src/components/ReportsView.tsx` + `ReportTemplateModal.tsx` (tiếng Việt + tiếng Anh, sentence case, UI Kit 100%, tích hợp nút **Xem báo cáo** / **Xuất Excel** từ `RunsView`).
- **P7.4 — OJT MVP Delivery (`FIN24`):**
  1. Cập nhật `README.md` và hướng dẫn cài đặt/sử dụng (Docker Compose + native dev, cấu hình target/provider, Import → Execute → Evaluate/Review → Report → Custom Excel Export).
  2. Bộ dataset mẫu + báo cáo quality/calibration + tài liệu Limitations trung thực.
  3. Demo E2E trọn luồng trên **FoodGo hoặc target hiện có** (không xây IT Helpdesk, không làm Regression Diff, không làm Project Release Gate).

### 6.2. Ma trận 13 Tiêu Chí Nghiệm Thu Đã Duyệt (P7.3–P7.4)

| AC | Nội dung nghiệm thu | Bằng chứng kiểm thử bắt buộc ở P7.3–P7.4 |
| :-: | :--- | :--- |
| **P7-AC01** | Luồng E2E hoàn chỉnh Import → Execute → Evaluate/Review → Report → Export `.xlsx` | Integration test + Playwright E2E trên target hiện có |
| **P7-AC02** | Công thức metric & mẫu số chính xác (PASS/FAIL/ERROR/NOT_EVALUATED/N/A, P50/P95/P99, `Unknown` cost) | Unit test `core/tests/test_phase7_reporting.py` bao phủ mẫu số 0, partial cost, missing trace |
| **P7-AC03** | Nhiều template tái sử dụng theo dự án + template mặc định + clone | API test CRUD/clone/default uniqueness trên PostgreSQL |
| **P7-AC04** | Đổi tên cột, đổi thứ tự cột, ánh xạ nhiều nguồn dữ liệu persisted | Unit + API + Vitest test xác minh header & thứ tự cột trong `.xlsx` đọc lại bằng `openpyxl` |
| **P7-AC05** | Preset Mentor 13 cột đúng 100% tên cột và thứ tự `user_id`..`eval_final_reason` | Regression test đọc file `.xlsx` xuất ra, assert chính xác list 13 header |
| **P7-AC06** | Tạo báo cáo với các cột hoàn toàn khác (nested JSON path tùy ý) bằng No-code không sửa code | API + UI test tạo template custom mới và xuất `.xlsx` thành công |
| **P7-AC07** | Bảo toàn dữ liệu multi-turn, metadata, trace động, tiếng Việt Unicode, multiline/JSON và chống Formula Injection | Unit test với chuỗi `=SUM(A1)`, `+cmd`, tiếng Việt có dấu, JSON lồng nhau |
| **P7-AC08** | Lịch sử bất biến & export snapshot tái lập (không sửa AI verdict gốc, không lộ Blind Review pending) | API test xác minh `report_exports` + hash SHA-256 + kiểm tra blind lock |
| **P7-AC09** | Quy mô báo cáo 100–1.000 dòng ổn định (không OOM/timeout) | Synthetic scale test 100 & 1.000 rows trong `pytest` ở P7.3 *(chưa bắt buộc benchmark ở P7.2)* |
| **P7-AC10** | 0 gọi target HTTP và 0 gọi LLM Judge trong suốt quá trình xem báo cáo, preview và export | Test gắn fail-on-call mock transport cho target & provider, xác nhận call count = 0 |
| **P7-AC11** | Full regression Phase 0–7 (Ruff, full Pytest, TSC, ESLint, Vitest, Vite build, Playwright E2E) | Raw logs toàn bộ quality gates |
| **P7-AC12** | Tài liệu cài đặt & hướng dẫn sử dụng đầy đủ (`FIN24`) | Kiểm tra README, hướng dẫn chạy Docker/native và Limitations |
| **P7-AC13** | Demo E2E thành công trên FoodGo hoặc target hiện có (không yêu cầu bot thứ 2, không Regression Diff, không Release Gate) | Evidence gói demo & file `.xlsx` mẫu xuất thực tế ở P7.4 |
