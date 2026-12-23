# ViEvals — API Contract Specification (`/api/v1`)

> **Phiên bản:** 1.3 (Phase 3 — đồng bộ endpoints thực tế Phase 1 + Phase 2 + Phase 3 Datasets/Cases/Turns/Import-Export/Variables/Resources/Suites; giữ nguyên hợp đồng Phase 4+)  
> **Tham chiếu quyết định:** `AR15–AR17`, `SEC01–SEC08`, `FIN01–FIN08`, `EX08–EX15`, `EV01–EV15`, `HV01–HV06`, `MET09–MET12`.

---

## 1. Quy Ước Chung (`AR16`, `AR17`, `DR-03A`, `DR-03D`, `R06`, `R09`)

- **Base URL:** `/api/v1` (mặc định host publish `127.0.0.1` ở chế độ local-first — `RES04`, `R06`).
- **OpenAPI 3.1 & Codegen (`DR-03D`):** FastAPI xuất OpenAPI 3.1 schema chuẩn; Frontend dùng **`openapi-typescript` + typed HTTP client** kèm `credentials: "include"`, header `X-CSRF-Token`, và error wrapper chuẩn hóa (`AR17`).
- **Authentication & CSRF (`DR-03A`, `R06`):** Local account login cấp **HttpOnly Session Cookie** (`SameSite=Lax`) có expiry/revocation/rotation. Mọi endpoint state-changing (`POST`/`PUT`/`PATCH`/`DELETE`) bắt buộc kiểm tra `X-CSRF-Token` + `Origin`/`Referer`. Mọi endpoint tài nguyên dự án đều kiểm tra quyền sở hữu `project_id`.
- **Correlation ID (`AR22`):** Mọi response đính kèm header `X-Correlation-ID`.
- **Pagination chuẩn:** `?page=1&page_size=50` trả về `{ "items": [...], "total": 120, "page": 1, "page_size": 50 }`.

### Error Schema Chuẩn Hóa & Validation Redaction (`AR16`, `F02`)
- Mọi lỗi 422 (`VALIDATION_ERROR`) chỉ trả danh sách `{ "code", "loc", "message" }` đã chuẩn hóa — **tuyệt đối không trả `input` gốc, `ctx`, hay raw exception** để tránh lộ mật khẩu/API key/token/PII qua response hoặc log; luôn bảo toàn `correlation_id` trong body và header `X-Correlation-ID`.
```json
{
  "error": {
    "code": "JUDGE_PREFLIGHT_UNAVAILABLE",
    "message": "Model hoặc API key của Judge không khả dụng.",
    "details": {
      "provider_profile_id": "uuid",
      "health_status": "auth_failed",
      "allowed_actions": ["fix_provider_config", "confirm_run_without_judge"]
    },
    "correlation_id": "corr_8f2a9c10"
  }
}
```

---

## 2. Danh Mục Endpoint Chính

### 2.1. Auth & System (`SEC01`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/v1/auth/csrf` | Cấp hoặc bảo toàn CSRF token (không ghi đè làm hỏng session đang hoạt động — `F05`). |
| `POST` | `/api/v1/auth/login` | Đăng nhập local account (thu hồi session cũ nếu có, xoay session + CSRF token). |
| `POST` | `/api/v1/auth/change-password` | Đổi mật khẩu, thu hồi mọi session cũ và cấp session + CSRF mới. |
| `POST` | `/api/v1/auth/logout` | Đăng xuất / thu hồi session. |
| `GET` | `/api/v1/auth/me` | Lấy thông tin user hiện tại & locale (`vi`/`en`). |
| `GET` | `/api/v1/health` & `/api/v1/health/ready` | Liveness & Readiness check (PostgreSQL, Redis, SecretStore). |

