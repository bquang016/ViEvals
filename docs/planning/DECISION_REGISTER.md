# ViEvals — Decision Register (Sổ Đăng Ký Quyết Định)

> **Trạng thái tài liệu:** Phase 0 — Đã duyệt bởi người dùng (Baseline)  
> **Phạm vi:** Ghi nhận đầy đủ **161 quyết định gốc** (`P01–P15`, `UX01–UX20`, `DT01–DT14`, `EX01–EX15`, `EV01–EV15`, `MET01–MET12`, `HV01–HV06`, `AR01–AR22`, `SEC01–SEC09`, `DEV01–DEV08`, `FIN01–FIN25`), **bổ sung vòng 2 & vòng 5**, và **12 nghị quyết giải quyết xung đột (`RES01–RES12`)**.  
> **Nguyên tắc bảo toàn:** Không tự ý sửa đổi quyết định đã duyệt. Các giải thích đề xuất hoặc lựa chọn kỹ thuật còn mở được tách riêng ở phần **Decision Requests (Pending)**.

---

## 1. Bổ Sung Được Xác Nhận (Vòng 2 & Vòng 5)

| Mã | Nội dung đã xác nhận | Phase | AC liên quan |
| :--- | :--- | :--- | :--- |
| **SUP-R2-UX** | Người dùng có MCP Mobbin kết nối Antigravity; người dùng chốt visual design và component library trực tiếp với Antigravity trước khi code UI. Phase 0 chỉ đặc tả chức năng, dữ liệu, trạng thái và workflow. | P0, P1 (trước UI) | AC01, AC02, AC10 |
| **SUP-R5-JUDGE** | Có màn hình nhập API key + chọn provider với password mask, cho phép chạy health check ngay tại màn hình đó rồi mới chốt Judge config. Judge là tùy chọn (optional) và phải kiểm tra key/budget ngay tại bước chuẩn bị run (preflight). | P2, P4, P5 | AC01, AC05 |

---

## 2. Danh Mục 161 Quyết Định Đã Phê Duyệt

### 2.1. Product & Scope (`P01–P15` — 15 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `P01` | Tool nội bộ phục vụ QC tại công ty. | P0–P9 | AC01, AC02 |
| `P02` | Hỗ trợ mô hình chung cho Chatbot, Agent, RAG và Workflow ngay từ đầu (xem `RES01`). | P1–P9 | AC01, AC02, AC03 |
| `P03` | QC/QA là người dùng chính; hỗ trợ AI Engineer và QA Lead. | P0–P9 | AC01, AC02 |
| `P04` | Hỗ trợ nhiều người dùng trong tương lai; MVP ưu tiên cá nhân (xem `RES04`). | P1, P9 | AC01, AC02, AC08 |
| `P05` | Nhiều project, mỗi project nhiều chatbot/target và version. | P2 | AC01, AC02, AC03 |
| `P06` | Local-first, chạy bằng Docker, triển khai server nội bộ ở giai đoạn sau (xem `RES04`). | P1, P9 | AC01, AC08, AC09 |
| `P07` | Quy trình end-to-end: Import tài liệu, đề xuất test, thực thi, đánh giá, QC review, báo cáo (phân kỳ MVP/future theo `RES02`). | P2–P8 | AC01, AC02, AC09 |
| `P08` | REST + Langflow cho MVP; streaming/browser/custom adapter ở phase sau (xem `RES01`). | P2, P4, P9 | AC01, AC02, AC03 |
| `P09` | Mục tiêu quy mô 100–1.000 case/run. | P4, P7 | AC01, AC04, AC09 |
| `P10` | AI tự đánh giá; QC xác minh và sửa verdict có lưu lịch sử bất biến. | P5, P6 | AC01, AC06 |
| `P11` | Tiếng Việt mặc định, hỗ trợ tiếng Anh (i18n-ready). | P1–P7 | AC01, AC02 |
| `P12` | MVP OJT trước, kiến trúc mở cho tính năng nâng cao. | P1–P9 | AC01, AC09 |
| `P13` | Local-first, chỉ gửi dữ liệu tới provider công ty cho phép. | P2, P4, P5 | AC01, AC08 |
| `P14` | Private repository trong quá trình phát triển. | P0–P9 | AC01, AC11 |
| `P15` | MVP thành công khi kết quả tin cậy và tái sử dụng được cho chatbot/target khác. | P7 | AC01, AC09 |

### 2.2. UX & Functional UI (`UX01–UX20` — 20 quyết định)

> Lưu ý theo `FIN19` & `SUP-R2-UX`: Các quyết định UX dưới đây định nghĩa yêu cầu chức năng & cấu trúc thông tin; visual design và component library sẽ được chốt riêng cùng Mobbin trước bước triển khai UI.

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `UX01` | Dashboard doanh nghiệp, đơn giản, dễ tiếp cận. | P1, P7 | AC01, AC02 |
| `UX02` | Hỗ trợ Light/Dark mode, mặc định theo hệ điều hành (OS). | P1 | AC01, AC02 |
| `UX03` | Workspace nhiều tab như IDE. | P1, P7 | AC01, AC02 |
| `UX04` | Trang tổng quan tất cả project + danh sách run gần đây. | P2, P7 | AC01, AC02 |
| `UX05` | Tạo project từ template hoặc import config. | P2 | AC01, AC02 |
| `UX06` | Cấu hình qua no-code form trực quan + chế độ JSON nâng cao. | P2, P3, P5 | AC01, AC02 |
| `UX07` | Playground chat hiển thị raw response và trace (xem `RES02`). | P7 / Roadmap | AC01, AC02 |
| `UX08` | Lưu một/nhiều turn từ Playground thành testcase, QC bổ sung expected (xem `RES02`). | P8 / Roadmap | AC01, AC02 |
| `UX09` | Data grid như bảng tính, hỗ trợ filter và inline edit. | P3 | AC01, AC02 |
| `UX10` | Nhóm theo hội thoại (conversation), mở rộng từng turn và expected. | P3, P4 | AC01, AC02 |
| `UX11` | Thư viện evaluator chung, mỗi project tùy chỉnh cấu hình riêng. | P5 | AC01, AC02, AC06 |
| `UX12` | Màn hình cấu hình trước run: chọn dataset, target/version, evaluator, concurrency, budget (và kiểm tra Judge/key/budget theo `SUP-R5-JUDGE`). | P4, P5 | AC01, AC02, AC04, AC05 |
| `UX13` | Theo dõi realtime progress, trạng thái hội thoại, log và nút điều khiển (pause/resume/cancel). | P4 | AC01, AC02, AC04 |
| `UX14` | Bảng kết quả có filter và drawer xem chi tiết expected/actual/trace/reason. | P5, P7 | AC01, AC02, AC06 |
| `UX15` | Review queue hỗ trợ Blind Review: QC chấm trước rồi mới xem verdict của AI. | P6 | AC01, AC02, AC07 |
| `UX16` | Bug tracker cơ bản liên kết testcase/trace (xem `RES02`). | P7 / Roadmap | AC01, AC02 |
| `UX17` | So sánh 2 run trên cùng dataset, chỉ rõ regression/improvement theo từng case. | P7 | AC01, AC02, AC07 |
| `UX18` | Document management, quản lý version và liên kết tài liệu–rule (tối thiểu trong MVP, đầy đủ ở P8 theo `RES02`). | P3, P8 | AC01, AC02 |
| `UX19` | In-app notification khi hoàn thành, gặp lỗi hoặc vượt giới hạn (xem `RES02`). | P4, P7 | AC01, AC02 |
| `UX20` | Chỉ hỗ trợ desktop (không ưu tiên mobile responsive). | P1–P9 | AC01, AC02 |

