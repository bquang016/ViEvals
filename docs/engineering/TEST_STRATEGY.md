# ViEvals — Test & Verification Strategy

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `DEV04–DEV07`, `FIN09`, `FIN12–FIN14`, `EV12`, `HV06`, `RES08`, `RES10`.  
> **Trạng thái thực thi tại Phase 0:** Chưa có source code ứng dụng (`FIN17`); mọi lệnh pytest/build/E2E trong Phase 0 đều ở trạng thái **`not_run`** (lý do: Phase 0 chỉ lập và review tài liệu). Không tuyên bố test pass nếu chưa thực sự chạy.

---

## 1. Tháp Kiểm Thử (Test Pyramid) Theo Thành Phần

| Tầng | Phạm vi kiểm thử | Công cụ (`DEV04`, `DEV05`) | Phase kích hoạt |
| :--- | :--- | :--- | :--- |
| **Static Analysis & Types** | Lint, format, static type checking cho Python Core/Backend/Worker và TypeScript Frontend. | `ruff`, `mypy`/`pyright`, `tsc --noEmit`, `eslint` | Phase 1+ |
| **Unit Tests** | Domain logic, state machines, verdict aggregation (`PASS`/`FAIL`/`N/A`/`NOT_EVALUATED`), metrics formulas (chia cho 0 → `N/A`), PII masking, SSRF/redirect filter, variable resolution, exact duplicate. | `pytest` (BE/Core), `Vitest` (FE) | Phase 1+ |
| **Integration Tests** | PostgreSQL + Alembic migrations, Redis queue + Worker execution/evaluation, HTTPX mock target adapter, Secret Store encrypt/decrypt (không lộ plaintext), SSE reconnect sync từ DB, OpenAPI contract validation. | `pytest` + Docker Compose test DB/Redis + mock HTTP server | Phase 1–5 |
| **Adversarial & Security Tests** | Bộ test **Judge Prompt Injection** (`EV12`), test cấm thực thi code từ data nhập (`SEC07`), test chặn redirect trái policy (`SEC06`), test ẩn AI verdict trong Blind Review API (`HV01`). | `pytest` security suite | Phase 2, 5, 6 |
| **Reliability & Stress Tests (Mock)** | Chạy giả lập **100 case** và **1.000 case** (`FIN12`); worker kill/crash recovery, stale job lease detection, side-effect safety (không replay mù), session isolation, turn ordering (`FIN13`). | `pytest` / CLI stress harness với mock target server | Phase 4, 7 |
| **E2E UI Tests** | Luồng chính trên desktop: Login → Tạo Project/Target → Import Dataset có lỗi & xác nhận → Launch Run (Judge tắt/bật) → Theo dõi SSE → Blind Review → Compare 2 runs. | `Playwright` | Phase 3–7 |
| **Live Smoke & Reuse Validation** | Kiểm thử thật trên **FoodGo** (deterministic + optional Judge) và **1 target JSON AI độc lập** (`FIN09`). **Bắt buộc chạy offline/mock trước; live smoke chỉ chạy sau khi người dùng duyệt ngân sách, provider, model và ước tính chi phí (`FIN14`).** | CLI / Web UI với ngân sách duyệt riêng | Phase 5–7 |

---

## 2. Kịch Bản Kiểm Thử Trọng Yếu Bắt Buộc Cho MVP Gate (`FIN12–FIN14`)

### 2.1. Mock Stress Test 100 & 1.000 Case (`FIN12`, `RES10`)
- **Môi trường:** Local Docker Compose (PostgreSQL + Redis) + Mock HTTP Target Server (giả lập độ trễ phân bố thực tế, tỷ lệ lỗi 429/500 có kiểm soát, và multi-turn conversations).
- **Mục tiêu kiểm chứng:**
  - Hoàn tất ổn định 100 case và 1.000 case dưới `max_concurrency` cấu hình.
  - Tổng số `case_executions` và `turn_executions` khớp 100% dataset version, không mất bản ghi, không lẫn `session_id` giữa hai case.
  - Thứ tự `turn_index` trong từng conversation tuân thủ nghiêm ngặt `1 → 2 → ... → n`.
  - Kết quả mock stress test được báo cáo **tách biệt hoàn toàn** với live smoke test (`RES10`).

### 2.2. Worker Crash, Pause/Resume & Recovery Tests (`FIN13`, `RES07`)
1. **Worker Hard-Kill giữa chừng:** Ngắt đột ngột tiến trình worker khi đang chạy 50% run → xác minh 100% các turn đã `COMPLETED` trước khi kill vẫn nguyên vẹn trong PostgreSQL.
2. **Side-effect Safety:** Với target `has_side_effects = true` và `supports_idempotency_key = false`, turn đang in-flight khi worker chết phải chuyển `UNCERTAIN` (`stale_job_flag = true`), **không tự ý replay mù**, và các turn phụ thuộc sau chuyển `BLOCKED`.
3. **Pause / Resume / Cancel:** Xác minh Pause không cấp turn mới, đợi in-flight hoàn tất; Resume chạy tiếp từ safe checkpoint; Cancel bảo toàn kết quả đã commit.

### 2.3. Optional Judge & Budget Edge-Case Tests (`FIN03–08`, `RES03`, `RES06`)
- Judge tắt mặc định → không gọi bất kỳ LLM provider nào; required semantic criterion trả `NOT_EVALUATED`; case không được `PASS`; deterministic critical `FAIL` vẫn là `FAIL`.
- Judge bật nhưng key lỗi/model unavailable → preflight chặn chạy LLM và trả mã lỗi chuẩn cho phép user sửa hoặc xác nhận chạy không Judge.
- Chi phí `Unknown` → UI/API trả `Unknown` (không phải `0`), chặn launch nếu đặt monetary cap mà chưa tick `unknown_cost_opt_in` + `max_requests`.

---

## 3. Manual Quality Gates vs CI/CD (`DEV06`, `DEV07`, `FIN20`, `RES08`)

- **Giai đoạn MVP (Phase 1–7):** Quality gates được chạy **thủ công** qua script chuẩn trước mỗi PR/milestone (`ruff`, `pytest`, type check, `pnpm typecheck`, `pnpm lint`, `vitest`, `playwright`). Báo cáo nghiệm thu phải đính kèm kết quả chạy thật của từng lệnh (hoặc ghi rõ `not_run` kèm lý do nếu chưa có code).
- **Giai đoạn Post-MVP (Phase 8):** Tự động hóa toàn bộ quality gates trên CI pipeline (`RES08`). Không tuyên bố CI bắt buộc đã tồn tại ở MVP.
