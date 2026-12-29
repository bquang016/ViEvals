# ViEvals — Phase 0–6 Final UAT Results & Bugfix Backlog (`BUG-001`–`BUG-022`, `UX-023`)

**Latest Task:** `VIEVALS-P06.3-FINAL-RETEST-HOTFIX` (builds on `VIEVALS-P06.2-FINAL-UAT-REMEDIATION`, `VIEVALS-UAT-HOTFIX-BUG020`, `VIEVALS-UAT-BUGFIX-BATCH-01`)
**Branch:** `feature/phase-6-human-review-calibration`
**Date:** 2026-12-29

> **Note:** Automated code/browser E2E verification is tracked strictly separately from manual user UAT sign-off. Never mark a manual retest PASS until the user executes and confirms it.

---

## 0. Final Retest Results (9/12 PASS — 3 Reopened Hotfixes in `VIEVALS-P06.3-FINAL-RETEST-HOTFIX`)

| Retest ID | User Result | Linked Bug / Scope | Verbatim User Feedback / Status | P06.3 Automated Status | Manual Retest Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **RT01** | **PASS** | Targets & Versions basic flow | User reported PASS (does NOT imply Trace discoverability PASS; see RT12). | PASS | Closed (PASS) |
| **RT02** | **PASS** | Providers & dynamic models | User reported PASS (`BUG-005`–`009`). | PASS | Closed (PASS) |
| **RT03** | **FAIL** | **`BUG-010` REOPENED (`H01`)** | User reported seeing two buttons: `"Xuất bản Snapshot"` and `"Xuất bản phiên bản"` on the actual import/draft/publish screen. | **Fixed + Real Browser E2E PASS** (removed duplicate `p40-publish-btn` in `IntegrationPrepPanel.tsx`; single header CTA `open-publish-dataset` publishes 1 immutable snapshot) | **Pending manual retest** |
| **RT04** | **PASS** | Invalid file upload / metadata / preconditions | User reported PASS (`BUG-011`–`014`). | PASS | Closed (PASS) |
| **RT05** | **PASS** | `$RESET` grouping & boundaries | User reported PASS (`BUG-015`). | PASS | Closed (PASS) |
| **RT06** | **FAIL** | **`BUG-016` REOPENED (`H02`)** | User reported still seeing: `"[UNKNOWN_COST_NO_HARD_MONETARY_CAP] Target monetary cost is Unknown; execution limit is 156 requests."` | **Fixed + Real Browser E2E PASS** (localized `RunsView.tsx` & `QuickTestWizard.tsx` to Vietnamese with dynamic cap + collapsed technical `<details>` preserving cap/consent/diagnostic) | **Pending manual retest** |
| **RT07** | **PASS** | Multi-turn completion integrity | User reported PASS (`BUG-017`). | PASS | Closed (PASS) |
| **RT08** | **PASS** | Required `tool_trace` missing -> `NOT_EVALUATED` | User reported PASS (`BUG-019`). | PASS | Closed (PASS) |
| **RT09** | **PASS** | Live LLM Judge & model allowlist | User reported PASS (`BUG-020`). | PASS | Closed (PASS) |
| **RT10** | **PASS** | Blind review separated LLM/Rule/Hybrid/QC-Final | User reported PASS (`BUG-021`). | PASS | Closed (PASS) |
| **RT11** | **PASS** | OJT Gate, `metric_basis`, Calibration vs Held-out guide | User reported PASS (`BUG-022`, `UX-023` on respective scopes). | PASS | Closed (PASS) |
| **RT12** | **FAIL** | **`BUG-002` REOPENED / `BUG-018` (`H03`)** | User reported could not find Trace configuration in UI. (`BUG-018` external FoodGo trace collector blocker remains open; zero fake trace.) | **Fixed Discoverability + Real Browser E2E PASS** (added `targets-trace-status-banner` in `TargetsView.tsx` + `run-detail-open-trace-config` CTA in `RunsView.tsx` opening `TraceConfigModal`; `BUG-018` remains `BLOCKED_EXTERNAL`) | **Pending manual retest (discoverability); `BUG-018` BLOCKED_EXTERNAL** |

---

## 1. Full 15-UAT Results Ledger (User-Reported + Evidence Audited)