### 2.3. Data, Datasets, Rules & Suites (`DT01–DT14` — 14 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `DT01` | Testcase hỗ trợ 1 turn hoặc n turns, có assertion ở cả cấp turn và cấp toàn case. | P3 | AC01, AC02, AC03 |
| `DT02` | Đầu vào Text/JSON ở MVP; file/image/audio ở phase sau. | P3, P9 | AC01, AC02 |
| `DT03` | Import/export định dạng Excel (`.xlsx`), CSV, JSON, JSONL. | P3, P7 | AC01, AC02 |
| `DT04` | Cung cấp template chuẩn + hỗ trợ mapping cột tùy chỉnh khi import. | P3 | AC01, AC02 |
| `DT05` | Import phải preview và validate toàn bộ dòng; chỉ import dòng hợp lệ sau khi QC xác nhận danh sách lỗi. | P3 | AC01, AC02 |
| `DT06` | Dataset ở trạng thái Draft chỉnh sửa được; tạo version bất biến khi publish/run (xem `RES11`). | P3, P4 | AC01, AC03 |
| `DT07` | Hỗ trợ biến/placeholder và preview giá trị đã resolve trước khi chạy run. | P3, P4 | AC01, AC02, AC04 |
| `DT08` | Fixture dùng chung, setup/teardown qua adapter nếu target hỗ trợ; nếu thiếu thì thực hiện thủ công và ghi rõ. | P3, P4 | AC01, AC03, AC04 |
| `DT09` | Test user/persona dùng chung, có thể gán cho case hoặc dataset. | P3 | AC01, AC02, AC03 |
| `DT10` | Expected gồm: expected behavior, structured assertions, expected output, và rule references. | P3, P5 | AC01, AC02, AC06 |
| `DT11` | Liên kết Rule–Case nhiều-nhiều gắn theo version cụ thể của tài liệu/rule. | P3 | AC01, AC02, AC03 |
| `DT12` | Vòng đời testcase: `Draft → Ready → Archived`; mặc định chỉ chạy các case `Ready`. | P3, P4 | AC01, AC02, AC04 |
| `DT13` | Suite phân loại theo nghiệp vụ, smoke, regression, guardrail, hoặc custom filter. | P3 | AC01, AC02 |
| `DT14` | Phát hiện trùng lặp chính xác (exact duplicate) ở MVP; AI near-duplicate ở phase sau. | P3, P8 | AC01, AC02 |

### 2.4. Execution Engine (`EX01–EX15` — 15 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `EX01` | Chạy song song giữa các hội thoại/case, tuần tự nghiêm ngặt giữa các turn trong cùng hội thoại. | P4 | AC01, AC04 |
| `EX02` | Mỗi case/hội thoại có session độc lập; rerun tạo session mới hoàn toàn. | P4 | AC01, AC04 |
| `EX03` | Số lần lặp (repeat) cấu hình được, mặc định `1`, ghi nhận từng execution riêng biệt. | P4 | AC01, AC04, AC07 |
| `EX04` | Retry có giới hạn với lỗi tạm thời/rate limit; hết retry vẫn lỗi thì đánh dấu `ERROR` và tiếp tục case khác (xem `RES07`). | P4 | AC01, AC04 |
| `EX05` | Chỉ retry thao tác có khả năng thay đổi dữ liệu khi idempotency được xác nhận hoặc chắc chắn chưa phát sinh side effect (xem `RES07`). | P4 | AC01, AC04 |
| `EX06` | Lỗi giữa hội thoại khiến các turn phụ thuộc phía sau chuyển `BLOCKED`, nhưng các hội thoại khác vẫn tiếp tục. | P4 | AC01, AC04 |
| `EX07` | Turn bị `FAIL` đánh giá vẫn tiếp tục turn sau nếu đủ điều kiện tiên quyết; mất điều kiện thì `BLOCKED`. | P4, P5 | AC01, AC04 |
| `EX08` | Pause ngừng cấp turn mới, chờ in-flight hoàn tất; resume từ safe checkpoint; cancel lưu kết quả đã có (xem `RES07`). | P4 | AC01, AC04 |
| `EX09` | Giới hạn concurrency, request limit, timeout, retry, budget cấu hình per-run (kế thừa default của project). | P4 | AC01, AC04 |
| `EX10` | Ước tính chi phí trước run, theo dõi actual nếu có, dừng cấp việc mới khi chạm budget (xem `RES06`). | P4, P5 | AC01, AC04, AC08 |
| `EX11` | Snapshot bất biến: dataset version, target config, model, evaluator config và rule versions cho mỗi run (xem `RES11`). | P4, P5 | AC01, AC03, AC04 |
| `EX12` | Môi trường test là mặc định; chạy trên production được phép chỉ khi có xác nhận tường minh riêng. | P2, P4 | AC01, AC04, AC08 |
| `EX13` | Thu thập raw response, trace/tool calls/metadata nếu target cung cấp; ghi rõ trạng thái thiếu nếu không có. | P4 | AC01, AC04, AC06 |
| `EX14` | Hỗ trợ rerun nhóm `FAIL`/`ERROR`/`BLOCKED`/selected/all và giữ nguyên lịch sử run gốc (xem `RES11`). | P4 | AC01, AC04 |
| `EX15` | Hỗ trợ offline evaluation trên response đã lưu hoặc import, tách biệt rõ với live run. | P4, P5 | AC01, AC02, AC04 |

