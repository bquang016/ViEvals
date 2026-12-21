# ViEvals — Phase 0.1 Architecture Review Remediation Report

> **Task ID:** `VIEVALS-P00-REMEDIATION`  
> **Baseline trước hiệu chỉnh:** `dev` = `a488f29`, `origin/dev` = `a488f29`, `origin/feature/phase-0-docs` = `a488f29`, `main` = `da94b6e` (working tree sạch).  
> **Phạm vi:** Chỉ hiệu chỉnh tài liệu dưới `docs/` (`FIN17`, `RA09`); không viết code ứng dụng, không cài package, không chạy live AI/phí API, không tự mở Phase 1.

---

## 1. Tổng Hợp Quyết Định Đã Chốt (`DR-01..DR-03`) & Còn Mở (`DR-04..DR-06`) (`RA01`)

| Mã | Trạng thái | Nội dung chốt / Phạm vi | Tài liệu đồng bộ |
| :--- | :--- | :--- | :--- |
| **`DR-01`** | **Accepted** | Dùng nhánh `dev` thay `develop`; cho phép commit `docs/` và push thông thường lên `origin/dev`. | [DECISION_REGISTER.md](./DECISION_REGISTER.md), [ENGINEERING_STANDARDS.md](../engineering/ENGINEERING_STANDARDS.md) |
| **`DR-02`** | **Accepted** | Chọn **Dramatiq + Redis** (không ARQ); loại bỏ claim benchmark chưa chạy; app-owned retry; ghi rõ hạng mục xác minh thực nghiệm cho async bridge & middleware ở Phase 1/4. | [0001-task-queue.md](../architecture/adr/0001-task-queue.md), [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) |
| **`DR-03A`** | **Accepted** | Local Auth: **HttpOnly Session Cookie + Argon2id + CSRF** (double-submit token + Origin/Referer), session expiry/revocation/rotation, bootstrap không hardcode password. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md), [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md) |
| **`DR-03B`** | **Accepted** | Secret Store: **`env_ref` + Authenticated Encryption DB** (`AES-256-GCM`/`Fernet`), master key ngoài DB, `key_version` rotation & masking. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md), [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md) |
| **`DR-03C`** | **Accepted** | Artifact Storage: **Local Filesystem qua `ArtifactStore` interface + PostgreSQL metadata** (`artifact_refs`), authorized & path-safe, sẵn sàng S3-compatible. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md) |
| **`DR-03D`** | **Accepted** | Frontend Client: **`openapi-typescript` + typed HTTP client** tích hợp cookie auth, CSRF header và error wrapper chuẩn. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md), [API_CONTRACT.md](../architecture/API_CONTRACT.md) |
| **`DR-04`** | **Pending** | Provider/Model allowlist công ty & ngân sách Live Smoke Test (`P13`, `FIN14`). | Chốt trước Phase 2 / Phase 5 |
| **`DR-05`** | **Pending** | Visual Design & Component Library cùng Antigravity + MCP Mobbin (`AR07`, `FIN19`). | Chốt trước khi code UI (Phase 1/2) |
| **`DR-06`** | **Pending** | Target JSON AI độc lập (`FIN09`) & ngưỡng Quality Gate cụ thể từng project (`MET11`). | Chốt trước Phase 4 / Phase 7 |

---

## 2. Ma Trận Xử Lý Findings `R01–R10` (`RA02–RA06`)

