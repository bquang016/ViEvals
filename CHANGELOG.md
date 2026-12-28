# Changelog

Tài liệu ghi nhận lịch sử thay đổi theo từng phase của **ViEvals** (`DEV08`).

## [Phase 5.3 — Live UAT Stabilization & Final Closeout (`C01–C04`, `AC01–AC04`)] - 2026-12-28 (`feature/phase-5-hybrid-evaluation`)

### Accepted Conditionally (`VIEVALS-P05.3-FINAL-CLOSEOUT` @ `5330496` kế thừa `6e6a213`)
- **Closeout Phase 5.3:** Hoàn tất UX tiếng Việt Simple First / Advanced Optional (`QuickTestWizard.tsx`, `RunsView.tsx`, `EvaluationPanels.tsx`, `TraceEvidencePanels.tsx`), honest trace guidance (`LIVE_TRACE_SOURCE_REQUIRED`), regression Judge negative/invalid-NA/missing-tool-trace (`test_p53_c03_judge_negative_fail_error_invalid_na_and_missing_tool_trace`), và hướng dẫn QC 1 trang `docs/guide/FOODGO_UAT.md`.
- **4 Nợ kỹ thuật (Conditional Acceptance Debts):**
  1. **Live trace correlation:** FoodGo hiện chưa có Langfuse/session-correlated trace source; cần xác thực trace correlation thật khi có nguồn hỗ trợ.
  2. **Negative live Judge:** Mới xác minh negative/error/invalid-N/A qua offline/mock regression; chưa chạy negative live Judge có phí.
  3. **Full regression/worker evidence:** Cần bảo toàn và đối chiếu full PG16/Redis/Dramatiq worker evidence khi tổng hợp bàn giao.
  4. **Phân biệt PASS kỹ thuật vs PASS nghiệp vụ ở Phase 7:** Không coi technical HTTP 200 / execution pass là business PASS.

## [Phase 5 — Hybrid Evaluation Engine & Optional Mock Judge (`R00–R14`, `P5-AC00–P5-AC08`, `EV01–EV15`, `L01`)] - 2026-12-24 (`feature/phase-5-hybrid-evaluation`)

### Added (`VIEVALS-P05-HYBRID-EVALUATION-ENGINE` — Pending Independent Acceptance)
- **Core Hybrid Evaluation Engine (`core/src/vieval_core/evaluation_engine.py`):** Độc lập FastAPI/SQLAlchemy (`test_core_isolation.py` pass); `EvaluatorRegistry` hỗ trợ Exact Match, Contains, Safe Regex (chặn ReDoS), JSONPath, JSON Schema, Tool/Trace Evidence (bám chặt P4.2 normalized trace, `L01` trả `NOT_EVALUATED` khi thiếu trace bắt buộc), Conversation `$RESET` isolation, và `MockLlmJudgeEvaluator` (mặc định **OFF**, `LIVE_JUDGE_LOCKED_P5=True`, JSON Schema validation, prompt-injection defense `EV12`, majority vote `EV14`, same-model disclosure `EV13`); bảng chân trị tổng hợp turn → case → run với critical-fail dominance và `Pass Rate = PASS / (PASS + FAIL)` (`MET09`).
- **Database Migration `0009` & Durable Evaluation Worker (`0009_phase5_hybrid_evaluation.py`, `evaluation_service.py`, `routers/evaluations.py`, `actors.py`, `main.py`):** 3 bảng forward-only (`evaluator_profiles`, `evaluation_jobs`, `evaluation_results`), REST `/api/v1` CRUD/templates/dry-test/evaluate/overview, Dramatiq `EVALUATION_QUEUE` worker với lease fencing, idempotency, autonomous reconciler phục hồi sau Redis `FLUSHALL`, lịch sử bất biến và **0 chatbot replay**.
- **No-Code Evaluation UI (`EvaluationPanels.tsx`, `RunsView.tsx`):** 100% UI Kit & `--ve-*` tokens: `EvaluationConfigModal` (template tiếng Việt, danh sách tiêu chí no-code, toggle Judge OFF mặc định, chế độ JSON lossless), `RunEvaluationSummaryBar` (`PASS`/`FAIL`/`NOT_EVAL`/`N/A`/`ERR`/`Pass Rate`), và `TurnEvaluationSection` tách biệt khỏi Input/Expected/Observed/Trace.
- **Verification (`$0` / 0 live calls):** PG16 fresh `0001→0009` (43 bảng) & populated `0008→0009` (39/39 bảng cũ khớp SHA-256), real Dramatiq worker (`PID=19680`), đánh giá offline FoodGo (12 cases/15 turns), IT Helpdesk synthetic (PASS/FAIL/malformed/injection/exec-error), Redis `FLUSHALL` recovery, stress 100 cases (`0.523s`) & 1.000 cases (`1.029s`), Playwright `msedge` UI, Ruff/mypy/Pytest/tsc/ESLint/Vitest/Vite build đều pass.

## [Phase 4.3 — Controlled FoodGo Live E2E & Limited Live Execution Opt-in (`R01–R09`, `P43-AC01–P43-AC05`)] - 2026-12-24 (`feature/phase-4.2-trace-collection`)

### Added & Verified (`VIEVALS-P04.3-FOODGO-LIVE-E2E` — Conditional Accepted)
- **Narrowly Scoped Limited Live Execution Opt-in (Default OFF):**
  - `backend/src/vieval_backend/config.py`: Bổ sung cờ opt-in fail-closed `VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION` (mặc định **`False`**, giữ nguyên khóa live mặc định và bảo toàn toàn bộ test `$0`).
  - `backend/src/vieval_backend/execution_service.py`: Chỉ cho phép `run_mode="live"` khi `VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION=true` **và** có giới hạn cứng `policy.max_requests` (`LIVE_MAX_REQUESTS_REQUIRED`), giữ nguyên yêu cầu `unknown_cost_opt_in` & `NetworkPolicy`.
  - `worker/src/vieval_worker/execution_worker.py`: Thêm nhánh live HTTP dispatch cho `LangflowTargetAdapter`/`RestTargetAdapter`, resolve `secret_ref_id` qua `AesGcmSecretStore` (`resolve_scoped_target_secret`) và chặn SSRF/origin ngoài allowlist (`NETWORK_POLICY_BLOCKED`). Không hardcode FoodGo vào mã nguồn sản phẩm.
- **Controlled FoodGo Live E2E Verification (`<= $1.00`, Judge OFF, Langfuse OFF):**
  - Offline dry-run 12 case / 15 lượt (`$0`, 0 live call) và chứng minh hard stop-condition (`max_requests=2` → `2 completed / 13 blocked`).
  - Thực thi qua **PG16 + Redis 7 + Real Dramatiq OS Worker (`PID=37592`)** với `LangflowTargetAdapter` → FoodGo Langflow 1.14.1 (`:7860`) → FoodGo Mock Tools (`:8000`) + Gemini (`gemini-3.5-flash`): **12/12 case, 15/15 lượt `completed`**, 0 lỗi, 0 retry, xác minh `FG-10` multi-turn continuity, `FG-11` `$RESET` session isolation, `FG-07..09` guardrails (~184–221ms, skip LLM), `FG-12` 422 error handling, idempotent 1 attempt/turn.
  - Tổng tích lũy 2 lần chạy có kiểm soát: 30 outbound calls (24 LLM-bearing + 6 guardrail skip LLM), 0 retry, actual token/cost = `unknown`, trần ước tính xấu nhất = `$0.7584` (24 LLM turns) / `$0.9480` (30 turns) **≤ `$1.00`**.
  - Xác minh UI ViEvals thực tế bằng Playwright (`msedge`, `$0`) kèm 4 ảnh chụp màn hình; Quality Gates: Ruff 0 lỗi, mypy 0 lỗi, Pytest 3/3 P4.3 + 8/8 P4.2 + 14/14 P4.1 passed.
- **Known Limitations:** Token/cost thực tế từ FoodGo là `unknown` (ràng buộc bằng `max_requests` + trần ước tính); Langfuse không bật trên FoodGo (`not_configured` / `unavailable_not_enabled`); nhãn UI dropdown `live` trong `RunsView.tsx` giữ nguyên ngoài phạm vi Phase 4.3.

