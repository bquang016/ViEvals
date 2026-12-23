# ViEvals — Phase 4 Integration Contracts & Extension Points

> **Task ID:** `VIEVALS-P04.0` (QA/QC Format & Integration Preparation)  
> **Tham chiếu:** `ROADMAP.md` v1.2, `DECISION_REGISTER.md` (`ADD-P40-ROADMAP-V12`, `PD01–PD06`, `DT03–DT11`, `EX02/13/15`, `AR21`, `GUX01–GUX08`, `FIN09/12/24`).  
> **Phạm vi:** Tài liệu hóa hợp đồng dữ liệu thực thi của **Phase 4.0**, đồng thời định nghĩa **extension point contracts** (KHÔNG triển khai runtime) cho **Phase 4.2 (Trace Collector)** và **Phase 7 (13-Column Report Output)**.

---

## 1. Phase 4.0 — QA/QC Format & Integration Preparation Contract (`CP01–CP10`)

### 1.1. Multi-sheet Excel Importer & Provenance (`CP01`)
- Không tự động chọn `wb.active` làm mặc định ẩn. Importer phải liệt kê toàn bộ tên sheet theo thứ tự workbook, cho phép chọn sheet đích và dòng header (`header_row >= 1`), xem trước cấu trúc trước khi biên dịch.
- Bảo toàn provenance cho từng dòng: `source_filename`, `source_checksum_sha256`, `source_sheet`, `source_row_number`, `source_columns`, `raw_row_key`, `raw_fields`, `unmapped_fields`.
- **Bảo toàn header & bảng phụ không mất mát (`IA402-01`):** `_read_sheet_table()` và các parser cho `PRECONDITIONS` / `Traceability` phát hiện header trùng (exact hoặc chuẩn hóa case → `DUPLICATE_HEADER`), ô có dữ liệu ở cột không header (`UNHEADED_COLUMN_DATA`), khóa trùng hoặc thiếu khóa trong `PRECONDITIONS` (`DUPLICATE_PRECONDITION_REF`, `PRECONDITION_MISSING_KEY`), và sheet phụ lỗi cấu trúc (`MALFORMED_TRACEABILITY_SHEET`). Mọi giá trị theo vị trí cột gốc được bảo toàn raw, không âm thầm drop hay last-wins và chặn publish cho tới khi xử lý.

### 1.2. Versioned Import Profiles & Company 6-Field Template (`CP02–CP04`)
- `ImportProfile` được lưu theo project và có phiên bản (`profile_key`, `version_number`). Cập nhật hoặc tạo phiên bản profile mới **không bao giờ làm thay đổi** `DatasetVersion` đã publish (`DT06`).
- Template 6 cột (dạng cấu hình, **không hardcode vào Core**):
  - `id` → `raw_row_key` / `external_case_key` (không coi `id` dòng hay `user_id` là `conversation_id` duy nhất).
  - `section_name` → `title` / `section_name`.
  - `custom_preconds` (alias: `custom_precond`) → khai báo precondition / session boundary / metadata ref.
  - `custom_nlp_sample` → `input_payload`.
  - `custom_nlp_expected_dialog` → `expected_behavior`.
  - `flow` → `expected_flow` (tách biệt hoàn toàn với `observed_trace_flow`).
- **Alias Conflict Validation (`CP04`):** Nếu cả `custom_precond` và `custom_preconds` cùng xuất hiện trong một sheet/dòng với giá trị mâu thuẫn hoặc mơ hồ, hệ thống phát sinh lỗi blocking `ALIAS_CONFLICT`, tuyệt đối không chọn ngầm, không remap âm thầm, không xóa cột chưa map (`unmapped_behavior = "preserve_raw"`).

