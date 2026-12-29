# ViEvals — Phase Plan (Kế Hoạch Thực Thi Theo Phase)

> **Cơ sở:** `FIN15–FIN25`, `RES01–RES12`, và Roadmap Phase 0–9.  
> **Nguyên tắc chuyển phase (`FIN22`):** Không tự động chuyển sang phase tiếp theo; mỗi phase cần Intent Contract được duyệt trước khi bắt đầu (`FIN15`) và acceptance evidence + user review để đóng phase.

---

## 1. Tổng Quan Tiến Trình Phase 0–9

```mermaid
flowchart LR
    P0["P0: Planning & Architecture Docs"] --> P1["P1: Foundation & Monorepo"]
    P1 --> P2["P2: Project, Target & Provider"]
    P2 --> P3["P3: Datasets, Rules & Suites"]
    P3 --> P4["P4: Execution Engine & Workers"]
    P4 --> P5["P5: Hybrid Evaluation & Optional Judge"]
    P5 --> P6["P6: Blind Review & Calibration"]
    P6 --> P7["P7: Reports, Regression & MVP Gate"]
    P7 -.-> P8["P8: AI Test Gen, Docs & CI"]
    P8 -.-> P9["P9: Enterprise, RBAC, Streaming & Browser"]
```

---

## 2. Chi Tiết Từng Phase

### Phase 0 / 0.1 — Product Planning, Architecture & Remediation (Hiện tại)
- **Mục tiêu:** Hoàn thiện, rà soát và đóng băng baseline bộ tài liệu đặc tả, kiến trúc, ERD, API contract, evaluation/metrics, security, ADR (`DR-01..DR-03` đã chốt), roadmap, AC và báo cáo review `PHASE_0_ARCHITECTURE_REVIEW.md` dưới `docs/`.
- **Phạm vi:** Chỉ tài liệu (`FIN17`), không code ứng dụng, không cài package, không chạy live AI.
- **Đầu ra bắt buộc:** 18 tài liệu cốt lõi + `PHASE_0_ARCHITECTURE_REVIEW.md` + báo cáo consistency & trace 161 quyết định + push `origin/dev` theo `DR-01`.
- **Exit Gate:** Đạt `AC01–AC11` và `RA01–RA10`, người dùng nghiệm thu lại baseline Phase 0 trước khi mở Phase 1.

### Phase 1 — Foundation & Monorepo Setup
- **Tiền điều kiện:** Phase 0.1 được nghiệm thu; `DR-01`, `DR-02` (Dramatiq + Redis), `DR-03A/B/C/D` đã chốt; bắt đầu phiên chốt UI/Mobbin (`DR-05`) trước khi code màn hình.
- **Phạm vi:** Khởi tạo monorepo (`frontend/`, `backend/`, `worker/`, `docs/`, `infrastructure/`), Docker Compose (PostgreSQL + Redis, host publish `127.0.0.1`), `uv` + `pnpm`, Python core package độc lập FastAPI, FastAPI skeleton `/api/v1`, SQLAlchemy + Alembic baseline, local account auth (HttpOnly cookie + Argon2id + CSRF), storage abstraction (`ArtifactStore`), structured logging (`AR22`), `openapi-typescript` codegen (`AR17`), manual quality gate scripts (`DEV04`, `DEV05`, `DEV07`).
- **Exit Gate:** `docker compose up` chạy DB/Redis sạch, migration chạy pass, login local + CSRF hoạt động, CLI/import gọi được Python core mà không import FastAPI, Ruff/pytest/TS check pass.

