# ViEvals — Product & Delivery Roadmap (Phase 0–9)

> **Phiên bản:** 2.0 (**OJT-First MVP** — Kế thừa lịch sử v1.2/v1.3 và cập nhật supersession cho Phase 7–9 sau khi nghiệm thu Phase 6 & P7.1 Baseline Stabilization tại `84bd8dde8fda1d292138c6be0022ff7c59d5ee4f`, tích hợp vào `dev` tại `9f2e772918eb5249f04d09ab975b3868b440a1cd`)  
> **Tham chiếu quyết định:** `P12`, `P15`, `DT03–DT11`, `EX02`, `EX13`, `EX15`, `AR21`, `EV01–EV08`, `MET01–MET05`, `HV01–HV02`, `FIN09–FIN25`, `RES01–RES12`, `GUX01–GUX08`, `ADD-P40-ROADMAP-V12`, `PD01–PD06`, `ADD-P72-ROADMAP-V20`.  
> **Trạng thái tiến độ (2026-12-29):**
> - **P0 / P0.1:** Accepted.
> - **P1 / P1 Remediation:** Accepted & tích hợp trên `dev` (`L06` Verified).
> - **P2 & P2.1 UI Kit:** Accepted (local-first MVP) & tích hợp trên `dev` (`2ddefac` → `8ed8b2e`).
> - **P3 (3.0–3.2.1-HOTFIX):** Accepted (local-first MVP) trên `dev` (`e0d5a8c` → `cce0257`).
> - **P4.0 / P4.0.1 (QA/QC Format & Integration Preparation):** Accepted trên `dev` (`8b3a701`).
> - **P4.1 (Execution Engine & Workers + Workspace UX):** Accepted & tích hợp trên `dev`.
> - **P4.2 (Trace Collector & Evidence) & P4.3 (Controlled FoodGo Live E2E):** Accepted & tích hợp trên `dev`.
> - **P5 (P5.0–P5.3 Hybrid Evaluation & Optional Judge):** Conditionally Accepted & tích hợp trên `dev` (`5760b68`).
> - **P6 (P6.0–P6.3 Blind Human Review, Calibration & UAT Remediation) & P7.1 (Baseline Stabilization):** **Accepted** tại `84bd8dde8fda1d292138c6be0022ff7c59d5ee4f` (`evi_88e7f72eb566afc4e5088101a6b159db`) và **đã tích hợp vào `dev`** tại `9f2e772918eb5249f04d09ab975b3868b440a1cd`.
> - **P7.2 (`VIEVALS-P07.2-REPORTING-DESIGN`):** Đang triển khai trên `feature/phase-7-reporting-export` (chỉ cập nhật Roadmap v2.0 + thiết kế Reporting & Custom Report Template/Excel Export; chưa code nghiệp vụ P7.3).
> **Lưu ý:** Giữ nguyên toàn bộ lịch sử v1.2/v1.3 và dữ liệu UAT; các điều chỉnh phạm vi MVP dưới đây được ghi nhận tường minh qua `ADD-P72-ROADMAP-V20`. Không tự động chuyển phase khi chưa có phê duyệt của người dùng (`FIN22`).

---

## 1. Phân Kỳ MVP Gate (OJT) vs Post-MVP Backlog