| UAT Suite | Recorded User Result | Key Findings / Linked Bugs | Manual Re-check Status |
| :--- | :--- | :--- | :--- |
| **UAT-01** | **PASS** | — | Closed (PASS) |
| **UAT-02** | **F03 MISSING (Trace config), rest PASS** | `BUG-001`–`004` fixed; `BUG-002` fixed Trace config discoverability; `BUG-018` live trace source blocker remains open. | Pending user re-check (Trace source blocker open) |
| **UAT-03** | **UX01 FAIL, rest PASS** | `BUG-005`–`009` fixed (Providers discovery/stale/menu/i18n). | Pending user re-check |
| **UAT-04** | **N01 FAIL, rest PASS** | `BUG-010`–`014` fixed (Dataset publish CTA, invalid file validation, metadata/preconditions). | Pending user re-check |
| **UAT-05** | **F02/F03/UX01/UX02 FAIL, N01 N/A** | `BUG-010`–`015` fixed (`$RESET` grouping & boundaries). | Pending user re-check |
| **UAT-06** | **6/8 PASS; F03 multi-turn & N02 Live FAIL** (40 cases / 52 turns) | `BUG-016` (Live cost clarity), `BUG-017 P1` (multi-turn completion integrity). | Pending user re-check |
| **UAT-07** | **PASS 7/7** | Pause, Resume, Cancel, Rerun, repeated actions, UX controls/history all PASS. | Closed (PASS 7/7) |
| **UAT-08** | **PASS 7/7** | Reload results, close/reopen browser, two-tab sync, reload while running, multi-tab actions, context & UX PASS. | Closed (PASS 7/7) |
| **UAT-09** | **7/8 PASS; N01 PASS; F05 MISSING (no trace)** | `BUG-018`: FoodGo/Langflow has no live trace exporter/collector configured (`PG16 trace_connectors=0`, `turn_trace_evidences=0`). | **OPEN / BLOCKED** on live trace source |
| **UAT-10** | **7/8 PASS; F04 MISSING (required trace)** | `BUG-019`: Required `tool_trace` verified to return `NOT_EVALUATED` when trace missing; live trace data absent (`BUG-018`). | Pending user re-check (depends on `BUG-018` for positive trace) |
| **UAT-11** | **Retest Live PASS 9/9** (`BUG-020` retest PASS) | `BUG-020` retested PASS; Live LLM Judge heartbeat + async worker + auto-rubric + summary bar error display also hardened. | **Closed (PASS 9/9)** |
| **UAT-12** | **PASS 8/8** | — | Closed (PASS 8/8) |
| **UAT-13** | **11/12; F04 FAIL** (20 blind reviews completed) | `BUG-021 P1`: AI comparison only showed rule aggregate `"All evaluated turns, case, and conversation criteria passed."` instead of separated LLM Judge verdict/score/reason + Rule + Hybrid. | Pending user re-check after `BUG-021` fix |
| **UAT-14** | **8 PASS; 3 N/A (F07/N01/N02)** (Agreement 95%, OJT PENDING reported) | `BUG-022` audited on live PG16 queue `eddf5ef5-...` (20/20 comparable, 95% -> `ojt_gate.status="pass"` verified); `UX-023` Calibration/Held-out Vietnamese guide added; F07/N01/N02 automated via fixture (manual stays N/A until user runs). | Pending user re-check (F07/N01/N02 manual N/A) |
| **UAT-15** | **PASS 12/12** (User satisfaction 7/10) | — | Closed (PASS 12/12) |

---

## 2. Final Remediation Items (`BUG-018`, `BUG-019`, `BUG-021`, `BUG-022`, `UX-023`)

