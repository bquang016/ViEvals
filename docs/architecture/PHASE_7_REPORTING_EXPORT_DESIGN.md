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

### 2.2. Nguồn Verdict (`verdict_source`) & Quy tắc phân tách nhất quán
Người dùng chọn tường minh nguồn đánh giá trên thanh lọc báo cáo (không trộn lẫn mập mờ giữa trạng thái, PIC và lý do):

| `verdict_source` | Ý nghĩa | Quy tắc nguồn cho `status` / `pic` / `reason` |
| :--- | :--- | :--- |
| `hybrid_ai` *(mặc định khi có eval)* | Kết quả AI tổng hợp (Rule + LLM Judge nếu bật) | Đọc từ `evaluation_results` (`is_current = TRUE`, `scope = case/turn`). |
| `rule_only` | Chỉ các tiêu chí deterministic bằng code | Đọc từ `evaluation_results` lọc `evaluator_kind = 'deterministic'`. |
| `llm_judge` | Chỉ các tiêu chí do LLM Judge chấm | Đọc từ `evaluation_results` lọc `evaluator_kind = 'llm_judge'` (trả `NOT_EVALUATED` nếu Judge tắt). |
| `qc_final_strict` | Chỉ tính kết quả đã có QC xác nhận | Chỉ đọc từ `human_reviews` mới nhất (`qc_final`/`revision`/`blind_original`). Case chưa có human review giữ nguyên **`NOT_EVALUATED`** (tuyệt đối không fallback sang AI). |
| `qc_override_or_ai` *(opt-in — dùng cho preset 13 cột)* | Ưu tiên QC-Final, fallback AI khi chưa review QC | Nếu có `human_reviews`: cả 3 cột `eval_final_status`, `eval_pic`, `eval_final_reason` **cùng lấy từ bản ghi QC đó**. Nếu chưa có human review: cả 3 cột **cùng lấy từ `hybrid_ai`** (chưa chấm AI → `NOT_EVALUATED`). Tuyệt đối không trộn status của QC với reason của AI. |

- **Gắn nhãn cấp độ QC trên dòng Turn (`case_level_qc`):** Do `human_reviews` được lưu ở cấp **`case_execution_id`** (Phase 6), khi báo cáo/export chạy ở mức `row_granularity = "turn"` mà hiển thị verdict/PIC/reason từ `human_reviews`, API & Preview bắt buộc trả kèm `verdict_grain = "case_level_qc"`, và chuỗi `eval_pic` / `eval_final_reason` được gắn nhãn rõ `(QC cấp Case)` / `(Case-level QC)` để tránh hiểu nhầm là QC chấm riêng từng turn.

### 2.3. Công thức Metric, Toàn Bộ Trạng Thái & Mẫu Số Tường Minh (`MET07–MET09`, `RES12`)

Mọi thẻ chỉ số trên Dashboard bắt buộc hiển thị **giá trị + tử số/mẫu số (`k / n`)** và đảm bảo tổng các trạng thái khớp chính xác `total_planned_items`:

- **Phân loại trạng thái đầy đủ (Mutual Exclusive theo từng đơn vị case/turn):**
  - `PASS`, `FAIL` (tập đã đánh giá đạt/không đạt — mẫu số của Pass Rate).
  - `ERROR` (gồm execution `error` và `EVALUATION_ERROR`).
  - `BLOCKED` (turn bị chặn do phụ thuộc hội thoại/precondition).
  - `UNCERTAIN` (trạng thái thực thi/side-effect chưa xác định rõ).
  - `CANCELLED` (bị hủy chủ động trước khi hoàn tất).
  - `PENDING` (`queued` / `running` / in-flight chưa kết thúc).
  - `NOT_EVALUATED` (đã chạy nhưng chưa chấm hoặc thiếu required evidence / Judge tắt).
  - `N/A` (tiêu chí không áp dụng).
  - Bất biến đối soát: `PASS + FAIL + ERROR + BLOCKED + UNCERTAIN + CANCELLED + PENDING + NOT_EVALUATED + N/A == total_planned_items`.