### 1.3. No-code Metadata Schema Profiles (`CP05`, `PD01`)
- Hỗ trợ kiểu đệ quy: `string`, `number`, `integer`, `boolean`, `null`, `object` (nested), `array`, kèm `required`, `nullable`, `default`.
- Kiểm tra kiểu nghiêm ngặt (`bool` không được chấp nhận là `integer`/`number`).
- Đồng bộ hai chiều lossless giữa Visual Schema Builder và JSON Schema (`GUX04`).
- **Tách biệt 3 lớp metadata:**
  1. `input_metadata`: metadata khai báo ở dữ liệu đầu vào / dataset / case.
  2. `request_metadata`: metadata đã render vào payload gửi target.
  3. `observed_trace_metadata`: metadata quan sát được từ trace (Phase 4.2, không bao giờ ghi đè `input_metadata`).
- **Thứ tự ưu tiên (`PD01`):** `test_case > dataset_version > target_default`. Hợp nhất sâu (deterministic deep merge) cho nested object; phát hiện và báo lỗi `METADATA_TYPE_COLLISION` khi hai tầng có kiểu không tương thích.

### 1.4. Precondition Builder & Session Boundary Compilation (`CP06`, `PD02`)
- Ngữ pháp marker hoàn toàn cấu hình được trong `SessionBoundaryPolicy` (Core **không hardcode** chỉ `$RESET`).
- Ngữ nghĩa đã xác nhận từ mentor cho template công ty:
  - `$RESET` (hoặc marker cấu hình tương đương) mở một **hội thoại (session) mới cô lập hoàn toàn**, không kế thừa ngữ cảnh trước đó.
  - Dòng không có reset marker **tiếp nối hội thoại ngay trước đó** theo đúng thứ tự dòng trong **cùng một sheet** (không xuyên sheet).
  - Hai dòng có cùng `user_id` nhưng đều mang `$RESET` phải được biên dịch thành **2 hội thoại độc lập**.
  - `_USER_METADATA_*` (hoặc prefix cấu hình được) tham chiếu JSON tương ứng trong sheet `PRECONDITIONS` / alias cấu hình.
- **Chính sách thiếu ranh giới đầu tiên (`P40-AC32`):** Khi dòng đầu tiên không có reset marker, mặc định yêu cầu chính sách tường minh (`missing_initial_boundary_policy = "require_explicit_policy"` → báo lỗi blocking `MISSING_INITIAL_BOUNDARY`, không tự động gom nhóm ngầm).
- **Unknown markers / references (`PD02`):** Giữ nguyên raw token, đánh dấu blocking để chặn publish; tuyệt đối không thực thi session/API/fixture trong Phase 4.0.
- **Thay đổi metadata giữa chừng trong cùng hội thoại:** Bề mặt cảnh báo/validation `MID_CONVERSATION_METADATA_CHANGE` thay vì suy đoán hợp đồng `session_id` của target.

### 1.5. Traceability Mapping (`CP07`, `PD05`, `IA402-02`)
- Liên kết nhiều-nhiều (`many-to-many`) có phiên bản giữa `rule_id` / `requirement_id` / `expected_flow` / `expected_behavior_ref` với `conversation_key` và `turn_index`, bảo toàn `source_sheet` và `source_version`.
- **Phân giải phạm vi chặt chẽ (`scope`):** Hỗ trợ 4 phạm vi tường minh `row` | `conversation` | `flow` | `global`. Liên kết gắn theo dòng (`row` / `case_id`) **chỉ khớp đúng dòng đó**, tuyệt đối không tự mở rộng sang dòng khác cùng `expected_flow`. Scope không hợp lệ (`INVALID_TRACEABILITY_SCOPE`), mâu thuẫn (`AMBIGUOUS_TRACEABILITY_SCOPE`), hoặc tham chiếu không khớp dòng nào (`UNRESOLVED_TRACEABILITY_REF`) tạo lỗi blocking.
- `expected_flow` luôn tách biệt với `observed_trace_flow`.

