# ViEvals — API Contract Specification (`/api/v1`)

> **Phiên bản:** 1.0 (Phase 0 Baseline — Đặc tả hợp đồng, chưa sinh code)  
> **Tham chiếu quyết định:** `AR15–AR17`, `SEC01–SEC08`, `FIN01–FIN08`, `EX08–EX15`, `EV01–EV15`, `HV01–HV06`, `MET09–MET12`.

---

## 1. Quy Ước Chung (`AR16`, `AR17`)

- **Base URL:** `/api/v1` (mặc định bind `127.0.0.1` ở chế độ local-first — `RES04`).
- **OpenAPI 3.1:** FastAPI xuất schema chuẩn để generate TypeScript client (`AR17`).
- **Authentication (`SEC01`):** Local account login cấp session/JWT token (chi tiết cơ chế token nằm trong `DR-03` tại [0002-pending-tech-decisions.md](./adr/0002-pending-tech-decisions.md)).
- **Correlation ID (`AR22`):** Mọi response đính kèm header `X-Correlation-ID`.
- **Pagination chuẩn:** `?page=1&page_size=50` trả về `{ "items": [...], "total": 120, "page": 1, "page_size": 50 }`.

### Error Schema Chuẩn Hóa (`AR16`)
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
| `POST` | `/api/v1/auth/login` | Đăng nhập local account. |
| `POST` | `/api/v1/auth/logout` | Đăng xuất / thu hồi session. |
| `GET` | `/api/v1/auth/me` | Lấy thông tin user hiện tại & locale (`vi`/`en`). |
| `GET` | `/api/v1/health` | Liveness/Readiness check (PostgreSQL, Redis, Storage). |

### 2.2. Projects, Targets & Versions (`P05`, `UX05–06`, `EX12`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET / POST` | `/api/v1/projects` | Liệt kê / tạo project (hỗ trợ `from_template` hoặc `import_config`). |
| `GET / PATCH` | `/api/v1/projects/{project_id}` | Xem / cập nhật default policy, provider allowlist, data policy, quality gate, retention. |
| `GET / POST` | `/api/v1/projects/{project_id}/targets` | Liệt kê / tạo Target (`chatbot`/`agent`/`rag`/`workflow`, environment). |
| `POST` | `/api/v1/targets/{target_id}/versions` | Tạo `TargetVersion` bất biến mới (REST / Langflow config + capability flags). |
| `POST` | `/api/v1/targets/{target_id}/versions/{ver_id}/test-connection` | Kiểm tra kết nối tới target endpoint (áp dụng SSRF & redirect policy `SEC06`). |

### 2.3. Shared Provider Profiles & Health Check (`FIN01–04`, `RES05`, `SUP-R5-JUDGE`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET / POST` | `/api/v1/providers` | Liệt kê (chỉ trả `masked_key_preview`, **không bao giờ trả plaintext**) / tạo provider profile mới (nhận `api_key` trong request body, mã hóa ngay tại backend). |
| `PATCH` | `/api/v1/providers/{provider_id}` | Cập nhật endpoint/model/pricing hoặc rotate `api_key`. |
| `POST` | `/api/v1/providers/{provider_id}/health-check` | Chạy health check (`mode`: `connect_only` / `model_list` / `minimal_probe`, yêu cầu `fee_warning_acknowledged: true` khi dùng probe có thể phát sinh phí). |

### 2.4. Datasets, Rules, Fixtures, Personas & Suites (`DT01–DT14`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET / POST` | `/api/v1/projects/{project_id}/datasets` | Liệt kê / tạo dataset (bắt đầu ở bản Draft). |
| `POST` | `/api/v1/datasets/{dataset_id}/import/preview` | Upload `.xlsx`/`.csv`/`.json`/`.jsonl` + column mapping → parse & validate **toàn bộ dòng**, trả danh sách hợp lệ, danh sách lỗi từng dòng và exact duplicates (`DT05`, `DT14`). |
| `POST` | `/api/v1/datasets/{dataset_id}/import/commit` | Ghi các dòng hợp lệ sau khi QC xác nhận (`preview_token` + `confirm_valid_rows_only: true`). |
| `POST` | `/api/v1/datasets/{dataset_id}/publish` | Đóng băng Draft thành `DatasetVersion` bất biến (`DT06`). |
| `GET` | `/api/v1/dataset-versions/{ver_id}/export` | Xuất `.xlsx`/`.csv`/`.json`/`.jsonl` (`DT03`). |
| `POST` | `/api/v1/dataset-versions/{ver_id}/preview-variables` | Preview giá trị input sau khi resolve placeholder/persona/fixture (`DT07`). |
| `CRUD` | `/api/v1/projects/{project_id}/{documents,rules,personas,fixtures,suites}` | Quản lý Document/Rule versions, Personas, Fixtures, Suites. |