- **Pass Rate:**
  $$\text{Pass Rate} = \frac{\text{PASS}}{\text{PASS} + \text{FAIL}} \times 100\%$$
  - Nếu `PASS + FAIL == 0` → trả về **`N/A`** (tuyệt đối không trả `0%` hay `100%`).
- **Evaluation Coverage:**
  $$\text{Coverage} = \frac{\text{PASS} + \text{FAIL}}{\text{total\_planned\_items}} \times 100\%$$
- **Execution Completion Rate:**
  $$\text{Completion Rate} = \frac{\text{completed\_items}}{\text{total\_planned\_items}} \times 100\%$$
  *(báo cáo tách riêng `ERROR`, `BLOCKED`, `UNCERTAIN`, `CANCELLED`, `PENDING`)*
- **Category / Domain Breakdown:** nhóm theo `business_domain` (hoặc `section_name` trong frozen metadata, fallback `"Chưa phân loại"` / `"Uncategorized"`), xuất đủ cột `Total`, `PASS`, `FAIL`, `ERROR`, `BLOCKED`, `UNCERTAIN`, `CANCELLED`, `PENDING`, `NOT_EVALUATED`, `N/A`, `Pass Rate`, `Coverage`.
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
| **T09** | Reproducible Export Snapshot | Mỗi lần xuất tạo bản ghi bất biến trong `report_exports` kèm `frozen_template_json`, `template_hash`, `filters_json`, `evaluation_job_id`, **`source_manifest_json` + `source_manifest_hash` (chốt cứng danh sách `trace_evidence_ids[]`, `human_review_ids[]`, `run_snapshot_hash` tại thời điểm xuất)**, `row_count`, và giữ bất biến file `.xlsx` đã tạo (`artifact_ref_id`, `file_sha256` theo `SEC09`). Do `is_current` của trace/review có thể có bản ghi mới về sau, tải lại luôn phục vụ chính artifact `.xlsx` đóng băng kèm manifest đối chiếu. |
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
| 7 | `actual_chatbot_response` | `response.full_text` (đọc từ `raw_response_artifact_id` qua `ArtifactStore` khi sẵn có) → fallback `response.preview` (`turn_executions.response_preview`, gắn cờ metadata `source_state = "truncated_preview"`) → `trace.normalized_evidence.observed_response` | Phân biệt rõ full response vs truncated preview; trống `""` nếu không có |
| 8 | `card_render_object` | `trace.normalized_evidence.card_items` → `trace.selected_fields.card_items.value` | Serialize JSON (`ensure_ascii=False`) nếu có, trống `""` nếu thiếu |
| 9 | `custom_actual_chatbot_suggestion` | `trace.normalized_evidence.suggestions` → `trace.selected_fields.suggestions.value` | Serialize JSON/multiline nếu có, trống `""` nếu thiếu |
| 10 | `trace_id` | **Chỉ lấy canonical external trace ID:** `trace.matched_trace_id` (từ `turn_trace_evidences` với `is_current = TRUE` và `status IN ('collected', 'imported_offline', 'partial')`) | **Không** fallback sang internal `turn.id` hoặc `turn.trace_ref_id` chưa xác minh ngoài; nếu thiếu trả trống `""` với trạng thái `missing_external_trace` |
| 11 | `eval_final_status` | `verdict.resolved_status` (preset mặc định dùng `verdict_source = "qc_override_or_ai"`, đồng bộ cùng nguồn với cột 12–13; nếu người dùng đổi sang `qc_final_strict` thì case chưa review trả `NOT_EVALUATED`) | Không bao giờ tự chuyển thành `PASS` |
| 12 | `eval_pic` | Cùng nguồn thắng ở cột 11: nếu từ `human_reviews` → `review.reviewer_name` kèm nhãn `(QC cấp Case)` khi xuất mức Turn; nếu từ AI → `"AI (" + evaluation.evaluator_kind + ")"` | Trống `""` nếu `NOT_EVALUATED` |
| 13 | `eval_final_reason` | Cùng nguồn thắng ở cột 11: nếu từ `human_reviews` → `review.reason` (kèm `[QC cấp Case]` ở mức Turn); nếu từ AI → `evaluation.reason`; nếu lỗi thực thi → `turn.error_message` | Trống `""` nếu không có |

