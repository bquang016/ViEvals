# ViEvals — Product & Delivery Roadmap (Phase 0–9)

> **Phiên bản:** 1.3 (**OJT-Aligned MVP** — Cập nhật theo phê duyệt của người dùng sau Phase 4.1 Conditional Acceptance tại `642971656e15790f6662f5f7990347d1fd5c9e3e`; giữ nguyên baseline Phase 0 và toàn bộ các phase đã nghiệm thu P0–P4.0)  
> **Tham chiếu quyết định:** `P12`, `P15`, `DT03–DT11`, `EX02`, `EX13`, `EX15`, `AR21`, `EV01–EV08`, `MET01–MET05`, `HV01–HV02`, `FIN09–FIN25`, `RES01–RES12`, `GUX01–GUX08`, `ADD-P40-ROADMAP-V12`, `PD01–PD06`.  
> **Trạng thái tiến độ (2026-12-24):**
> - **P0 / P0.1:** Accepted.
> - **P1 / P1 Remediation:** Accepted & tích hợp trên `dev` (`L06` Verified subject to regression).
> - **P2 & P2.1 UI Kit:** **P2 Conditionally Accepted** (single-user local MVP, chưa production-ready; technical debt OCC bắt buộc xử lý trước multi-user/live cloud tại `update_provider`/`rotate_provider_key_encryption`) & **P2.1 Accepted**, tích hợp trên `dev` (`2ddefac` → `8ed8b2e`).
> - **P3 (3.0–3.2.1-HOTFIX):** **Accepted (local-first MVP)** trên `dev` (`e0d5a8c` → `cce0257`, từ audited feature HEAD `5384355`).
> - **P4.0 / P4.0.1 (QA/QC Format & Integration Preparation):** **Accepted (local-first synthetic MVP)** trên `dev` (`8b3a701`, từ audited feature HEAD `e32cabb`).
> - **P4.1 (Execution Engine & Background Workers + UX Simplification v1.1 + Multi-Tab Workspace):** **Conditionally Accepted (Audited Mock Scope)** tại `642971656e15790f6662f5f7990347d1fd5c9e3e` & gói UX/Workspace (`18dcd50202e51509e43e9d1b8118819374e919c6`).
- **P4.2 (Trace Integration & Evidence Collection + Integrity Remediation + Final Trace Ownership Hotfix):** **Accepted** tại `adc3a73271aba8e49ba58c1e598fd33b4622220d` trên `feature/phase-4.2-trace-collection` (`$0` / 0 live calls, Judge OFF).
- **P4.3 (`VIEVALS-P04.3-FOODGO-LIVE-E2E` — Controlled FoodGo Live E2E Validation):** **Conditionally Accepted** (từ baseline `adc3a73`, triển khai cờ opt-in `VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION=False` mặc định, xác thực 12 case / 15 lượt FoodGo qua PG16 + Redis 7 + Dramatiq OS worker + `LangflowTargetAdapter` + Playwright UI; ghi nhận điều kiện: actual token/cost `unknown`, upper estimate `<= $1.00` không phải hard USD proof, 30 outbound calls tích lũy vs 15 lượt trong JSON evidence, và các giới hạn gói ZIP đã chấp nhận không remediation live; Judge OFF, Langfuse OFF; chưa merge `dev`/`main`, chưa deploy/archive).
- **P5 (`VIEVALS-P05-HYBRID-EVALUATION-ENGINE` — Hybrid Evaluation Engine & Optional Mock Judge):** Triển khai trên `feature/phase-5-hybrid-evaluation` từ clean baseline `40d6764` (**Pending Independent Acceptance**; `$0` / 0 live cloud calls; Judge mặc định **OFF**; `L01` verified offline; PG16 `0001→0009` 43 bảng & `0008→0009` 39/39 legacy tables SHA-256 match; FoodGo offline 12 cases/15 turns + IT Helpdesk synthetic + 100/1.000 offline stress + Redis `FLUSHALL` recovery + Playwright UI).
> **Lưu ý:** Cần phân biệt rõ **mục tiêu OJT (Target Goals)** với **kết quả đã đạt (Achieved Results)**. Không tự động chuyển phase khi chưa có phê duyệt của người dùng (`FIN22`).