## [Phase 4.2 Trace Integration & Evidence Collection (`R01–R12`, `TC01–TC14`)] - 2026-12-24 (`feature/phase-4.2-trace-collection`)

### Added (`VIEVALS-P04.2`)
- **Database & Migration (`0008_phase42_trace_collection.py`):** Bổ sung 3 bảng forward-only `trace_connectors`, `trace_extraction_profiles` (versioned bất biến), và `turn_trace_evidences` (lịch sử snapshot bất biến theo `collection_attempt_no` + `is_current`). Xác minh trên PG16 cô lập: fresh `0001→0008` (39 bảng) & populated `0007→0008` (36/36 bảng cũ khớp 100% SHA-256).
- **Core Trace Collector (`core/src/vieval_core/trace_collector.py`):** Độc lập hoàn toàn với FastAPI & `TargetAdapter`; hỗ trợ `MockLangfuseTraceConnector` (`$0`, khóa live cloud `LIVE_TRACE_LOCKED_P42=True`), `NoTraceConnector`, tương quan chặt `correlate_trace_candidates` (cấm suy diễn từ `user_id`, cô lập `$RESET`), safe pure-Python JSONPath `evaluate_jsonpath`, no-code presets (Langfuse & IT Helpdesk JSON độc lập), bảo toàn nguyên vẹn `malformed_json`, redaction secret/PII và parser import JSON/JSONL offline.
- **Backend API & Async Worker (`trace_service.py`, `routers/traces.py`, `actors.py`, `execution_worker.py`):** CRUD project-scoped Trace Connectors & Versioned Extraction Profiles, zero-network dry-test extract, gắn `trace_config` bất biến vào Run snapshot, thu thập & poll có giới hạn qua Dramatiq (`run_trace_collection_job`) + Outbox reconciler, re-fetch từng lượt/toàn run **không replay chatbot** (idempotent & giữ lịch sử cũ), và offline JSON/JSONL trace import preview/commit.
- **Frontend UI (`TraceEvidencePanels.tsx`, `RunsView.tsx`):** Xây dựng 100% trên UI Kit & `--ve-*` tokens: `TraceConfigModal` (No-code + custom JSONPath + lossless JSON toggle), `OfflineTraceImportModal`, Run Trace Summary badge, nút Re-fetch không gọi lại bot, và `TurnTraceEvidenceSection` tiếng Việt tách biệt `Expected` vs `Observed` vs `Evaluation` kèm mục chẩn đoán nâng cao thu gọn mặc định.
- **Verification & Docs:** Pytest **132/132**, Ruff 0 lỗi, mypy 0 lỗi, `tsc --noEmit` 0 lỗi, ESLint 0 lỗi, Vitest **34/34**, Vite build pass, Playwright `1.66.1` (`msedge`) **4/4**, PG16 + Redis 7 + real Dramatiq worker 100 cases (`35.032s`, `95 collected` / `5 missing`) & 1.000 cases (`131.148s`, `990 collected` / `10 missing`, 0 lost/duplicate). Bổ sung `docs/guides/PHASE_42_TRACE_UAT_GUIDE.md` và bảng đối chiếu `TC01–TC14` tại `docs/planning/ACCEPTANCE_CRITERIA.md`.

## [Phase 4.1 Multi-Tab QA Workspace & Large-Table Ergonomics (`WS00–WS07`)] - 2026-12-24 (`feature/phase-4.1-execution-engine`)

### Added & Changed (`VIEVALS-P04.1-WORKSPACE-UX`)
- **`WS00` (Mobbin MCP Research):** Nghiên cứu 4 sản phẩm tham chiếu (Bolt.new, GitLab, Stripe, Mixpanel) cho multi-tab workspace kiểu IDE và bảng dữ liệu lớn.
- **`WS01–WS04` (IDE-Inspired Multi-Tab Bar & State Preservation):** Mở rộng thanh tab hiện có trong `App.tsx` với định danh canonical theo dự án (`buildCanonicalTabId`), mở chi tiết Run trong tab riêng, chống trùng tab, điều hướng bàn phím, ghim/bỏ ghim (Pin/Unpin), menu tràn tab & đóng hàng loạt (`Close Others` / `Close All` bảo vệ tab đã ghim), giữ nguyên filter/scroll từng tab khi chuyển đổi, tạm dừng SSE/polling ở tab nền, và hộp thoại xác nhận bảo vệ tab đang có thay đổi chưa lưu (`dirty`).
- **`WS05` (Safe Per-User/Project Persistence):** Khôi phục metadata tab tối thiểu theo `userId` + `projectId` trong `localStorage` (tuyệt đối không lưu credentials, raw payload hay draft chưa lưu), cô lập hoàn toàn giữa các dự án.
- **`WS06` (Large-Table Ergonomics):** Bổ sung sticky `<thead>` và cuộn ngang/dọc mượt trên `DataTable` và bảng `RunsView` cho bộ dữ liệu 100–1.000 dòng.
- **`WS07`:** Tích hợp liền mạch với `UX Simplification v1.1` (SHA `4b6fbda`), cập nhật hướng dẫn UAT & tài liệu nghiệm thu hợp nhất.

## [Phase 4.1 UX Simplification & Manual Fixture Safety Guard (`UX00–UX07`)] - 2026-12-24 (`feature/phase-4.1-execution-engine`)

### Added & Changed (`VIEVALS-P04.1-UX-SIMPLIFICATION-V1.1`)
- **`UX00` (Mobbin MCP Research):** Hoàn tất nghiên cứu 5 sản phẩm tham chiếu thực tế qua Mobbin MCP (Braintrust, Vercel, Postman, Snowflake/Fibery, n8n/Adaline), ánh xạ pattern tái sử dụng sang `UX01–UX07` và bảo toàn bản sắc neutral zinc (`--ve-*`) của ViEvals.
- **`UX01–UX03` (Vietnamese Localization & Basic-First Forms):** Việt hóa nhất quán hành trình cốt lõi (`Datasets`, `ImportWizardModal`, `CaseBuilderModal`, `RunsView`, giữ chế độ EN); ưu tiên câu hỏi & hành vi kỳ vọng lên đầu, thu gọn tùy chọn nâng cao bằng progressive disclosure, tách bạch Expected Behavior / Expected Output JSON / Assertions, và bảo toàn lossless Form ↔ JSON round-trip.
- **`UX04–UX06` (Input / Expected / Actual Inspector & Collapsed Diagnostics):** Chi tiết lượt trong `RunsView` tách rõ **Đầu vào đã gửi (Input)**, **Kỳ vọng (Expected)** từ snapshot bất biến hiện có (hoặc hiển thị trung thực `"Không có dữ liệu kỳ vọng"` khi thiếu, không thay đổi API, không giả lập PASS/FAIL), và **Phản hồi thực tế (Actual Output)**; thu gọn mặc định chi tiết chẩn đoán (snapshot hash, IDs, cost classification, event stream, attempt history); bổ sung nút chuyển tiếp trực tiếp từ phiên bản Dataset đã xuất bản sang `Runs`.
- **Safety Fix (Manual Fixture Teardown Guard):** Chặn tuyệt đối fixture `manual_required`/`manual_acknowledged` tự động gọi `setup` hoặc `teardown` trên cả `execution_service.py` (`admit_fixture_hook`, `record_fixture_hook_skipped`) và `execution_worker.py`; bảo toàn trạng thái `manual_acknowledged` và request ledger; bổ sung regression test `test_manual_acknowledged_fixture_never_invokes_auto_setup_or_teardown`.
- **Docs (Roadmap v1.3 OJT-Aligned MVP & Beginner UAT Guide):** Cập nhật `docs/product/ROADMAP.md` (v1.3, Conditional Acceptance Phase 4.1 tại `6429716`, mốc OJT 30/12–28/01, chính sách Risk-Based Quality Gates), `docs/planning/ACCEPTANCE_CRITERIA.md` (Mục 24), và `docs/guides/PHASE_41_DEMO_UAT_GUIDE.md` cho QA/QC junior tiếng Việt.

## [Phase 4.1 MVP-First Closeout (`IA412-01–IA412-06`)] - 2026-12-24 (`feature/phase-4.1-execution-engine`)

