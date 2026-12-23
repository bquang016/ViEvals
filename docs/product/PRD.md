# ViEvals — Product Requirements Document (PRD)

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `P01–P15`, `UX01–UX20`, `FIN09–FIN11`, `FIN19`, `FIN24–FIN25`, `RES01–RES04`.

---

## 1. Tóm Tắt Sản Phẩm & Mục Tiêu

**ViEvals** là nền tảng nội bộ phục vụ kiểm thử và đánh giá chất lượng (AI Evaluation & Quality Assurance Platform) cho các hệ thống AI tại công ty (`P01`).

### Vấn đề cần giải quyết
- Kiểm thử thủ công chatbot/agent/RAG/workflow khó mở rộng ở quy mô 100–1.000 testcase mỗi lần chạy (`P09`), dễ bỏ sót lỗi hồi quy (regression) khi thay đổi prompt, model, knowledge base hoặc workflow.
- Các công cụ đánh giá thuần tự động bằng LLM thiếu cơ chế kiểm chứng chéo của QC, dễ dẫn tới đánh giá sai ngầm (false pass) hoặc bỏ qua trường hợp thiếu bằng chứng (`EV07`, `HV01–HV06`).
- Dữ liệu nội bộ và API key cần cơ chế vận hành **local-first**, kiểm soát chặt provider được phép gửi dữ liệu (`P13`, `SEC04`).

### Mục tiêu thành công MVP OJT (`P12`, `P15`, `FIN09`, `FIN24`)
1. **Kết quả đáng tin cậy:** Kết hợp đánh giá deterministic, LLM-as-a-Judge tùy chọn (mặc định tắt) và quy trình QC Blind Review có lịch sử bất biến (`P10`, `EV01`, `HV01–HV02`). Đạt ngưỡng OJT `Agreement >= 80%` trên khoảng 20 case kiểm chứng độc lập, công bố rõ false pass và giới hạn cỡ mẫu (`HV06`, `RES10`).
2. **Tái sử dụng đa target:** Chứng minh hoạt động trên **FoodGo** (deterministic + optional Judge) và ít nhất **1 target JSON AI độc lập** khác mà không cần viết lại lõi đánh giá (`P15`, `FIN09`).
3. **Ổn định ở quy mô mục tiêu:** Vượt qua bài kiểm thử giả lập (mock) ở mức **100 case** và **1.000 case** không làm mất kết quả đã commit (`P09`, `FIN12`, `FIN13`).

---

## 2. Đối Tượng Người Dùng (Personas) (`P03`, `P04`)

| Persona | Vai trò trong ViEvals | Nhu cầu chính | Giai đoạn |
| :--- | :--- | :--- | :--- |
| **QC / QA Engineer** *(Chính)* | Quản lý dataset/rules/suites, cấu hình & chạy run, thực hiện Blind Review, so sánh regression, xuất báo cáo. | Giao diện rõ ràng như bảng tính, thao tác nhanh bằng no-code form, minh bạch lý do PASS/FAIL, không phải viết code khi chạy test thường ngày. | MVP (Cá nhân) |
| **AI Engineer** *(Hỗ trợ)* | Cấu hình target/adapter, xem raw response/trace/tool calls, phân tích nguyên nhân lỗi và hiệu năng (latency/error). | Truy cập trace, JSON config nâng cao, tái hiện lỗi qua rerun, chạy Python core từ CLI/script. | MVP & Post-MVP |
| **QA Lead** *(Hỗ trợ)* | Theo dõi chất lượng theo project, thiết lập Quality Gate, đánh giá độ tin cậy của Judge (calibration), phê duyệt phát hành. | Dashboard tổng quan, báo cáo tỷ lệ lỗi/coverage/false pass, so sánh giữa các phiên bản. | MVP & Post-MVP |

---

## 3. Loại Hệ Thống AI Được Hỗ Trợ (Target Types) (`P02`, `P08`, `RES01`)

ViEvals thiết kế mô hình dữ liệu và capability flags chung cho cả **4 loại hệ thống AI** ngay từ đầu:

| Target Type | Khả năng đánh giá cốt lõi | Yêu cầu dữ liệu / Capability | Phạm vi MVP (`RES01`) |
| :--- | :--- | :--- | :--- |
| **Chatbot** | Hội thoại 1-turn / multi-turn, memory, context retention, task completion, guardrail. | `text`/`json` input-output, `session_id` isolation. | Hỗ trợ qua REST / Langflow adapter. |
| **Agent** | Gọi tool (tool name, arguments, thứ tự gọi khi nghiệp vụ yêu cầu, tool result). | Target trả về `tool_calls` / trace metadata. | Đánh giá nếu adapter thu được trace; thiếu trace thì metric Agent là `N/A`/`NOT_EVALUATED`. |
| **RAG** | Tách biệt retrieval quality, groundedness (faithfulness) và answer correctness. | Target trả về `retrieved_contexts` / KB excerpts / citations. | Đánh giá nếu có nguồn retrieval; thiếu nguồn thì không suy đoán và ghi `N/A`/`NOT_EVALUATED`. |
| **Workflow** | Routing, bước xử lý trung gian và kết quả cuối (final output). | Target trả về `workflow_steps` / execution trace. | Đánh giá bước nếu có trace; luôn đánh giá được final output nếu có expected. |