---

## 1. Phân Kỳ MVP Gate (OJT) vs Post-MVP Backlog

| Mốc | Phạm vi | Tiêu chí đạt mốc |
| :--- | :--- | :--- |
| **Phase 0 (Đã nghiệm thu)** | Product Planning & Architecture Docs | Đạt `AC01–AC11`, đủ 161 quyết định, ADR & Decision Requests rõ ràng, chưa code ứng dụng (`FIN17`). |
| **MVP Gate (Phase 1–7)** | Core Platform phục vụ OJT: Foundation, Project/Target/Provider, Datasets/Rules/Suites, **P4.0 QA/QC Format & Integration Prep → P4.1 Execution Engine → P4.2 Trace Collector**, Hybrid Evaluation + Optional Judge (P5), Blind Review/Calibration (P6), Reports/Comparison/13-column Excel (P7) (`FIN10`). | 1. Hoạt động trên **FoodGo** (deterministic + optional Judge) + **1 target JSON AI độc lập** (`FIN09`, đề xuất mặc định `DR-06`: IT Helpdesk Assistant JSON Target).<br>2. Pass mock stress test **100 & 1.000 case**, không mất committed result (`FIN12–13`).<br>3. Đạt ngưỡng OJT **Agreement >= 80%** trên ~20 case blind review độc lập kèm báo cáo false pass & giới hạn mẫu (`HV06`, `RES10`).<br>4. Bàn giao đủ gói `FIN24`. |
| **Post-MVP (Phase 8–9)** | AI Test Generation, Full Document Management, Playground-to-Testcase, Bug Tracker, CI/CD, Multi-user RBAC, Server nội bộ, Streaming/Browser/Custom Adapters, Multimodal, OpenTelemetry (`FIN11`, `RES02`). | Triển khai theo nhu cầu thực tế sau OJT, từng phase có Intent Contract và duyệt scope riêng (`FIN15`). |

---

## 2. Lộ Trình Chi Tiết & Phụ Thuộc (Roadmap v1.2)