### Fixed (`VIEVALS-P04.1-MVP-CLOSEOUT`, `M01–M06`)
- **`M01` (`IA412-02`):** Sửa cancel before send (`mark_turn_running`) và in-flight drain (`commit_turn_outcome`) luôn chốt terminal `CaseExecution`, tính lại bộ đếm case/turn từ DB (`_recompute_run_counters`), đối soát `reserved_requests` khi sweep stale lease trước send, và bảo toàn durable retry deadline (`TurnAttempt.finished_at`) qua pause/resume/stale recovery.
- **`M02` (`IA412-03`):** Đọc đúng cấu trúc P4.0 `frozen_snapshot_json` (`schema`/`mapping`) và fail-closed khi mapping sai; bảo toàn valid empty compiled payload `{}`; tách trusted internal compiled-state vào `config_snapshot["compiled_execution_contract"]` (loại bỏ marker khỏi user `request_metadata`); deep-merge nested metadata; hỗ trợ `$RESET` mở session cô lập mới và tiếp nối multi-turn cùng session khi không reset.
- **`M03` (`IA412-04`):** Đồng bộ `effective_max_requests` giữa preflight và create (tính cả auto fixture hooks); chặn rõ ràng fixture yêu cầu autonomous recovery hoặc có side-effect không chắc chắn (`MANUAL_FIXTURE_ACK_REQUIRED`); ghi trạng thái bền vững `setup_skipped`/`teardown_skipped`/`fixture_uncertain` kèm `RunEvent` thay vì bỏ qua âm thầm; ghi nhận nợ kỹ thuật được phê duyệt cho advanced autonomous durable fixture recovery trong `docs/planning/ACCEPTANCE_CRITERIA.md`.
- **`M04` (`IA412-05`):** Bắt `raw_request_bytes`/`raw_response_bytes` (`resp.content`) thật trong `RestTargetAdapter`/`LangflowTargetAdapter` và ghi `usage_metadata["evidence_provenance"]` phân biệt rõ `raw_wire` / `normalized_reconstructed` / `synthetic` / `unavailable`.
- **`M05` (`IA412-01`, `IA412-06` — `L02`/`L03`):** Nâng cấp `scripts/verify_phase41_dramatiq_real_workers.py` đo thời gian thực (0 hằng số `1.0s`) và chụp bằng chứng PG16 in-flight `lease_owner`/`lease_epoch`/PID trước khi hard-kill worker; bổ sung Playwright E2E trình duyệt thật nối trực tiếp FastAPI + PG16 thật xác minh toàn bộ chuỗi sự kiện `1..N` qua SSE disconnect/reconnect.
- **`M06`:** Bổ sung hướng dẫn Demo/UAT từng bước theo góc nhìn sản phẩm tại `docs/guides/PHASE_41_DEMO_UAT_GUIDE.md`.

## [Phase 4.1.1 Runtime Integrity Hotfix (`IA411-01–IA411-06`)] - 2026-12-24 (`feature/phase-4.1-execution-engine`)

### Fixed (`VIEVALS-P04.1.1-RUNTIME-INTEGRITY-HOTFIX`, `H01–H06`, `H-AC01–H-AC14`)
- **`H01` (`IA411-01`):** Khởi chạy thực tế entrypoint `python -m vieval_worker.main` (cấu hình Redis broker, bật daemon reconciler tự trị và quản lý tiến trình con `dramatiq`); bỏ hoàn toàn mọi lời gọi `reconcile_durable_execution` từ harness kiểm thử; xác minh tự phục hồi sau Redis `FLUSHALL` và abrupt worker kill.
- **`H02` (`IA411-02` — `L02`):** Đánh giá `now` **sau** khi chiếm row locks trong `mark_turn_running`, `heartbeat_turn_lease`, `commit_turn_outcome` để loại bỏ race hết hạn khi chờ lock; mở biên cấu hình `lease_duration_sec >= 2`, `lease_heartbeat_sec >= 1` và chứng minh invocation dài hơn lease gốc (`4.2s > 2s`, `>= 3` heartbeats) hoàn tất an toàn.
- **`H03` (`IA411-03`):** Ép `retry_wait` -> `cancelled` trong cả `commit_turn_outcome` và `sweep_stale_leases` khi `run.status == "cancelled"` (chống orphan turn); enforce durable exponential backoff trên `retry_wait` trong `claim_turn_lease_detailed`.
- **`H04` (`IA411-04`):** `run_preflight` và `create_run_from_preflight` nạp fail-closed P4.0 `DatasetIntegrationConfig.frozen_snapshot_json` (`resolve_layered_metadata` + `render_target_payload_dry_preview`), chặn preflight/create nếu thiếu hoặc sai mapping; worker gửi bất biến payload `_payload_compiled_by_p40` không ghi đè `metadata` lúc runtime.
- **`H05` (`IA411-05`):** Thêm `admit_fixture_hook` kiểm tra lease fence & dự phòng `max_requests` trước khi chạy fixture setup/teardown (không đếm đúp khi ghi outcome); thêm `parse_status="unavailable"` cho lỗi transport không có raw response bytes thay vì tự tổng hợp JSON giả.
- **`H06` (`IA411-06` — `L03`):** Bổ sung Playwright E2E trình duyệt thật (`frontend/e2e/phase41_runs.spec.ts`) chứng minh SSE disconnect `503` -> multi-page `/events/history` catchup `2.050` events (11 trang) không mất/trùng sự kiện và parity no-code modal/JSON.

## [Phase 4.1 Audit Remediation (`IA410-01–IA410-08`)] - 2026-12-23 (`feature/phase-4.1-execution-engine`)

### Fixed (`VIEVALS-P04.1-AUDIT-REMEDIATION`, `R01–R08`)
- **`R01` (`IA410-01`):** Tách `ClaimLeaseOutcome(status="saturated")` vs `"not_claimable"`, thêm delayed re-admission trực tiếp trên Dramatiq actor `run_turn_execution_job`, thêm `reconcile_durable_execution` + background reconciler thread trong `worker/main.py`, cache pooled SQLAlchemy engine theo DB URL; xác minh trên tiến trình OS `dramatiq vieval_worker.actors` thật (100 cases saturation 6 workers > cap 3, 1.000 cases, Redis `FLUSHALL` recovery).
- **`R02` (`IA410-02` — `L02`):** Thêm `populate_existing=True` trên `_lock_row`, kiểm tra `now < lease_expires_at` ở pre-send/heartbeat/commit trước sweep, bật daemon heartbeat thread hoạt động thực tế trong `execute_turn_job` (chứng minh PG16 concurrent claim race + active heartbeat).
- **`R03` (`IA410-03`):** Thêm `LifecycleAdmissionBlockedError` guard sau lease trước send, tính `uncertain_reserved_usd` vào `execution_budget_cap_usd` không double-count, giới hạn retry khi sweep (`STALE_LEASE_RETRIES_EXHAUSTED`).
- **`R04`/`R05` (`IA410-04`/`IA410-05`):** Dùng trực tiếp P4.0 `resolve_layered_metadata` & `render_target_payload_dry_preview`, bỏ heuristic tên/FoodGo hardcode (mặc định `"generic_synthetic"`), fixture `"setup_pending"` -> chạy hook thật, `session_continuity_status` xác minh theo response thực tế, bảo toàn wire bytes & optional `trace_ref_id`.
- **`R06`/`R07` (`IA410-06`/`IA410-07` — `L03` & `GUX01–08`):** SSE terminal xả đủ mọi page (`2.003/2.003` events trên 1.000 cases), frontend contiguous cursor + multi-page catchup, sửa lỗi `max_safe_retries=0` và parity no-code cho budget caps/selected cases/evaluator refs/lossless extra JSON.

## [Phase 4.1 — Execution Engine & Background Workers] - 2026-12-23 (`feature/phase-4.1-execution-engine`)

