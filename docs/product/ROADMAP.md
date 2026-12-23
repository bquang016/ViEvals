# ViEvals — Product & Delivery Roadmap (Phase 0–9)

> **Phiên bản:** 1.1 (Cập nhật trạng thái thực thi sau Phase 3 Closeout — giữ nguyên baseline Phase 0)  
> **Tham chiếu quyết định:** `P12`, `P15`, `FIN09–FIN25`, `RES01–RES10`, `GUX01–GUX08`.  
> **Trạng thái tiến độ trên `dev` (2026-12-23):**
> - **P0 / P0.1:** Accepted.
> - **P1 / P1 Remediation:** Accepted & tích hợp trên `dev` (`L06` Verified subject to regression).
> - **P2 & P2.1 UI Kit:** **P2 Conditionally Accepted** (single-user local MVP, chưa production-ready; technical debt OCC bắt buộc xử lý trước multi-user/live cloud tại `update_provider`/`rotate_provider_key_encryption`) & **P2.1 Accepted**, tích hợp trên `dev` (`2ddefac` → `8ed8b2e`).
> - **P3 (3.0 / 3.1 / 3.2 / 3.2.1 / 3.2.1-HOTFIX):** **Independent Audit GO (local-first MVP)** tại audited feature HEAD `5384355` (`H01–H03 PASS`, `IA321-01/02 resolved`; giữ `P31-AC01–P31-AC20`, `GUX01–GUX08`), đã tích hợp vào `dev` (`e0d5a8c`, chờ independent verification bởi ChatGPT; **chưa production-ready**; `$0` / 0 live cloud calls; `L01–L05`/`DR-04`/`DR-06` giữ Pending).
> - **P4 (Execution Engine & Workers):** Bước tiếp theo (chỉ bắt đầu lập kế hoạch sau khi ChatGPT hoàn tất independent verification gói tích hợp Phase 3).
> **Lưu ý:** Lộ trình dưới đây định nghĩa thứ tự phụ thuộc kỹ thuật và mốc nghiệm thu; khung thời gian cụ thể tuân theo lịch trình OJT/mentor thực tế và không tự động chuyển phase khi chưa có phê duyệt của người dùng (`FIN22`).

---

## 1. Phân Kỳ MVP Gate (OJT) vs Post-MVP Backlog

| Mốc | Phạm vi | Tiêu chí đạt mốc |
| :--- | :--- | :--- |
| **Phase 0 (Hiện tại)** | Product Planning & Architecture Docs | Đạt `AC01–AC11`, đủ 161 quyết định, ADR & Decision Requests rõ ràng, chưa code ứng dụng (`FIN17`). |
| **MVP Gate (Phase 1–7)** | Core Platform phục vụ OJT: Foundation, Project/Target/Provider, Datasets/Rules/Suites, Execution Engine, Hybrid Evaluation + Optional Judge, Blind Review/Calibration, Reports/Comparison/Excel (`FIN10`). | 1. Hoạt động trên **FoodGo** (deterministic + optional Judge) + **1 target JSON AI độc lập** (`FIN09`).<br>2. Pass mock stress test **100 & 1.000 case**, không mất committed result (`FIN12–13`).<br>3. Đạt ngưỡng OJT **Agreement >= 80%** trên ~20 case blind review độc lập kèm báo cáo false pass & giới hạn mẫu (`HV06`, `RES10`).<br>4. Bàn giao đủ gói `FIN24`. |
| **Post-MVP (Phase 8–9)** | AI Test Generation, Full Document Management, Playground-to-Testcase, Bug Tracker, CI/CD, Multi-user RBAC, Server nội bộ, Streaming/Browser/Custom Adapters, Multimodal, OpenTelemetry (`FIN11`, `RES02`). | Triển khai theo nhu cầu thực tế sau OJT, từng phase có Intent Contract và duyệt scope riêng (`FIN15`). |

---

## 2. Lộ Trình Chi Tiết & Phụ Thuộc