> **Giới hạn MVP minh bạch (`RES01`):** MVP không cam kết bộ adapter chuyên biệt hay benchmark đầy đủ cho cả 4 loại. Giao thức MVP là **REST** và **Langflow** với input **Text/JSON** (`P08`, `DT02`). Streaming, Browser và Custom SDK adapters thuộc Roadmap (`FIN11`).

---

## 4. Phạm Vi MVP vs Roadmap Tương Lai (`FIN10`, `FIN11`, `RES02`)

| Nhóm tính năng | MVP (Phase 1–7 — OJT Gate) | Post-MVP / Roadmap (Phase 8–9) |
| :--- | :--- | :--- |
| **Workspace & Auth** | Local account login (`SEC01`), ownership/project boundary sẵn sàng (`RES04`), Light/Dark theo OS (`UX02`), đa ngôn ngữ VI mặc định / EN (`P11`), desktop-only (`UX20`). | Multi-user RBAC đầy đủ (`Owner/Admin`, `QA`, `Reviewer`, `Viewer` — `SEC02`), triển khai server nội bộ có security review (`P06`). |
| **Project, Target & Provider** | Đa project, đa target/version (`P05`), tạo từ template/import config (`UX05`), no-code form + JSON (`UX06`), REST + Langflow adapters (`P08`), Shared Provider Profiles (`FIN01`), nhập API key che dấu + health check (`FIN02–03`, `SUP-R5-JUDGE`), cảnh báo production (`EX12`). Hỗ trợ Onboarding Workstream linh hoạt cho dự án công ty khi có đủ quyền/tài liệu/data policy (`FIN25`, `R10`). | Streaming adapter, Browser adapter, Custom adapter SDK (`P08`, `FIN11`). |
| **Datasets, Rules & Suites** | Testcase 1/n turn text/JSON (`DT01–02`), Data Grid inline edit (`UX09–10`), Excel/CSV/JSON/JSONL import/export có preview & validate (`DT03–05`), Draft→Ready→Archived (`DT12`), immutable versions (`DT06`), variables/fixtures/personas (`DT07–09`), Suites (`DT13`), exact duplicate (`DT14`), mô hình Document/Rule version tối thiểu (`DT11`, `RES02`). | Document management đầy đủ (`UX18`), AI đề xuất testcase từ tài liệu (`P07`, `FIN11`), AI near-duplicate detection (`DT14`), multimodal input file/image/audio (`DT02`), Playground chat & lưu turn thành testcase (`UX07–08`). |
| **Execution Engine** | Chạy song song giữa conversation, tuần tự trong conversation (`EX01`), session isolation (`EX02`), repeats (`EX03`), retry có kiểm soát side-effect (`EX04–05`), `BLOCKED` propagation (`EX06–07`), pause/resume/cancel (`EX08`), concurrency & budget controls (`EX09–10`, `FIN07–08`), run snapshot (`EX11`), SSE realtime progress (`UX13`, `AR15`), rerun subsets (`EX14`), offline eval (`EX15`). | Distributed multi-node scaling nâng cao, Kubernetes khi cần (`DEV02`), OpenTelemetry tracing đầy đủ (`AR21–22`). |
| **Evaluation & Judge** | Hybrid deterministic + optional LLM-as-a-Judge mặc định tắt (`EV01`, `FIN05`), plugin interface (`EV02`), verdict theo criterion/turn/case (`EV03–07`), JSON schema + injection defense (`EV10–12`), multi-provider + disclose same-model (`EV13`), majority vote (`EV14`), re-evaluation không ghi đè lịch sử (`RES11`). | Tích hợp plugin DeepEval/Ragas sau đánh giá license (`AR19`). |
| **Human Review & Calibration** | Blind Review queue (`UX15`, `HV01`), lưu riêng human verdict/history (`HV02`), random + stratified sampling (`HV03`), Agreement/confusion matrix/false pass-fail (`HV04`), tách calibration vs held-out (`HV05–06`). | Phân công reviewer đa người dùng, inter-annotator agreement nhiều reviewer. |
| **Reports, Regression & Ops** | Bảng kết quả + drawer chi tiết (`UX14`), Pass Rate/Coverage/Error/Latency/Stability (`MET07–09`), Quality Gate (`MET11`), so sánh 2 run (`UX17`, `MET12`), xuất Excel/JSON, in-app notification cơ bản (`UX19`). | Bug tracker đầy đủ (`UX16`), dashboard phân tích xu hướng nâng cao (`RES02`), CI/CD pipeline tự động (`DEV07`), S3-compatible storage (`AR20`). |

---

## 5. Đặc Tả UI Chức Năng (Functional UI Scope) (`UX01–UX20`, `FIN19`, `SUP-R2-UX`)