### 3.3. Quy tắc xử lý trạng thái Null / Missing / Invalid / Unknown & Bảo Vệ Blind Review Phía Server
- **Phân biệt rõ 3 trạng thái nguồn dữ liệu trong preview & metadata:**
  - `missing`: đường dẫn hợp lệ nhưng giá trị `null` hoặc khóa không tồn tại → ô Excel để trống `""` (không ghi `"None"`/`"null"`), ghi nhận vào `missing_cell_count`.
  - `invalid`: đường dẫn JSONPath sai cú pháp hoặc raw artifact JSON hỏng không parse được → đánh dấu `invalid_source_count` trong preview/export metadata, giữ nguyên thông báo lỗi rõ ràng mà không crash export.
  - `unknown`: dữ liệu không xác định được (ví dụ `cost_usd` / `usage_metadata_json` không có từ provider) → hiển thị `"Unknown"`, tuyệt đối không quy về `0`.
- **Phân biệt Full Response vs Truncated Preview:** Namespace `response.full_text` đọc nội dung đầy đủ từ `raw_response_artifact_id` qua `ArtifactStore`; chỉ fallback sang `response.preview` khi không có raw artifact và gắn cờ `truncated_preview` trong metadata preview.
- **Bảo vệ Blind Review bắt buộc ở phía Server (`enforce_blind_review_mask`):**
  - Mọi endpoint Phase 7 (`GET /report`, `GET /report/rows`, `POST /report/preview`, `POST /report/export`, `GET /report/exports`) **và cả tuyến tải artifact `GET /api/v1/artifacts/{artifact_id}`** khi truy cập artifact thuộc `report_exports` đều chạy chung một lớp kiểm tra server-side:
  - Nếu người dùng hiện tại đang có bất kỳ `ReviewQueueItem` ở trạng thái `pending` (`is_original_blind` chưa submit) cho `run_id` đó:
    - Chặn trả về / ẩn hoàn toàn `ai_verdict`, `ai_reason`, `ai_score`, `hybrid_ai`/`llm_judge` trên các item đang pending blind (`403 BLIND_REVIEW_PENDING` cho export/download chứa AI verdict, hoặc mask trường AI thành `[Ẩn — chờ đánh giá mù]` trên drill-down).
    - Không tồn tại bất kỳ đường dẫn thay thế (alternate route) nào làm rò rỉ nhãn AI của item đang chờ blind review.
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
        varchar default_verdict_source "hybrid_ai | rule_only | llm_judge | qc_final_strict | qc_override_or_ai"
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
        jsonb source_manifest_json "pinned trace_evidence_ids, human_review_ids, run_snapshot_hash"
        varchar source_manifest_hash "sha256"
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

### 6.3. Quy Trình Bàn Giao UAT Cho Người Dùng (Áp Dụng Ở P7.3–P7.4 — Chỉ Thiết Kế Ở P7.2)

Trước khi đóng P7.3 hoặc P7.4, hệ thống bắt buộc bàn giao gói UAT thực tế trên giao diện đang chạy (chờ người dùng nghiệm thu trực tiếp trước khi chốt closeout):

1. **Môi trường & Đường dẫn UI đã xác minh:**
   - URL cục bộ: `http://127.0.0.1:5178` (backend `http://127.0.0.1:8100`, 5 container Docker healthy, DB PostgreSQL 16 + Redis 7 giữ nguyên dữ liệu UAT).
   - Đường dẫn menu: Sidebar **`Chạy kiểm thử`** → chọn Run đã chạy trên FoodGo / target hiện có → bấm **`Xem báo cáo`** / **`Xuất Excel`** (hoặc tab workspace **`Báo cáo & xuất dữ liệu`**).
2. **Dữ liệu kiểm thử chuẩn bị sẵn:**
   - Ít nhất 1 lần chạy đã hoàn tất trên FoodGo hoặc target hiện có gồm: hội thoại multi-turn, metadata (`user_id`, `section_name`, `sheet_name`), trace (kèm cả case có trace và case thiếu trace để kiểm tra trạng thái missing), kết quả AI evaluation và ít nhất 1 ca đã chấm QC review + 1 ca đang chờ Blind Review.