| Phase | Tên Phase | Phụ thuộc | Deliverable chính | Kiểm thử & Chất lượng |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | Discovery, Planning & Architecture | — | 17+ tài liệu đặc tả, ERD, API Contract, ADR Queue & Tech mở, Decision Register 161 IDs. | Review consistency, trace 161 IDs, không lộ secret (`not_run` cho pytest/build). |
| **P1** | Foundation & Monorepo | P0 + Chốt `DR-02`, `DR-03` | Monorepo (`frontend/`, `backend/`, `worker/`, `docs/`, `infrastructure/`), Docker Compose (PG+Redis), `uv`/`pnpm`, Python core độc lập, FastAPI `/api/v1`, Local Auth, Storage abstraction, OpenAPI TS gen. Chốt UI/Mobbin (`DR-05`) trước khi code UI. | Manual quality gate (`DEV04`, `DEV05`, `DEV07`): Ruff, pytest, TS check, migration smoke. |
| **P2** | Project, Target & Provider | P1 + Chốt `DR-04` | CRUD Project/Target/Version, REST & Langflow adapters (HTTPX async), capability flags, Shared Provider Profiles, masked API key + health check + fee warning, SSRF/redirect guard, audit log. | Unit + integration test với mock HTTP server & secret encryption test. |
| **P3** | Datasets, Rules & Suites | P2 | Testcase 1/n turn, Expected, Personas, Fixtures, Variables + preview, Document/Rule version tối thiểu, Suites, Exact duplicate, Draft→Ready→Archived, Immutable DatasetVersion, Data Grid UI, Excel/CSV/JSON/JSONL import/export có preview & validate. | Unit + integration test import/export, immutability, Playwright luồng chính. |
| **P4** | Execution Engine & Workers | P3 + Chốt `DR-06` (target JSON) | Execution queue/worker, song song giữa case / tuần tự trong case, session isolation, repeats, retry & side-effect safety, `BLOCKED`, pause/resume/cancel, lease/stale recovery, budget & `Unknown` cost, run snapshot, SSE reconnect, rerun, offline import. | **Mock stress test 100 & 1.000 case (`FIN12`)**, worker crash/recovery & session isolation tests (`FIN13`). |
| **P5** | Hybrid Evaluation & Optional Judge | P4 + Duyệt live budget (`FIN14`) | Evaluation queue, plugin interface, deterministic-first, Optional Judge (mặc định tắt), preflight key/model check, `NOT_EVALUATED` handling, JSON schema validation, retry/`EVALUATION_ERROR`, injection defense, multi-provider + same-model disclosure, majority vote, re-evaluation. | Offline/mock eval tests, bộ test Judge prompt injection (`EV12`), live smoke test trong ngân sách duyệt riêng (`FIN14`). |
| **P6** | Blind Review & Judge Calibration | P5 | Blind Review Queue (ẩn AI tới khi submit), immutable human review history, random + stratified sampling tách mẫu critical/FAIL, Agreement / Confusion Matrix / False Pass-Fail metrics, tách Calibration vs Held-out. | Thực thi blind review ~20 case độc lập; xác minh ngưỡng OJT `>= 80%` và báo cáo giới hạn mẫu (`HV06`, `RES10`). |
| **P7** | Reports, Regression & OJT Delivery | P6 | Báo cáo case/turn (AI vs QC-final), Latency/Error/Stability metrics, Project Quality Gate, So sánh 2 run + cảnh báo không tương đương, xuất Excel/JSON, chứng minh reuse FoodGo + JSON AI target, đóng gói bàn giao `FIN24`. | End-to-end verification toàn bộ MVP gate; không hardcode kết quả benchmark. |
| **P8** | Intelligent Test Gen, Docs & CI | P7 (Post-MVP) | Document management đầy đủ (`UX18`), Playground chat + lưu turn thành case (`UX07–08`), AI test suggestion (`P07`), AI near-duplicate (`DT14`), Bug tracker cơ bản (`UX16`), CI/CD tự động (`DEV06–07`, `RES08`). | Automated CI pipeline + integration tests. |
| **P9** | Enterprise Hardening & Extensions | P8 (Post-MVP) | Multi-user RBAC đầy đủ (`SEC02`), triển khai server nội bộ có security review (`P06`, `RES04`), Streaming/Browser/Custom adapters (`P08`), multimodal (`DT02`), S3 storage (`AR20`), OpenTelemetry (`AR21–22`), DeepEval/Ragas plugin (`AR19`). | Security review, load/soak tests, license audit trước khi thêm plugin ngoài. |

---

## 2.1. Workstream Linh Hoạt: Onboarding Dự Án Công Ty Thực Tế (`FIN25`, `R10`, `ADD-R10`)

- **Không bắt buộc chờ tới Phase 9:** Khi dự án AI nội bộ của công ty (ví dụ vào tuần 2–3 của kỳ OJT) sẵn sàng về **quyền truy cập, tài liệu kỹ thuật, data policy** và phù hợp với adapter hiện có (REST/Langflow), việc tích hợp được kích hoạt như một **Onboarding Workstream song song** sau khi có đủ nền tảng Project/Target/Execution (Phase 2–4).
- **Ràng buộc bắt buộc (`FIN25`):** Tuyệt đối không tự ý mở rộng scope, không tiếp cận dữ liệu/secret công ty khi chưa có phê duyệt tường minh; mọi adapter đặc thù ngoài REST/Langflow chỉ lập Intent Contract riêng sau khi có tài liệu thực tế.

---

## 3. Gói Bàn Giao OJT Cuối Phase 7 (`FIN24`)

1. **Source code** trên private repository (`P14`) tổ chức theo monorepo chuẩn (`AR02`).
2. **README & Hướng dẫn sử dụng** (cài đặt Docker Compose + native dev, cấu hình target/provider, chạy offline/live, blind review).
3. **Dataset mẫu** (bao gồm 1-turn, multi-turn, rule references, và bộ test cho FoodGo + target JSON AI độc lập).
4. **Báo cáo Quality & Calibration** (kết quả mock 100/1.000 case, kết quả live smoke theo ngân sách duyệt, Agreement/Confusion Matrix/False Pass trên ~20 case blind review kèm mẫu số và giới hạn cỡ mẫu).
5. **Demo end-to-end** minh họa khả năng tái sử dụng giữa FoodGo và target JSON AI độc lập.
6. **Tài liệu Hạn chế (Limitations)** nêu rõ những gì chưa có ở MVP (chưa có streaming/browser adapter, chưa có multi-user RBAC đầy đủ, chi phí `Unknown` không có hard cap, cỡ mẫu calibration OJT còn nhỏ).