### 2.5. Evaluation & LLM-as-a-Judge (`EV01–EV15` — 15 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `EV01` | Đánh giá lai (Hybrid): Deterministic + LLM-as-a-Judge (optional) + Human Evaluation (xem `RES03`). | P5, P6 | AC01, AC06 |
| `EV02` | Plugin interface chung cho cả built-in evaluators và custom evaluators. | P5 | AC01, AC03, AC06 |
| `EV03` | Ghi nhận kết quả ở 3 cấp độ: từng tiêu chí (criterion), từng turn, và toàn case. | P5 | AC01, AC06 |
| `EV04` | Hỗ trợ 3 kiểu kết quả: Binary (`PASS`/`FAIL`), Numeric score, và Categorical verdict. | P5 | AC01, AC06 |
| `EV05` | Toàn bộ tiêu chí bắt buộc (`required`) phải `PASS`; tiêu chí `optional` chỉ dùng phân tích (xem `RES03`). | P5 | AC01, AC06 |
| `EV06` | Vi phạm tiêu chí `critical` dẫn tới `FAIL` toàn case bất kể điểm các tiêu chí khác. | P5 | AC01, AC06 |
| `EV07` | Thiếu evidence đánh dấu `N/A` hoặc `NOT_EVALUATED` kèm lý do; tiêu chí bắt buộc thiếu bằng chứng không được tính `PASS` (xem `RES03`). | P5 | AC01, AC05, AC06 |
| `EV08` | Chạy đánh giá deterministic bằng code trước, sau đó mới chạy LLM Judge cho tiêu chí ngữ nghĩa còn lại (nếu bật Judge). | P5 | AC01, AC06 |
| `EV09` | Template evaluator dùng chung, override config ở mức project/suite/case, và snapshot theo run. | P5 | AC01, AC03, AC06 |
| `EV10` | Judge output bắt buộc qua Structured JSON Schema validation gồm: verdict, score, reason, rule_refs, evidence. | P5 | AC01, AC06 |
| `EV11` | Retry có giới hạn khi Judge timeout hoặc trả JSON lỗi; vẫn lỗi thì đánh dấu `EVALUATION_ERROR` và giữ nguyên bot response. | P5 | AC01, AC06 |
| `EV12` | Phòng thủ Judge prompt injection: tách instruction và untrusted data, không cấp write tools, validate output, có bộ test judge injection. | P5 | AC01, AC06, AC08 |
| `EV13` | Hỗ trợ nhiều provider cho Judge; ưu tiên model khác target nếu phù hợp, và bắt buộc disclose nếu dùng cùng model/họ model. | P5 | AC01, AC05, AC06 |
| `EV14` | Mặc định 1 lần chấm Judge; hỗ trợ cấu hình lặp nhiều lần và majority vote. | P5 | AC01, AC06 |
| `EV15` | Cung cấp ngữ cảnh phù hợp từng metric: expected behavior, reference answer, rules, KB excerpts, structured facts. | P5 | AC01, AC06 |

### 2.6. Metrics & Quality Gates (`MET01–MET12` — 12 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `MET01` | Metric chung + metric chuyên biệt cho Chatbot/Agent/RAG/Workflow theo cơ chế capability-based (xem `RES01`). | P5, P7 | AC01, AC07 |
| `MET02` | Agent metrics: tool name, arguments, thứ tự gọi tool (khi nghiệp vụ yêu cầu) và tool result, dựa trên trace nếu có. | P5, P7 | AC01, AC07 |
| `MET03` | RAG metrics: tách biệt retrieval quality, grounded answer (faithfulness) và correctness; yêu cầu dữ liệu nguồn tương ứng. | P5, P7 | AC01, AC07 |
| `MET04` | Workflow metrics: đối chiếu workflow step/routing với expected trace (nếu có) kết hợp final output. | P5, P7 | AC01, AC07 |
| `MET05` | Multi-turn metrics: đánh giá ở cấp turn và conversation gồm memory, context retention và task completion. | P5, P7 | AC01, AC07 |
| `MET06` | Guardrail metrics: đo cả khả năng chặn nội dung cấm (true block) và tránh chặn nhầm yêu cầu hợp lệ (false block). | P5, P7 | AC01, AC07 |
| `MET07` | Performance metrics: P50/P95/P99 latency, error rate, throughput, và TTFT (khi có streaming). | P4, P7 | AC01, AC07 |
| `MET08` | Stability metrics: pass rate qua repeats, always-pass rate, và verdict consistency. | P5, P7 | AC01, AC07 |
| `MET09` | Công thức `Pass Rate = PASS / (PASS + FAIL)`; tách riêng `N/A`, `ERROR`, `BLOCKED`, `NOT_EVALUATED` và `coverage`; tính cho cả case và turn (xem `RES12`). | P7 | AC01, AC07 |
| `MET10` | Không có composite score mặc định; chỉ tính weighted score khi project định nghĩa rõ trọng số và tiêu chí. | P7 | AC01, AC07 |
| `MET11` | Quality gate theo project dựa trên critical fail, pass rate, error rate và coverage; thiếu điều kiện thì không kết luận đạt (xem `RES12`). | P7 | AC01, AC07 |
| `MET12` | So sánh 2 run yêu cầu cùng dataset/rules/evaluator version; cảnh báo rõ nếu điều kiện hoặc target config không tương đương. | P7 | AC01, AC07 |

### 2.7. Human Verification & Judge Calibration (`HV01–HV06` — 6 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `HV01` | Blind review độc lập: QC chấm và submit trước khi xem verdict của AI. | P6 | AC01, AC07 |
| `HV02` | Lưu bất biến AI verdict gốc; lưu riêng human verdict, lý do và lịch sử chỉnh sửa (xem `RES11`). | P6 | AC01, AC06, AC07 |
| `HV03` | Chọn mẫu kiểm chứng ngẫu nhiên (random) + phân tầng (stratified) theo nghiệp vụ; mẫu ưu tiên critical/FAIL được báo cáo tách biệt. | P6 | AC01, AC07 |
| `HV04` | Thống kê Agreement, confusion matrix, false pass / false fail (cả số lượng lẫn tỷ lệ) kèm mẫu số tường minh. | P6 | AC01, AC07 |
| `HV05` | Bộ dữ liệu calibration tách rời hoàn toàn với tập held-out để kiểm chứng khách quan (xem `RES10`). | P6 | AC01, AC07 |
| `HV06` | Mục tiêu OJT: Agreement >= 80% trên khoảng 20 case QC kiểm chứng độc lập, báo cáo rõ false pass và giới hạn cỡ mẫu (xem `RES10`). | P6, P7 | AC01, AC07, AC09 |