### Added (`VIEVALS-P04.1`, `R01–R26`, `P41-AC01–P41-AC36`, `P41-D01–P41-D10`, `ST01–ST17`)
- **Trạng thái:** Triển khai trên `feature/phase-4.1-execution-engine` từ accepted baseline `dev=8b3a701` (**Pending Independent Audit; chưa production-ready**; `L02`/`L03` chờ independent verification; mock/offline only, `$0` / 0 live calls, Judge OFF).
- **Core Execution Engine (`core/src/vieval_core/execution_engine.py`):** Phê duyệt mặc định `P41-D01–P41-D10`, state machine lifecycle idempotent, `decide_execution_retry` chống blind replay side-effect (`UNCERTAIN`), `classify_target_cost` (`Unknown` không bao giờ là `$0`), `SyntheticTargetExecutor` hỗ trợ độc lập FoodGo-style & IT Helpdesk JSON (`#NEW_TICKET_SESSION`) với cô lập session theo `session_id`, redaction preview, bảo toàn malformed raw JSON, và bộ parser offline response (`JSON`/`JSONL`/`CSV`/`XLSX`).
- **Database Migration `0007` & Execution Service (`backend/alembic/versions/0007_phase41_execution_engine.py`, `models.py`, `execution_service.py`):** 8 bảng forward-only (`preflight_tokens`, `runs`, `run_budget_ledgers`, `case_executions`, `turn_executions`, `turn_attempts`, `outbox_events`, `run_events`); zero-network preflight token/fingerprint, immutable run snapshot (không plaintext secret), transactional outbox (`L02`), monotonic `lease_epoch` fencing (`StaleLeaseFenceError`), atomic concurrency/request/budget reservation, stale lease sweeper, rerun lineage (`parent_run_id`), và commit-ordered `run_events` (`SELECT ... FOR UPDATE` — `L03`).
- **Worker & REST/SSE API (`worker/src/vieval_worker/execution_worker.py`, `actors.py`, `backend/src/vieval_backend/routers/runs.py`):** Dramatiq `run_turn_execution_job` với app-owned retry (`max_retries=0`), REST `/api/v1` runs/lifecycle/case-executions/turns/offline preview & import, Durable SSE `Last-Event-ID` replay + `/events/history` polling catchup.
- **Runs Workspace UI (`frontend/src/components/RunsView.tsx`, `App.tsx`, `useAppStore.ts`):** Màn hình Runs Workspace dùng 100% UI Kit/`--ve-*`, No-code Run Form + lossless Advanced JSON toggle (`GUX01–08`), Preflight summary, Pause/Resume/Cancel/Rerun, SSE Live + 2s Polling fallback dedup, Conversation Turn & Attempt History inspector, Offline Import wizard (không hiển thị pass-rate trước P5).

## [Phase 4.0 / 4.0.1 Closeout & Integration into `dev`] - 2026-12-23 (`dev`)

### Acceptance Closeout & Merge (`VIEVALS-P04.0-CLOSEOUT-INTEGRATION`, `CL01–CL07`)
- **Quyết định nghiệm thu độc lập:** **Phase 4.0 / 4.0.1: Conditional GO (local-first synthetic MVP)** tại audited feature HEAD `e32cabb268c5f6124c3ed5ee29e7d5ef9bc152cd` (bao gồm `CP01–CP10`, `P40-AC01–P40-AC33`, `R01–R07` / `IA400-01..05`, `H01–H06` / `IA402-01..05`, `F01–F03` / `IA403-01..02`, và các commit UI/branding của người dùng `0d7c3d0`, `ec3da7f`, `54b0811`). **Chờ independent integration audit; chưa production-ready.**
- **Xác minh thực tế PostgreSQL 16.16 trước merge (`CL02`):** Chạy trên PG16 cô lập cả **populated `0005 → 0006`** (`24/24` bảng cũ khớp 100% row counts & SHA-256 digests, 4 bảng mới + FK hợp lệ) và **fresh `0001 → 0006`** (`28` bảng public, `alembic_version=0006_phase40_integration_prep`).
- **Tích hợp vào `dev` (`CL04`):** Merge thường (`--no-ff`, giữ nguyên lịch sử) `feature/phase-4.0-qa-integration-preparation` (`e32cabb`) vào `dev` (`4fb825977d973e76987c82d4e3b64ee3a5224c4c`), không squash/rebase, không merge `main` (`da94b6e` bất biến).
- **Bảo toàn ràng buộc & giới hạn:** Giữ nguyên nghiệm thu P0–P3, Phase 2 Conditional Acceptance & provider OCC debt (`update_provider`/`rotate_provider_key_encryption`), 161 baseline decisions, `GUX01–GUX08` (No-code First), `L01–L05`/`DR-04`/`DR-06` Pending, `L06` Verified (subject to regression), judge mặc định tắt, `$0` / 0 live cloud calls; chưa triển khai P4.1/P4.2/P5–P7 runtime.

## [Phase 4.0 — QA/QC Format & Integration Preparation] - 2026-12-23 (`feature/phase-4.0-qa-integration-preparation`)

### Added (`VIEVALS-P04.0`, `CP01–CP10`, `P40-AC01–P40-AC33`)
- **Core Workbook & Integration Prep (`core/src/vieval_core/workbook_profiles.py`, `metadata_schema.py`, `synthetic_fixtures.py`):**
  - Multi-sheet XLSX inspector (`inspect_xlsx_sheets`, không tự mặc định `wb.active`), bảo toàn provenance (`source_filename`, `source_checksum_sha256`, `source_sheet`, `source_row_number`, `raw_row_key`, `unmapped_fields`).
  - Versioned reusable `ImportProfileConfig` cùng template cấu hình 6 cột (`company_qa_six_field_v1`) và template độc lập IT Helpdesk (`it_helpdesk_assistant_v1` dùng `#NEW_TICKET_SESSION`, không hardcode `$RESET` vào Core); kiểm soát xung đột alias `custom_precond`/`custom_preconds` (`ALIAS_CONFLICT`).
  - No-code `MetadataSchemaConfig` đệ quy (`string`/`number`/`integer`/`boolean`/`null`/`object`/`array`), đồng bộ lossless hai chiều JSON Schema, phân tầng `test_case > dataset_version > target_default` (`PD01`) và phát hiện xung đột kiểu.
  - Biên dịch session boundary theo thứ tự dòng cùng sheet (`$RESET` mở hội thoại mới cô lập, cùng `user_id` vẫn tách độc lập, không có marker tiếp nối hội thoại trước, `_USER_METADATA_*` tham chiếu JSON từ `PRECONDITIONS`, chặn `MISSING_INITIAL_BOUNDARY` khi chưa chọn chính sách tường minh, giữ raw và chặn publish khi gặp unknown marker/ref).
  - Many-to-many `TraceabilityLinkSpec`, Target Payload Mapping & **zero-network** dry preview (`render_target_payload_dry_preview`), và `parse_raw_json_with_status` bảo toàn raw + `malformed_json` cho chuỗi có control char.
  - Hai bộ mock synthetic độc lập: FoodGo-style và IT Helpdesk Assistant JSON (`DR-06` proposed default, không phụ thuộc Langfuse), cùng generator benchmark 100 & 1.000 dòng.
- **Backend API & Migration `0006` (`backend/src/vieval_backend/routers/integration_prep.py`, `routers/datasets.py`, `alembic/versions/0006_phase40_integration_prep.py`):**
  - 4 bảng mới forward-only (`import_profiles`, `metadata_schema_profiles`, `target_payload_mappings`, `dataset_integration_configs`), lưu nguồn workbook cục bộ + SHA-256 checksum qua `ArtifactStore` (`PD06`).
  - Chặn publish (`409 DATASET_BLOCKING_ISSUES_PRESENT`) khi draft còn lỗi blocking; đóng băng snapshot bất biến vào `frozen_snapshot_json` và `DatasetVersion.content_hash` khi publish.
- **No-code Frontend UI (`frontend/src/components/datasets/IntegrationPrepPanel.tsx`, `DatasetsView.tsx`):**
  - Tab `Tích hợp Workbook (P4.0)` / `Workbook Prep (P4.0)` hoàn chỉnh luồng upload/tải mẫu → chọn sheet → cấu hình profile & metadata schema (kèm JSON Schema tùy chọn) → preview hội thoại & dry payload (0 network) → lưu draft lossless → publish snapshot bất biến.
- **Tài liệu Roadmap v1.2 & Hợp đồng mở rộng:** Cập nhật `ROADMAP.md` v1.2, `PHASE_PLAN.md`, `DECISION_REGISTER.md` (`ADD-P40-ROADMAP-V12`, `PD01–PD06`), `ACCEPTANCE_CRITERIA.md` (`P40-AC01–P40-AC33`), và tạo `docs/architecture/PHASE_4_INTEGRATION_CONTRACTS.md` (ghi rõ hợp đồng P4.2 `TC01–TC14` & P7 13-cột, không triển khai runtime).

