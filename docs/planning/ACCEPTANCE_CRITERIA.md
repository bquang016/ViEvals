# ViEvals — Phase 0 Acceptance Criteria & Traceability Matrix

> **Task ID:** `VIEVALS-P00`  
> **Mục tiêu:** Đối chiếu từng tiêu chí nghiệm thu `AC01–AC11` với các tài liệu đầu ra cụ thể của Phase 0 và bằng chứng xác minh.

---

## Ma Trận Nghiệm Thu `AC01–AC11`

| AC ID | Tiêu chí nghiệm thu (từ Intent Contract) | Tài liệu đáp ứng chính | Cách xác minh |
| :--- | :--- | :--- | :--- |
| **AC01** | Đủ 161 ID duy nhất, quyết định bổ sung vòng 2/5, requirement trace tới phase và AC; không thất lạc hoặc tự sửa quyết định. | [DECISION_REGISTER.md](./DECISION_REGISTER.md), [ACCEPTANCE_CRITERIA.md](./ACCEPTANCE_CRITERIA.md) | Đếm chính xác 161 ID duy nhất (`P01–15`, `UX01–20`, `DT01–14`, `EX01–15`, `EV01–15`, `MET01–12`, `HV01–06`, `AR01–22`, `SEC01–09`, `DEV01–08`, `FIN01–25`), kiểm tra `SUP-R2-UX`, `SUP-R5-JUDGE`, `RES01–RES12`. |
| **AC02** | PRD/SRS/workflows định nghĩa target types, personas, UI chức năng, phạm vi MVP/future, project/target/version, documents/rules/suites và offline/live rõ ràng. | [PRD.md](../product/PRD.md), [SRS.md](../product/SRS.md), [USER_WORKFLOWS.md](../product/USER_WORKFLOWS.md) | Review cấu trúc từng tài liệu; xác nhận UI chỉ đặc tả chức năng/trạng thái/dữ liệu, không tự chốt visual/component library. |
| **AC03** | Architecture/ERD/API contract làm rõ core độc lập CLI/import, modular monolith, hai queue/worker, PostgreSQL source of truth, Redis queue, HTTPX, SSE reconnect, artifact storage, auth local, version/snapshot và capability-based interfaces. Công nghệ mở có ADR/decision request. | [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md), [API_CONTRACT.md](../architecture/API_CONTRACT.md), [0001-task-queue.md](../architecture/adr/0001-task-queue.md), [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) | Review sơ đồ Mermaid, ERD, REST `/api/v1` + SSE contract, và danh sách Decision Requests (`DR-01..DR-06`). |
| **AC04** | Execution spec có state machine, thứ tự turn, isolation, repeat, dependencies/blocked, retry/idempotency và side-effect safety, safe pause/resume/cancel/recovery/rerun, limits và unknown cost. Không tuyên bố exactly-once nếu không có bằng chứng. | [SRS.md](../product/SRS.md), [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md) | Review state machine Mermaid, bảng chuyển trạng thái, quy tắc idempotency/side-effect, lease/recovery và cost cap. |
| **AC05** | Provider management & optional judge spec đầy đủ: nhập che dấu, secret gửi backend qua kênh phù hợp, không đọc lại plaintext, health check khi add/update/on demand/preflight có cảnh báo phí; Judge mặc định tắt, preflight per run và chặn LLM nếu thiếu key/model; deterministic/human path vẫn hoạt động; required unevaluated không PASS. | [USER_WORKFLOWS.md](../product/USER_WORKFLOWS.md), [API_CONTRACT.md](../architecture/API_CONTRACT.md), [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md), [EVALUATION_SPEC.md](../evaluation/EVALUATION_SPEC.md) | Kiểm tra đủ luồng `FIN01–06`, `RES03`, `RES05`, `SUP-R5-JUDGE`. |
| **AC06** | Evaluation spec có deterministic + optional LLM + human, verdict riêng theo criterion/turn/case, critical assertion, schema/evidence, injection defense, explicit `N/A`/`NOT_EVALUATED`/`EVALUATION_ERROR`; phân tách raw/AI/human immutable history; không tính missing thành pass. | [EVALUATION_SPEC.md](../evaluation/EVALUATION_SPEC.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md) | Kiểm tra schema JSON Judge, luồng đánh giá 2 pha, bảng quy tắc tổng hợp verdict, và cơ chế immutable history. |
| **AC07** | Metrics catalog có công thức và mẫu số cho case/turn Pass Rate, coverage, Error Rate, stability, performance, RAG/Agent/Workflow capability requirements, human/judge agreement/false pass/false fail và comparison gate. Calibration độc lập held-out, mục tiêu OJT >=80% trên khoảng 20 case, không nói đại diện toàn bộ chất lượng. | [METRICS_CATALOG.md](../evaluation/METRICS_CATALOG.md), [JUDGE_CALIBRATION.md](../evaluation/JUDGE_CALIBRATION.md) | Kiểm tra mọi công thức đều có tử số, mẫu số, đơn vị, điều kiện dữ liệu, xử lý chia cho 0 (`N/A`) và giới hạn cỡ mẫu. |
| **AC08** | Security spec có local account, ownership/RBAC-ready, secret refs, data policy + allowlist, PII mask, authorized endpoint including local/internal, redirect policy, trusted plugin, audit, retention, không thực thi code từ dữ liệu nhập. Budget unknown rõ ràng và in-flight exposure ghi nhận. | [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md) | Kiểm tra đủ `SEC01–SEC09`, `RES04–RES06`, threat model và danh mục kiểm soát. |
| **AC09** | Roadmap Phase 1–9 có dependency, MVP gate vs future, OJT mapping, mock 100/1000 case, FoodGo + JSON target, live smoke chỉ sau ngân sách, quality checks và bàn giao thực tế. Không hardcode kết quả benchmark hoặc đánh dấu test giả. | [ROADMAP.md](../product/ROADMAP.md), [PHASE_PLAN.md](./PHASE_PLAN.md), [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md), [ENGINEERING_STANDARDS.md](../engineering/ENGINEERING_STANDARDS.md) | Kiểm tra tính đồng nhất giữa Roadmap, Phase Plan và Test Strategy. |
| **AC10** | Tài liệu tiếng Việt rõ ràng, thuật ngữ kỹ thuật chuẩn, Mermaid/ERD, không lộ secret, link/path/reference nội bộ nhất quán. Báo cáo review tài liệu và file thay đổi, quyết định còn mở, next exact action; không tự chuyển phase. Phase 0 ghi `not_run` cho pytest/build kèm lý do. | Toàn bộ 18 file trong `docs/` | Kiểm tra liên kết nội bộ, quét secret/plaintext, kiểm tra ngữ nghĩa và báo cáo nghiệm thu cuối Phase 0. |
| **AC11** | Git chỉ thực hiện đúng `FIN21` với feature branch xác định; báo trạng thái Git thật. Không push nếu chưa xác định branch; không merge, force push, deploy hay archive. Handoff qua Gateway `pending_user_start`, HITL Start riêng. | Báo cáo kết quả thực thi Phase 0 & trạng thái Git thực tế | Chạy `git status` & `git branch -a` xác nhận không push trái phép; cập nhật quy ước `origin/dev` theo `DR-01` ở Phase 0.1. |