3. **Các bước thao tác UAT cho người dùng:**
   - Bước 1: Mở Reporting Dashboard, đối chiếu Pass Rate, Coverage, tử số/mẫu số, phân bổ danh mục, P50/P95/P99 latency, Trace coverage và trạng thái `Unknown` cost; chuyển đổi giữa `hybrid_ai` / `rule_only` / `qc_final_strict` / `qc_override_or_ai`.
   - Bước 2: Mở modal **Xuất báo cáo Excel**, chọn **Preset Mentor (13 cột)** → bấm **Xem trước** (xác nhận 0 gọi bot/Judge) → bấm **Xuất .xlsx** → tải file về kiểm tra đúng 13 cột theo thứ tự và nhãn `(QC cấp Case)` ở mức Turn.
   - Bước 3: Tạo mới / nhân bản 1 **Custom Template** với các cột hoàn toàn khác (đổi tên cột, đảo thứ tự, ánh xạ nested JSON path, bật bộ lọc) → **Xem trước** → **Xuất .xlsx**.
   - Bước 4: Xác minh bảo vệ Blind Review (mục chưa submit blind không bị lộ AI verdict qua báo cáo, preview, export hay link tải artifact).
4. **Bằng chứng Read-Back bắt buộc kèm bàn giao:**
   - File `.xlsx` thực tế sinh từ engine cho cả **Mentor 13-column preset** và **Custom Template**.
   - Kết quả đọc ngược bằng `openpyxl` xác nhận chính xác danh sách header, số dòng, Unicode tiếng Việt, JSON lồng nhau và chống Formula Injection.
   - **Cổng chốt:** Dừng chờ xác nhận UAT của người dùng trước khi đánh dấu hoàn thành P7.3/P7.4.

---

## 7. Mở Rộng Smart Report Builder & Dynamic Field Discovery (R11–R14)

Bổ sung chính thức cho Phase 7.3 để người dùng QA/QC có thể vừa xuất chuẩn 13 cột Mentor trong 1 cú bấm, vừa mở rộng thêm các trường động thực sự tồn tại trong Trace/Metadata/Response mà không cần nhớ tên đường dẫn JSONPath:

1. **R11 — Dynamic Field Discovery (0 LLM, thuần deterministic):**
   - Endpoint `GET /api/v1/runs/{run_id}/report/discover-fields?row_granularity=turn|case` duyệt có giới hạn (`max_depth=5`, `max_fields=250`, `max_rows_scan=500`) trên các dữ liệu persisted của lần chạy (core, conversation, trace, evaluation, metadata, response).
   - Tự động tính `non_empty_count / total_scanned` (`coverage_ratio`), kiểu dữ liệu (`string`, `number`, `boolean`, `object`, `array`), `sample_value` đã redact, và cờ `is_exact` (xác nhận quét đủ 100% hay ước lượng trên 500 dòng đầu).
   - Bao gồm cả các trường đã cấu hình trong `TraceExtractionProfile` nhưng chưa có dữ liệu (`is_configured_missing=True`, `0/n`).
   - Tự động loại bỏ mọi key nghi ngờ secret (`api_key`, `authorization`, `password`, `secret`, `token`, `cookie`, `credential`) và **loại bỏ toàn bộ đường dẫn AI/eval** khi Blind Human Review đang pending.
2. **R12 — Gợi ý trường & cảnh báo dữ liệu thưa (Sparse / Missing):**
   - Các trường được nhóm theo nguồn (`core`, `conversation`, `trace`, `evaluation`, `metadata`, `response`) kèm tỷ lệ phủ `k/n (%)`, nhãn cảnh báo **Ít dữ liệu** (`coverage < 50%`) hoặc **Chưa có dữ liệu** (`0%`).
   - Không suy diễn bằng LLM; toàn bộ là thống kê deterministic từ dữ liệu đã lưu.