### 2.2. Overview, Audit, Projects, Allowlist, Targets & Versions (`P05`, `UX05–06`, `EX12`, `M03–M06`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/v1/overview` | Trả số liệu tổng quan thực từ PostgreSQL (projects, targets, providers, recent mock jobs, recent audit logs). |
| `GET` | `/api/v1/audit-logs` | Truy vấn append-only sanitized audit trail (hỗ trợ filter `project_id`, `limit`). |
| `GET / POST` | `/api/v1/projects` | Liệt kê (`?include_archived=false`) / tạo project (hỗ trợ `template_id`: `blank` / `foodgo_langflow` / `synthetic_json_rest`). |
| `POST` | `/api/v1/projects/import/preview` & `/import/commit` | Preview & commit JSON config import fail-closed, atomic (cấm plaintext secret và cấm bind `secret_ref_id` từ project khác — `M03`/`M04`). |
| `GET / PATCH` | `/api/v1/projects/{project_id}` | Xem / cập nhật metadata, `data_classification`, `retention_days`, `default_policy`, `quality_gate`. |
| `POST` | `/api/v1/projects/{project_id}/archive` | Soft-archive project (bảo toàn lịch sử, không hard delete). |
| `GET / POST / DELETE` | `/api/v1/projects/{project_id}/provider-allowlist` (`/{provider_profile_id}`) | Quản lý allowlist shared provider profiles & optional `allowed_model_ids` theo project (`SEC04`). |
| `GET / POST` | `/api/v1/projects/{project_id}/targets` | Liệt kê / tạo Target (`chatbot`/`agent`/`rag`/`workflow`, `rest`/`langflow`, `test`/`staging`/`production`). |
| `PATCH` | `/api/v1/targets/{target_id}` | Cập nhật metadata Target (`name`, `description`, `environment`, `allow_production_run`). |
| `GET / POST` | `/api/v1/targets/{target_id}/versions` | Liệt kê / tạo `TargetVersion` bất biến mới (SHA-256 `config_hash`, strict credential-safe schema `M04`, scoped `secret_ref_id` `M03`). |
| `POST` | `/api/v1/targets/{target_id}/versions/{version_id}/test-connection` | Kiểm tra kết nối tới `TargetVersion` qua `NetworkGuard` IP-pinned (`M02`/`R04`) & scoped secret resolution (`M03`), chặn production ở Phase 2. |

### 2.3. Shared Provider Profiles, Dynamic Discovery & Health Check (`FIN01–04`, `RES05`, `P2.10–12`, `M01`, `M05`, `FH01–FH03`, `OC01`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET / POST` | `/api/v1/providers` | Liệt kê (chỉ `masked_key_preview`, `base_url` được sanitize an toàn trên read, không plaintext) / tạo provider profile cho 5 loại first-class (`openai`, `anthropic`, `gemini`, `deepseek`, `openai_compatible`), mã hóa AES-256-GCM duy nhất; chặn `base_url` chứa credential (`PROVIDER_BASE_URL_UNSAFE`). |
| `PATCH` | `/api/v1/providers/{provider_id}` | Cập nhật metadata/endpoint/policy/credentials/enable-disable; chặn `base_url` chứa credential trước khi lưu; tăng `state_generation` (và `credential_revision` + vô hiệu hóa catalog cache khi đổi key/endpoint hoặc disable — `M05`, `FH03`, `OC01`). |
| `POST` | `/api/v1/providers/{provider_id}/rotate-key` | Xoay vòng mã hóa AES-256-GCM (`key_version`) cho credential `encrypted_db` và tăng `state_generation`. |
| `GET` | `/api/v1/providers/{provider_id}/models` | Lấy cached model catalog theo profile kèm cờ `is_stale`, `credential_revision`, `provenance`. |
| `POST` | `/api/v1/providers/{provider_id}/models/refresh` | Gọi Dynamic Model Discovery thực tế theo contract riêng từng provider với atomic conditional OCC gắn `state_generation`, `selected_model_id` và catalog state; fail-closed vô hiệu hóa cache cũ khi lỗi, lỗi resolve secret (`PROVIDER_SECRET_RESOLUTION_FAILED`) hoặc xung đột đồng thời (`CATALOG_REVISION_CONFLICT`) (`M05`, `FH02`, `OC01`). |
| `POST` | `/api/v1/providers/{provider_id}/select-model` | Chọn model chỉ từ catalog tươi và đủ điều kiện `judge_eligible` bằng atomic conditional OCC gắn `state_generation`, `data_classification` và `catalog_refreshed_at` (`409 PROVIDER_REVISION_CHANGED` nếu trạng thái đổi đồng thời); revalidate allowlist & `data_classification` khi gắn `project_id` (`403 MODEL_NOT_ALLOWLISTED_FOR_PROJECT` nếu ngoài danh sách cho phép) (`M05`, `FH02`, `OC01`). |
| `POST / GET` | `/api/v1/providers/{provider_id}/health-check` & `/health-checks` | Chạy & xem lịch sử health check (`connect_only` / `model_list` / `minimal_probe`) với atomic conditional OCC gắn `state_generation`, `selected_model_id`, `credential_revision` và catalog state (`409 PROVIDER_REVISION_CHANGED` với mọi xung đột kể cả đổi model `A→B`, ABA `A→B→A`, hoặc `disable→re-enable`). `minimal_probe` yêu cầu `fee_warning_acknowledged=true`, model đã chọn, bị chặn live cloud dưới `$0`, xác thực chặt phản hồi inference cho cả 5 provider (`FH01`), và mọi probe/health check thất bại đều vô hiệu hóa usable catalog cache trong khi lịch sử vẫn ghi trung thực trạng thái discovery vs inference (`M01`, `FH02`, `OC01`). |