## [Phase 3 Closeout & Integration into `dev`] - 2026-12-23 (`dev`)

### Acceptance Closeout & Merge (`VIEVALS-P03-CLOSEOUT-INTEGRATION`, `C01–C05`, `CL-AC01–CL-AC06`)
- **Quyết định nghiệm thu độc lập:** **Phase 3: GO (local-first MVP)** tại audited feature HEAD `5384355ca721bcd032856ab2f391d8d0c4362fe8` (`H01–H03 PASS`, `IA321-01` & `IA321-02` resolved). **Chưa production-ready.**
- **Tích hợp vào `dev`:** Merge thường (`--no-ff`, không squash/rewrite lịch sử) `feature/phase-3-dataset-management` (`5384355`) vào `dev` (`e0d5a8ccd4238fdd184b7b74f5a16f2663f8b177`), bảo toàn nguyên vẹn mọi thay đổi độc lập trên `dev` (bao gồm single-screen login redesign, nordic christmas scene & brand assets tại `8ed8b2e`).
- **Bảo toàn ràng buộc & giới hạn:** Giữ nguyên `P3-AC01–P3-AC19`, original `P31-AC01–P31-AC20`, `GUX01–GUX08` (No-code First, Code Optional), **Phase 2 Conditional Acceptance** (single-user local MVP) cùng technical debt OCC bắt buộc xử lý trước multi-user/live cloud (`update_provider`/`rotate_provider_key_encryption`), `L01–L05`/`DR-04`/`DR-06` Pending, `L06` Verified (subject to regression), `$0` / 0 live cloud calls.
- **Xác minh sau tích hợp:** Chạy lại toàn bộ quality gates trên candidate `dev` trước khi push (`scripts/verify_phase1.ps1`, PG16 migration `0001→0005`, benchmark 100/1000, Playwright Dev & Prod Preview E2E, docs/secret/dist scans), đóng gói audit ZIP sanitized ngoài repo có `MANIFEST_SHA256.json`; chờ independent verification bởi ChatGPT trước khi lập kế hoạch Phase 4.

## [Phase 3.2.1 Hotfix — Type-Aware Metadata Equality & JSONL Conflict Guard] - 2026-12-23 (`feature/phase-3-dataset-management`)

### Targeted Hotfix (`VIEVALS-P03.2.1-HOTFIX`, `IA321-01–IA321-02`, `H01–H03`)
- **`H01` (`IA321-01` — Type-Aware JSON Semantic Equality):** Bổ sung `json_semantic_equal` dùng chung trong `vieval_core.dataset_variables` phân biệt đệ quy `bool` vs `int`/`float` (`true` ≠ `1`, `false` ≠ `0`, kể cả nested objects/arrays, độc lập thứ tự key), áp dụng đồng bộ cho Core conflict detection, API preview diff (`changed` keys) và commit conflict (`409 DATASET_VARIABLES_CONFLICT`).
- **`H02` (`IA321-02` — Repeated JSONL `__dataset_meta__` Conflict Detection):** Chặn silent last-wins khi JSONL chứa nhiều record `__dataset_meta__` mâu thuẫn (`dataset_variables` hoặc `default_persona_ref`), báo lỗi rõ `row_number`/`code` và chặn cấp `preview_token`, trong khi vẫn hỗ trợ metadata trùng khớp hoàn toàn và file legacy.

## [Phase 3.2.1 — Final Data Integrity Patch] - 2026-12-23 (`feature/phase-3-dataset-management`)

### Targeted Data Integrity Remediation (`VIEVALS-P03.2.1`, `IA32-01–IA32-03`, `T01–T05`)
- **`T01`/`T02` (`IA32-01` — Dataset Variables 4-Format Round-Trip & Explicit Conflict Policy):** Bổ sung xuất/nhập lossless `dataset_variables` (tách biệt case variables, bảo toàn `null`, nested Object/Array, Unicode, whitespace keys, empty `{}` vs legacy absent `None`) qua cả 4 định dạng `.xlsx`/`.csv`/`.json`/`.jsonl`; bổ sung `dataset_variables_conflict` + `dataset_variables_diff` trong preview, chặn `409 DATASET_VARIABLES_CONFLICT` (không đốt token) nếu chưa xác nhận chính sách (`keep_existing`/`overwrite_variables`/`merge_prefer_imported`/`merge_prefer_existing`), và hộp thoại chọn chính sách VI/EN trên `ImportWizardModal`.
- **`T03` (`IA32-02` — Exact JSON Object Keys Preservation):** Bỏ `.trim()` trên `entry.key` trong `visualNodeToUnknown` / `objectEntriesToRecord` và `VariableBuilder.tsx` để bảo toàn nguyên vẹn valid JSON object keys có khoảng trắng đầu/cuối (`"account id "`, `"label "`), kiểm tra duplicate theo exact key, và từ chối tường minh empty key `""` cùng unsafe special keys (`__proto__`, `constructor`, `prototype`).
- **`T04`/`T05` (`IA32-03` — End-to-End Semantic Resolution & Baseline Evidence):** Mở rộng test Core/API 4 định dạng & Playwright No-code actual `.xlsx` download/reimport assert đủ `All Valid`, `gold`, `VND`, `missing_variables: []`, conflict UI và JSON exact-key parity; lưu raw baseline preflight tại `f8de336` trước sửa và đồng bộ docs.

## [Phase 3.2 — Final No-code & Data Integrity Closeout] - 2026-12-23 (`feature/phase-3-dataset-management`)

### Remediation of Independent Re-Audit Findings (`VIEVALS-P03.2`, `IA31-01–IA31-07`, `F01–F08`)
- **`F01` (`IA31-01` — Dataset Default Persona 4-Format Round-Trip & Conflict Protection):** Bổ sung `dataset_default_persona_ref` qua cả 4 định dạng `.xlsx`/`.csv`/`.json`/`.jsonl` (bảo toàn tách biệt inherited vs explicit override), strict owner/project/version/status validation trong import preview (chặn `preview_token` khi unresolved), phát hiện xung đột `default_persona_conflict` và yêu cầu xác nhận QC tường minh (`default_persona_policy`: `keep_existing`/`overwrite_default`, trả `409 DEFAULT_PERSONA_CONFLICT` nếu không xác nhận), commit atomic kèm OCC/token.
- **`F02` (`IA31-02` — Lossless Form ↔ Advanced JSON Sync):** Chuyển đổi sang mô hình cây `VisualValueNode` bảo toàn `null`, nested Object/Array, booleans/numbers/strings, typed assertion values, `preconditions`, và `extra_fields`; chặn chuyển mode khi JSON lỗi hoặc không biểu diễn được (không silent coercion, không lossy fallback, không submit stale valid data).
- **`F03` (`IA31-03` — Recursive Visual Data Builder & Case/Turn Assertions):** Nâng cấp `VariableBuilder.tsx` thành Recursive Visual Data Builder hỗ trợ `Object`/`Array`/`Null`/primitives, reorder phần tử mảng, kiểm tra duplicate key/invalid number/depth limit, dùng cho Dataset Variables, Persona Attributes, Fixture Setup/Teardown Specs, Case Variables/Expected, Turn JSON Input/Expected Output/Preconditions, và Visual Assertions ở cả cấp Case & Turn.
- **`F04` (`IA31-04` — Full Saved Draft Case Visual Editing):** Mở rộng `PATCH /api/v1/datasets/{dataset_id}/cases/{case_id}` hỗ trợ cập nhật atomic toàn bộ `turns` kèm OCC `expected_draft_revision` (chặn mutate published `409 DATASET_VERSION_IMMUTABLE`); `CaseBuilderModal.tsx` & `DatasetsView.tsx` hỗ trợ mở lại và chỉnh sửa đầy đủ saved draft case (`>=10` turns, add/edit/delete/duplicate/reorder).
- **`F05` (`IA31-05` — Scoped Placeholder Picker, Live Preview & VI/EN Polish):** Bổ sung `PlaceholderPicker.tsx` chèn biến theo scope (`dataset`/`case`/`persona`/`fixture`) kèm `LivePlaceholderPreview` (resolved text, missing vars, non-scalar type errors, cycle detection); hoàn thiện VI/EN cho toàn bộ Datasets Workspace (`datasets/i18n.ts`).
- **`F06` (`IA31-06` — Integrated No-code Playwright E2E + Real XLSX + JSON Parity):** Nâng cấp `frontend/e2e/smoke.spec.ts` chạy luồng thuần No-code (nested/null vars, 10 turns, edit saved case + reload verify, visual Suite, `.xlsx` thật với custom column mapping + unresolved ref + invalid row, publish/COW, export/download/reimport verify integrity) + test riêng JSON parity trên cả dev & prod preview.
- **`F07` (`IA31-07` — Original `P31-AC01–P31-AC20` Semantics Restored):** Khôi phục nguyên vẹn ID và ngữ nghĩa gốc `P31-AC01–P31-AC20` trong `docs/planning/ACCEPTANCE_CRITERIA.md`, đối chiếu minh bạch lịch sử cũ và `IA31-01–IA31-07`, đồng bộ `API_CONTRACT.md`, `README.md`, `CHANGELOG.md`.