---

## Ma Trận Nghiệm Thu Phase 0.1 Remediation (`RA01–RA10`)

| RA ID | Tiêu chí nghiệm thu Remediation | Tài liệu đáp ứng chính | Trạng thái |
| :--- | :--- | :--- | :--- |
| **RA01** | `DR01–DR03` đầy đủ, ADR/Decision Register đồng bộ; `DR04–06` vẫn pending. | [DECISION_REGISTER.md](./DECISION_REGISTER.md), [0001-task-queue.md](../architecture/adr/0001-task-queue.md), [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) | Đã xử lý |
| **RA02** | `R01–R10` được xử lý, báo cáo finding→file/mục/evidence và các test scenarios. | [PHASE_0_ARCHITECTURE_REVIEW.md](./PHASE_0_ARCHITECTURE_REVIEW.md), [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md) | Đã xử lý |
| **RA03** | Không `PASS` khi thiếu required evidence, bảng verdict và coverage nhất quán. | [EVALUATION_SPEC.md](../evaluation/EVALUATION_SPEC.md), [METRICS_CATALOG.md](../evaluation/METRICS_CATALOG.md) | Đã xử lý |
| **RA04** | Recovery, session isolation, idempotency, safe retries, durable queue/reconciliation được đặc tả nhất quán. | [SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md), [SRS.md](../product/SRS.md) | Đã xử lý |
| **RA05** | Blind review/re-evaluation/calibration truy vết đúng phiên bản, giữ immutable original verdict. | [JUDGE_CALIBRATION.md](../evaluation/JUDGE_CALIBRATION.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md), [API_CONTRACT.md](../architecture/API_CONTRACT.md) | Đã xử lý |
| **RA06** | ERD/API/Security/Architecture đồng nhất; cookie/CSRF/secrets/SSRF/artifact policy rõ. | [SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md), [API_CONTRACT.md](../architecture/API_CONTRACT.md), [DATA_MODEL.md](../architecture/DATA_MODEL.md) | Đã xử lý |
| **RA07** | 161 ID duy nhất đủ, SUP và 12 RES, 11 AC, file links hợp lệ, không lộ secret; báo cáo kiểm tra thực tế. | [PHASE_0_ARCHITECTURE_REVIEW.md](./PHASE_0_ARCHITECTURE_REVIEW.md) | Kiểm tra tự động |
| **RA08** | Commit `docs/`, push `origin/dev` thông thường, evidence Git actual remote SHA/branch/working tree. | Báo cáo Phase 0.1 & Git output thực tế | Thực hiện ở bước cuối |
| **RA09** | Không code ứng dụng, package/live AI/chi phí; `pytest`/`build` `not_run` có lý do, không mở Phase 1. | [TEST_STRATEGY.md](../engineering/TEST_STRATEGY.md), [PHASE_0_ARCHITECTURE_REVIEW.md](./PHASE_0_ARCHITECTURE_REVIEW.md) | Đã tuân thủ |
| **RA10** | Báo cáo review đầy đủ gồm changed files, acceptance evidence, blockers/open decisions/next exact action để user nghiệm thu lại. | [PHASE_0_ARCHITECTURE_REVIEW.md](./PHASE_0_ARCHITECTURE_REVIEW.md) | Đã xử lý |

---

## Ma Trận Nghiệm Thu Phase 1 Foundation (`P1-AC01–P1-AC18`) & Trace `L01–L06`

| AC ID | Tiêu chí nghiệm thu Phase 1 | Bằng chứng thực thi | Trạng thái |
| :--- | :--- | :--- | :--- |
| **P1-AC01** | Monorepo, runtime, toolchain (`uv`, `pnpm`), lockfiles & fresh setup. | `pyproject.toml`, `uv.lock`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `README.md` | Verified |
| **P1-AC02** | Docker Compose healthy, local-safe loopback networking/volumes/readiness. | `infrastructure/docker-compose.yml` + `native.yml`, PG16 & Redis7 `(healthy)`, `/api/v1/health/ready` = `ready` | Verified |
| **P1-AC03** | Independent Core import/CLI từ backend/worker, không import FastAPI/Starlette. | `core/tests/test_core_isolation.py` + `uv run vieval-core check-isolation` (`isolated: true`) | Verified |
| **P1-AC04** | SQLAlchemy/Alembic migration smoke pass. | `alembic upgrade head` → `downgrade base` → `upgrade head` trên PostgreSQL 16 | Verified |
| **P1-AC05** | `/api/v1` typed contract & standardized error schema integration pass. | `backend/tests/test_health_and_errors.py` | Verified |
| **P1-AC06** | Bootstrap CLI, login/logout/change-password/session lifecycle auth tests pass. | `vieval-admin bootstrap-user` + `backend/tests/test_auth_csrf_authz.py` | Verified |
| **P1-AC07** | CSRF bootstrap/rotation + Origin/Referer & resource authz positive/negative tests. | `backend/tests/test_auth_csrf_authz.py` | Verified |
| **P1-AC08** | AES-256-GCM SecretStore, `env_ref`, `key_version`/rotation, masking, fail-closed (`L06`). | `core/tests/test_secret_store.py` + `backend/tests/test_secrets_artifacts_api.py` | Verified (`L06`) |
| **P1-AC09** | ArtifactStore PG metadata read/write/auth/raw guard & canonical path safety. | `core/tests/test_artifact_store.py` + `backend/tests/test_secrets_artifacts_api.py` | Verified |
| **P1-AC10** | Two Dramatiq queues (`execution_jobs`, `evaluation_jobs`) Redis→PG + HTTPX mock & app-owned retry. | `worker/tests/test_worker_queues.py` + real Redis 7 → Dramatiq 2.2.1 → PG 16 roundtrip | Verified |
| **P1-AC11** | OpenAPI types generation + typed client credentials/CSRF/typecheck. | `scripts/export_openapi.py` → `openapi-typescript` → `frontend/src/api/schema.d.ts` + `tsc --noEmit` | Verified |
| **P1-AC12** | Frontend foundation `vi`/`en`, **`system`/`light`** *(xem Addendum `ADD-UX02-V2`, bỏ Dark thủ công)*, build & smoke. | `vitest run` (3/3), `vite build`, Playwright E2E smoke xác minh actual computed `backgroundColor` theo OS & Light | Verified |
| **P1-AC13** | `DR-05` giữ HITL riêng trước UI chính thức; hiện là technical scaffold. | `frontend/src/App.tsx` hiển thị rõ thông báo technical scaffold (`DR-05` Pending) | Verified |
| **P1-AC14** | Output thực tế Ruff, mypy, pytest, migration, ESLint, TS, Vitest, build, OpenAPI, Playwright, Docker/worker/secret scan. | Toàn bộ lệnh đã chạy thực tế & fail-fast qua `scripts/verify_phase1.ps1` | Verified |
| **P1-AC15** | Kiến trúc nhất quán (đồng bộ `core/` tại root) & bảo toàn 161 IDs, SUP, 12 RES, data policy. | Kiểm tra tự động 161/161 IDs, 0 broken links, 0 secret hits | Verified |
| **P1-AC16** | `README.md` fresh setup (Native & Docker), `CHANGELOG.md`, docs, test evidence, limitations, next action. | `README.md`, `CHANGELOG.md`, docs đồng bộ | Verified |
| **P1-AC17** | `L01–L06` trace đúng phase: `L06` verified, `L01–L05` pending. | [DECISION_REGISTER.md](./DECISION_REGISTER.md) §5 | Verified |
| **P1-AC18** | Commit theo nhóm & push thông thường duy nhất lên `origin/feature/phase-1-foundation`; `dev`/`main` giữ nguyên. | Xác minh Git remote SHA, `ahead/behind`, clean working tree | Verified |