| Finding | Tóm tắt vấn đề cần khắc phục | Tài liệu & Mục đã cập nhật | Bằng chứng thiết kế / Test Scenario (`TEST_STRATEGY.md`) |
| :--- | :--- | :--- | :--- |
| **`R01`** | Phân biệt `N/A` vs `NOT_EVALUATED`; chống vacuous `PASS`; ưu tiên `critical`/`required FAIL`; đồng bộ mẫu số Coverage. | [EVALUATION_SPEC.md](../evaluation/EVALUATION_SPEC.md) (§2.3), [METRICS_CATALOG.md](../evaluation/METRICS_CATALOG.md) (§1), [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) (§4.3) | Bảng 7 mức ưu tiên tách runtime failure khỏi verdict; $C_{\text{req}} = \emptyset \Rightarrow$ `N/A`; `NOT_EVALUATED` giữ trong mẫu số Coverage. Scenario R01 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R02`** | Transactional Outbox / Reconciliation PG→Redis; atomic lease + fencing token (`lease_epoch`); unique constraints; bỏ qua job trùng trên terminal state; không tuyên bố exactly-once. | [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) (§5), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.4, §3), [0001-task-queue.md](../architecture/adr/0001-task-queue.md) (§3) | Bảng `outbox_events`, `turn_attempts`, cột `lease_epoch`, 4 unique constraints bắt buộc. Scenario R02 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R03`** | Phân biệt business side-effect vs conversation/session state; timeout không rõ kết quả không replay mù; stable `idempotency_key` + `request_fingerprint`; fixture & session continuity; `UNCERTAIN`/`BLOCKED`. | [SRS.md](../product/SRS.md) (§2.3–2.5), [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) (§4.1, §5), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.2, §2.4) | Tách `has_business_side_effects` vs `has_conversation_state`; thêm `request_fingerprint`, `fixture_status`, `session_continuity_status`. Scenario R03 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R04`** | Truy vết `evaluation_run_id`/criterion/snapshot cho review; tách `is_original_blind` (calibration) vs `is_post_reveal_edit`; chống leakage API/results/filter/export; loại triage khỏi mẫu blind; single-user limitation; human QC cần đủ evidence. | [JUDGE_CALIBRATION.md](../evaluation/JUDGE_CALIBRATION.md) (§1–3), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.5, §3), [API_CONTRACT.md](../architecture/API_CONTRACT.md) (§2.6), [EVALUATION_SPEC.md](../evaluation/EVALUATION_SPEC.md) (§2.3) | Partial unique index cho `is_original_blind`; `required_evidence_verified` bắt buộc khi `PASS`; `BLIND_LOCKED` trên `/results`. Scenario R04 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R05`** | Freeze toàn bộ version/suite/resolved inputs/persona/fixture/provider non-secret refs (cấm plaintext secret); offline provenance không bắt buộc live target; immutability vs controlled retention. | [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.3, §2.4, §3), [SRS.md](../product/SRS.md) (§2.5), [API_CONTRACT.md](../architecture/API_CONTRACT.md) (§2.5) | `target_version_id` nullable cho `OFFLINE` + `offline_provenance`; `artifact_refs.purged_at`/`purge_reason` giữ nguyên dấu vết khi retention chạy. Scenario R05 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R06`** | Session expiry/revocation/rotation/bootstrap; CSRF; project authz; secret authenticated encryption + master key ngoài DB + rotation; DNS rebinding + cloud metadata + redirect revalidation + không chuyển auth cross-origin; Docker container vs host loopback; artifact authorized & path-safe. | [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md) (§1–5), [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) (§1–3), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.1, §2.2), [API_CONTRACT.md](../architecture/API_CONTRACT.md) (§1, §2.6) | Bảng `user_sessions`, `key_version`, `127.0.0.1:<PORT>:<PORT>`, `/api/v1/artifacts/{artifact_id}` path-safe. Scenario R06 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R07`** | Đủ công thức/mẫu số/scopes case-turn-repeats/blocked-cancelled coverage; RAG Recall/Precision đòi relevance ground truth; Quality Gate precedence (`FAILED` > `INCONCLUSIVE` > `PASSED`); tách AI/QC & sample limitations. | [METRICS_CATALOG.md](../evaluation/METRICS_CATALOG.md) (§1, §2, §5.1) | Quy tắc precedence rõ ràng không che giấu known critical/definite fail bằng `INCONCLUSIVE`; thêm `Cancelled Rate` và `MISSING_RELEVANCE_GROUND_TRUTH`. Scenario R07 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R08`** | Atomic budget reserve/settle theo execution/evaluation/total & requests; in-flight exposure; preflight TTL + `config_fingerprint`; fee warning trước probe; Judge off mặc định; `Unknown` không hiển thị `0`. | [SRS.md](../product/SRS.md) (§2.6), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.4), [API_CONTRACT.md](../architecture/API_CONTRACT.md) (§2.5), [USER_WORKFLOWS.md](../product/USER_WORKFLOWS.md) (§3) | Bảng `preflight_tokens` (TTL 10 phút) & `run_budget_ledgers` (atomic reserve/settle). Scenario R08 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R09`** | Đủ REST CRUD/query MVP (dataset/case/turn/run/evaluation/review history/artifacts); SSE durable sequence (`run_events.event_seq`) + watermark/replay, Redis chỉ là tín hiệu đánh thức; xác thực SSE. | [API_CONTRACT.md](../architecture/API_CONTRACT.md) (§2.4–2.6), [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md) (§3.2), [DATA_MODEL.md](../architecture/DATA_MODEL.md) (§2.4), [USER_WORKFLOWS.md](../product/USER_WORKFLOWS.md) (§3) | Bổ sung đầy đủ endpoints CRUD/query và bảng `run_events` chống mất sự kiện do race condition. Scenario R09 tại [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) (§2.3). |
| **`R10`** | Onboarding dự án công ty tuần 2–3 thành workstream linh hoạt khi có quyền/tài liệu/data policy & adapter phù hợp, không bắt buộc chờ Phase 9; không tự mở scope/đọc dữ liệu công ty. | [ROADMAP.md](../product/ROADMAP.md) (§2.1), [PHASE_PLAN.md](./PHASE_PLAN.md), [PRD.md](../product/PRD.md) (§4), [DECISION_REGISTER.md](./DECISION_REGISTER.md) (§4 `ADD-R10`) | Tách rõ workstream song song sau Phase 2–4 với điều kiện tiên quyết `FIN25`. |

---

## 3. Kiểm Tra Chất Lượng Tài Liệu & Trạng Thái Kiểm Thử (`RA07`, `RA09`)

- **Kiểm tra tự động tài liệu:** Xác minh đủ 19 file dưới `docs/`, **161/161** Decision IDs duy nhất, **2** bổ sung vòng 2/5, **12/12** RES, **11/11** AC, **10/10** RA, **0** broken internal links, và quét không lộ secret/plaintext.
- **`pytest` / `tsc` / `build`:** **`not_run`** — Lý do: Phase 0.1 chỉ hiệu chỉnh và đóng băng tài liệu đặc tả (`FIN17`, `RA09`), chưa có source code ứng dụng.

---

## 4. Blockers, Open Decisions & Next Exact Action (`RA10`)

- **Blockers hiện tại:** Không có blocker kỹ thuật nào cho việc nghiệm thu Phase 0.1.
- **Open Decisions (vẫn giữ Pending đúng phase):**
  - `DR-04`: Provider/Model allowlist & ngân sách Live Smoke Test (trước Phase 2 / Phase 5).
  - `DR-05`: Phiên thiết kế Visual & Component Library cùng Antigravity + MCP Mobbin (trước khi code UI ở Phase 1/2).
  - `DR-06`: Target JSON AI độc lập & Quality Gate cụ thể từng project (trước Phase 4 / Phase 7).
- **Next Exact Action:** Người dùng review lại bộ tài liệu Phase 0.1 đã push lên `origin/dev` và xác nhận nghiệm thu Phase 0; sau khi duyệt mới lập Intent Contract riêng cho **Phase 1 — Foundation & Monorepo Setup**.