### Phase 2 — Project, Target & Provider Management
- **Tiền điều kiện:** Phase 1 pass; chốt danh sách provider allowlist cho môi trường test (`DR-04`).
- **Phạm vi:** CRUD Project (tạo từ template/import config), Target & Target Version (REST + Langflow adapters qua HTTPX async, capability flags, test vs production confirmation), Shared Provider Profiles (`FIN01`), màn hình nhập API key che dấu + health check (`FIN02`, `FIN03`, `SUP-R5-JUDGE`), secret encryption/masking (`SEC03`, `RES05`), SSRF & redirect policy (`SEC06`), audit log (`SEC08`).
- **Exit Gate:** Cấu hình được FoodGo target và 1 target JSON AI độc lập (`FIN09`); health check hoạt động và không lộ plaintext key qua network response/storage/log; unit + integration tests pass.

### Phase 3 — Datasets, Rules & Suites
- **Tiền điều kiện:** Phase 2 pass.
- **Phạm vi:** Mô hình Testcase 1/n turn (text/JSON), Expected (`DT10`), Test User/Persona (`DT09`), Fixtures (`DT08`), Variables/Placeholders + preview resolved (`DT07`), Rule & Document version tối thiểu (`DT11`, `RES02`), Suites (`DT13`), Exact duplicate detection (`DT14`), vòng đời `Draft → Ready → Archived` (`DT12`), immutable dataset versions (`DT06`), Data Grid UI (`UX09`, `UX10`), Excel/CSV/JSON/JSONL import/export với preview & validate toàn bộ trước khi xác nhận (`DT03–DT05`).
- **Exit Gate:** Import/export thành công bộ dataset mẫu (bao gồm multi-turn & rule refs), publish tạo version bất biến, sửa draft không ảnh hưởng version đã publish.

### Phase 4.0 — QA/QC Format & Integration Preparation (Đang triển khai — `VIEVALS-P04.0`)
- **Tiền điều kiện:** Phase 3 independent audit GO (local-first MVP) tích hợp trên `dev` (`cce0257`); Roadmap v1.2 đã duyệt.
- **Phạm vi:** Multi-sheet Excel importer (chọn sheet theo tên, chọn header row, giữ nguyên provenance filename/sheet/row/column), versioned reusable Import Profiles (`DT03`, `DT04`), template 6 cột cấu hình được (không hardcode nghiệp vụ vào Core), kiểm soát xung đột alias (`custom_precond`/`custom_preconds`), No-code Metadata Schema Profiles (nested/array/null, round-trip JSON, thứ tự ưu tiên `test-case > dataset > target`), Precondition Builder & biên dịch ranh giới hội thoại theo thứ tự dòng (cấu hình marker như `$RESET`, continuation không có marker, phân giải `_USER_METADATA_*` từ `PRECONDITIONS`, chặn publish khi thiếu initial boundary policy hoặc có ref chưa nhận diện), many-to-many Traceability mapping (`DT11`), Target Payload Dry-Preview (**0 network calls**), lossless draft + immutable publish snapshot (`DT06`), 2 bộ mock synthetic độc lập (FoodGo-style + IT Helpdesk JSON target — `DR-06` proposed default), tài liệu hợp đồng mở rộng cho P4.2 (`TC01–TC14`) và P7 (13-column output).
- **Exit Gate:** Pass `P40-AC01–P40-AC33` (Core/API/PG16/Vitest/Playwright No-code E2E upload→publish, import+preview 100 & 1.000 synthetic cases, full regression, `$0` / 0 live calls), báo cáo sẵn sàng cho independent audit.

### Phase 4.1 — Execution Engine & Background Workers
- **Tiền điều kiện:** Phase 4.0 pass independent audit.
- **Phạm vi:** Execution queue & worker (`AR10–AR13`), chạy song song giữa các hội thoại và tuần tự trong hội thoại (`EX01`), session isolation & reset thực tế (`EX02`), repeats (`EX03`), retry có giới hạn & side-effect safety (`EX04`, `EX05`, `RES07`), `BLOCKED` propagation (`EX06`, `EX07`), pause/resume/cancel & durable outbox/lease fencing (`EX08`, `AR13`, `L02`), budget preflight/reserve/unknown cost handling (`EX09`, `EX10`, `FIN07`, `FIN08`, `RES06`), run snapshot bất biến (`EX11`), SSE realtime progress + durable replay/poll (`AR15`, `UX13`, `L03`), rerun subsets (`EX14`), offline response import (`EX15`), raw response collection (`EX13`).
- **Exit Gate:** Pass mock stress test **100 case** và **1.000 case** (`FIN12`), pass worker crash/recovery & session isolation tests (`FIN13`), không mất committed result.