---

## Ma Trận Nghiệm Thu Phase 1 Remediation (`VIEVALS-P01-REMEDIATION` — `F01–F09` & `FA01–FA10`)

| FA ID | Tiêu chí nghiệm thu Remediation | Findings liên quan | Tệp / Kiểm chứng chính | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| **FA01** | `F01–F09` được xử lý đầy đủ, từng finding liên kết file/line/test/evidence. | `F01–F09` | Bảng traceability dưới đây & báo cáo remediation | Verified |
| **FA02** | Mock worker/API không gọi arbitrary endpoint; chỉ dùng MockTransport hoặc allowlist cấu hình tường minh (fail-closed). | `F01` | `core/src/vieval_core/mock_adapters.py`, `backend/src/vieval_backend/routers/mock_jobs.py`, `worker/src/vieval_worker/actors.py`, `backend/tests/test_mock_jobs_api.py`, `worker/tests/test_worker_queues.py` | Verified |
| **FA03** | Không lộ plaintext password/API key/secret trong success/error response hoặc logs; validation redaction & `env_ref` allowlist synthetic tests. | `F02`, `F03` | `backend/src/vieval_backend/errors.py`, `core/src/vieval_core/secrets.py`, `backend/src/vieval_backend/routers/secrets.py`, `backend/tests/test_health_and_errors.py`, `core/tests/test_secret_store.py`, `backend/tests/test_secrets_artifacts_api.py` | Verified |
| **FA04** | Auth/session/CSRF/SecretStore/ArtifactStore security regression pass: rotation, multi-tab CSRF, ownership, safe download/size/checksum/path. | `F03`, `F04`, `F05` | `core/src/vieval_core/artifacts.py`, `backend/src/vieval_backend/routers/artifacts.py`, `backend/src/vieval_backend/routers/auth.py`, `frontend/src/api/client.ts`, `backend/tests/test_auth_csrf_authz.py`, `backend/tests/test_secrets_artifacts_api.py`, `frontend/src/__tests__/App.test.tsx` | Verified |
| **FA05** | Worker retry policy an toàn cho HTTP/transport/timeout mơ hồ, không replay mù side-effect; không triển khai sớm Phase 4. | `F06` | `core/src/vieval_core/mock_adapters.py` (`decide_mock_retry_action`), `worker/src/vieval_worker/actors.py`, `worker/tests/test_worker_queues.py` | Verified |
| **FA06** | **Revised v2:** CHỈ `Light` và `System` (không có `Dark` thủ công); `System` theo OS change; kiểm chứng actual rendered style trong browser; ghi addendum `ADD-UX02-V2`. | `F07` | `frontend/src/index.css`, `frontend/src/store/useAppStore.ts`, `frontend/src/App.tsx`, `frontend/src/i18n/messages.ts`, `frontend/src/__tests__/App.test.tsx`, `frontend/e2e/smoke.spec.ts`, `docs/planning/DECISION_REGISTER.md` | Verified |
| **FA07** | Docker và Native fresh setup reproducible; tách hostname/port/artifact path, health/migration/bootstrap thực tế trong môi trường test riêng, không xóa volumes hiện có. | `F08` | `.env.example`, `infrastructure/docker-compose.yml`, `frontend/vite.config.ts`, `README.md` | Verified |
| **FA08** | Manual quality gate `scripts/verify_phase1.ps1` fail-fast theo exit code từng lệnh, chứng minh lệnh thất bại không thể in `PASS`. | `F09` | `scripts/verify_phase1.ps1`, `backend/tests/test_verify_script_failfast.py` | Verified |
| **FA09** | Chạy lại toàn bộ `P1-AC01–18` với output lệnh/test thực tế, đồng bộ docs root `core/`, `L06` verified có bằng chứng, `L01–L05` pending. | Docs & Evidence | `docs/architecture/SYSTEM_ARCHITECTURE.md`, `SECURITY_ARCHITECTURE.md`, `API_CONTRACT.md`, `CHANGELOG.md`, full suite output | Verified |
| **FA10** | Commit theo nhóm và push thông thường duy nhất lên `origin/feature/phase-1-foundation`; `dev`/`main` giữ nguyên; không tự chuyển Phase 2. | Git & Report | Verified remote SHA `7f38e15`, merged `--ff-only` vào `dev` | Verified |

---

## Ma Trận Nghiệm Thu Phase 2 — Project, Target & Provider Management (`VIEVALS-P02` — `P2-AC01–P2-AC33`)