### 2.4. Datasets, Test Cases, Turns, Rules, Fixtures, Personas & Suites (`DT01–DT14`, `R09`, `P3.02–P3.13`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET / POST` | `/api/v1/projects/{project_id}/datasets` | Liệt kê (`?include_archived=false`) / tạo dataset (tự khởi tạo Draft v1, `draft_revision=1`). |
| `GET / PATCH / DELETE` | `/api/v1/datasets/{dataset_id}` | Xem chi tiết / cập nhật metadata / soft-archive dataset. |
| `GET` | `/api/v1/datasets/{dataset_id}/versions` | Liệt kê lịch sử các `DatasetVersion` (Draft & Published kèm `content_hash`). |
| `PATCH` | `/api/v1/datasets/{dataset_id}/draft/variables` | Cập nhật dataset variables và/hoặc `default_persona_id` trên Draft bằng atomic OCC (`expected_draft_revision`). |
| `POST` | `/api/v1/datasets/{dataset_id}/publish` | Đóng băng Draft thành `DatasetVersion` bất biến (`is_immutable=true`, `frozen_refs_json` gồm `default_persona_id`/personas/fixtures/rules, canonical SHA-256 `content_hash` — `DT06`). |
| `POST` | `/api/v1/datasets/{dataset_id}/drafts` | Tạo Draft mới bằng copy-on-write từ phiên bản đã publish, bảo toàn `default_persona_id`, cases, turns & refs (`409 DRAFT_ALREADY_EXISTS` nếu đã có Draft). |
| `GET / POST` | `/api/v1/datasets/{dataset_id}/cases` | Liệt kê có filter (`version_id`, `lifecycle_status`, `business_domain`, `search`, `duplicates_only`, `sort_by`, `sort_dir`, `page`, `page_size`) / tạo `TestCase` kèm 1..n ordered turns trong Draft. |
| `GET / PATCH / DELETE` | `/api/v1/datasets/{dataset_id}/cases/{case_id}` | Xem / sửa inline hoặc cập nhật toàn bộ case + `turns` nguyên tử (atomic OCC `expected_draft_revision` trên Draft, `409 DATASET_VERSION_IMMUTABLE` trên Published) / soft-archive (`archived`) (`F04`). |
| `GET / POST / PATCH / DELETE` | `/api/v1/cases/{case_id}/turns` & `/{turn_id}` | CRUD từng `TestTurn` (`turn_index` duy nhất, `text`/`json`, expected/assertions/rule_refs) trên Draft (`409` trên Published). |
| `GET` | `/api/v1/dataset-versions/{ver_id}/duplicates` | Nhóm các exact duplicate theo canonical normalized turns SHA-256 (`DT14`, không dùng AI near-duplicate). |
| `GET` | `/api/v1/datasets/import/template?format=xlsx\|csv\|json\|jsonl` | Tải template chuẩn cả 4 định dạng với cột `case_rule_refs`, `turn_rule_refs`, `persona_ref`, `fixture_ref` tách biệt. |
| `POST` | `/api/v1/datasets/{dataset_id}/import/preview` | Upload `.xlsx`/`.csv`/`.json`/`.jsonl` (base64, bounded size/zip, chặn raw formula nhưng lossless với escaped literal `'=`) + `column_mapping` + `ref_resolutions` → parse & validate **toàn bộ dòng** không ghi DB, kiểm tra chặt exact `RuleVersion`/`DocumentVersion`/`Persona`/`Fixture`, `dataset_default_persona_ref` và `dataset_variables` (báo rõ `unresolved_refs`, `default_persona_conflict`, `dataset_variables_conflict` + `dataset_variables_diff`, chặn `preview_token` khi metadata lỗi/unresolved, không silent remap/drop), cấp expiring scoped `preview_token` (TTL 15 phút) (`F01`, `T01`, `T02`). |
| `POST` | `/api/v1/datasets/{dataset_id}/import/commit` | Commit atomic các dòng hợp lệ với exact resolved IDs (`preview_token` + `confirm_valid_rows_only: true`, tùy chọn `skip_duplicates`, `default_persona_policy`, `dataset_variables_policy`: `apply_if_unset`\|`overwrite_variables`\|`merge_prefer_imported`\|`merge_prefer_existing`\|`keep_existing`, trả `409 DEFAULT_PERSONA_CONFLICT` / `409 DATASET_VARIABLES_CONFLICT` khi xung đột chưa xác nhận); chặn token stale/foreign/replayed/expired/tampered (`F01`, `T01`, `T02`). |
| `GET` | `/api/v1/dataset-versions/{ver_id}/export?format=xlsx\|csv\|json\|jsonl` | Xuất đúng snapshot phiên bản (round-trip 4 định dạng lossless gồm `dataset_default_persona_ref` và `dataset_variables`, tách `case_rule_refs` vs `turn_rule_refs`, exact `CODE@vN#doc:<doc_ver_id>`, trung hòa formula spreadsheet đảo ngược được) (`F01`, `T01`). |
| `POST` | `/api/v1/dataset-versions/{ver_id}/preview-variables` | Preview deterministic placeholder resolution (không `eval`), precedence rõ ràng, kiểm tra missing/type/cycle và cờ `fixture_manual_required`. |
| `CRUD` | `/api/v1/projects/{project_id}/{documents,rules,personas,fixtures,suites}` + `/suites/{suite_id}/resolve` | Quản lý Document/DocumentVersion (artifact authz + checksum + revoke), RuleVersion, Persona (versioned), Fixture (versioned, không chạy hook ở P3), Suite (safe typed filter DSL + explicit membership). |