### Phase 4.2 — Trace Collector & Extraction Runtime (`TC01–TC14`)
- **Tiền điều kiện:** Phase 4.1 pass.
- **Phạm vi:** Trace connector tách biệt khỏi target adapter (mocked Langfuse trước, không phụ thuộc cứng Langfuse trong Core), correlation theo `trace_id`/`session_id`/`turn`, no-code trace extraction (`prompt_chars`, `card_items`, `turn_facts`, `flow`, `last_turn_tools`, trường cấu hình tùy ý), raw + normalized evidence/provenance/status (`AR21`, `EX13`), bounded polling/retry/refetch không replay target, phân biệt rõ missing evidence (tuyệt đối không ghi đè expected bằng observed), offline trace import, immutable evidence, secret/redaction/access controls (`SEC05`).
- **Exit Gate:** Pass mocked trace API integration, correlation/polling/redaction tests, malformed raw payload preservation, `$0` / 0 live calls.

### Phase 5 — Hybrid Evaluation & Optional LLM-as-a-Judge
- **Tiền điều kiện:** Phase 4 pass; duyệt ngân sách live smoke test (`FIN14`) nếu test Judge live.
- **Phạm vi:** Evaluation queue tách riêng (`AR12`), plugin interface (`EV02`), deterministic evaluators chạy trước (`EV08`), LLM-as-a-Judge tùy chọn mặc định tắt (`FIN05`, `RES03`), preflight kiểm tra Judge key/model/budget (`FIN03`, `FIN04`), xử lý `NOT_EVALUATED` khi Judge tắt có required semantic (`FIN06`), structured JSON schema validation + retry + `EVALUATION_ERROR` (`EV10`, `EV11`), judge prompt injection defense & test suite (`EV12`), multi-provider & same-model disclosure (`EV13`), majority vote (`EV14`), re-evaluation trên response cũ không ghi đè lịch sử (`RES11`), capability-based metrics cho Chatbot/Agent/RAG/Workflow (`MET01–MET06`).
- **Exit Gate:** Chạy hoàn chỉnh deterministic-only run và Judge-enabled run (offline/mock trước, live smoke sau khi duyệt ngân sách); pass bộ test judge injection và các case `N/A`/`NOT_EVALUATED`/`EVALUATION_ERROR`.

### Phase 6 — Blind Human Review & Judge Calibration *(Completed & Merged into `dev` at `9f2e772`)*
- **Tiền điều kiện:** Phase 5 pass.
- **Phạm vi:** Review queue với chế độ Blind Review (`UX15`, `HV01`), lưu riêng human verdict/reason/history không ghi đè AI verdict gốc (`HV02`, `RES11`), chọn mẫu random + stratified theo nghiệp vụ và tách riêng mẫu ưu tiên critical/FAIL (`HV03`), tính toán Agreement, confusion matrix, false pass/false fail kèm mẫu số (`HV04`), quản lý tách biệt calibration set và held-out set (`HV05`). **Giữ nguyên Phase 6 OJT Gate & Agreement metrics trong Roadmap v2.0.**
- **Exit Gate:** Hoàn tất kiểm chứng blind review, UAT remediation (`P6.2`, `P6.3`), và baseline stabilization (`P7.1` tại `84bd8dd`, merged `dev` `9f2e772`).