## [Phase 3.1 — Dataset Integrity, No-code First UX & Acceptance Hardening] - 2026-12-23 (`feature/phase-3-dataset-management`)

### Integrity & Data Safety Remediation (`VIEVALS-P03.1`, `IA01–IA04`, `R01–R04`)
- **`R01` (`IA01` — Separate Case vs Turn Rule Refs & Lossless 4-Format Round-Trip):** Tách biệt hoàn toàn `case_rule_refs` và `turn_rule_refs` trên cả 4 định dạng `.csv`/`.xlsx`/`.json`/`.jsonl` (giữ fallback đọc cột cũ `rule_codes` kèm cảnh báo tương thích); bảo toàn lossless turns, inputs, expected, assertions, variables, persona/fixture/rule refs.
- **`R02` (`IA02` — Exact RuleVersion & DocumentVersion Preservation):** Export và import dùng định danh phiên bản chính xác (`CODE@vN#doc:<doc_ver_id>`), tuyệt đối không tự ý remap sang phiên bản mới nhất hoặc âm thầm bỏ qua tham chiếu không tồn tại/inactive/revoked/cross-project; báo cáo minh bạch trong `unresolved_refs` và hỗ trợ `ref_resolutions` tường minh khi commit.
- **`R03` (`IA03` — Lossless Spreadsheet Formula Defense):** Giữ nguyên chặn raw unescaped formula (`=`/`+`/`@` -> `FORMULA_NOT_ALLOWED`) trong khi khôi phục lossless các ô literal được ViEvals trung hòa (`'=...` -> `=...`) không sinh thêm dấu `'` thừa; kiểm chứng tiếng Việt, Unicode, multiline, nested JSON trên cả 4 định dạng.
- **`R04` (`IA04` — Dataset-Level Default Persona & Forward Migration `0005`):** Bổ sung forward-only migration `0005_phase31_dataset_persona` (`dataset_versions.default_persona_id`), không sửa `0001–0004`; hỗ trợ gán Persona mặc định cấp Dataset + override cấp Case, khóa bất biến khi publish, sao chép khi COW Draft, và giữ cờ `manual_required` cho Fixture hooks (hoãn sang Phase 4).

### No-code First UX & Modular Frontend (`IA05`, `R05–R06`, `GUX01–GUX08`)
- **`R05`/`R06` (`IA05` & `GUX01–GUX08`):** Refactor `DatasetsView.tsx` thành các module độc lập (`components/datasets/types.ts`, `VariableBuilder.tsx`, `CaseBuilderModal.tsx`, `ImportWizardModal.tsx`, `SuitesPanel.tsx`) với trải nghiệm **No-code First**: multi-turn visual builder (>=10 turns, add/edit/delete/duplicate/reorder, Text + structured JSON), visual assertion builder, typed key-value variable builder (`String`/`Number`/`Boolean`/`Object`/`Array`), 3-step visual Import Wizard với dropdown mapping cột & resolver cho `unresolved_refs`, visual Suite condition builder, đồng bộ 2 chiều Form ↔ Advanced JSON bảo toàn `extra_fields` và không ghi đè JSON đang lỗi cú pháp.
- **Toast Overlay Polish:** Nâng cấp `ToastProvider` (`pointer-events-none` container, vị trí `top-14 right-4`, tự đóng non-error toast sau 3s) để không che nút thao tác phía dưới.
- **Docs & Global UX Principles:** Bổ sung `GUX01–GUX08` vào `DECISION_REGISTER.md`, `UI_KIT.md`, `PRD.md`, `SRS.md`, đồng bộ `DATA_MODEL.md`, `API_CONTRACT.md`, `ACCEPTANCE_CRITERIA.md` (`P31-AC01–P31-AC20`), và `README.md`.

## [Phase 3 — Dataset, Test Case & Rules Management] - 2026-12-23 (`feature/phase-3-dataset-management`)

### Added (`VIEVALS-P03`, `P3-AC01–P3-AC19`)
- Triển khai đầy đủ quản lý Datasets, immutable DatasetVersions, Copy-on-Write Draft, multi-turn TestCases/TestTurns, Document/Rule versioning, Personas, Fixtures, Suites, 4-format Import/Export preview-commit, exact duplicate detection, deterministic variable preview, migration `0004_phase3_datasets`, benchmark 100/1,000 cases, và Datasets Workspace trên UI Kit.

## [Phase 2 & 2.1 Acceptance Closeout] - 2026-12-22 (`dev`)

### Acceptance & Merge (`VIEVALS-P02-ACCEPTANCE-MERGE`, `CM01–CM06`)
- **Nghiệm thu:** **Phase 2: Conditionally Accepted** (single-user local MVP, không hỗ trợ concurrent credential writes trên cùng provider profile; **chưa production-ready**) và **Phase 2.1 (UI Kit & Design System): Accepted**.
- **Merge baseline đã audit:** Merge `feature/phase-2-project-target-provider` (`8f1ef3c3932f99aa33b87c951662760f55ec6a6d`) vào `dev` (`2ddefac8bf3223902e8c0e979bd449d62f40aa09`), bao gồm toàn bộ hardening `FH01–FH07` (`IA01/IA02/IA05–IA08`) và OCC/allowlist closeout `OC01–OC04` (`IA09/IA10`, forward migration `0003_provider_state_generation`).
- **Technical Debt (bắt buộc xử lý trước multi-user hoặc live cloud):** Nâng cấp OCC atomicity tại `update_provider` và `rotate_provider_key_encryption` (`backend/src/vieval_backend/routers/providers.py`).
- **Pending Decisions:** Giữ nguyên `L01–L05`, `DR-04` (live cloud allowlist/budget) và `DR-06` ở trạng thái **Pending**; `L06` giữ **Verified (subject to regression)**.

## [Phase 2 Remediation — Security, Functional Completeness & Regression Hardening] - 2026-12-22 (`feature/phase-2-project-target-provider`)

### Security & Reliability Hardening (`A01–A05`, `M01–M05`, `MA01–MA05`)
- **`M01`/`A01` (True Inference Probe Verification):** Tách bạch `connect_only`/`model_list` với `minimal_probe` trong `vieval_core.provider_adapters.DynamicProviderClient`; GET catalog không bao giờ trả `inference_verified`; `minimal_probe` yêu cầu `fee_warning_acknowledged=true`, model đã chọn, tiếp tục bị chặn live cloud dưới `$0` và chỉ báo `inference_verified` sau request inference synthetic hợp lệ.
- **`M02`/`A02`/`R04` (Network Guard IP Binding):** Nâng cấp `vieval_core.network_guard` với `PinnedNetworkTransport` gắn kết nối trực tiếp vào IP đã validate (bảo toàn `Host` & TLS SNI), `trust_env=False` chống untrusted proxy env, chặn DNS rebinding giữa các lời gọi, IPv4-mapped IPv6, URL credentials và non-http schemes.
- **`M03`/`A03` & `M04`/`A04` (Scoped Secret Authz & Credential-Safe Target Config):** Bổ sung `vieval_backend.target_security` dùng chung trên create/version/import preview/commit và lúc resolve/use; chặn cross-project `secret_ref_id` và đảm bảo atomic import; áp `extra="forbid"` và kiểm tra đệ quy chặn credential plaintext trong URL/query/headers/input_template/tweaks mà không echo secret.
- **`M05`/`A05` (Catalog Freshness & Policy Revalidation):** Fail-closed vô hiệu hóa catalog cache khi refresh/health lỗi, disable provider, hết hạn TTL, hoặc xảy ra tranh chấp `credential_revision` đồng thời; revalidate allowlist và `data_classification` khi chọn model gắn project.