### 2.5. Runs, Preflight (TTL/Fingerprint), Execution Query, Control & Durable SSE (`EX01–EX15`, `AR15`, `R08`, `R09`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `POST` | `/api/v1/projects/{project_id}/runs/preflight` | Kiểm tra allowlist, data policy, ước tính chi phí (hoặc `Unknown`), chạy Judge health check nếu `judge_enabled: true` (có fee warning trước probe). Trả về **`preflight_token` (TTL 10 phút) + `config_fingerprint`** (`R08`). |
| `POST` | `/api/v1/projects/{project_id}/runs` | Tạo & xếp hàng Run (qua Transactional Outbox). Bắt buộc gửi `preflight_token` còn hạn và khớp chính xác `config_fingerprint` (`R08`); khóa `config_snapshot` (chỉ non-secret refs — `R05`). |
| `POST` | `/api/v1/projects/{project_id}/runs/offline` | Tạo Offline Run từ file response import (lưu `offline_provenance`, không bắt buộc live `target_version_id` — `EX15`, `R05`). |
| `GET` | `/api/v1/projects/{project_id}/runs` & `/api/v1/runs/{run_id}` | Liệt kê / xem chi tiết Run, `config_snapshot`, và trạng thái `run_budget_ledgers`. |
| `GET` | `/api/v1/runs/{run_id}/case-executions` & `/api/v1/case-executions/{case_exec_id}/turns` | Truy vấn danh sách `CaseExecution` (filter theo status/repeat/suite) và chi tiết từng `TurnExecution` + `turn_attempts` + `normalized_trace` (`R09`). |
| `POST` | `/api/v1/runs/{run_id}/{pause,resume,cancel,rerun}` | Điều khiển vòng đời Run theo state machine (`EX08`, `EX14`). |
| `GET` | `/api/v1/runs/{run_id}/events` | **Durable SSE Stream** (`text/event-stream`). Xác thực bắt buộc bằng `HttpOnly` session cookie + `project_id` ownership (`R09`). Hỗ trợ `Last-Event-ID`: backend trả snapshot watermark + replay `run_events` (`event_seq > Last-Event-ID`) từ PostgreSQL rồi dùng Redis chỉ như tín hiệu đánh thức → không mất sự kiện do race condition. |