| Nhóm AC | Phạm vi tiêu chí | Tệp / Bằng chứng thực thi chính | Trạng thái |
| :--- | :--- | :--- | :--- |
| **P2-AC01 – P2-AC05** | Ghi nhận `DR-05` Accepted; Official Split Login & App Shell; Collapsible Sidebar (`240px↔56px`) + IDE Tabs; `VI/EN` + chỉ `Light`/`System` (actual OS styles); WCAG AA verdict badges & keyboard focus. | `docs/architecture/adr/0002-pending-tech-decisions.md`, `frontend/src/App.tsx`, `frontend/src/components/*`, `frontend/src/__tests__/App.test.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **P2-AC06 – P2-AC09** | Project CRUD/soft-archive trong PostgreSQL; template (`foodgo_langflow`, `synthetic_json_rest`) & JSON import preview/commit fail-closed; multi-target ownership isolation; immutable `TargetVersion` + SHA-256 `config_hash`. | `backend/src/vieval_backend/routers/resources.py`, `routers/targets.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **P2-AC10 – P2-AC12** | Reusable Python Core `RestTargetAdapter` & `LangflowTargetAdapter` qua HTTPX async; cấu hình mẫu FoodGo Langflow & synthetic JSON target *(không tự nhận live real AI, `DR-06` giữ Pending)*. | `core/src/vieval_core/target_adapters.py`, `core/tests/test_phase2_adapters_and_discovery.py` | Verified |
| **P2-AC13 – P2-AC19** | Shared Provider Profiles CRUD/disable/rotate key (AES-256-GCM, không lộ plaintext); Health Check history + fee warning acknowledgement + `$0` cloud block; project provider allowlist & data classification; SSRF/DNS-rebinding/redirect/authz negative tests; append-only sanitized `audit_logs`. | `core/src/vieval_core/network_guard.py`, `provider_adapters.py`, `backend/src/vieval_backend/routers/providers.py`, `audit.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **P2-AC20 – P2-AC25** | Alembic migration `0002_phase2_ptp` bảo toàn dữ liệu Phase 1 trên PG16; OpenAPI → TS codegen; Playwright E2E thật; full Phase 1 regressions + Phase 2 quality gates; docs/traceability nhất quán (`L06` Verified, `L01–L05` Pending); commit & push thường duy nhất `origin/feature/phase-2-project-target-provider`. | `backend/alembic/versions/0002_phase2_project_target_provider.py`, `scripts/verify_phase1.ps1`, Playwright E2E, Git verification | Verified |
| **P2-AC26 – P2-AC33** | 5 provider first-class (`openai`, `anthropic`, `gemini`, `deepseek`, `openai_compatible`) kèm DeepSeek first-class; Dynamic Model Discovery theo schema từng provider (mock transport); Searchable Model Selector chỉ chọn model đã discover (không hardcode/không nhập tay); backend reject ID chưa verify/không allowlist; xử lý pagination/timeout/401/429/empty/unsupported/malformed; per-profile cache & invalidation khi đổi key/endpoint; phân biệt `Discovered` vs `Inference Verified`; `$0` / 0 live cloud calls. | `core/src/vieval_core/provider_adapters.py`, `backend/src/vieval_backend/routers/providers.py`, `frontend/src/components/ProvidersView.tsx`, `core/tests/test_phase2_adapters_and_discovery.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |

---

## 5. Phase 2.1 — UI Kit & Design System Foundation Verification (`UAC01–UAC08`)

> **Trạng thái nghiệm thu:** **Phase 2.1: Accepted**; **Phase 2: Conditionally Accepted** cho single-user local MVP (không hỗ trợ concurrent credential writes cùng provider) sau independent audit trên baseline `8f1ef3c3932f99aa33b87c951662760f55ec6a6d` và merge vào `dev` (`2ddefac8bf3223902e8c0e979bd449d62f40aa09`). Xem mục 10 bên dưới cho điều kiện nghiệm thu và technical debt bắt buộc xử lý trước multi-user / live cloud.