### UI Completeness, Accessibility & Docs (`A06–A08`, `M06–M08`, `MA06–MA08`)
- **`M06`/`A06` (Phase 2 UI Workflows):** Bổ sung đầy đủ luồng UI trên typed APIs: Edit Project + modal xác nhận archive, Project Allowlist remove + optional `allowed_model_ids`, Edit Target + tạo `TargetVersion` bất biến mới (no-code/JSON), Edit Provider / Replace Key / Rotate Key Encryption / Disable-Enable với confirmation dialog; phủ Playwright E2E thực tế.
- **`M07`/`A07`/`R05` (`DropdownMenu` Keyboard/ARIA):** Bổ sung điều hướng bàn phím `ArrowUp`/`ArrowDown`/`Home`/`End`/`Enter`/`Space`/`Escape`, bỏ qua disabled item, `aria-controls` và trả focus về trigger, kiểm chứng bằng Vitest + Playwright.
- **`M08`/`A08` (Docs Alignment):** Đồng bộ `DATA_MODEL.md` (5 providers, AES-256-GCM duy nhất, bỏ Fernet, catalog/revision, immutable target versions), `API_CONTRACT.md` (đủ routes Phase 2 thực tế), `ACCEPTANCE_CRITERIA.md` (`MA01–MA12`), `README.md`, và `CHANGELOG.md`.

## [Phase 2.1 — UI Kit & Design System Foundation] - 2026-12-22 (`feature/phase-2-project-target-provider`)

### Polish Closeout (`ADD-DR05-POLISH`, `R01–R03`, `R05`)
- **Visual Polish (`R01`):** Chuyển bảng màu sang **True Neutral Zinc** (Light & OS-adaptive System Dark), nút `Button variant="primary"` mặc định **Neutral Charcoal** và giữ **Cobalt `#2563EB`** tiết chế cho `variant="accent"` & soft focus ring; nâng cấp `SemanticBadge` lên hệ thống 3 tầng (`soft`, `dot`, `outline`), bổ sung `SelectMenu` custom popover, tích hợp `DropdownMenu` trong shell/views, làm phẳng `DataTable` (`36/40px`), và bổ sung `UiIcon` hiệu chỉnh nét quang học (`1.75`/`1.5`).
- **Approved Workspace Skills:** Tích hợp `.agents/skills/ui-craft-system/SKILL.md` và `.agents/skills/icon-craft-system/SKILL.md` đã được người dùng phê duyệt.
- **Accessibility (`R05`):** Bổ sung điều hướng bàn phím đầy đủ (`ArrowDown`/`ArrowUp`/`Home`/`End`/`Enter`/`Space`/`Escape`), `aria-controls`, `aria-activedescendant` và trả focus về trigger cho `SelectMenu`, `SearchableCombobox` và `DropdownMenu`, kèm kiểm chứng Vitest & Playwright. *(Lưu ý: `R04` Network Guard DNS/connection binding giữ nguyên cho independent audit Phase 2 sau closeout.)*
- **Docs & ADR Sync (`R03`):** Ghi nhận addendum `ADD-DR05-POLISH` tại `ADR-0002` và `DECISION_REGISTER.md` (không sửa lịch sử), đồng bộ `docs/engineering/UI_KIT.md` theo đúng CSS tokens và component APIs thực tế, cập nhật `ACCEPTANCE_CRITERIA.md` và `README.md`.

### Added & Refactored
- **Centralized Design Tokens (`U01`):** Chuẩn hóa toàn bộ CSS semantic tokens (surfaces, text, borders, focus/disabled/error, WCAG AA semantic verdicts, Balanced-Compact `36–40px`) trong `frontend/src/index.css`; duy trì chặt chẽ chỉ 2 chế độ `Light` và `System` (`ADD-UX02-V2`).
- **Self-Hosted Typography (`U05`, `ADD-DR05-MONO`):** Tự đóng gói `@fontsource-variable/inter` và `@fontsource/ibm-plex-mono` (SIL OFL 1.1) trong `frontend/src/main.tsx`, gỡ toàn bộ Google Fonts/CDN khỏi `frontend/index.html` (0 external font requests lúc runtime).
- **Modular UI Primitives & Shared Components (`U02`, `U03`):** Tách `ui.tsx` thành `frontend/src/components/ui/*` (`Button`, `Input`/`PasswordInput`/`Textarea`, `Select`/`SearchableCombobox`, `Checkbox`, `Label`/`FormField`, `ModalDialog`/`Drawer`, `DropdownMenu`, `Tooltip`, `ToastProvider`/`useToast`, `SemanticBadge`, `Card`) và `frontend/src/components/shared/*` (`DataTable` trên TanStack Table v8, `PageHeader`, `ErrorBanner`, `EmptyState`, `LoadingSkeleton`); refactor toàn bộ các màn hình Phase 2 và `App.tsx` giữ nguyên mọi API/auth/CSRF/model validation.
- **Dev-Only Component Gallery (`U04`):** Bổ sung `/dev/ui-kit` (`UiKitGallery.tsx`) bảo vệ sau `import.meta.env.DEV`, dùng dữ liệu synthetic, 0 network calls, và bị loại bỏ hoàn toàn khỏi production build.
- **Tests & Docs (`U06`, `U07`):** Bổ sung `UiKit.test.tsx`, mở rộng Playwright E2E kiểm tra 0 external font requests và `/dev/ui-kit` dev vs prod preview, bổ sung `docs/engineering/UI_KIT.md` và cập nhật `ADR-0002`/`DECISION_REGISTER.md`/`ACCEPTANCE_CRITERIA.md`/`README.md`.

## [Phase 2 — Project, Target & Provider Management] - 2026-12-22 (`feature/phase-2-project-target-provider`)

### Added
- **Official DR-05 UI (`P2.1`):** Triển khai giao diện chính thức theo hướng **AI Eval Precision** (Neutral Slate + Cobalt Blue `#2563EB`, `Inter` + `IBM Plex Mono`, `shadcn/ui` Radix + `TanStack Table v8` + `Lucide icons`, Balanced-Compact `36–40px`), Split 2-column Login local-only, Collapsible Sidebar (`240px↔56px`), IDE-style Workspace Tab Bar (`UX03`), `VI/EN`, chỉ `Light`/`System` (`ADD-UX02-V2`), và WCAG AA Semantic Verdict Badges.
- **Project Management (`P2.2`):** CRUD & soft-archive Project, templates (`blank`, `foodgo_langflow`, `synthetic_json_rest`), Import JSON config preview/commit fail-closed, per-project provider allowlist & data classification enforcement, và Workspace Overview đọc dữ liệu thực từ PostgreSQL.
- **Targets & Immutable TargetVersions (`P2.3`, `P2.4`):** Hỗ trợ đa Target (`chatbot`/`agent`/`rag`/`workflow`), REST & Langflow adapters (`vieval_core.target_adapters`) qua HTTPX async với SSRF/DNS-rebinding/redirect guard (`vieval_core.network_guard`) và app-owned safe retry; phiên bản `TargetVersion` bất biến kèm SHA-256 `config_hash` và kiểm tra kết nối.
- **Shared Provider Profiles & Dynamic Model Discovery (`P2.5`, `P2.6`, `P2.10–P2.12`):** Hỗ trợ đủ 5 loại provider first-class (`openai`, `anthropic`, `gemini`, **`deepseek`**, `openai_compatible`), AES-256-GCM encrypted credentials + key rotation, Dynamic Model Discovery theo schema riêng từng provider (pagination, deduplication, error/unsupported handling), Searchable Model Selector chỉ chọn model đã discover (không hardcode/không nhập tay), per-profile cache & invalidation khi đổi key/endpoint, phân biệt `Discovered` vs `Inference Verified`, Health Check history có fee warning & chính sách `$0` chặn gọi cloud ngoài.
- **Database, Audit & Verification (`P2.7`, `P2.8`, `P2.9`):** Alembic migration `0002_phase2_ptp` bảo toàn dữ liệu Phase 1, bảng `audit_logs` append-only đã mask secret/PII, tái sinh OpenAPI TS client, cập nhật `ADR-0002`/`DECISION_REGISTER.md`/`ACCEPTANCE_CRITERIA.md` (`P2-AC01–P2-AC33`).