3. **R13 — 3 chế độ UX trong Smart Report Builder (`builder_mode`):**
   - `default_13`: **Mặc định Mentor (13 cột)** — xuất ngay 13 cột chuẩn Mentor theo đúng thứ tự `user_id`..`eval_final_reason`.
   - `expanded_13_plus`: **Mở rộng (13 cột + chọn thêm)** — khóa an toàn 13 cột Mentor gốc và cho phép tick chọn thêm trường bất kỳ từ Dynamic Field Discovery hoặc JSONPath thủ công.
   - `custom`: **Tùy biến hoàn toàn** — thêm/bỏ/đổi tên/đảo thứ tự mọi cột tự do.
4. **R14 — Tái sử dụng mẫu mở rộng giữa các lần chạy:**
   - Mẫu lưu trong `report_templates` (gồm cả `builder_mode`, `columns`, `verdict_source`, `row_granularity`, `filters`) có thể tái sử dụng cho các lần chạy khác trong cùng dự án.
   - Nếu lần chạy khác thiếu một trường đã chọn, preview và export hiển thị cảnh báo `diagnostics.missing_fields` và điền giá trị fallback an toàn thay vì gây lỗi crash.

---

## 8. Tách Luồng Kiểm Thử Tự Động Khỏi Blind Review & Smart Custom Export Cho Kiểm Thử Độc Lập (`VIEVALS-P07.3-REVIEW-DECOUPLING`)

### 8.1. Ghi Nhận Kết Quả Manual UAT P7.3 & Business Gap (AC01)
- **Technical UAT P7.3 (baseline `49437c5`):** Người dùng xác nhận **9/9 chức năng kỹ thuật PASS** (Reporting Dashboard, 3 chế độ Smart Report Builder, Dynamic Field Discovery, Preview, Template save/reuse, Immutable History/Hash, Excel single-line header, native numeric cells, formula guard, JSON & `_Payload_Overflow` chunking).
- **Business Gap ghi nhận từ phản hồi người dùng:**
  1. Ở thiết kế cũ, sự tồn tại của một hàng đợi Blind Review chưa hoàn tất (hoặc OJT Gate `PENDING`) khóa cứng toàn bộ việc xem/xuất báo cáo AI thông thường và làm Run Detail hiển thị trạng thái `Pending Blind Review` / `BLIND_LOCKED` dù người dùng chỉ muốn kiểm thử tự động bình thường.
  2. Chưa có cơ chế **Direct QC** trên lần chạy thường (phải tạo phiên Blind Review trước).
  3. Trang **Kiểm thử độc lập (`ReviewsView`)** chưa có CTA **Smart Custom Export** tái sử dụng chung engine báo cáo cho phiên Blind Review đã hoàn tất hợp lệ.

### 8.2. Kiến Trúc Tách Luồng Đã Chuẩn Hóa (R02–R14)
1. **Blind Review tùy chọn (mặc định OFF cho luồng thường):**
   - Lần chạy mới hoàn tất (`execution_status = completed`) luôn hiển thị đầy đủ kết quả AI (`hybrid_ai`, `rule_only`, `llm_judge`) và cho phép xem Dashboard, Preview, Discovery, Export `.xlsx` bình thường — **không bị khóa** bởi phiên Blind Review ở lần chạy khác, của người dùng khác, hoặc OJT Gate `PENDING`.
   - Tách bạch 3 trạng thái độc lập trên API và UI: `execution_status` (Thực thi), `evaluation_status` (Đánh giá AI), `human_review_status` (QC: `none`, `direct_qc`, `blind_pending`, `blind_submitted`, `qc_finalized`, `excluded`).
2. **Direct QC trên lần chạy thường (R06, Migration `0013_phase73_review_decoupling`):**
   - `human_reviews.queue_item_id` cho phép `NULL` cho bản ghi `review_kind = "direct_qc"`, `is_original_blind = False`.
   - API: `GET /api/v1/runs/{run_id}/direct-qc` và `POST /api/v1/runs/{run_id}/case-executions/{case_exec_id}/direct-qc` (hỗ trợ OCC `expected_review_count`, `idempotency_key`, chặn `409 BLIND_REVIEW_ACTIVE` nếu chính user đó đang có pending blind cho case này).
   - Không sửa dữ liệu AI frozen và **không tính vào chỉ số Agreement / Calibration / OJT Gate độc lập**.