### 1.6. Target Payload Mapping, Per-Turn Validation & Zero-Network Dry Preview (`CP08`, `IA402-05`)
- Dựa trên adapter config Phase 2 (`rest` / `langflow`), hỗ trợ map trường lồng nhau (dot-path), kiểm tra `required`, kiểu dữ liệu, phát hiện xung đột đường dẫn lồng nhau (`PAYLOAD_TARGET_PATH_COLLISION`), đồng bộ No-code ↔ JSON, và chặn embedded credentials.
- Dry preview sử dụng session placeholder (`{{DRY_RUN_SESSION_NEW:...}}` cho turn 1 / `{{DRY_RUN_SESSION_CONTINUE:...}}` cho turn `>= 2`), **0 network calls**, không gọi API tạo/reset session thật.
- **Xác thực đầy đủ mọi turn & Authoritative Publish Guard:** Cả `workbook/preview`, `workbook/commit-draft` và `datasets/{id}/publish` đều chạy `validate_all_turns_payload_mapping()` trên **toàn bộ conversation và mọi turn** của bản nháp hiện hành (không chỉ mẫu turn đầu; sửa bản nháp sau commit không thể lách bằng preview cũ).

### 1.7. Project Isolation, COW Preservation, Blocking Publish Guard & Immutable Snapshot (`CP09`, `PD03`, `PD06`, `IA402-03`, `IA402-04`, `IA402-05`)
- Mọi `import_profile_id`, `metadata_schema_id`, `payload_mapping_id` được kiểm tra quyền sở hữu project và tính tương đương với inline config (nếu truyền đồng thời) **trước khi ghi DB/artifact** (`404` sanitized cho cross-project, `409 *_CONFLICT` khi inline mâu thuẫn ID).
- **Copy-on-Write (`create_new_draft_copy_on_write`):** Khi tạo bản nháp mới từ phiên bản đã publish, `DatasetIntegrationConfig` được nhân bản độc lập sang bản nháp mới (`is_immutable = false`, `frozen_snapshot_json = null`) trong khi bản cha đã publish giữ nguyên tính bất biến.
- Lưu draft cho phép giữ toàn bộ dòng (kể cả dòng có lỗi validation) kèm `source_checksum_sha256` và raw provenance.
- Publish bị chặn (`409` / `can_publish = false`) nếu còn bất kỳ lỗi blocking nào (JSON lỗi, kiểu sai, header trùng/không header, xung đột alias, ref chưa phân giải, trùng external key, thiếu initial boundary policy, lỗi payload mapping ở bất kỳ turn nào).
- Khi publish thành công, `DatasetVersion` đóng băng chính xác cấu hình hiệu lực (`source: "persisted" | "inline"`, không null-drop inline config) vào `frozen_snapshot_json` và `content_hash` SHA-256.
- **Hợp đồng xử lý raw payload lỗi cú pháp:** Mẫu output TXT của mentor có `card_render_object` JSON bị lỗi do ký tự điều khiển (control char); hệ thống bảo toàn nguyên văn raw string + ghi nhận `parse_status = "malformed_json"` thay vì âm thầm ép `null` hoặc giả định API hỏng.

### 1.8. Dual Synthetic Mock Targets (`CP10`, `PD04`, `FIN09`)
1. **FoodGo-style Synthetic Mock Target:** REST/Langflow schema mô phỏng chatbot đặt đồ ăn có `external_user_id`, `language`, `current_location {lat, long, title}` (toàn bộ dữ liệu giả lập synthetic, không chứa tọa độ/ID/URL thật).
2. **IT Helpdesk Assistant JSON Target (`DR-06` Proposed Default):** Target JSON AI độc lập hoàn toàn, **không phụ thuộc FoodGo hay Langfuse**, schema request/response tách biệt (`ticket_context {employee_id, department, priority, device_os}`, `query` → `resolution_summary`, `suggested_kb_articles`, `escalation_required`), dùng marker cấu hình riêng `#NEW_TICKET_SESSION`.

---

## 2. Phase 4.2 Extension Point — Trace Collector Contract (KHÔNG triển khai runtime ở P4.0)

> Giữ nguyên toàn bộ phạm vi & ràng buộc **`TC01–TC14`** cho Phase 4.2.