## [Phase 1 Remediation — Foundation Hardening & Regression Verification] - 2026-12-22 (`feature/phase-1-foundation`)

### Security & Reliability Hardening (`F01–F09`, `FA01–FA10`)
- **`F01` (Fail-Closed Mock Endpoint Guard):** Chặn URL tùy ý từ payload tại cả API (`backend/src/vieval_backend/routers/mock_jobs.py`), worker (`worker/src/vieval_worker/actors.py`) và `core` (`validate_mock_endpoint_url`); chỉ cho phép `MockTransport` synthetic (`mock.local`) hoặc URL khai báo tường minh trong `VIEVALS_ALLOWED_MOCK_ENDPOINTS`.
- **`F02` (Sanitized Validation Errors):** Chuẩn hóa handler 422 trong `backend/src/vieval_backend/errors.py`, loại bỏ hoàn toàn `input`/`ctx`/raw exception khỏi response và logs, bảo toàn `X-Correlation-ID` trên cả error responses.
- **`F03` (`env_ref` Allowlist):** `AesGcmSecretStore` chỉ cho phép `env_ref` nằm trong allowlist tường minh (`VIEVALS_ALLOWED_ENV_SECRET_REFS`), mặc định fail-closed và luôn chặn master key / DB credentials / biến hệ thống.
- **`F04` (ArtifactStore Hardening):** Bổ sung giới hạn kích thước (`VIEVALS_ARTIFACT_MAX_BYTES`, mặc định 10 MiB), allowlist content-type + xác thực cấu trúc nội dung, xác minh SHA-256 checksum khi đọc (`ARTIFACT_INTEGRITY_FAILED` nếu bị sửa đổi), và header tải an toàn (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`).
- **`F05` (CSRF Lifecycle Consistency):** `GET /api/v1/auth/csrf` bảo toàn token của session đang hoạt động (multi-tab safe), `POST /api/v1/auth/login` thu hồi session cũ nếu có, và `frontend/src/api/client.ts` ưu tiên đọc live cookie `vieval_csrf` trước in-memory store.
- **`F06` (Safe App-Owned Retry Policy):** Tách rõ lỗi trước khi thực thi (`CONNECT_TIMEOUT`/`CONNECT_ERROR`), lỗi mơ hồ (`TIMEOUT_UNKNOWN`/`TRANSPORT_UNKNOWN`/`HTTP_502`/`HTTP_504`) và lỗi HTTP tạm thời (`HTTP_429`/`HTTP_503`); chỉ retry khi chắc chắn chưa thực thi hoặc có `supports_idempotency_key=true`, tuyệt đối không replay mù side-effect.
- **`F07` Revised v2 (Light / System Theme Only — `ADD-UX02-V2`):** Bỏ tùy chọn `Dark` thủ công, chỉ giữ `Light` và `System` (theo dõi OS `prefers-color-scheme` live + migrate preference `"dark"` cũ sang `"system"`), bổ sung Tailwind v4 `@custom-variant dark` bám `data-theme="dark"` và kiểm chứng actual computed styles trong Playwright.
- **`F08` (Native vs Docker Config Separation):** Tách rõ mặc định Native (`127.0.0.1:5438`/`6388`, `./.vieval_data/artifacts`) trong `.env.example` với cấu hình nội bộ container trong `infrastructure/docker-compose.yml` + bổ sung healthcheck cho `backend`, `worker`, `frontend`, cập nhật `vite.config.ts` (`127.0.0.1:5178`) và `README.md`.
- **`F09` (Fail-Fast Quality Gate Script):** Nâng cấp `scripts/verify_phase1.ps1` kiểm tra exit code từng external command và dừng ngay khi lỗi (không bao giờ in `PASS`), kèm regression test `backend/tests/test_verify_script_failfast.py`.
- **Docs Sync:** Đồng bộ cấu trúc `core/` tại root trong `SYSTEM_ARCHITECTURE.md`, cập nhật `DECISION_REGISTER.md` (`ADD-UX02-V2`), `ACCEPTANCE_CRITERIA.md` (`FA01–FA10`), `SECURITY_ARCHITECTURE.md`, và `API_CONTRACT.md`.

## [Phase 1 — Foundation & Monorepo Setup] - 2026-12-21 (`feature/phase-1-foundation`)

### Added
- **Monorepo & Tooling (`P1.1`):** Khởi tạo `core/`, `backend/`, `worker/`, `frontend/`, `infrastructure/`, `scripts/` với `uv` workspace (`uv.lock`), `pnpm` workspace (`pnpm-lock.yaml`), `.env.example`, `.gitignore`, `scripts/verify_phase1.ps1`, và `README.md` fresh setup.
- **Docker Compose (`P1.2`):** `infrastructure/docker-compose.yml` (PostgreSQL 16, Redis 7 internal mặc định, Backend `127.0.0.1:8100`, Worker, Frontend `127.0.0.1:5178`) + `docker-compose.native.yml` override (`5438`/`6388`) tránh xung đột FoodGo/Langflow.
- **Independent Python Core (`P1.3`):** Package `vieval-core` độc lập hoàn toàn với FastAPI/Starlette (đã kiểm chứng bằng AST test & CLI `vieval-core check-isolation`), định nghĩa `AdapterCapabilities`, `TargetAdapter`, `ProviderAdapter`, `BaseEvaluator`, `SecretStore`, `ArtifactStore`, `AesGcmSecretStore`, `LocalFilesystemArtifactStore`, structured JSON logging & redaction.
- **Security Foundation — `L06` Closed (`P1.4`):**
  - Local Auth: CLI `vieval-admin bootstrap-user` (không hardcode password), Argon2id, `HttpOnly` session cookie (`SameSite=Lax`), idle/absolute expiry trong PostgreSQL, session rotation khi login, revocation khi logout/đổi mật khẩu, `/api/v1/auth/me`.
  - CSRF: Pre-login bootstrap `/api/v1/auth/csrf`, double-submit + session-bound rotation sau login, kiểm tra `Origin`/`Referer`, ownership authorization positive/negative tests.
  - SecretStore: **AES-256-GCM** (không Fernet) với AAD binding, random 96-bit nonce, `env_ref` + `encrypted_db`, `key_version` rotation, fail-closed khi thiếu/lỗi master key, không trả plaintext.
  - ArtifactStore: Local filesystem + PostgreSQL metadata (`artifact_refs`), authorized UUID lookup, project ownership & raw access guard, canonical path containment.
- **Dramatiq Workers (`P1.5`):** 2 queue riêng (`execution_jobs`, `evaluation_jobs`), tắt `Retries` middleware mặc định để dùng app-owned retry (xác minh không replay timeout khi `has_business_side_effects=true`), kiểm chứng roundtrip thật qua Redis 7 → Dramatiq 2.2.1 → PostgreSQL 16 và `HTTPX async` mock transport.
- **Frontend Foundation (`P1.6`):** React 19 + TypeScript + Vite 6 + TailwindCSS v4, TanStack Query, Zustand, `vi` mặc định / `en`, `system`/`light`/`dark`, `openapi-typescript` + `openapi-fetch` với credentials/CSRF/error normalization, technical scaffold cho smoke test (`DR-05` official UI giữ Pending chờ Mobbin review).
- **Verification (`P1.7`):** Pass toàn bộ Ruff format/lint, mypy (29 files), pytest (24/24), Alembic `upgrade/downgrade/upgrade` trên PostgreSQL 16, ESLint, `tsc --noEmit`, Vitest (2/2), Vite build, OpenAPI codegen, và Playwright E2E smoke test.

## [Phase 0.1 — Architecture Review Remediation] - 2026-12-21 (`dev` @ `5f136d1`)
- Chốt `DR-01` (`dev`), `DR-02` (Dramatiq + Redis), `DR-03A/B/C/D`.
- Xử lý toàn bộ review findings `R01–R10` và bổ sung `docs/planning/PHASE_0_ARCHITECTURE_REVIEW.md`.

## [Phase 0 — Product Planning & Architecture] - 2026-12-21 (`a488f29`)
- Tạo bộ 18 tài liệu đặc tả nền tảng với đầy đủ 161 quyết định, `SUP-R2-UX`, `SUP-R5-JUDGE`, `RES01–RES12`, `AC01–AC11`.