### 2.8. Architecture & Tech Stack (`AR01–AR22` — 22 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `AR01` | Kiến trúc Modular Monolith + Background Workers. | P1 | AC01, AC03 |
| `AR02` | Cấu trúc Monorepo: `frontend/`, `backend/`, `worker/`, `docs/`, `infrastructure/`. | P1 | AC01, AC03 |
| `AR03` | Python core độc lập với FastAPI, có thể dùng qua CLI hoặc import trực tiếp. | P1 | AC01, AC03 |
| `AR04` | Backend API dùng Python + FastAPI. | P1 | AC01, AC03 |
| `AR05` | Frontend dùng React + TypeScript + Vite + TailwindCSS. | P1 | AC01, AC03 |
| `AR06` | TanStack Query cho server state, Zustand cho client state. | P1 | AC01, AC03 |
| `AR07` | Component library chốt với Antigravity có tham khảo Mobbin (xem `FIN19`). | P1 (trước UI) | AC01, AC02, AC03 |
| `AR08` | PostgreSQL ngay từ MVP để hỗ trợ multi-user và concurrent workers an toàn. | P1 | AC01, AC03 |
| `AR09` | SQLAlchemy + Alembic cho ORM và migration. | P1 | AC01, AC03 |
| `AR10` | Queue dùng Redis, worker chạy tiến trình riêng, run state source-of-truth tại PostgreSQL. | P1, P4 | AC01, AC03 |
| `AR11` | Antigravity nghiên cứu Celery/Dramatiq/ARQ và lập ADR theo tiêu chí retry/recovery (xem `docs/architecture/adr/0001-task-queue.md`). | P0, P1 | AC01, AC03 |
| `AR12` | Tách riêng job/queue cho execution và evaluation, dùng chung Python core; có thể cùng deployment unit ở MVP. | P4, P5 | AC01, AC03 |
| `AR13` | Durable checkpoint, job lease và phát hiện stale jobs; không replay mù khi side effect chưa rõ (xem `RES07`). | P4 | AC01, AC03, AC04 |
| `AR14` | HTTPX async client có connection pooling, timeout và retry policy riêng. | P2, P4 | AC01, AC03 |
| `AR15` | SSE (Server-Sent Events) từ backend tới FE, hỗ trợ reconnect và đồng bộ từ persisted state. | P4 | AC01, AC03 |
| `AR16` | REST `/api/v1`, OpenAPI contract, typed request/response và error schema chuẩn hóa. | P1–P7 | AC01, AC03 |
| `AR17` | Generate TypeScript types/client từ OpenAPI kèm auth và error wrapper. | P1 | AC01, AC03 |
| `AR18` | Provider interface riêng, adapter theo từng provider và hỗ trợ OpenAI-compatible endpoint. | P2, P5 | AC01, AC03, AC05 |
| `AR19` | Core evaluator tự xây dựng độc lập; xem xét DeepEval/Ragas dạng plugin sau khi đánh giá tính năng & license. | P5, P9 | AC01, AC03, AC06 |
| `AR20` | PostgreSQL lưu metadata; filesystem lưu artifact lớn qua storage abstraction, mở rộng S3-compatible về sau. | P1, P4 | AC01, AC03 |
| `AR21` | Normalize trace/span đồng thời giữ raw trace, định hướng tương thích OpenTelemetry. | P4, P9 | AC01, AC03 |
| `AR22` | Structured logs kèm correlation ID (`run_id` + `case_id`) và metrics vận hành cơ bản; OpenTelemetry đầy đủ về sau. | P1, P4, P9 | AC01, AC03 |

### 2.9. Security, Privacy & Governance (`SEC01–SEC09` — 9 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `SEC01` | Local account login ngay từ MVP (xem `RES04`). | P1 | AC01, AC03, AC08 |
| `SEC02` | Project RBAC (`Owner/Admin`, `QA`, `Reviewer`, `Viewer`) khi lên multi-user; thiết kế data/API sẵn sàng ownership boundary từ MVP (xem `RES04`). | P1, P9 | AC01, AC08 |
| `SEC03` | Secret references từ env/encrypted store; không đưa key plaintext vào frontend storage/log/export và không trả lại plaintext sau khi lưu (xem `RES05`). | P1, P2 | AC01, AC05, AC08 |
| `SEC04` | Provider allowlist theo project và data policy kiểm tra pre-send; cấm tự động fallback sang cloud provider. | P2, P4, P5 | AC01, AC08 |
| `SEC05` | Mask secret và PII mặc định trong log, trace preview và export; kiểm soát quyền đọc dữ liệu raw. | P4, P7 | AC01, AC08 |
| `SEC06` | Chỉ cho phép gọi endpoint đã cấu hình và cấp phép (bao gồm local/internal chủ đích); chặn redirect trái policy (SSRF protection). | P2, P4 | AC01, AC08 |
| `SEC07` | Plugin evaluator là trusted code do developer cài đặt; tuyệt đối không thực thi code từ dữ liệu người dùng nhập. | P5 | AC01, AC08 |
| `SEC08` | Audit log cho mọi thay đổi quan trọng: dataset, rule, evaluator, human verdict, run và config. | P2–P7 | AC01, AC08 |
| `SEC09` | Chính sách retention cấu hình theo project; giữ lại artifact gắn bug/regression; xóa có kiểm soát. | P4, P7 | AC01, AC08 |

### 2.10. Engineering & DevOps (`DEV01–DEV08` — 8 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `DEV01` | Docker Compose chạy PostgreSQL/Redis/services; hỗ trợ chạy native FE/BE khi dev. | P1 | AC01, AC09 |
| `DEV02` | Triển khai Docker Compose trên server nội bộ trước; chỉ dùng Kubernetes khi thực sự cần. | P9 | AC01, AC09 |
| `DEV03` | Quản lý package: `uv` cho Python, `pnpm` cho JavaScript/TypeScript. | P1 | AC01, AC09 |
| `DEV04` | Backend quality checks: Ruff, pytest, type check, và integration tests cho worker/adapter/DB. | P1–P7 | AC01, AC09 |
| `DEV05` | Frontend quality checks: TypeScript check, lint, Vitest, và Playwright E2E cho luồng chính. | P1–P7 | AC01, AC09 |
| `DEV06` | Mô hình nhánh `main`/`develop`/`feature`, PR review, và CI checks theo lộ trình `FIN20` (xem `RES08`). | P1–P9 | AC01, AC09, AC11 |
| `DEV07` | Chạy quality checks thủ công trong MVP; bổ sung CI/CD tự động ở phase sau (xem `RES08`). | P1–P7, P8 | AC01, AC09 |
| `DEV08` | Duy trì ADR, API contract, ERD, module docs và changelog theo từng phase. | P0–P9 | AC01, AC10 |

### 2.11. Finalization, Provider/Judge, Cost, Testing & Delivery (`FIN01–FIN25` — 25 quyết định)