> **Ranh giới thiết kế:** Tài liệu này chỉ đặc tả cấu trúc màn hình, dữ liệu hiển thị, hành động người dùng và trạng thái. Visual design, layout chi tiết và component library sẽ được người dùng chốt trực tiếp với Antigravity có tham khảo MCP Mobbin trước khi triển khai Frontend.

1. **Workspace Shell (`UX01–UX04`, `UX19–UX20`):**
   - Giao diện desktop doanh nghiệp, hỗ trợ nhiều tab làm việc như IDE (`UX03`), chuyển đổi Light/Dark (mặc định theo OS — `UX02`), chuyển ngôn ngữ VI/EN (`P11`).
   - Trang Tổng quan (Overview): liệt kê tất cả project, trạng thái run gần đây, cảnh báo/notification in-app (`UX04`, `UX19`).
2. **Project & Target Configuration (`UX05–UX06`, `EX12`):**
   - Wizard tạo project từ template hoặc import config JSON; cấu hình target/version hỗ trợ song song No-code Form và JSON Editor.
   - Gắn nhãn môi trường (`test` mặc định / `staging` / `production` có hộp thoại xác nhận riêng).
3. **Provider & Judge Setup (`FIN01–FIN04`, `SUP-R5-JUDGE`):**
   - Quản lý Shared Provider Profiles: chọn provider (hoặc OpenAI-compatible endpoint), nhập API key qua ô input password mask, nút **Health Check** kèm cảnh báo phí trước khi chạy (nếu cần gửi probe request), hiển thị trạng thái kết nối/model availability rồi mới chốt cấu hình Judge.
4. **Dataset, Rules & Suites Manager (`UX09–UX10`, `UX18`, `DT03–DT14`, `GUX01–GUX08`):**
   - **No-code First (`GUX01–GUX08`):** Mọi luồng nghiệp vụ QC/QA chính (tạo/sửa multi-turn case >=10 turns, biến typed key-value, assertions trực quan, gán Persona mặc định cấp Dataset & override cấp Case, Import Wizard 3 bước với mapping cột dropdown & resolver cho tham chiếu không hợp lệ, Suite filter builder trực quan) phải thực hiện hoàn toàn bằng giao diện trực quan; **Advanced JSON** là tùy chọn bổ sung có đồng bộ 2 chiều bảo toàn `extra_fields` và không ghi đè JSON đang lỗi cú pháp.
   - Bảng dữ liệu dạng spreadsheet (Data Grid) hỗ trợ lọc, sửa trực tiếp (inline edit), nhóm theo hội thoại và mở rộng các turn + expected + rule links.
   - Luồng Import wizard: chọn file → chọn template chuẩn hoặc map cột tùy chỉnh → Preview & Validate toàn bộ dòng (báo rõ `unresolved_refs`, tách biệt `case_rule_refs` và `turn_rule_refs`) → QC xử lý tham chiếu & xác nhận mới import các dòng hợp lệ.
5. **Run Launch Preflight (`UX12`, `FIN03–FIN08`, `SUP-R5-JUDGE`):**
   - Chọn Dataset Version (hoặc Suite), Target/Version, chế độ Live vs Offline, Evaluator profile, bật/tắt LLM Judge (mặc định tắt), concurrency, timeout, retry, repeats, execution budget & evaluation budget (hiển thị chi phí ước tính hoặc `Unknown` kèm cảnh báo).
   - Tự động kiểm tra preflight health check cho Judge khi Judge đang bật; nếu key/model lỗi thì chặn chạy LLM và đưa ra lựa chọn sửa cấu hình hoặc chủ động chuyển sang chạy không Judge.
6. **Realtime Run Monitor (`UX13`, `EX08`):**
   - Hiển thị tiến độ thời gian thực qua SSE: tổng case, số đang chạy/hoàn tất/lỗi/blocked, trạng thái từng hội thoại, chi phí thực tế (hoặc `Unknown`), log có correlation ID và các nút `Pause`, `Resume`, `Cancel`.
7. **Results Explorer & Comparison (`UX14`, `UX17`, `MET09–MET12`):**
   - Bảng kết quả filter theo status/verdict/suite/criterion; mở Drawer xem đầy đủ: input, expected, actual raw response, normalized trace, kết quả từng tiêu chí, lý do của AI và lịch sử QC review.
   - Màn hình so sánh 2 run trên cùng dataset: đánh dấu rõ `Regression` (`PASS → FAIL`), `Improvement` (`FAIL → PASS`), và cảnh báo nếu khác target config/evaluator/điều kiện chạy.
8. **Blind Review & Calibration Queue (`UX15`, `HV01–HV06`):**
   - Hàng đợi review ẩn hoàn toàn AI verdict & reason cho tới khi QC submit đánh giá độc lập; sau khi submit mới hiển thị đối chiếu AI vs QC và cho phép xem thống kê Agreement / Confusion Matrix / False Pass / False Fail.