| Phase | Tên Phase | Phụ thuộc | Deliverable chính | Kiểm thử & Chất lượng |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | Discovery, Planning & Architecture | — | 17+ tài liệu đặc tả, ERD, API Contract, ADR Queue & Tech mở, Decision Register 161 IDs. | Review consistency, trace 161 IDs, không lộ secret (`not_run` cho pytest/build). |
| **P1** | Foundation & Monorepo | P0 + Chốt `DR-02`, `DR-03` | Monorepo (`frontend/`, `backend/`, `worker/`, `docs/`, `infrastructure/`), Docker Compose (PG+Redis), `uv`/`pnpm`, Python core độc lập, FastAPI `/api/v1`, Local Auth, Storage abstraction, OpenAPI TS gen. Chốt UI/Mobbin (`DR-05`) trước khi code UI. | Manual quality gate (`DEV04`, `DEV05`, `DEV07`): Ruff, pytest, TS check, migration smoke. |
| **P2 / P2.1** | Project, Target, Provider & UI Kit | P1 + Chốt `DR-04-P2` (`$0`) | CRUD Project/Target/Version, REST & Langflow adapters (HTTPX async), capability flags, 5 Shared Provider Profiles + Dynamic Model Discovery, masked API key + health check + fee warning, SSRF/redirect guard, audit log, UI Kit (`DR-05`, `ADD-DR05-POLISH`). | Unit + integration test với mock HTTP server, secret encryption, Playwright E2E, PG16 migration. |
| **P3 (3.0–3.2.1)** | Datasets, Rules & Suites | P2 / P2.1 | Testcase 1/n turn, Expected, Personas, Fixtures, Variables + preview, Document/Rule version tối thiểu, Suites, Exact duplicate, Draft→Ready→Archived, Immutable DatasetVersion, No-code First (`GUX01–GUX08`) Data Grid UI, Excel/CSV/JSON/JSONL lossless import/export có preview & validate. | Unit + integration test 4-format round-trip, immutability, Playwright No-code E2E, 100/1000 synthetic benchmark. |
| **P4.0** | **QA/QC Format & Integration Preparation** | P3 (dev `cce0257`) | Multi-sheet Excel importer (chọn sheet/header, provenance), versioned Import Profiles, template 6 cột có thể cấu hình (không hardcode Core), alias conflict guard (`custom_precond`/`custom_preconds`), No-code Metadata Schema Profiles (nested/array/null, round-trip JSON, precedence `case > dataset > target`), Precondition & Session Boundary Compilation (cấu hình marker ví dụ `$RESET`, continuation theo thứ tự dòng, `_USER_METADATA_*` lookup từ `PRECONDITIONS`), many-to-many Traceability mapping, Target Payload Dry-Preview (0 network), lossless draft + blocking publish guard, immutable execution-ready snapshot, 2 bộ mock synthetic độc lập (FoodGo-style + IT Helpdesk JSON), tài liệu hợp đồng mở rộng P4.2 & P7. | Core/API/PG16/Vitest/Playwright No-code E2E upload→publish, import+preview 100/1000 cases, full regression, `$0` / 0 live calls. |
| **P4.1** | **Execution Engine & Workers** | P4.0 | Execution queue/worker (Dramatiq/Redis), song song giữa hội thoại / tuần tự trong hội thoại, session isolation & reset calls, repeats, retry & side-effect safety, `BLOCKED`, pause/resume/cancel, durable outbox & lease fencing (`L02`), budget & `Unknown` cost, run snapshot, SSE durable replay/poll (`L03`), rerun, offline import. | **Mock stress test 100 & 1.000 case (`FIN12`)**, worker crash/recovery & session isolation tests (`FIN13`). |
| **P4.2** | **Trace Collector & Extraction Runtime (`TC01–TC14`)** | P4.1 | Trace connector tách biệt khỏi target adapter (mocked Langfuse trước), correlation, no-code extraction (VD `prompt_chars`, `card_items`, `turn_facts`, `flow`, `last_turn_tools`, trường cấu hình tùy ý), raw + normalized evidence/provenance/status, bounded polling/retry/refetch không replay target, missing evidence tách biệt (không ghi đè expected), offline trace import, immutable evidence, secret/redaction/access controls. | Mocked trace API tests, correlation/polling/redaction tests, malformed raw payload preservation, `$0` / 0 live calls. |
| **P4.3** | **Controlled FoodGo Live E2E Validation (`R01–R09`)** | P4.2 (`adc3a73`) | Cờ opt-in `VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION` (mặc định `False`) + nhánh worker live HTTP/secret (`AesGcmSecretStore`, `NetworkPolicy` allowlist, bắt buộc `max_requests`); kiểm chứng tích hợp E2E cục bộ với FoodGo (Langflow 1.14.1 + Mock Tools + Gemini `gemini-3.5-flash`) qua PG16, Redis 7, Dramatiq OS worker và UI thực tế trước Phase 5; không hardcode FoodGo, Judge OFF, Langfuse OFF. | Offline dry-run 15/15 + stop-condition (`max_requests=2`), 12 case / 15 lượt live (`15/15 completed`, `$RESET` & multi-turn verified), tổng tích lũy ≤ `$1.00` (actual `unknown`, worst-case upper bound `$0.7584`/`$0.9480`), Playwright UI, Ruff/mypy/Pytest pass (**Independently Accepted**). |
| **P5** | Hybrid Evaluation & Optional Judge | P4.1 / P4.2 + Duyệt live budget (`FIN14`) | Evaluation queue, plugin interface, deterministic-first, Optional Judge (mặc định tắt), preflight key/model check, `NOT_EVALUATED` khi thiếu required evidence (`L01`), JSON schema validation, retry/`EVALUATION_ERROR`, injection defense, multi-provider + same-model disclosure, majority vote, re-evaluation. | Offline/mock eval tests, bộ test Judge prompt injection (`EV12`), live smoke test trong ngân sách duyệt riêng (`FIN14`). |
| **P6** | Blind Review & Judge Calibration | P5 | Blind Review Queue (ẩn AI tới khi submit), immutable human review history (`L04`), random + stratified sampling tách mẫu critical/FAIL, Agreement / Confusion Matrix / False Pass-Fail metrics, tách Calibration vs Held-out. | Thực thi blind review ~20 case độc lập; xác minh ngưỡng OJT `>= 80%` và báo cáo giới hạn mẫu (`HV06`, `RES10`). |
| **P7** | Reports, Regression & OJT Delivery | P6 + Chốt ngưỡng `DR-06` | Báo cáo case/turn (AI vs QC-final), xuất báo cáo 13 cột chuẩn hóa + trường trace cấu hình được (tách biệt sau thực thi), Latency/Error/Stability metrics, Project Quality Gate (`L05`), So sánh 2 run + cảnh báo không tương đương, chứng minh reuse FoodGo + IT Helpdesk JSON AI target, đóng gói bàn giao `FIN24`. | End-to-end verification toàn bộ MVP gate; không hardcode kết quả benchmark. |
| **P8** | Intelligent Test Gen, Docs & CI | P7 (Post-MVP) | Document management đầy đủ (`UX18`), Playground chat + lưu turn thành case (`UX07–08`), AI test suggestion (`P07`), AI near-duplicate (`DT14`), Bug tracker cơ bản (`UX16`), CI/CD tự động (`DEV06–07`, `RES08`). | Automated CI pipeline + integration tests. |
| **P9** | Enterprise Hardening & Extensions | P8 (Post-MVP) | Multi-user RBAC đầy đủ (`SEC02`), triển khai server nội bộ có security review (`P06`, `RES04`), Streaming/Browser/Custom adapters (`P08`), multimodal (`DT02`), S3 storage (`AR20`), OpenTelemetry (`AR21–22`), DeepEval/Ragas plugin (`AR19`). | Security review, load/soak tests, license audit trước khi thêm plugin ngoài. |