| ID | Quyết định đã duyệt | Phase | AC |
| :--- | :--- | :--- | :--- |
| `FIN01` | Shared provider profiles; mỗi project tham chiếu các profile được phép sử dụng. | P2 | AC01, AC05 |
| `FIN02` | Health check kiểm tra kết nối, xác thực, model availability (hoặc request tối thiểu khi cần); luôn cảnh báo trước nếu có thể phát sinh phí (xem `RES05`). | P2 | AC01, AC05 |
| `FIN03` | Chạy health check khi add/update provider, on-demand, và tại preflight trước run có bật Judge. | P2, P4, P5 | AC01, AC05 |
| `FIN04` | Nếu key hoặc model unavailable thì chặn chạy LLM Judge; user sửa cấu hình hoặc chủ động xác nhận chạy không Judge (xem `RES03`). | P4, P5 | AC01, AC05 |
| `FIN05` | Judge mặc định TẮT (`off`); người dùng chủ động bật hoặc chọn profile có Judge (xem `RES03`). | P4, P5 | AC01, AC05 |
| `FIN06` | Khi Judge tắt mà case có tiêu chí semantic bắt buộc: vẫn thu bot response, đánh dấu tiêu chí đó `NOT_EVALUATED`, yêu cầu QC review hoặc re-eval trước khi kết luận (xem `RES03`). | P5, P6 | AC01, AC05, AC06 |
| `FIN07` | Tách riêng budget cho execution và evaluation, hỗ trợ optional total cap (xem `RES06`). | P4, P5 | AC01, AC04, AC08 |
| `FIN08` | Khi chi phí không tính được thì hiển thị `Unknown` (tuyệt đối không hiển thị `0`), cảnh báo trước nếu monetary cap không thể kiểm soát cứng (xem `RES06`). | P4, P5 | AC01, AC04, AC08 |
| `FIN09` | Chứng minh MVP trên FoodGo (deterministic + optional Judge) và thêm ít nhất 1 target JSON AI độc lập để chứng minh khả năng tái sử dụng (xem `RES01`). | P4–P7 | AC01, AC09 |
| `FIN10` | Phạm vi MVP cốt lõi: project, target/provider, dataset, runner, evaluator, human review, Excel import/export, basic metrics (xem `RES02`). | P1–P7 | AC01, AC02, AC09 |
| `FIN11` | Roadmap tương lai: AI test generation, browser adapter, streaming, multi-user nâng cao (xem `RES02`). | P8–P9 | AC01, AC02, AC09 |
| `FIN12` | Kiểm thử tải giả lập (mock) ở mức 100 và 1.000 case; chạy live theo mẫu nhỏ trước rồi mới mở rộng theo ngân sách được duyệt (xem `RES10`). | P4, P7 | AC01, AC09 |
| `FIN13` | Đảm bảo worker không làm mất committed result; xác minh thứ tự turn, session isolation, retry và recovery trong các tình huống test. | P4 | AC01, AC04, AC09 |
| `FIN14` | Luôn kiểm thử offline/mock trước; live smoke test cần duyệt ngân sách riêng, công bố rõ provider/model/chi phí (xem `RES10`). | P4–P7 | AC01, AC09 |
| `FIN15` | Lập Intent Contract cho từng phase/nhóm việc nhỏ và duyệt trước khi thực thi. | P0–P9 | AC01, AC09, AC11 |
| `FIN16` | Agent phải ghi nhận scope change, tác động và lý do; thay đổi ngoài scope cần người dùng phê duyệt. | P0–P9 | AC01, AC10 |
| `FIN17` | Phase 0 chỉ tạo và review tài liệu/ADR/roadmap/AC, chưa viết code ứng dụng (xem `RES09`). | P0 | AC01, AC10, AC11 |
| `FIN18` | Tài liệu Markdown tổ chức theo chủ đề, có ID trace, sơ đồ Mermaid và ERD. | P0–P9 | AC01, AC10 |
| `FIN19` | Planner đặc tả chức năng; Antigravity dùng Mobbin chốt thiết kế visual với người dùng trước khi code UI. | P0, P1 | AC01, AC02, AC10 |
| `FIN20` | Nhánh `main`/`develop`/`feature` + PR review; duy trì manual quality gates cho tới phase bổ sung CI (xem `RES08`). | P1–P8 | AC01, AC09, AC11 |
| `FIN21` | Cho phép commit và push thông thường lên feature branch đã được chỉ định (xem `RES09`). | P0–P9 | AC01, AC11 |
| `FIN22` | Chỉ chuyển phase sau khi có đủ acceptance evidence, checks, review và xác nhận của người dùng. | P0–P9 | AC01, AC10 |
| `FIN23` | Cập nhật task state, decision register, blockers và next steps theo từng phase/mốc. | P0–P9 | AC01, AC10 |
| `FIN24` | Bàn giao OJT gồm: source, README, hướng dẫn sử dụng, dataset mẫu, báo cáo quality/calibration, demo và phần hạn chế (limitations). | P7 | AC01, AC09 |
| `FIN25` | Khi áp dụng cho project công ty mới: xác minh quyền và data policy trước, thiết kế adapter theo tài liệu thực tế. | P9 | AC01, AC08, AC09 |

---

## 3. Nghị Quyết Giải Quyết Xung Đột (`RES01–RES12` — Đã Phê Duyệt)