| ID | Severity | Area | Verified Root Cause / Audit Finding | Action & Files Changed | Automated Status | Manual UAT Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **BUG-018** | **P2 (External Env Blocker)** | Live Trace Source (FoodGo/Langflow) | Audited FoodGo `.env` (contains ONLY `GEMINI_API_KEY`; zero `LANGFUSE_*` or `OTEL_*` variables) and PG16 (`trace_connectors=0`, `trace_extraction_profiles=0`, `turn_trace_evidences=0`). No live trace backend exists in FoodGo/Langflow. | **Blocker documented honestly** (zero fake traces, FoodGo not modified). Setup steps for user: (1) deploy/connect Langfuse or OTel collector and enable FoodGo Langflow tracing env vars; (2) open `Targets & Phiên bản -> Cấu hình Trace` in ViEvals to configure Trace Connector + Extraction Profile; (3) re-run Live UAT-09 F05 & UAT-10 F04. | Verified read-only (no fake trace) | **OPEN (Blocked on external Trace collector)** |
| **BUG-019** | **P2** | Required `tool_trace` Missing Trace | Verified `ToolTraceEvaluator` in `core/src/vieval_core/evaluation_engine.py`: when `requirement_level="required"` and `normalized_trace` is `None`/missing/not_configured, it returns `NOT_EVALUATED` (`REQUIRED_TRACE_EVIDENCE_MISSING`), never fake `PASS` or `N/A`, and `aggregate_run_summary` excludes `NOT_EVALUATED` from pass-rate denominator (`pass_rate=None`). Missing UAT-10 F04 is **missing live trace data (`BUG-018`)**, not missing evaluator capability. | Added regression test `test_r03_bug019_required_tool_trace_missing_returns_not_evaluated` in `backend/tests/test_p062_final_uat_remediation.py`. | **Verified + Tested** | Pending live trace (`BUG-018`) |
| **BUG-021** | **P1** | AI–QC Comparison Provenance (`review_service` + `ReviewsView`) | `_resolve_case_ai_verdict` only read `scope == "case"` (`__case_aggregate__`, whose reason is always `"All evaluated turns, case, and conversation criteria passed."`), hiding all `evaluator_kind == "llm_judge"` (`scope == "conversation"` / `"criterion"`) verdicts/scores/reasons and deterministic rule details! | Added `_resolve_case_ai_breakdown` in `backend/src/vieval_backend/review_service.py` (attached strictly when `blind_unlocked=True`) separating `llm_judge` (verdict, score, model_id, mode, per-criterion/conversation reasons or honest unavailable), `rules`, `hybrid_final`, `qc_blind_verdict`, and `qc_final_verdict`. Upgraded `ReviewsView.tsx` to render each source distinctly without leaking before blind submit. | **Fixed + Tested** (`test_r04_bug021_and_r07_ux023_blind_ai_provenance_drift_and_calibration_split`, `ReviewsView.test.tsx`) | Pending user UAT-13 F04 re-check |
| **BUG-022** | **Audit (Not a Gate Formula Bug)** | OJT Gate & Agreement Metrics | Audited live PG16 queue `eddf5ef5-b704-4d10-a7b9-25b84b634ee8` (20 `random_stratified` items, 20 distinct `conversation_key`, 19 PASS + 1 FAIL vs 20 PASS): `get_queue_calibration_metrics` computes `observed_comparable_cases=20`, `agreement_rate=0.95`, `tp=19, fp=1, fn=0, tn=0`, and **`ojt_gate.status="pass"`**. Canonical 20 / 0.80 threshold, priority exclusion, deduplication, and `original_blind_only` basis are sound. **Historical `PENDING` vs current `PASS`:** Unresolved historical cause — no historical UI/DB snapshot was captured at the exact moment `PENDING` appeared during UAT-14, so we cannot prove whether it was a stale UI state or an intermediate 19/20 count before completion. | Kept canonical 20 / 0.80 untouched; added explicit `metric_basis` in API & UI (`hybrid_case_aggregate` vs `original_blind_only` on `random_stratified`) and explicit denominator (`20/20 ca đối chiếu độc lập · ngưỡng ≥ 80%`) next to OJT Gate badge in `ReviewsView.tsx`, plus divergent LLM FAIL vs Hybrid PASS + dedup + zero-denominator regression tests. | **Audited + Tested** (`test_r05_r06_bug022_...`, `test_r04_r05_divergent_...`) | Pending user UAT-14 re-check |
| **UX-023** | **P3** | Calibration vs Held-out Clarity | Advanced section had raw `Calibration` / `Held-out` dropdown with no Vietnamese explanation of anti-leakage semantics. | Added concise Vietnamese/English guide (`calibration-heldout-guide`) inside the collapsed-by-default Advanced section in `ReviewsView.tsx`, plus fixture tests for Calibration creation & Held-out overlap anti-leakage block (`F07/N01/N02`). | **Fixed + Tested** (`test_p062_final_uat_remediation.py`, `ReviewsView.test.tsx`) | Manual F07/N01/N02 remains N/A until user runs |

---

## 3. Prior Batch Summary (`BUG-001`–`BUG-017`, `BUG-020`)

- **`BUG-001`–`BUG-017`:** Fixed and review-accepted in `VIEVALS-UAT-BUGFIX-BATCH-01` (`874a80bf`, `8955f6ac`).
- **`BUG-020` (P1):** Fixed and review-accepted in `VIEVALS-UAT-HOTFIX-BUG020` (`b46bceee`, `9b6fa09b`), and **retested PASS** by user in UAT-11 Live (9/9 PASS).

---