3. **Bảo vệ Blind Review theo phạm vi reviewer & mẫu + Rút/Hủy phiên an toàn (R07):**
   - `get_blind_locked_case_ids_for_user` chỉ khóa các `case_execution_id` thuộc `ReviewQueue` có `status == "active"`, `created_by == user_id`, và chưa được user submit `is_original_blind = True`.
   - Người dùng khác hoặc các ca nằm ngoài tập mẫu blind không bị ảnh hưởng.
   - API `POST /api/v1/projects/{project_id}/review-queues/{queue_id}/cancel` cho phép chính người tạo rút/hủy phiên đang `active` (chuyển `status = "cancelled"`, giữ nguyên lịch sử đã submit, không xóa dữ liệu và không giả hoàn tất), trả lại luồng báo cáo thường ngay lập tức.
4. **Smart Custom Export cho phiên Kiểm thử độc lập đã hoàn tất (R11–R14):**
   - Tái sử dụng 100% `vieval_core.reporting`, `report_service`, `ReportTemplate`, `ReportExport` (bổ sung `report_context = "independent"` và `review_queue_id` trong migration `0013`) và `ReportTemplateModal`.
   - Endpoints mới:
     - `GET /api/v1/review-queues/{queue_id}/report/discover-fields`
     - `POST /api/v1/review-queues/{queue_id}/report/preview`
     - `POST /api/v1/review-queues/{queue_id}/report/export`
     - `GET /api/v1/review-queues/{queue_id}/report/exports`
   - Server-side gate `_require_completed_independent_queue`: chặn tuyệt đối phiên chưa hoàn tất (`403 INDEPENDENT_SESSION_INCOMPLETE`) và phiên đã hủy (`409 INDEPENDENT_SESSION_CANCELLED`) trên cả discovery, preview, export, download và `/api/v1/artifacts/{id}`.
   - Namespace `independent.*` cung cấp đầy đủ trường đối chiếu theo đúng phạm vi phiên: `blind_verdict/reason/pic/submitted_at`, `qc_final_*`, `ai_source/verdict/score/reason`, `agreement_status` (`AGREE`/`FALSE_PASS`/`FALSE_FAIL`/`NOT_COMPARABLE`), `sample_kind`, `stratum_key`, `sampling_seed/strategy`.

---

## 9. Chuẩn hóa Độ trung thực Dữ liệu Xuất & Mẫu Mặc định 14 cột (Phase 7.3 — Export Data Fidelity)

Sau vòng kiểm thử thủ công UAT của `VIEVALS-P07.3-REVIEW-DECOUPLING` (6/7 PASS: `RT01–RT05`, `RT07`; `RT06 FAIL` trên live run FoodGo thực `40 cases / 52 turns`), tài liệu và kiến trúc xuất báo cáo được chuẩn hóa như sau:

1. **Nguyên nhân gốc đã xác nhận trên dữ liệu thực PG16 (`40 cases / 52 turns`):**
   - `actual_chatbot_response` từng trả nguyên Langflow JSON wrapper từ `raw_response_artifact_id` thay vì văn bản trả lời cuối của trợ lý.
   - `sheet_name` (`variables_json.source_sheet`), `user_id` (`variables_json.input_metadata.user_id`), và `custom_precond` (`TestTurn.preconditions_json`) bị bỏ trống do lệch đường dẫn khóa.
   - Mức `Case` trước đó ghép `first_turn` (Input/Expected) với `last_turn` (Actual), làm rơi toàn bộ các turn giữa (ví dụ `FG-MT-01` có 3 turn bị mất Turn 2 và lệch cặp Input 1 ↔ Actual 3).
   - Các bản ghi kỹ thuật `__case_aggregate__` / `__turn_aggregate__` bị nhận nhầm thành rule deterministic và che khuất lý do nghiệp vụ của LLM Judge (`rubric_helpfulness`) trong `eval_final_reason`.
   - Thiếu cột `actual_tool_calls` trong mẫu mặc định, và nhãn giao diện còn dùng tên nội bộ `"Mentor 13"`.