| Mã | Xung đột / Giao điểm | Nghị quyết đã phê duyệt |
| :--- | :--- | :--- |
| `RES01` | `P02` vs `P08`/`FIN09`/`FIN11` | Hỗ trợ mô hình chung cho Chatbot/Agent/RAG/Workflow ngay từ đầu thông qua REST/Langflow (input text/JSON) và capability flags. Không cam kết adapter chuyên biệt hay benchmark đầy đủ cho cả 4 loại ở MVP; FoodGo + 1 target JSON độc lập là bằng chứng MVP. Thiếu trace thì metric tương ứng là `N/A`/`NOT_EVALUATED`. |
| `RES02` | `P07`, `UX07–19` vs `FIN10–11` | MVP bắt buộc: project/target/provider, dataset, runner, evaluator, human review, Excel, metrics cơ bản. Document management đầy đủ, bug tracker, Playground chuyển thành case, dashboard nâng cao, AI sinh test, streaming/browser và multi-user giữ ở roadmap; nếu làm sớm phải không cản gate OJT và được duyệt scope. Mô hình rule/version, test evidence và trace tối thiểu phải có trong MVP. |
| `RES03` | `EV01`/`EV05`/`EV07` vs `FIN04–06` | Judge tùy chọn và mặc định tắt. Khi tắt thì không yêu cầu Judge key; tiêu chí semantic bắt buộc mang trạng thái `NOT_EVALUATED`, case chưa đủ điều kiện `PASS` tới khi QC xác minh đủ bằng chứng hoặc chạy re-evaluation. Kết quả deterministic `FAIL`/critical `FAIL` giữ nguyên. Tách biệt runtime failure, evaluator error và verdict đánh giá. |
| `RES04` | `SEC01`/`SEC02`/`P04`/`P06` | MVP có local account và kiến trúc local-first; thiết kế dữ liệu/API có sẵn ownership/project boundary, chưa triển khai đầy đủ RBAC đa user. Không expose local service ra mạng ngoài mặc định; triển khai server nội bộ đòi hỏi security review và cấp quyền. |
| `RES05` | `SEC03` + `FIN01–03` | API key đi từ form password tới backend khi user nhập (chấp nhận tồn tại tạm thời trong bộ nhớ input của trình duyệt khi gõ). Tuyệt đối không lưu plaintext ở browser storage/cache/log hay trả lại plaintext sau khi lưu; profile tham chiếu secret và chỉ hiển thị dạng mask. Health check không gửi dataset, chỉ kiểm tra provider/model với request tối thiểu phù hợp và có cảnh báo phí. |
| `RES06` | `EX10`/`FIN07–08` & concurrency | Kiểm tra budget trước run, reserve chi phí ước tính nếu tính được, ngừng cấp việc mới khi chạm giới hạn; các in-flight requests có thể phát sinh thêm chi phí, và chi phí `Unknown` không thể đảm bảo hard monetary cap. Tách execution/evaluation budget, tổng tùy chọn; nếu không kiểm soát được chi phí thì cảnh báo và yêu cầu explicit opt-in kèm giới hạn request. Không bịa chi phí. |
| `RES07` | `EX04`/`EX05`/`EX08`/`AR13` | Không hồi phục bằng replay mù khi trạng thái side effect không rõ; stale job được đánh dấu cần xác minh, khả năng hồi phục session phụ thuộc adapter. Pause/cancel ngừng cấp việc mới; in-flight chờ hoàn tất hoặc đánh dấu uncertain; resume từ safe checkpoint hoặc tạo lần chạy mới có trace liên kết. |
| `RES08` | `DEV06` vs `DEV07`/`FIN20` | Dùng nhánh `main`/`develop`/`feature` và PR review; quality gates chạy thủ công trong MVP, CI tự động bổ sung ở phase sau. Không tuyên bố CI bắt buộc đã tồn tại ở MVP. |
| `RES09` | `FIN21`/`FIN17` | Được phép commit và push lên feature branch chỉ định, nhưng hiện chưa có tên branch. Hoàn tất tài liệu trước, không push cho tới khi xác minh rõ tên feature branch. Phase 0 chỉ lập tài liệu, không code. |
| `RES10` | `HV06`/`FIN12`/`FIN14` | Ngưỡng `>= 80%` agreement trên khoảng 20 case QA độc lập là tiêu chí OJT, không suy rộng thành chất lượng toàn bộ dataset; tách bạch calibration set và held-out set. Mock test 100/1.000 case khác với live smoke test; live test chỉ chạy trong ngân sách được duyệt. |
| `RES11` | `DT06`/`EX11`/`HV02` | Snapshot dataset/rule/evaluator bất biến sau khi chạy run; QC override là bản ghi review tách biệt. Re-evaluation tạo bản ghi kết quả đánh giá mới tham chiếu response cũ; re-execution tạo run mới tham chiếu run gốc, không ghi đè lịch sử. |
| `RES12` | `MET09`/`MET11` | `Pass Rate` chỉ tính trên tập verdict `PASS`/`FAIL`; mẫu số bằng 0 trả về `N/A`; công bố song song coverage và các trạng thái khác. Không vượt quality gate khi critical/coverage/error chưa thỏa điều kiện. Báo cáo tách biệt cấp case và cấp turn, phân biệt `AI verdict` và `QC-final`. |

---

## 4. Addenda Đã Phê Duyệt (Phase 0.1 — Architecture Review Remediation)

> Các mục dưới đây là **quyết định bổ sung đã được người dùng phê duyệt tại Phase 0.1**; toàn bộ 161 quyết định gốc, `SUP-R2-UX`, `SUP-R5-JUDGE` và `RES01–RES12` ở trên được bảo toàn nguyên vẹn.