### 2.5. Runs, Preflight, Execution Control & SSE (`EX01–EX15`, `AR15`, `FIN03–08`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `POST` | `/api/v1/projects/{project_id}/runs/preflight` | Kiểm tra trước run: provider allowlist, data policy, estimate cost (hoặc `Unknown` + cảnh báo hard cap), và tự động chạy Judge health check nếu `judge_enabled: true`. |
| `POST` | `/api/v1/projects/{project_id}/runs` | Tạo & xếp hàng Run (khóa `config_snapshot`). Chặn nếu `judge_enabled: true` mà preflight lỗi (trừ khi user đổi `judge_enabled: false`); chặn nếu `production` mà thiếu `production_confirmed: true`; chặn nếu cost `Unknown` với monetary cap mà thiếu `unknown_cost_opt_in: true` + `max_requests`. |
| `POST` | `/api/v1/projects/{project_id}/runs/offline` | Tạo Offline Run từ file response import hoặc tham chiếu response đã lưu (`EX15`). |
| `POST` | `/api/v1/runs/{run_id}/pause` | Chuyển `PAUSING` → ngừng cấp turn mới, chờ in-flight (`EX08`). |
| `POST` | `/api/v1/runs/{run_id}/resume` | Resume từ safe checkpoint (`EX08`). |
| `POST` | `/api/v1/runs/{run_id}/cancel` | Hủy các turn chưa chạy, bảo toàn toàn bộ kết quả đã commit (`EX08`). |
| `POST` | `/api/v1/runs/{run_id}/rerun` | Tạo Run mới (`parent_run_id`) cho nhóm `fail` / `error` / `blocked` / `selected` / `all` với session mới (`EX14`). |
| `GET` | `/api/v1/runs/{run_id}/events` | **SSE Stream** (`text/event-stream`). Hỗ trợ `Last-Event-ID`; luôn đồng bộ snapshot mới nhất từ PostgreSQL khi reconnect (`AR15`). |

### 2.6. Evaluation, Re-evaluation & Blind Review (`EV01–EV15`, `HV01–HV06`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `CRUD` | `/api/v1/evaluator-profiles` | Quản lý thư viện evaluator chung và cấu hình theo project (`UX11`, `EV09`). |
| `POST` | `/api/v1/runs/{run_id}/evaluations` | Chạy **Re-evaluation** mới trên response cũ của Run mà không gọi lại target và không ghi đè lịch sử (`RES11`). |
| `GET` | `/api/v1/runs/{run_id}/results` | Bảng kết quả có filter (verdict, status, criterion, suite); mặc định mask PII/secret (`SEC05`). |
| `GET` | `/api/v1/runs/{run_id}/review-queue` | Lấy danh sách case cần Blind Review (`channel`: `calibration_random_stratified` hoặc `triage_critical_fail`). **Payload cố ý loại bỏ `ai_verdict`, `ai_score`, `ai_reason` khi `was_blind=true` và user chưa submit** (`HV01`). |
| `POST` | `/api/v1/case-executions/{case_exec_id}/human-reviews` | Submit Blind Review (tạo bản ghi bất biến mới); response trả về cả bản ghi review vừa lưu lẫn `ai_verdict` để đối chiếu sau khi submit (`HV01`, `HV02`). |

### 2.7. Reports, Metrics, Calibration & Comparison (`MET07–MET12`, `HV04–HV06`, `UX17`)
| Method | Endpoint | Mô tả |
| :--- | :--- | :--- |
| `GET` | `/api/v1/runs/{run_id}/summary` | Trả về đầy đủ metrics theo case & turn (`Pass Rate`, `Coverage`, `Error Rate`, `N/A`, `NOT_EVALUATED`, `BLOCKED`, `P50/P95/P99 latency`, stability), tách riêng `ai_summary` vs `qc_final_summary`, và trạng thái `quality_gate` (`MET09–11`, `RES12`). |
| `GET` | `/api/v1/projects/{project_id}/calibration-report` | Trả về Agreement, Confusion Matrix, False Pass/False Fail (counts & rates + mẫu số), tách riêng theo `review_channel` và `dataset_split` (`calibration` vs `held_out`) (`HV03–06`). |
| `POST` | `/api/v1/runs/compare` | So sánh Run A và Run B; trả danh sách `regressions`, `improvements`, `unchanged`, `status_changes` và danh sách `equivalence_warnings` nếu khác dataset/rules/evaluator/target config (`UX17`, `MET12`). |
| `GET` | `/api/v1/runs/{run_id}/export` | Xuất báo cáo Excel/JSON (mặc định đã mask PII/secret trừ khi có quyền raw — `SEC05`). |