2. **Mẫu Mặc định 14 cột (`builtin:default_14_columns`, tên hiển thị `"Mặc định"` / `"Default"`):**
   - Thứ tự cố định 14 cột: `user_id`, `section_name`, `custom_precond`, `custom_nlp_sample`, `custom_nlp_expected_dialog`, `sheet_name`, `actual_chatbot_response`, `card_render_object`, `custom_actual_chatbot_suggestion`, `actual_tool_calls`, `trace_id`, `eval_final_status`, `eval_pic`, `eval_final_reason`.
   - Giữ tương thích ngược cho `builtin:mentor_13_columns` và toàn bộ template đã lưu trong DB; không chỉnh sửa/xóa các `ReportExport` đã tồn tại.

3. **Trích xuất chuẩn hóa (Zero target/Judge calls, không bịa dữ liệu):**
   - `extract_canonical_response_text` (dùng chung cho cả `Turn` và `Case`): trích văn bản trợ lý cuối từ Langflow envelope (`outputs[*].outputs[*].results.message`), REST JSON hoặc plain text; tuyệt đối không xả raw JSON wrapper vào `actual_chatbot_response` (raw JSON vẫn giữ nguyên tại `response.raw_json` để chọn ở chế độ Mở rộng/Tùy biến).
   - `extract_verified_tool_calls`: trích danh sách tên tool theo đúng thứ tự và bảo toàn lặp lại từ trace đã lưu (`last_turn_tools`, `full_trace.spans[*].outputs.*.data.trace.tools_called`, `TOOL` spans/observations, `turn_facts`); phân biệt rõ `[]` (trace đã thu thập, xác nhận không gọi tool) với rỗng `""` (thiếu/chưa cấu hình trace); không bao giờ suy đoán từ văn bản trả lời.

4. **Đồng nhất chuyển đổi mức `Case` / `Turn` & Gộp đa lượt thẳng hàng:**
   - Đổi `row_granularity` giữa `turn` và `case` trên giao diện giữ nguyên chế độ cột, danh sách/thứ tự/tiêu đề cột, formatter và `verdict_source`.
   - Ở mức `Case`: ca 1 turn hiển thị sạch (không tiền tố thừa `[Turn 1]`); ca nhiều turn gom đủ mọi turn theo `(turn_index, id)` với định dạng thẳng hàng `[Turn N] ...` cho văn bản (`custom_nlp_sample`, `custom_nlp_expected_dialog`, `actual_chatbot_response`, `custom_precond`, `trace_id`, `eval_final_reason`) và mảng JSON hợp lệ `[{"turn_index": N, "value": ...}]` cho trường cấu trúc (`actual_tool_calls`, `card_render_object`, `custom_actual_chatbot_suggestion`).

5. **Nhất quán nguồn kết luận (`eval_final_status` / `eval_pic` / `eval_final_reason`):**
   - Loại trừ `__case_aggregate__` và `__turn_aggregate__` khỏi tập rule deterministic; `rule_only` trả `NOT_EVALUATED` trung thực nếu run không có rule deterministic.
   - `hybrid_ai` / `qc_override_or_ai` / `llm_judge` luôn ưu tiên lý do nghiệp vụ thực tế của QC hoặc LLM Judge / Rule (theo từng `[Turn N]` ở mức Case khi cần) thay vì câu tổng hợp kỹ thuật chung chung.

---

## 10. Chuẩn hóa Định danh Ca kiểm thử, Nhóm Nghiệp vụ & Mapping Trường Cấu trúc (Phase 7.3 — R21–R27)