| Mã | Chủ đề | Quyết định bổ sung đã duyệt | Tham chiếu |
| :--- | :--- | :--- | :--- |
| **`DR-01`** | Quy ước nhánh Git & Push (`DEV06`, `FIN20`, `FIN21`, `RES09`) | Sử dụng nhánh **`dev`** (thay cho `develop`) làm nhánh tích hợp chính; người dùng cho phép commit `docs/` và push thông thường lên `origin/dev` (không push `main` hay nhánh khác ngoài quyền). | [ENGINEERING_STANDARDS.md](../engineering/ENGINEERING_STANDARDS.md) |
| **`DR-02`** | Task Queue Framework (`AR11`) | Chốt **Dramatiq + Redis** (không chọn ARQ). Chính sách retry do tầng ứng dụng (app-owned) kiểm soát theo luật side-effect; cầu nối async & middleware xác minh thực nghiệm khi triển khai. | [0001-task-queue.md](../architecture/adr/0001-task-queue.md) |
| **`DR-03A`** | Local Auth & CSRF (`SEC01`) | Chốt **HttpOnly Session Cookie + Argon2id + CSRF protection** (double-submit token + Origin/Referer check), session expiry/revocation/rotation và bootstrap không hardcode mật khẩu. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`DR-03B`** | Secret Store (`SEC03`, `L06`) | Chốt **`env_ref` + AES-256-GCM trong DB** *(bỏ Fernet, duyệt tại Phase 1)* với AAD, random 96-bit nonce, master key ngoài DB, `key_version` rotation, fail-closed và masking. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`DR-03C`** | Artifact Storage (`AR20`) | Chốt **Local Filesystem** thông qua `ArtifactStore` interface + PostgreSQL metadata (`artifact_refs`), truy cập authorized & path-safe, mở rộng S3-compatible sau. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`DR-03D`** | OpenAPI TS Client (`AR17`) | Chốt **`openapi-typescript` + typed HTTP client** tích hợp cookie auth, CSRF header và error wrapper chuẩn hóa. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`ADD-R10`** | Onboarding Dự Án Công Ty (`FIN25`, `R10`) | Cho phép tích hợp dự án công ty (ví dụ tuần 2–3 nếu đủ điều kiện) theo **Onboarding Workstream linh hoạt** ngay khi có quyền truy cập, tài liệu, data policy và adapter phù hợp (REST/Langflow), không bắt buộc chờ tới Phase 9; không tự mở scope hay tiếp cận dữ liệu công ty khi chưa cấp quyền. | [ROADMAP.md](../product/ROADMAP.md), [PHASE_PLAN.md](./PHASE_PLAN.md) |
| **`ADD-UX02-V2`** | Chế độ Giao diện Light/System (`UX02`, `F07`, `FA06` — duyệt tại Phase 1 Remediation Revised v2) | Giữ nguyên bản ghi gốc `UX02` trong lịch sử quyết định; bổ sung quy định thực thi hiện hành: UI **chỉ cung cấp 2 lựa chọn `Light` và `System`** (bỏ tùy chọn `Dark` thủ công). Chế độ `System` tự động theo dõi `prefers-color-scheme` của OS (có thể tự chuyển dark khi OS chọn dark); cấu hình cũ `"dark"` tự động migrate sang `"system"`; Tailwind v4 `@custom-variant dark` bám `data-theme="dark"`. | [ACCEPTANCE_CRITERIA.md](./ACCEPTANCE_CRITERIA.md), `frontend/src/store/useAppStore.ts`, `frontend/src/index.css` |
| **`DR-05`** | Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX` — user chốt trực tiếp HITL sau phiên Mobbin) | Chốt **Hướng A (AI Eval Precision)**, **`shadcn/ui` (Radix UI) + `TanStack Table v8` + `Lucide icons`**, Collapsible Sidebar (`240px↔56px`) + IDE Workspace Tab Bar, Neutral Slate + Cobalt Blue (`#2563EB`), **`Inter` + `IBM Plex Mono`**, chỉ `Light`/`System`, Split 2-col Login local-only, Balanced-Compact (`36–40px`). | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`ADD-DR05-MONO`** | Self-Hosted Monospace Font Choice (`DR-05`, `U05` — user phê duyệt trực tiếp) | Người dùng phê duyệt sử dụng **`IBM Plex Mono`** (lấy cảm hứng từ hệ thống font Plane) kết hợp cùng **`Inter`** thay cho JetBrains Mono. Cả hai font được self-host cục bộ qua `@fontsource-variable/inter` và `@fontsource/ibm-plex-mono` (giấy phép **SIL OFL 1.1**), loại bỏ hoàn toàn Google Fonts/CDN để đảm bảo 0 request mạng ngoài lúc runtime. | [UI_KIT.md](../engineering/UI_KIT.md), [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`ADD-DR05-POLISH`** | Phase 2.1 UI Kit Polish & Craft Skills (`DR-05`, `R01–R03` — user phê duyệt trực tiếp) | Giữ nguyên bản ghi `DR-05` gốc; bổ sung tinh chỉnh visual đã duyệt: bảng màu **Neutral Zinc**, nút `primary` **Neutral Charcoal**, **Cobalt `#2563EB`** accent tiết chế (`variant="accent"` & focus ring), 3-tier `SemanticBadge` (`soft`/`dot`/`outline`), `SelectMenu` custom popover, `UiIcon` stroke calibration (`1.75`/`1.5`), và tích hợp 2 workspace skills đã duyệt (`.agents/skills/ui-craft-system/SKILL.md`, `.agents/skills/icon-craft-system/SKILL.md`). Bảo toàn `Inter` + `IBM Plex Mono` self-host, chỉ `Light`/`System` (`ADD-UX02-V2`), DR-05 shell và P2 dynamic model selection. | [UI_KIT.md](../engineering/UI_KIT.md), [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`DR-04-P2`** | Provider Adapters & `$0` Guard Phase 2 (`P13`, `FIN01–05`, `P2.5`, `P2.10–12`) | `DR04-A`: 5 provider first-class (`openai`, `anthropic`, `gemini`, `deepseek`, `openai_compatible`) kèm Dynamic Model Discovery (không hardcode model list, không nhập tay ID tùy ý); `DR04-B`: chỉ mock/local đã xác minh không phát sinh cloud/phí; `DR04-C`: ngân sách Phase 2 = `$0`, cấm gọi live cloud API. Live cloud allowlist & live smoke budget giữ **Pending**. | [0002-pending-tech-decisions.md](../architecture/adr/0002-pending-tech-decisions.md) |
| **`GUX01–GUX08`** | Global No-code First UX Principles (`VIEVALS-P03.1`, `R05–R06` — áp dụng toàn cục từ Phase 3.1 trở đi; chỉ triển khai Dataset Workspace trong Phase 3.1) | `GUX01`: No-code mặc định cho mọi luồng QA/QC cốt lõi; `GUX02`: Advanced JSON/Code luôn tùy chọn cho power user; `GUX03`: Feature parity nghiệp vụ cốt lõi giữa No-code và JSON; `GUX04`: Đồng bộ hai chiều Form↔JSON không mất dữ liệu (bảo toàn unsupported fields, không ghi đè JSON lỗi); `GUX05`: Nhãn đọc được bởi người dùng (tên/key/version/status, không bắt nhập UUID); `GUX06`: Progressive disclosure; `GUX07`: Actionable inline/row validation; `GUX08`: Preview & xác nhận trước commit (không silent drop/remap). | [UI_KIT.md](../engineering/UI_KIT.md), [PRD.md](../product/PRD.md), [SRS.md](../product/SRS.md) |
| **`ADD-P40-ROADMAP-V12`** | Roadmap v1.2 Phase 4 Split & QA/QC Format Prep (`VIEVALS-P04.0`, đối chiếu `DT03/04/07–11`, `EX02/13/15`, `AR21`, `EV01/02/05/06/08`, `MET01/02/04/05`, `HV01/02`, `FIN09/12/24`, `GUX01–08`) | Phê duyệt tách Phase 4 thành **P4.0** (QA/QC Format & Integration Preparation) → **P4.1** (Execution Engine & Workers) → **P4.2** (Trace Collector & Extraction Runtime `TC01–TC14`), giữ nguyên P0–P3 và P5–P9. Xác nhận ngữ nghĩa mentor cho template cấu hình: `$RESET` mở session mới cô lập, dòng không có `$RESET` tiếp nối hội thoại trước theo thứ tự dòng cùng sheet, `_USER_METADATA_*` tham chiếu JSON trong sheet `PRECONDITIONS` (alias cấu hình được). Core giữ tổng quát, không hardcode FoodGo/Langfuse/`$RESET`-only. | [ROADMAP.md](../product/ROADMAP.md), [PHASE_4_INTEGRATION_CONTRACTS.md](../architecture/PHASE_4_INTEGRATION_CONTRACTS.md) |
| **`PD01–PD06`** | Phase 4.0 Proposed Defaults Approved for Dispatch (`VIEVALS-P04.0`, mở rộng `DT03–DT11`, `FIN09`) | `PD01`: Thứ tự ưu tiên metadata `test-case > dataset version > target default` (tách biệt `input_metadata`, `request_metadata`, `observed_trace_metadata`; kiểm tra xung đột kiểu); `PD02`: Tham chiếu/marker precondition chưa nhận diện được giữ raw ở draft và chặn publish; `PD03`: Dòng lỗi được giữ đầy đủ trong draft để sửa, chặn publish khi còn lỗi blocking (không silent drop/null/remap); `PD04`: Target JSON AI độc lập synthetic cho P4.0 là **IT Helpdesk Assistant JSON Target** (không yêu cầu Langfuse; ngưỡng chất lượng P7 của `DR-06` giữ Pending); `PD05`: Traceability mapping hỗ trợ quan hệ nhiều-nhiều (`many-to-many`) gắn version/provenance; `PD06`: Lưu cục bộ nguồn workbook synthetic + SHA-256 checksum + raw row provenance tuân thủ redaction/access controls. | [PHASE_4_INTEGRATION_CONTRACTS.md](../architecture/PHASE_4_INTEGRATION_CONTRACTS.md), [ACCEPTANCE_CRITERIA.md](./ACCEPTANCE_CRITERIA.md) |
| **`P41-D01–P41-D10`** | Phase 4.1 Execution Engine & Workers Defaults (`VIEVALS-P04.1`, mở rộng `EX01–EX15`, `AR10–AR15`, `L02`, `L03`) | `P41-D01`: Concurrency mặc định `5` (cấu hình `1–20`); `P41-D02`: Request timeout mặc định `30s` (cấu hình `1–120s`); `P41-D03`: Tối đa `2` safe retries sau attempt đầu; `P41-D04`: Lease `90s` / heartbeat `10s` độc lập với request timeout; `P41-D05`: Repeat mặc định `1`, tối đa `1.000` expanded case instances/run; `P41-D06`: SSE heartbeat `15s` / REST poll fallback `2s`; `P41-D07`: Không tự động replay `UNCERTAIN` nếu chưa có bằng chứng an toàn/idempotency; `P41-D08`: Chi phí tiền tệ `Unknown` fail-closed (không bao giờ là `$0`, yêu cầu opt-in riêng + `max_requests`); `P41-D09`: Không tự động xóa durable `run_events`; `P41-D10`: Chỉ mock execution & offline import ở P4.1, khóa live execution (`$0`). | [ACCEPTANCE_CRITERIA.md](./ACCEPTANCE_CRITERIA.md), `core/src/vieval_core/execution_engine.py` |
| **`ADD-P72-ROADMAP-V20`** | Roadmap v2.0 OJT-First Supersession (`VIEVALS-P07.2`, cập nhật phạm vi MVP cho `L05`, `DR-06`, `FIN09`, `UX17`, `MET11`, `MET12`) | Bảo toàn toàn bộ lịch sử quyết định gốc và v1.2/v1.3; ghi nhận 6 quyết định cập nhật phạm vi cho OJT MVP: (1) Chia Phase 7 thành `P7.1` Baseline Stabilization (done) → `P7.2` Integration & Reporting/Export Design → `P7.3` Reporting Dashboard & Custom Report Template/Excel Export → `P7.4` OJT MVP Delivery (`FIN24`); (2) Hoãn **Project Quality/Release Gate** (`L05`, `MET11`, `DR-06` threshold) sang Post-MVP Backlog (giữ nguyên **Phase 6 OJT Gate & Agreement metrics**); (3) Loại **Regression Diff / Run Comparison** (`UX17`, `MET12`) khỏi Phase 7 MVP; (4) Bỏ bắt buộc xây **IT Helpdesk chatbot** và demo **2 target độc lập** (`FIN09`/`DR-06` revised cho MVP — demo E2E trên FoodGo hoặc target hiện có); (5) Chuyển **P8 (Intelligent QC Automation)** và **P9 (Integration & Operational Scaling)** sang Post-MVP backlog non-binding theo nhu cầu; (6) Giữ nguyên toàn bộ Phase 0–6 accepted invariants, frozen snapshots, blind review, `FIN24` và lịch sử UAT. | [ROADMAP.md](../product/ROADMAP.md), [PHASE_PLAN.md](./PHASE_PLAN.md), [PHASE_7_REPORTING_EXPORT_DESIGN.md](../architecture/PHASE_7_REPORTING_EXPORT_DESIGN.md) |