## 4. Short Per-Bug Manual Retest Guide (`http://localhost:5178`)

1. **`BUG-021` (UAT-13 F04):** Mở **Đánh giá mù QC** (`Reviews`) → chọn hàng đợi `OJT Blind Review 20 Cases` → chọn ca đã gửi đánh giá mù (ví dụ `FG-NORM-10`) → kiểm tra khung **So sánh với kết quả AI (bất biến)** hiển thị tách biệt 3 phần: **Kết quả LLM Judge** (verdict + điểm + lý do thật của `gemini-3.1-flash-lite`), **Kết quả Quy tắc (Deterministic)**, **Tổng hợp Hybrid**, cùng badge `QC Blind` và `QC-Final`.
2. **`BUG-022` (UAT-14 OJT Gate):** Trong cùng hàng đợi `OJT Blind Review 20 Cases` → bật **Chỉ số hiệu chuẩn & Cổng OJT** → xác nhận hiển thị `20/20 ca đối chiếu độc lập · ngưỡng ≥ 80%` và `OJT Gate: PASS` với Agreement `95.0%` (`19/20`, `FP=1`).
3. **`UX-023` (UAT-14 F07/N01/N02):** Trong **Đánh giá mù QC** → mở mục thu gọn **Nâng cao: Tập hiệu chuẩn & Held-out** → đọc phần giải thích tiếng Việt Calibration vs Held-out → thử tạo 1 tập `Calibration` và 1 tập `Held-out` dùng cùng phiên bản dataset để xác nhận hệ thống chặn trùng lặp.
4. **`BUG-018` / `BUG-019` (UAT-09 F05 / UAT-10 F04):** Chưa thể retest Live Trace cho đến khi FoodGo/Langflow được nối tới Langfuse/OTel collector; sau đó cấu hình tại **Targets & Phiên bản → Cấu hình Trace**.

---

## 5. Actual Phase 5.3 Carryover Debts, Pending Manual UAT & Proposed Recommendation

- **Phase 5.3 Carryover Debts (4 actual items, reconciled explicitly):**
  1. **Live Trace Correlation (`BUG-018` / UAT-09 F05 / UAT-10 F04):** Still `BLOCKED_EXTERNAL` — FoodGo `.env` contains only `GEMINI_API_KEY` (0 `LANGFUSE_*`/`OTEL_*` keys; PG16 `trace_connectors=0`, `trace_extraction_profiles=0`, `turn_trace_evidences=0`). Requires external Langfuse/OTel instrumentation in FoodGo, then configuring ViEvals Trace Connector & Extraction Profile.
  2. **Negative Live LLM Judge Path:** Still pending live negative verification under authorized live mode (e.g., invalid key / quota / malformed live judge output). Covered by automated mock/unit tests (`core/tests/` & `test_uat_hotfix_bug020.py`); 0 paid live calls were executed in P06.2.
  3. **Full Core/Backend/Worker Regression & Worker Runtime Evidence:** Addressed in P06.2 rev 2 by executing the full `core/tests/`, `backend/tests/`, and `worker/tests/` suites + live Docker PG16/Redis/Worker health & runtime provenance (explicitly distinguishing composite working tree from scoped P06.2 commit).
  4. **Technical Execution Status vs Business PASS Clarity (Phase 7 carryover):** Deferred to Phase 7 reporting/dashboards (out of scope for P06.2); in Phase 6 `ojt_gate.technical_vs_business_note` and `ReviewsView.tsx` explicitly separate HTTP 200/`completed` from business `PASS`.
- **Manual UAT Pending (separate from P5.3 debts):**
  - User manual re-verification of `BUG-021` (UAT-13 F04), `BUG-022` (UAT-14 OJT Gate & `metric_basis`), `UX-023` (UAT-14 F07/N01/N02), and earlier `BUG-001`–`BUG-017` (UAT-02–06) on the rebuilt stack; `UAT-09`/`UAT-10` remain `BLOCKED_EXTERNAL`/`PARTIAL` until FoodGo exports traces.
- **Preserved Out-of-Scope Working Tree Files:** Pre-existing user UI Kit WIP and Normal-mode Live Judge UX fixes remain untouched and unstaged in the working tree.
- **Proposed Recommendation:** **Conditional Acceptance for Phase 0–6** once ChatGPT reviews `VIEVALS-P06.2-FINAL-UAT-REMEDIATION` rev 2 evidence (with external live trace collection and Phase 7 reporting tracked honestly). No merge/deploy/archive/Phase 7 executed.