---

## 2.1. Ưu Tiên OJT-Aligned MVP, Mốc Thời Gian & Chính Sách Kiểm Thử Theo Rủi Ro (Roadmap v1.3)

### Thứ tự ưu tiên OJT MVP (từ sau P4.1)
1. **P4.2 — Trace Collector (MVP):** Thu thập và chuẩn hóa bằng chứng trace tách biệt khỏi target adapter (mock trước, không ép Langfuse live).
2. **P5 — Evaluation MVP (`PASS` / `FAIL` / `Error` / `N/A`):** Ngữ nghĩa đánh giá deterministic-first rõ ràng; **Optional LLM Judge mặc định TẮT** và chỉ bật kiểm chứng OJT khi có phê duyệt ngân sách/phạm vi riêng (`FIN14`).
3. **P6 — Basic Blind Review:** Hàng đợi blind review cơ bản, ẩn nhãn AI đến khi QA chấm xong; **mục tiêu OJT (Target Goal, chưa đạt ở P4.1):** Agreement `>= 80%` trên `~20` case do QA đánh giá độc lập.
4. **P7 — Report, Regression & OJT Delivery:** Báo cáo tổng hợp, so sánh regression giữa các run và gói bàn giao OJT (`FIN24`).
5. **Trì hoãn sau OJT (Post-MVP / Deferred):** Calibration nâng cao, tính năng enterprise/multi-user RBAC đầy đủ, và *advanced autonomous durable fixture recovery* (đã ghi nhận nợ kỹ thuật tại P4.1 M03).