- **Tách biệt kiến trúc (`TC01`):** `TraceConnector` độc lập hoàn toàn với `TargetAdapter`; hỗ trợ mock Langfuse trước, không ép Core phụ thuộc cứng Langfuse.
- **Tương quan & Thu thập (`TC02–TC06`):** Liên kết trace theo `run_id`, `case_id`, `conversation_key`, `turn_index`, `trace_id`/`session_id`; bounded polling/retry/refetch chỉ đọc trace, **tuyệt đối không replay lời gọi target**.
- **Trường trích xuất cấu hình được (No-code Extraction):**
  - `prompt_chars` (số ký tự prompt — **không phải tokens**),
  - `card_items`,
  - `turn_facts`: `{intent, info_user_gave, bot_offered, bot_asked, status}`,
  - `flow` (lưu thành `observed_trace_flow`, **không bao giờ ghi đè `expected_flow`**),
  - `last_turn_tools`,
  - và các trường bằng chứng cấu hình tùy ý (exact extraction paths sẽ chốt khi có tài liệu/mẫu trace thật ở P4.2).
- **Bằng chứng bất biến & Trạng thái thiếu (`TC07–TC14`):**
  - Lưu song song `raw_trace` (bất biến) + `normalized_evidence` + `provenance` + `parse_status`.
  - Thiếu bằng chứng được đánh dấu tường minh (`missing_evidence_flags`), phục vụ `L01` (`NOT_EVALUATED`) ở Phase 5.
  - Hỗ trợ offline trace import (`EX15`), secret masking, PII redaction và kiểm soát quyền đọc dữ liệu raw (`SEC05`).

---

## 3. Phase 7 Extension Point — 13-Column Report Output Contract (KHÔNG triển khai runtime ở P4.0)

- Báo cáo xuất sau thực thi là artifact tách biệt với workbook đầu vào, gồm **13 cột chuẩn hóa** + các cột trace mở rộng cấu hình được:
  1. `user_id`
  2. `section_name`
  3. `custom_precond`
  4. `custom_nlp_sample`
  5. `custom_nlp_expected_dialog`
  6. `sheet_name`
  7. `actual_chatbot_response`
  8. `card_render_object` (bảo toàn raw + `parse_status` nếu gặp control char)
  9. `custom_actual_chatbot_suggestion`
  10. `trace_id`
  11. `eval_final_status`
  12. `eval_pic`
  13. `eval_final_reason`
- **Quy tắc ngữ nghĩa:**
  - Hai dòng output mẫu cùng `user_id` đều có `$RESET` (ví dụ 1 pass / 1 fail quy tắc thời tiết O1) được đối chiếu như 2 hội thoại độc lập.
  - Verdict nhập từ file ngoài có `provenance = "imported_external_unknown"` — **không bao giờ tự gắn nhãn là AI verdict hay Human blind review verdict** (`HV01`, `HV02`).

---

## 4. Giới Hạn Hiện Tại & Quyết Định Còn Mở (Known Limitations)

1. **Workbook công ty gốc chưa cung cấp:** Phase 4.0 chỉ xác minh bằng bộ synthetic fixtures; không tuyên bố full compatibility certification với file thật chưa kiểm chứng.
2. **Chưa có Execution / Trace / Judge / Report runtime:** P4.1, P4.2, P5, P6, P7 giữ nguyên ngoài phạm vi P4.0.
3. **Pending Decisions & Debt giữ nguyên:**
   - `DR-04`: Live cloud allowlist & live smoke budget (**Pending**; P4.0 duy trì `$0` / 0 live calls).
   - `DR-06`: IT Helpdesk Assistant JSON Target là proposed default synthetic cho P4.0; ngưỡng Quality Gate P7 giữ **Pending**.
   - `L01–L05`: Giữ **Pending** theo đúng phase đích; `L06`: Verified subject to regression.
   - Phase 2 Provider OCC technical debt (`update_provider` / `rotate_provider_key_encryption`) giữ nguyên ghi nhận trước multi-user/live cloud.