| Mốc | Phạm vi | Tiêu chí đạt mốc |
| :--- | :--- | :--- |
| **Phase 0 (Đã nghiệm thu)** | Product Planning & Architecture Docs | Đạt `AC01–AC11`, đủ 161 quyết định, ADR & Decision Requests rõ ràng, chưa code ứng dụng (`FIN17`). |
| **MVP Gate (Phase 1–7 — Roadmap v2.0 OJT-First)** | Core Platform phục vụ OJT: Foundation, Project/Target/Provider, Datasets/Rules/Suites, P4.0–P4.3 Execution & Trace, Hybrid Evaluation + Optional Judge (P5), Blind Review & OJT Gate/Calibration (P6), **P7.1 Baseline Stabilization → P7.2 Reporting & Custom Template Design → P7.3 Reporting Dashboard & Custom Excel Export → P7.4 OJT MVP Delivery** (`FIN10`, `ADD-P72-ROADMAP-V20`). | 1. Demo E2E hoàn chỉnh (Import → Execute → Evaluate/Review → Report → Custom Excel Export) trên **FoodGo hoặc target hiện có** *(bỏ bắt buộc xây IT Helpdesk và demo 2 target độc lập theo `ADD-P72-ROADMAP-V20`, superseding `FIN09`/`DR-06` cho MVP)*.<br>2. Quy mô báo cáo/export **100–1.000 case/turn** và 0 gọi lại target/Judge khi xem báo cáo hoặc xuất file.<br>3. Giữ nguyên **Phase 6 OJT Gate / Agreement >= 80%** trên ~20 case blind review độc lập kèm báo cáo false pass & giới hạn mẫu (`HV06`, `RES10`).<br>4. Bàn giao đủ gói `FIN24`. |
| **Post-MVP Backlog (Phase 8–9 — Non-Binding, Theo Nhu Cầu)** | **P8 — Intelligent QC Automation** (AI Test Gen, Playground-to-Testcase, Regression Diff / Run Comparison, Project Quality/Release Gate `L05`, Full Document Management, Bug Tracker) và **P9 — Integration & Operational Scaling** (CI/CD, Multi-user RBAC, Server nội bộ, Streaming/Browser/Custom Adapters, Multimodal, S3, OpenTelemetry) (`FIN11`, `RES02`, `ADD-P72-ROADMAP-V20`). | Chỉ kích hoạt theo nhu cầu thực tế sau OJT; từng hạng mục có Intent Contract và duyệt scope riêng (`FIN15`). |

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
| **P7.1** | Baseline Stabilization & P0–6 Audit | P6 (`ba75217`) | Chốt commit/push baseline sau UAT, audit kiến trúc/bảo mật/Docker/Alembic, khắc phục SSRF `LiveTraceConnector` (`F-01`) & Ruff (`F-02`), tích hợp vào `dev` (`9f2e772`). | Full Ruff, 178/178 Pytest, TSC/ESLint/52 Vitest/Vite build, SHA-256 Docker parity (**Accepted** `84bd8dd`). |
| **P7.2** | Roadmap v2.0 & Reporting / Custom Export Design | P7.1 (`dev` `9f2e772`) | Chuẩn hóa Roadmap v2.0 (OJT-first), tạo nhánh `feature/phase-7-reporting-export`, thiết kế Reporting Dashboard + Custom Report Template Engine + Excel `.xlsx` Export (gồm preset 13 cột mentor, không hardcode core), API/ERD/UI wireframes, kế hoạch 13 AC P7.3–7.4. | Integration gates trên `dev`, consistency review tài liệu & design artifacts (chưa viết code nghiệp vụ P7.3). |
| **P7.3** | Reporting Dashboard & Custom Excel Export Implementation | P7.2 Design Approved | Triển khai Reporting Dashboard (per project/run, drilldown case/turn, PASS/FAIL/ERROR/NOT_EVALUATED/N/A, P50/P95/P99, reliability, honest tokens/cost, trace coverage, tách rule/LLM/hybrid/QC-final) + Custom Report Template Engine (CRUD/clone, rename/reorder, nested JSON path, filter, case/turn grain, preview, default per project, preset 13 cột mentor, Excel `.xlsx` chống formula injection, snapshot tái lập). | Unit/API/PG16/Vitest/Playwright E2E cho 13 AC (gồm 0 gọi target/Judge khi report/export, quy mô 100–1.000 dòng, Unicode/JSON/formula injection). |
| **P7.4** | OJT MVP Delivery & Handoff (`FIN24`) | P7.3 | Hoàn thiện README, hướng dẫn cài đặt & sử dụng, dataset mẫu, báo cáo quality/calibration, tài liệu Limitations trung thực và demo E2E trên FoodGo hoặc target hiện có. | Full regression Phase 0–7 + kiểm tra gói bàn giao `FIN24`. |
| **P8** | Intelligent QC Automation *(Post-MVP Backlog — Non-Binding)* | P7 (theo nhu cầu) | Regression Diff / Run Comparison (`UX17`, `MET12` hoãn từ P7), Project Quality/Release Gate (`L05`, `MET11`, `DR-06` threshold hoãn từ P7), Document Management đầy đủ (`UX18`), Playground-to-Testcase (`UX07–08`), AI Test Suggestion (`P07`), AI Near-Duplicate (`DT14`), Bug Tracker (`UX16`). | Chỉ mở khi có nhu cầu và Intent Contract riêng. |
| **P9** | Integration & Operational Scaling *(Post-MVP Backlog — Non-Binding)* | P8 (theo nhu cầu) | CI/CD tự động (`DEV06–07`), Multi-user RBAC đầy đủ (`SEC02`), triển khai server nội bộ có security review (`P06`, `RES04`), Streaming/Browser/Custom adapters (`P08`), Multimodal (`DT02`), S3 (`AR20`), OpenTelemetry (`AR21–22`), DeepEval/Ragas plugin (`AR19`). | Security review, load/soak tests khi có nhu cầu. |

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
5. **Demo end-to-end** trên FoodGo hoặc target hiện có minh họa trọn luồng Import → Execute → Evaluate/Review → Report → Custom Excel Export *(bỏ bắt buộc xây IT Helpdesk / demo 2 target độc lập theo `ADD-P72-ROADMAP-V20`)*.
6. **Tài liệu Hạn chế (Limitations)** nêu rõ những gì chưa có ở MVP (chưa có streaming/browser adapter, chưa có multi-user RBAC đầy đủ, chi phí `Unknown` không có hard cap, cỡ mẫu calibration OJT còn nhỏ, workbook công ty gốc chưa cung cấp nên Phase 4.0 dùng synthetic fixtures).