### Mốc kế hoạch OJT (Target Milestones — phân biệt với kết quả đã đạt)
- **30/12 – 08/01:** Hoàn thiện công cụ cốt lõi OJT MVP (P4.1 UX + P4.2 + P5 + P6 cơ bản).
- **11/01 – 15/01:** Kiểm chứng thực tế (verify) & xuất báo cáo chất lượng / blind review.
- **18/01 – 22/01:** Chạy kiểm thử hồi quy (regression) và chốt ổn định bản phát hành OJT.
- **25/01 – 28/01:** Đóng gói và bàn giao đầy đủ tài liệu/mã nguồn/bằng chứng OJT (`FIN24`).

### Chính sách Quality Gates theo rủi ro (Risk-Based Verification)
- **Trong quá trình sửa:** Chạy nhanh các bộ test mục tiêu (targeted unit/component/regression tests) cho đúng vùng thay đổi.
- **Khi chốt SHA cuối:** Chạy đầy đủ các gate chịu tác động (Ruff, mypy, full Pytest, frontend lint/typecheck/Vitest/build, Playwright thực tế cho luồng UI/SSE bị ảnh hưởng, và PG16 targeted validation khi chạm DB/execution).
- **Không chạy lặp máy móc** migration từ đầu hoặc stress 100/1.000 case chỉ vì sửa nhãn/UX khi schema/queue/execution contract không thay đổi và bằng chứng trước đó vẫn hợp lệ — nhưng **bắt buộc ghi rõ phân tích tác động** và lý do tái sử dụng bằng chứng; nếu có thay đổi contract hoặc phát hiện regression, phải chạy lại gate tương ứng.

---

## 2.2. Workstream Linh Hoạt: Onboarding Dự Án Công Ty Thực Tế (`FIN25`, `R10`, `ADD-R10`)

- **Không bắt buộc chờ tới Phase 9:** Khi dự án AI nội bộ của công ty sẵn sàng về **quyền truy cập, tài liệu kỹ thuật, data policy** và phù hợp với adapter hiện có (REST/Langflow), việc tích hợp được kích hoạt như một **Onboarding Workstream song song** sau khi có đủ nền tảng Project/Target/Execution (Phase 2–4).
- **Ràng buộc bắt buộc (`FIN25`):** Tuyệt đối không tự ý mở rộng scope, không tiếp cận dữ liệu/secret công ty khi chưa có phê duyệt tường minh; mọi adapter đặc thù ngoài REST/Langflow chỉ lập Intent Contract riêng sau khi có tài liệu thực tế.

---

## 3. Gói Bàn Giao OJT Cuối Phase 7 (`FIN24`)

1. **Source code** trên private repository (`P14`) tổ chức theo monorepo chuẩn (`AR02`).
2. **README & Hướng dẫn sử dụng** (cài đặt Docker Compose + native dev, cấu hình target/provider, chạy offline/live, blind review).
3. **Dataset mẫu** (bao gồm 1-turn, multi-turn, rule references, và bộ test cho FoodGo + target JSON AI độc lập).
4. **Báo cáo Quality & Calibration** (kết quả mock 100/1.000 case, kết quả live smoke theo ngân sách duyệt, Agreement/Confusion Matrix/False Pass trên ~20 case blind review kèm mẫu số và giới hạn cỡ mẫu).
5. **Demo end-to-end** minh họa khả năng tái sử dụng giữa FoodGo và target JSON AI độc lập.
6. **Tài liệu Hạn chế (Limitations)** nêu rõ những gì chưa có ở MVP (chưa có streaming/browser adapter, chưa có multi-user RBAC đầy đủ, chi phí `Unknown` không có hard cap, cỡ mẫu calibration OJT còn nhỏ, workbook công ty gốc chưa cung cấp nên Phase 4.0 dùng synthetic fixtures).