### Phase 7 — Reporting, Custom Excel Export & OJT MVP Delivery *(Roadmap v2.0 — OJT-First)*
- **Supersession (`ADD-P72-ROADMAP-V20`):** Hoãn Project Quality/Release Gate (`L05`, `MET11`, `DR-06` threshold) và Regression Diff / Run Comparison (`UX17`, `MET12`) sang Post-MVP Backlog; bỏ bắt buộc xây IT Helpdesk và demo 2 target (`FIN09`/`DR-06` revised cho MVP — demo trên FoodGo hoặc target hiện có). Giữ nguyên Phase 6 OJT Gate/metrics và gói bàn giao `FIN24`.
- **P7.1 — Baseline Stabilization & P0–6 Audit (Completed):** Commit/push baseline, audit P0–6, sửa SSRF `LiveTraceConnector` (`F-01`) & Ruff (`F-02`), 178/178 Pytest & 52/52 Vitest, merge vào `dev` (`9f2e772`).
- **P7.2 — Roadmap v2.0 & Reporting / Custom Export Design (Current):** Chuẩn hóa Roadmap v2.0, tạo nhánh `feature/phase-7-reporting-export`, hoàn tất thiết kế Reporting Dashboard, Custom Report Template Engine + Excel `.xlsx` Export (preset 13 cột mentor, không hardcode core), API/ERD/schema proposal, UI wireframes tiếng Việt và kế hoạch 13 AC cho P7.3–7.4. Dừng ở design review.
- **P7.3 — Reporting Dashboard & Custom Report Template / Excel Export Implementation:** Triển khai backend + frontend + migration (chỉ sau khi duyệt P7.2), xác minh 13 AC (gồm 0 gọi target/Judge khi report/export, quy mô 100–1.000 dòng, Unicode/JSON/formula injection prevention).
- **P7.4 — OJT MVP Delivery (`FIN24`):** Hoàn thiện README, hướng dẫn cài đặt & sử dụng, dataset mẫu, báo cáo quality/calibration, tài liệu Limitations trung thực và demo E2E trên FoodGo hoặc target hiện có.
- **Exit Gate (MVP Gate):** Đáp ứng đủ 13 AC P7.3–7.4 và gói `FIN24`; người dùng phê duyệt hoàn thành MVP OJT.

### Phase 8 — Intelligent QC Automation *(Post-MVP Backlog — Non-Binding)*
- **Phạm vi:** Regression Diff / Run Comparison (`UX17`, `MET12`), Project Quality/Release Gate (`L05`, `MET11`), Document management đầy đủ (`UX18`), Playground chat & lưu turn thành testcase (`UX07`, `UX08`), AI đề xuất testcase (`P07`), AI near-duplicate detection (`DT14`), Bug tracker cơ bản (`UX16`). Chỉ triển khai theo nhu cầu thực tế sau OJT.

### Phase 9 — Integration & Operational Scaling *(Post-MVP Backlog — Non-Binding)*
- **Phạm vi:** CI/CD tự động (`DEV06`, `DEV07`, `RES08`), Multi-user RBAC đầy đủ (`SEC02`, `P04`), triển khai server nội bộ có security review (`P06`, `RES04`), Streaming & Browser/Custom adapters (`P08`, `FIN11`), multimodal inputs (`DT02`), S3-compatible artifact storage (`AR20`), OpenTelemetry export đầy đủ (`AR21`, `AR22`), DeepEval/Ragas plugin sau đánh giá license (`AR19`). Chỉ triển khai theo nhu cầu thực tế sau OJT.

### Onboarding Workstream Linh Hoạt — Dự Án Công Ty (`FIN25`, `R10`, `ADD-R10`)
- Có thể kích hoạt sớm (ví dụ tuần 2–3) ngay khi có đủ quyền truy cập, tài liệu kỹ thuật, data policy và adapter phù hợp (REST/Langflow), không bắt buộc chờ tới Phase 9. Không tự mở scope hoặc tiếp cận dữ liệu công ty khi chưa được phê duyệt.