1. **Tách biệt `section_name` (nhóm nghiệp vụ) khỏi `sheet_name` (tên worksheet) — R21:**
   - Khi workbook được import ở phiên bản trước, cột `category` được lưu vào `TestCase.title` trong khi `TestCase.business_domain` bị gán bằng tên worksheet (`"Test data"`).
   - `_extract_case_identity` phân biệt rõ nguồn theo provenance: ưu tiên `section_name` do người dùng cấu hình rõ ràng (`explicit_section`) → `category` (`explicit_category`) → `business_domain` khác tên sheet (`business_domain`) → fallback sang `TestCase.title` khi `business_domain == source_sheet` (`legacy_sheet_fallback_to_case_category`). Trên run FoodGo 40/52 thực tế, 7 nhóm nghiệp vụ khớp chính xác `normal_business` (10/10), `multi_turn` (8/17), `tool_calling` (6/6), `invalid_input` (5/5), `guardrail_injection` (5/5), `out_of_scope` (3/3), `session_reset` (3/6), đồng thời `sheet_name` giữ nguyên `"Test data"`.

2. **Mẫu Mặc định 15 cột (`builtin:default_15_columns`, tên `"Mặc định"`) — R22:**
   - Đặt **`case_key`** (`case.case_key`, mã nghiệp vụ gốc như `FG-MT-01`) ở cột đầu tiên, theo sau là 14 cột chuẩn (`user_id` … `eval_final_reason`).
   - Giữ tương thích ngược hoàn toàn cho `builtin:default_14_columns`, `builtin:mentor_13_columns`, mọi template đã lưu và mọi `ReportExport` bất biến trước đó.

3. **Trường định danh an toàn trong Dynamic Discovery — R23:**
   - Cung cấp rõ ràng và không trùng lặp: `case.case_key` (mã nghiệp vụ), `case.case_id` (UUID `TestCase`), `case.case_execution_id` (UUID `CaseExecution`), `case.conversation_key`, và `turn.turn_index` (`int` ở mức Turn; mảng có thứ tự `[1, 2, ...]` ở mức Case).

4. **Mapping có cấu hình theo Target/Trace Profile cho `card_render_object` & `custom_actual_chatbot_suggestion` — R25–R27 (đã gia cố F01–F04 tại `76a7b86`):**
   - Fallback sang `TestCase.title` cho `section_name` yêu cầu chứng cứ legacy importer rõ ràng (`sheet_name` có mặt, `business_domain == sheet_name`, `source_sheet == sheet_name`, và `source_row_numbers` không rỗng); explicit `section_name` luôn được giữ nguyên kể cả khi trùng `sheet_name`.
   - Đọc đường dẫn an toàn (`resolve_field_value`, không `eval`/`exec`, chặn khoá bí mật, áp dụng `redact_sensitive_data`, kiểm tra cấu trúc `dict`/`list`) từ `TargetVersion.config_json.response_mapping` (`card_render_object_path` / `suggestion_path`) và `TraceExtractionProfile.fields` (`category` = `cards`/`suggestions`) **theo đúng `extraction_profile_id` của từng turn** (không gộp toàn cục), có gating `VALID_TRACE_STATUSES` trước khi đọc `trace`/`full_trace`.
   - Bảo toàn trạng thái chẩn đoán riêng biệt từng turn trên cả mức Turn và mức Case (`extracted_configured_*`, `extracted_response`, `extracted_trace`, `configured_path_missing`, `configured_value_null`, `configured_value_empty`, `malformed_standard_field`, `invalid_mapping_shape`, `secret_blocked`, `missing_trace`, `not_supplied`).
   - Kiểm toán toàn bộ 52/52 turns thực tế của FoodGo trên PG16 (raw response, final component, `message.data`, `content_blocks=0/52`, `selected_fields`, `full_trace` spans, `agent_result.data` chỉ có `['reply', 'session_id', 'trace', 'user_id']`, cấu hình profile, và 41/52 tool outputs không bị dựng thành card) xác nhận 2 cột giữ trống trung thực với `not_supplied`.
   - **Kết quả đóng Phase 7:** Sau khi áp dụng `76a7b86`, người dùng xác nhận **Manual UAT RT06 Retest 10/10 PASS** (tổng kết Reporting **9/9 PASS**, Review Decoupling **7/7 PASS**, 0 lỗi UAT mở). Xem hồ sơ đóng pha và bàn giao Phase 8 tại `docs/planning/PHASE_7_CLOSEOUT.md`.