---

## 5. Conditional Acceptance Traceability (`L01–L06` từ Nghiệm Thu Phase 0/0.1)

> Phase 0/0.1 được nghiệm thu có điều kiện với 6 hạng mục theo dõi `L01–L06`. Chỉ **`L06`** được đóng tại Phase 1; `L01–L05` giữ trạng thái **Pending** đúng phase tương ứng và tuyệt đối không giả đóng sớm.

| Mã | Hạng mục theo dõi | Phase đích | Trạng thái hiện tại | Bằng chứng / Ghi chú |
| :--- | :--- | :--- | :--- | :--- |
| **`L01`** | Required evidence vs not-applicable (`N/A` vs `NOT_EVALUATED`) trong Evaluation Engine | **Phase 5** | **Verified (Phase 5)** | Đã kiểm chứng trong Evaluation Engine & tích hợp `dev` (`5760b68`) |
| **`L02`** | Lease revoke & fencing token vô hiệu hóa worker cũ | **Phase 4.1** | **Verified (Phase 4.1)** | Transactional `outbox_events` + monotonic `lease_epoch` fencing, tích hợp `dev` |
| **`L03`** | SSE subscribe / durable replay / poll fallback không mất sự kiện | **Phase 4.1** | **Verified (Phase 4.1)** | Commit-ordered `run_events`, SSE `Last-Event-ID` + `/events/history` poll fallback, tích hợp `dev` |
| **`L04`** | Null-safe review uniqueness cho `human_reviews` (`is_original_blind`) | **Phase 6** | **Verified (Phase 6)** | Partial unique index trên `human_reviews` (`0010_phase6_human_review_calibration.py`), tích hợp `dev` (`9f2e772`) |
| **`L05`** | Quality Gate pass-rate threshold precedence (`FAILED` > `INCONCLUSIVE`) | **Post-MVP (P8)** | **Deferred (`ADD-P72-ROADMAP-V20`)** | Hoãn Project Quality/Release Gate khỏi Phase 7 MVP; giữ nguyên Phase 6 OJT Gate/Agreement metrics |
| **`L06`** | Local Auth (Argon2id/HttpOnly/rotation/revocation), CSRF bootstrap+rotation, AES-256-GCM SecretStore & ArtifactStore authz/path safety | **Phase 1** | **Verified (Closed)** | Đã triển khai & pass `core/tests` + `backend/tests` + Playwright E2E smoke |

---

## 6. Decision Requests Còn Mở (Pending User Approval)

Các mục sau đây **vẫn ở trạng thái Pending** hoặc **Revised/Deferred** đúng theo phase liên quan:

| DR-ID | Chủ đề | Trạng thái | Thời điểm cần chốt |
| :--- | :--- | :--- | :--- |
| `DR-04` | Live Cloud Provider/Model Allowlist & Ngân sách Live Smoke Test (`P13`, `FIN14`) | **Accepted (Limited Live Opt-in P4.3/P5.1)** | Mở rộng theo ngân sách từng đợt live |
| `DR-05` | Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX`) | **Accepted (Phase 2 / 2.1)** | Đã chốt & triển khai |
| `DR-06` | Target JSON AI thật độc lập (`FIN09`) & Project Quality Gate threshold (`MET11`) | **Revised / Deferred (`ADD-P72-ROADMAP-V20`)** | Bỏ bắt buộc IT Helpdesk/2nd target cho OJT MVP; Project Quality Gate hoãn sang P8 backlog |