| Mã tiêu chí | Mô tả tiêu chí | Bằng chứng kỹ thuật | Trạng thái |
| :--- | :--- | :--- | :--- |
| **UAC01** | Tập trung toàn bộ semantic CSS tokens (surface, text, border, focus/disabled/error, semantic verdict WCAG AA, Balanced-Compact `36–40px`), typography `Inter` + `IBM Plex Mono`, chỉ `Light` & `System` (`ADD-UX02-V2`). | `frontend/src/index.css`, `frontend/src/__tests__/App.test.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **UAC02** | Tách `ui.tsx` nguyên khối thành các modular typed UI primitives (`button`, `input`/`password`/`textarea`, `select`/`SearchableCombobox`, `checkbox`, `form-field`, `dialog`/`drawer`, `dropdown`, `tooltip`, `toast`, `badge`, `card`) đủ a11y/keyboard/validation/loading/disabled. | `frontend/src/components/ui/*`, `frontend/src/__tests__/UiKit.test.tsx` | Verified |
| **UAC03** | Xây dựng shared components (`DataTable` trên TanStack Table v8, `PageHeader`, `EmptyState`, `ErrorBanner`, `LoadingSkeleton`) và refactor toàn bộ các màn hình Phase 2 + `App.tsx` giữ nguyên API/CSRF/auth/model validation. | `frontend/src/components/shared/*`, `frontend/src/components/*View.tsx`, `frontend/src/App.tsx` | Verified |
| **UAC04** | Dev-only Component Gallery tại `/dev/ui-kit` bảo vệ bởi `import.meta.env.DEV`, chỉ dùng dữ liệu synthetic, 0 network calls, và bị loại bỏ hoàn toàn khỏi production build (`frontend/dist`). | `frontend/src/components/dev/UiKitGallery.tsx`, `frontend/src/App.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **UAC05** | Self-host `Inter` (`@fontsource-variable/inter`) và `IBM Plex Mono` (`@fontsource/ibm-plex-mono`, SIL OFL 1.1), gỡ toàn bộ Google Fonts/CDN khỏi `frontend/index.html`, xác minh 0 external font requests trong Playwright & `dist/`. | `frontend/package.json`, `frontend/index.html`, `frontend/src/main.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **UAC06** | Đủ Vitest component/a11y/keyboard tests, Playwright E2E regression + font + prod preview `/dev/ui-kit` exclusion, full `scripts/verify_phase1.ps1`, secret/docs scan, `$0` / 0 live cloud calls. | `frontend/src/__tests__/UiKit.test.tsx`, `frontend/e2e/smoke.spec.ts`, `scripts/verify_phase1.ps1` | Verified |
| **UAC07** | Tài liệu hóa đầy đủ tokens, component API, `/dev/ui-kit`, font licenses, `ADD-DR05-MONO` và cập nhật ADR-0002 / Decision Register / Acceptance Criteria / README / CHANGELOG; không tuyên bố sớm nghiệm thu Phase 2. | `docs/engineering/UI_KIT.md`, `docs/architecture/adr/0002-pending-tech-decisions.md`, `docs/planning/DECISION_REGISTER.md`, `README.md`, `CHANGELOG.md` | Verified |
| **UAC08** | Commit theo phạm vi và push thường duy nhất lên `origin/feature/phase-2-project-target-provider`; giữ nguyên `dev`/`main`/`feature/phase-1-foundation`; không merge/archive/Phase 3. | Git log & `git ls-remote origin` trên `feature/phase-2-project-target-provider` | Verified |

---

## 6. Phase 2.1 UI Kit Polish Closeout Traceability (`VIEVALS-P02-UIKIT-CLOSEOUT` — `R01–R03`, `R05`, `CO01–CO05`)

> **Trạng thái nghiệm thu:** Phase 2 & Phase 2.1 vẫn **chưa nghiệm thu chính thức**; bước tiếp theo sau closeout là independent review / audit độc lập (bao gồm hạng mục `R04` Network Guard DNS/connection binding đang giữ nguyên cho audit Phase 2, không sửa backend trong closeout).

| Mã hạng mục | Phạm vi kiểm chứng | Bằng chứng kỹ thuật | Trạng thái |
| :--- | :--- | :--- | :--- |
| **CO01 / R01** | Xác minh baseline Git & hoàn tất local polish đã duyệt: Neutral Zinc, Primary Charcoal, Cobalt accent, 3-tier `SemanticBadge`, `SelectMenu`, `DropdownMenu` integration, `UiIcon` optical stroke; bảo toàn Inter + IBM Plex Mono, Light/System only, DR-05 shell & P2 dynamic model selection. | `frontend/src/index.css`, `frontend/src/components/ui/*`, `frontend/src/components/shared/DataTable.tsx`, `frontend/src/App.tsx`, `frontend/src/components/*View.tsx`, `UiKitGallery.tsx` | Verified |
| **CO02 / R03** | Rà soát & tích hợp 2 workspace skills đã duyệt (`ui-craft-system`, `icon-craft-system`), ghi nhận `ADD-DR05-POLISH` tại ADR-0002 & `DECISION_REGISTER.md` không sửa lịch sử, đồng bộ `UI_KIT.md`, `README.md`, `CHANGELOG.md`, `ACCEPTANCE_CRITERIA.md`. | `.agents/skills/*/SKILL.md`, `docs/engineering/UI_KIT.md`, `docs/architecture/adr/0002-pending-tech-decisions.md`, `docs/planning/DECISION_REGISTER.md` | Verified |
| **CO03 / R05** | Bổ sung & xác minh keyboard navigation (`ArrowDown`/`ArrowUp`/`Home`/`End`/`Enter`/`Escape`), `aria-controls`, `aria-activedescendant`, focus return cho `SelectMenu`/`SearchableCombobox`/`DropdownMenu`; chạy đầy đủ quality gates Phase 1+2/2.1, Playwright dev E2E + production preview (0 external font calls, gallery excluded) & secret/docs scan. | `frontend/src/components/ui/select.tsx`, `dropdown.tsx`, `frontend/src/__tests__/UiKit.test.tsx`, `frontend/e2e/smoke.spec.ts`, `scripts/verify_phase1.ps1` | Verified |
| **CO04 / CO05** | Commit/push thường duy nhất lên `origin/feature/phase-2-project-target-provider`, xác minh remote SHA cuối & working tree sạch, `dev`/`main`/`feature/phase-1-foundation` nguyên vẹn; báo cáo đầy đủ bằng chứng thực tế, trạng thái `R04`/`R05` và giới hạn. | Git log, `git ls-remote origin`, báo cáo closeout | Verified |

---

## 7. Phase 2 Remediation — Security, Functional Completeness & Regression Hardening (`VIEVALS-P02-REMEDIATION` — `MA01–MA12`)

> **Trạng thái nghiệm thu:** Phase 2 & Phase 2.1 vẫn **chưa nghiệm thu chính thức**; bước tiếp theo sau remediation là **independent audit độc lập bởi ChatGPT** (`L06` Verified subject to regression; `L01–L05`, `DR-04` live budget, `DR-06` giữ Pending).

| Mã tiêu chí | Hạng mục khắc phục (`A01–A08`, `M01–M09`) | Bằng chứng kỹ thuật chính | Trạng thái |
| :--- | :--- | :--- | :--- |
| **MA01 (`A01`/`M01`)** | Sửa lỗi false `inference_verified`: GET catalog không bao giờ trả `inference_verified`; `minimal_probe` yêu cầu `fee_warning_acknowledged`, model đã chọn, bị chặn live cloud dưới `$0` và chỉ trả `inference_verified` sau request inference synthetic hợp lệ. | `core/src/vieval_core/provider_adapters.py`, `core/tests/test_phase2_adapters_and_discovery.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **MA02 (`A02`/`M02`/`R04`)** | Network Guard destination IP binding (`PinnedNetworkTransport`), `trust_env=False`, chặn DNS rebinding giữa các lời gọi, IPv4-mapped IPv6, URL credentials, non-http schemes, redirect & cloud fallback. | `core/src/vieval_core/network_guard.py`, `core/tests/test_phase2_adapters_and_discovery.py` | Verified |
| **MA03 (`A03`/`M03`)** | Shared scoped secret authorization (`target_security.py`) trên create/version/import preview/commit và lúc resolve/use; cấm cross-project secret ref khi import; atomic invalid import không partial write. | `backend/src/vieval_backend/target_security.py`, `routers/targets.py`, `routers/resources.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **MA04 (`A04`/`M04`)** | Credential-safe Target Config (`extra="forbid"`, cấm credential trong URL/query/headers/input_template/tweaks, bảo toàn non-secret headers/mappings & immutable `TargetVersion`, không echo secret trong lỗi). | `core/src/vieval_core/target_adapters.py`, `backend/src/vieval_backend/target_security.py`, `core/tests/*`, `backend/tests/*` | Verified |
| **MA05 (`A05`/`M05`)** | Provider catalog fail-closed sau lỗi refresh/health, disable, TTL expiry hoặc tranh chấp `credential_revision` đồng thời; revalidate allowlist & `data_classification` khi chọn model theo project. | `backend/src/vieval_backend/routers/providers.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **MA06 (`A06`/`M06`)** | Hoàn thiện Phase 2 UI trên typed APIs: Edit Project + confirm archive, Allowlist add/remove + allowed model IDs, Edit Target + New Immutable Version (no-code/JSON), Edit Provider/Replace Key/Rotate/Disable; phủ E2E thực tế. | `frontend/src/components/{Projects,Targets,Providers}View.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **MA07 (`A07`/`M07`/`R05`)** | Hoàn thiện `DropdownMenu` keyboard (`ArrowUp`/`Down`/`Home`/`End`/`Enter`/`Space`/`Escape`), skip disabled, focus management & ARIA, kiểm chứng bằng Vitest + Playwright. | `frontend/src/components/ui/dropdown.tsx`, `frontend/src/__tests__/UiKit.test.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **MA08 (`A08`/`M08`)** | Đồng bộ `DATA_MODEL.md`, `API_CONTRACT.md`, `ACCEPTANCE_CRITERIA.md`, `README.md`, `CHANGELOG.md` với schema/route/5 providers/AES-256-GCM thực tế; giữ nguyên 161 IDs/`L01–06`/`DR-04`/`DR-06`. | `docs/architecture/{DATA_MODEL,API_CONTRACT}.md`, `docs/planning/ACCEPTANCE_CRITERIA.md`, `README.md`, `CHANGELOG.md` | Verified |
| **MA09–MA12 (`M09`, `M09-UAT`)** | Full quality gates Phase 1/2/2.1, Playwright dev + prod preview, `$0`/0 live cloud calls, tài khoản local UAT synthetic lưu ngoài Git đã verify login thực tế, commit/push thường duy nhất `origin/feature/phase-2-project-target-provider`, `dev`/`main` nguyên vẹn. | `scripts/verify_phase1.ps1`, Playwright dev/prod, Git verification, local-only UAT artifact | Verified |

---

## 8. Phase 2 / 2.1 Final Hardening (`VIEVALS-P02-FINAL-HARDENING` — `FH01–FH07`, `IA01–IA02`, `IA05–IA08`)

> **Trạng thái nghiệm thu:** Phase 2 & Phase 2.1 vẫn **chưa nghiệm thu chính thức** (`L06` Verified subject to regression; `L01–L05`, `DR-04` live budget, `DR-06` giữ Pending). Bước tiếp theo sau khi đóng gói bằng chứng là **independent re-audit bởi ChatGPT**.

| Mã tiêu chí | Hạng mục hardening (`IA01`, `IA02`, `IA05–IA08`) | Bằng chứng kỹ thuật chính | Trạng thái |
| :--- | :--- | :--- | :--- |
| **FH01 (`IA05`)** | Khắc phục false `inference_verified` tại `_validate_minimal_probe_response`: xác thực chặt theo schema từng provider trong cả 5 loại (`openai`, `anthropic`, `gemini`, `deepseek`, `openai_compatible`), chặn nested element không hợp lệ, content rỗng/thiếu, payload lỗi, model không khớp; giữ nguyên phân tách discovery vs inference, fee ack, provenance và chặn live cloud `$0`. | `core/src/vieval_core/provider_adapters.py`, `core/tests/test_phase2_adapters_and_discovery.py` (`test_fh01_all_five_providers_strict_inference_response_validation`) | Verified |
| **FH02 (`IA06`)** | Khắc phục `providers.py`: discovery thành công nhưng probe thất bại phải vô hiệu hóa usable cache (`catalog_credential_revision = None`, `selected_model_verification = "stale"`) đồng thời giữ trung thực trạng thái discovery/inference trong `ProviderHealthCheck`; cập nhật atomic conditional OCC (`UPDATE ... WHERE`) cho refresh/select/health-check; xử lý fail-closed lỗi giải mã/resolve secret, TTL expiry, model biến mất (không auto-switch), disable/re-enable và allowlist/classification. | `backend/src/vieval_backend/routers/providers.py`, `backend/tests/test_phase2_ptp_api.py` (`test_fh02_failed_probe_invalidates_cache_occ_concurrency_ttl_and_secret_fail`) | Verified |
| **FH03 (`IA07`)** | Chặn custom auth headers và opaque credentials trong `static_headers`, kiểm soát `auth_header_name`, chặn nested URLs/templates/tweaks chứa credential, và kiểm soát `provider.base_url` ở create/update/read (không echo secret, giữ nguyên non-secret headers hợp lệ và bất biến `TargetVersion` lịch sử). | `core/src/vieval_core/target_adapters.py`, `backend/src/vieval_backend/routers/providers.py`, `core/tests/test_phase2_adapters_and_discovery.py`, `backend/tests/test_phase2_ptp_api.py` | Verified |
| **FH04 (`IA08`)** | Tách `NetworkPolicyError(Exception)` khỏi `ValueError` trong `network_guard.py`; tách kiểm tra literal IP khỏi `try/except ValueError` để cả real và mock transport đều chặn forbidden literal IP & resolved DNS IP, xác minh IP pinning, Host header, TLS `sni_hostname`, `trust_env=False`, `follow_redirects=False` qua synthetic transport/resolver cục bộ. | `core/src/vieval_core/network_guard.py`, `core/tests/test_phase2_adapters_and_discovery.py` (`test_fh04_network_guard_exception_separation_mock_literal_dns_and_sni`) | Verified |
| **FH05 (`IA01`)** | Bổ sung đủ 4 luồng E2E thực tế trên local API: thay/xoay khóa provider (masked synthetic, không lộ plaintext trong DOM), xác nhận/hủy archive project, cấu hình + thực thi `allowed_model_ids`, và kiểm tra `config_hash` v1 không đổi sau khi tạo v2; bảo toàn UI Kit, keyboard/ARIA, Light/System và 0 external font requests. | `frontend/src/components/TargetsView.tsx`, `frontend/e2e/smoke.spec.ts` | Verified |
| **FH06 (`IA02`)** | Pre-seed dữ liệu synthetic Phase 1 trên PostgreSQL 16 cô lập tại revision `0001_phase1_foundation`, ghi nhận counts/IDs/SHA-256 của cả 6 bảng, nâng cấp Alembic `0001 -> 0002_phase2_ptp`, xác minh bảo toàn 100% dữ liệu Phase 1, defaults Phase 2, FK và API thực tế (không động vào volume hiện có hay migration đã apply). | Isolated PG16 pre-seeded `0001 -> 0002` verification log (outside-repo audit evidence package) | Verified |
| **FH07** | Chạy toàn bộ quality gates (Ruff, mypy, pytest, core isolation, OpenAPI, TS, ESLint, Vitest, Vite build, Playwright dev trên PG/Redis/worker cô lập & prod preview, docs/secret scan), cập nhật traceability trung thực, commit/push thường duy nhất lên `origin/feature/phase-2-project-target-provider`, và đóng gói bản final SHA audit evidence package đã sanitize ngoài repo kèm manifest SHA-256. | `scripts/verify_phase1.ps1`, Playwright dev/prod, Git verification, outside-repo sanitized audit archive | Verified |

---

## 9. Phase 2 / 2.1 OCC & Allowlist Closeout (`VIEVALS-P02-OCC-CLOSEOUT` — `OC01–OC04`, `IA09–IA10`)

> **Trạng thái nghiệm thu:** Phase 2 & Phase 2.1 vẫn **chưa nghiệm thu chính thức** (`L06` Verified subject to regression; `L01–L05`, `DR-04` live budget, `DR-06` giữ Pending). Bước tiếp theo là **independent re-audit bởi ChatGPT**.

| Mã tiêu chí | Hạng mục closeout (`IA09`, `IA10`) | Bằng chứng kỹ thuật chính | Trạng thái |
| :--- | :--- | :--- | :--- |
| **OC01 (`IA09`)** | Thêm cột monotonic `state_generation` (`0003_provider_state_generation` forward-only migration, không sửa migration lịch sử) và gắn toàn bộ cập nhật provider (`update`, `rotate-key`, `refresh`, `select-model`, `health-check`) vào atomic conditional OCC theo `state_generation`, `selected_model_id`, `credential_revision` và catalog state; chặn hoàn toàn kết quả probe cũ gắn nhầm `inference_verified` cho model mới, bao gồm ABA (`A→B→A`), `disable→re-enable` và `refresh` vs `select-model`. | `backend/src/vieval_backend/models.py`, `backend/alembic/versions/0003_provider_state_generation.py`, `backend/src/vieval_backend/routers/providers.py` | Verified |
| **OC02** | Bổ sung deterministic interleaved API/integration regressions cho `health-probe` vs `select-model`, ABA (`A→B→A`), `disable→re-enable`, `refresh` vs `select-model`, và xác minh bảo toàn dữ liệu migration `0001 -> 0002 -> 0003` trên PG16 cô lập; giữ xanh toàn bộ FH01–FH07. | `backend/tests/test_phase2_ptp_api.py` (`test_oc01_oc02_provider_occ_interleaving_and_aba_races`), isolated PG16 `0001 -> 0002 -> 0003` verification | Verified |
| **OC03 (`IA10`)** | Nâng cấp Playwright allowlist E2E dùng fresh synthetic catalog cục bộ (`http://127.0.0.1:8196/v1`, `$0` / 0 live cloud, auth + CSRF hợp lệ) có cả model được phép (`syn-allowed-model`) và bị chặn (`syn-blocked-model`); xác minh chọn model hợp lệ trả chính xác `200` (`discovered`) và chọn model bị chặn trả chính xác `403` + `MODEL_NOT_ALLOWLISTED_FOR_PROJECT`. | `frontend/e2e/smoke.spec.ts`, isolated Playwright Dev E2E + Prod Preview | Verified |
| **OC04** | Chạy toàn bộ quality gates (Ruff, mypy, pytest, core isolation, OpenAPI, TS, ESLint, Vitest, Vite build, Playwright dev trên PG/Redis/worker cô lập & prod preview, docs/secret scan, PG16 migration `0001->0002->0003`), cập nhật traceability `IA09/IA10`, commit/push thường duy nhất `origin/feature/phase-2-project-target-provider`, và đóng gói bản sanitized audit package ngoài repo kèm manifest SHA-256 + lockfiles. | `scripts/verify_phase1.ps1`, Playwright dev/prod, PG16 migration log, outside-repo sanitized audit archive | Verified |

---

## 10. Phase 2 / 2.1 Acceptance Closeout & Merge vào `dev` (`VIEVALS-P02-ACCEPTANCE-MERGE` — `CM01–CM06`)

- **Quyết định nghiệm thu đã duyệt:**
  - **Phase 2 (`VIEVALS-P02`):** **Conditionally Accepted** cho **single-user local MVP** (chính sách `$0` / local-first, không hỗ trợ ghi đồng thời credential/rotation trên cùng một provider profile). **Chưa production-ready.**
  - **Phase 2.1 (`VIEVALS-P02-UIKIT`):** **Accepted** (Neutral Zinc / Primary Charcoal / Cobalt accent, self-hosted Inter + IBM Plex Mono, chỉ `Light` & `System`, `/dev/ui-kit` bị loại khỏi prod build, keyboard/ARIA đã xác minh).
- **Baseline đã audit & Merge:**
  - Audited feature baseline SHA (`feature/phase-2-project-target-provider`): `8f1ef3c3932f99aa33b87c951662760f55ec6a6d`
  - Merge commit trên `dev`: `2ddefac8bf3223902e8c0e979bd449d62f40aa09`
- **Technical Debt bắt buộc xử lý trước multi-user hoặc live cloud:**
  - **OCC atomicity tại `update_provider` và `rotate_provider_key_encryption`** (`backend/src/vieval_backend/routers/providers.py`): hiện hai endpoint này cập nhật ORM `prov.state_generation += 1` trong transaction thay vì atomic conditional `UPDATE ... WHERE state_generation = :expected_gen` / `SET state_generation = state_generation + 1`; bắt buộc nâng cấp thành atomic OCC hoàn toàn trước khi mở multi-user concurrent writes hoặc live cloud.
- **Quyết định & giới hạn giữ nguyên Pending:**
  - `L01–L05`: **Pending** theo các phase tương ứng; `L06`: **Verified (subject to regression)**.
  - `DR-04` (live cloud allowlist/budget) & `DR-06` (FoodGo live target): **Pending**.
  - Bảo toàn nguyên vẹn lịch sử 161 decisions, `SUP-R2-UX`, `SUP-R5-JUDGE`, `RES01–RES12`.
- **Bước tiếp theo:** Lập kế hoạch Phase 3 (chưa triển khai Phase 3 trong closeout này).

---

## 11. Ma Trận Nghiệm Thu Phase 3 — Dataset, Test Case & Rules Management (`VIEVALS-P03` — `P3-AC01–P3-AC19`)

> **Trạng thái nghiệm thu:** Đã triển khai trên nhánh `feature/phase-3-dataset-management` (tách từ exact baseline `dev=8ed8b2edfa4eb2ef15506ae343e1a680c06b7f27`), **chưa nghiệm thu chính thức** — bước tiếp theo là **independent audit độc lập bởi ChatGPT**. Bảo toàn nguyên vẹn ghi nhận Phase 2 Conditional Acceptance, technical debt OCC tại `update_provider`/`rotate_provider_key_encryption`, `L01–L05`/`DR-04`/`DR-06` Pending, `L06` Verified (subject to regression), và 161 decisions + `SUP`/`RES01–12`. Chính sách `$0` / 0 live cloud calls.

| AC ID | Tiêu chí nghiệm thu Phase 3 | Bằng chứng kỹ thuật & kiểm thử thực tế | Trạng thái |
| :--- | :--- | :--- | :--- |
| **P3-AC01** | Full baseline regression pass trước khi sửa code; xác minh exact baseline `dev=8ed8b2ed...`, `main=da94b6e`, `P2=8f1ef3c`, `P1=7f38e15`. | Local & remote SHA khớp 100%; `scripts/verify_phase1.ps1` baseline PASSED (Ruff 53, mypy 36, pytest 52/52, Vitest 15/15, Vite build). | Verified |
| **P3-AC02** | Dataset CRUD, soft-archive, project ownership boundaries (403 cross-user/cross-project). | `backend/src/vieval_backend/routers/datasets.py`, `backend/tests/test_phase3_datasets_api.py`. | Verified |
| **P3-AC03** | 1/n ordered turns (`text`/`json`), unique `turn_index`. | `models.py` (`TestTurn`, `uq_turn_case_index`), `routers/datasets.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC04** | `expected_behavior`/`expected_output`/`structured_assertions`/`rule_version_ids` tại cả turn và case. | `schemas.py`, `routers/datasets.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC05** | Case lifecycle (`draft → ready → archived`) & validation ready yêu cầu >=1 turn. | `routers/datasets.py`, `DatasetsView.tsx`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC06** | Core độc lập FastAPI hỗ trợ 4 định dạng import (`.xlsx`, `.csv`, `.json`, `.jsonl`) qua `openpyxl` + stdlib; bounded upload/zip expansion; chặn formula. | `core/src/vieval_core/dataset_import.py`, `core/tests/test_phase3_datasets.py`, `core/tests/test_core_isolation.py`. | Verified |
| **P3-AC07** | Custom column mapping & parse/validate toàn bộ dòng kèm lỗi theo dòng. | `dataset_import.py` (`parse_and_validate_import`), `test_phase3_datasets.py`. | Verified |
| **P3-AC08** | Preview không ghi dataset; scoped expiring preview token (user/project/dataset/draft_revision/mapping/hash); chặn stale/foreign/replayed/expired/tampered; atomic valid-rows-only commit. | `models.py` (`DatasetImportPreview`), `routers/datasets.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC09** | Export 4 định dạng (`.xlsx`, `.csv`, `.json`, `.jsonl`) & round-trip chính xác, trung hòa formula spreadsheet. | `core/src/vieval_core/dataset_export.py`, `routers/datasets.py`, `core/tests/test_phase3_datasets.py`. | Verified |
| **P3-AC10** | Exact duplicate detection qua canonical normalized turns SHA-256 (không AI near-duplicate). | `dataset_variables.py` (`compute_case_input_fingerprint`), `GET /dataset-versions/{ver_id}/duplicates`, `test_phase3_datasets.py`. | Verified |
| **P3-AC11** | Published snapshot/version/SHA-256 bất biến trên mọi nested mutation routes (`PATCH/DELETE` case, `POST/PATCH/DELETE` turn) và bất biến trước thay đổi persona/fixture/rule sau publish; copy-on-write Draft mới. | `routers/datasets.py` (`frozen_refs_json`, `is_immutable`, `409 DATASET_VERSION_IMMUTABLE`), `test_phase3_datasets_api.py`. | Verified |
| **P3-AC12** | Deterministic safe placeholder resolution preview (không `eval`), precedence `case > dataset > persona > fixture`, kiểm tra missing/type/cycle, cờ `fixture_manual_required` & `phase4_deferred`. | `core/src/vieval_core/dataset_variables.py`, `POST /dataset-versions/{ver_id}/preview-variables`, `test_phase3_datasets.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC13** | MVP Document/DocumentVersion (artifact authz, checksum, revoke) & RuleVersion (severity, refs, chặn cross-project/inactive). | `routers/dataset_resources.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC14** | Suites (`business`/`smoke`/`regression`/`guardrail`/`custom`) & safe typed filter DSL + explicit membership validation. | `dataset_variables.py` (`SuiteFilterQuery`), `routers/dataset_resources.py`, `test_phase3_datasets_api.py`. | Verified |
| **P3-AC15** | Frontend Datasets Workspace (TanStack Table v8, inline edit, expandable multi-turn, details drawer, no-code/JSON, import/export, publish/COW, keyboard/ARIA, VI/EN, Light/System, 3 Mobbin references). | `frontend/src/components/DatasetsView.tsx`, `frontend/src/App.tsx`, `frontend/e2e/smoke.spec.ts`. | Verified |
| **P3-AC16** | Benchmark 100 & 1,000 synthetic cases đo thực tế (không bịa): 100 cases (preview `22.51ms`, commit `68.46ms`, grid50 `21.14ms`, export XLSX `58.71ms`); 1,000 cases (preview `77.39ms`, commit `520.76ms`, grid50 `17.48ms`, export XLSX `312.69ms`). | Synthetic local benchmark log (bao gồm trong audit evidence ZIP). | Verified |
| **P3-AC17** | Isolated PG16 forward migration `0001_phase1_foundation → 0002_phase2_ptp → 0003_provider_state_generation → 0004_phase3_datasets` bảo toàn 100% bảng/dữ liệu Phase 1 & 2, tạo đủ 12 bảng Phase 3. | `backend/alembic/versions/0004_phase3_datasets.py`, isolated PG16 migration verification log. | Verified |
| **P3-AC18** | Full `scripts/verify_phase1.ps1` (Ruff 61, mypy 41, pytest 62/62, core isolation, OpenAPI codegen, tsc, ESLint, Vitest 15/15, Vite build), Playwright Dev E2E (isolated PG16/Redis7) & Prod Preview, docs/secret/font/gallery scans; `$0` / 0 live cloud calls. | `scripts/verify_phase1.ps1`, Playwright Dev & Prod Preview logs, scan report. | Verified |
| **P3-AC19** | Commit & push thường duy nhất lên `origin/feature/phase-3-dataset-management`, `dev`/`main`/nhánh cũ giữ nguyên, clean tracked tree, không merge/archive, kèm sanitized audit evidence ZIP ngoài repo cho independent audit. | Git verification & outside-repo `ViEvals_Phase3_Audit_Evidence_<sha>.zip` kèm `MANIFEST_SHA256.json`. | Verified |