### 2.6. Evaluation, Re-evaluation, Blind Review History & Artifacts (`EV01–EV15`, `HV01–HV06`, `R04`, `R06`, `R09`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `CRUD` | `/api/v1/evaluator-profiles` | Quản lý thư viện evaluator chung và cấu hình theo project (`UX11`, `EV09`). |
| `GET / POST` | `/api/v1/runs/{run_id}/evaluations` | Liệt kê các `EvaluationRun` của một Run / khởi tạo **Re-evaluation** mới trên response cũ mà không ghi đè lịch sử (`RES11`, `R09`). |
| `GET` | `/api/v1/evaluations/{eval_run_id}/criterion-results` | Truy vấn chi tiết `CriterionResult` theo `case_execution_id`, `turn_execution_id`, `criterion_code`, `verdict`. |
| `GET` | `/api/v1/runs/{run_id}/results` | Bảng kết quả có filter; mặc định mask PII/secret (`SEC05`). Ẩn nhãn AI (`BLIND_LOCKED`) đối với các case đang mở phiên Blind Calibration chưa submit để chống leakage (`R04`). |
| `GET` | `/api/v1/evaluations/{eval_run_id}/review-queue` | Lấy danh sách case cần Blind Review (`channel`: `calibration_random_stratified` hoặc `triage_critical_fail`). **Chặn filter/sort theo `ai_verdict` trên kênh calibration và cắt bỏ hoàn toàn nhãn/lý do AI khi chưa submit** (`HV01`, `R04`). |
| `POST` | `/api/v1/evaluations/{eval_run_id}/human-reviews` | Submit Blind Review (lưu `is_original_blind=true` bất biến cho calibration; chỉnh sửa sau reveal tạo bản ghi `is_post_reveal_edit=true` riêng; kiểm tra `required_evidence_verified=true` nếu chọn `PASS` — `R04`). |
| `GET` | `/api/v1/case-executions/{case_exec_id}/human-reviews` | Truy vấn đầy đủ lịch sử `HumanReview` (append-only, gắn `evaluation_run_id` và `criterion_code`) của một case (`R09`). |
| `GET` | `/api/v1/artifacts/{artifact_id}` | Tải/xem artifact có xác thực session + `project_id` ownership + kiểm tra quyền `read_raw_artifacts` (nếu raw) + path-safe lookup bằng UUID + xác minh SHA-256 checksum khi đọc + header tải an toàn (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`) (`R06`, `R09`, `F04`). |

### 2.7. Reports, Metrics, Calibration & Comparison (`MET07–MET12`, `HV04–HV06`, `UX17`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/v1/runs/{run_id}/summary` | Trả về đầy đủ metrics theo case & turn (`Pass Rate`, `Coverage`, `Error Rate`, `N/A`, `NOT_EVALUATED`, `BLOCKED`, `P50/P95/P99 latency`, stability), tách riêng `ai_summary` vs `qc_final_summary`, và trạng thái `quality_gate` (`MET09–11`, `RES12`). |
| `GET` | `/api/v1/projects/{project_id}/calibration-report` | Trả về Agreement, Confusion Matrix, False Pass/False Fail (counts & rates + mẫu số), tách riêng theo `review_channel` và `dataset_split` (`calibration` vs `held_out`) (`HV03–06`). |
| `POST` | `/api/v1/runs/compare` | So sánh Run A và Run B; trả danh sách `regressions`, `improvements`, `unchanged`, `status_changes` và danh sách `equivalence_warnings` nếu khác dataset/rules/evaluator/target config (`UX17`, `MET12`). |
| `GET` | `/api/v1/runs/{run_id}/export` | Xuất báo cáo Excel/JSON (mặc định đã mask PII/secret trừ khi có quyền raw — `SEC05`). |
