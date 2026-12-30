# ViEvals — Phase 7 Final Closeout & Phase 8 Handoff (`VIEVALS-P07.4-FINAL-CLOSEOUT`)

> **Ngày đóng pha:** 2026-12-30  
> **Nhánh tính năng nghiệm thu:** `feature/phase-7-reporting-export` (baseline tính năng cuối cùng được duyệt: `76a7b86e25a61dc7560207ad94c1f2d602ddb8d0`)  
> **Nhánh tích hợp mục tiêu:** `dev` (tích hợp từ `9f2e772918eb5249f04d09ab975b3868b440a1cd`, bảo toàn lịch sử, không merge `main`, không force-push)  
> **Roadmap hiện hành:** `docs/product/ROADMAP.md` (v2.1) & `docs/planning/PHASE_PLAN.md`  
> **Thiết kế chi tiết Phase 7:** `docs/architecture/PHASE_7_REPORTING_EXPORT_DESIGN.md`

---

## 1. Tổng Kết Trạng Thái 6 Subtask Phase 7 Đã Nghiệm Thu (AC01)

Toàn bộ 6 subtask Phase 7 đã được duyệt (`reviewAcceptedAt` ghi nhận đầy đủ) và đồng bộ trạng thái `completed` (không archive):

| # | Task ID | Request ID | Commit SHA được duyệt | Thời điểm Accept (UTC) | Trạng thái sau R02 |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `VIEVALS-P07.1-BASELINE-STABILIZATION` | `exec_5b4c4145ef8cdb4e29d49400048b92d5` | `84bd8dde8fda1d292138c6be0022ff7c59d5ee4f` *(merged `dev` `9f2e772`)* | `2026-12-29T10:44:56.033Z` | `completed` |
| 2 | `VIEVALS-P07.2-REPORTING-DESIGN` | `exec_02e8efad49fb64ca92f671c527fbe3e1` | `0822df4d86eaa27c7e859c187f8910822b075c7d` | `2026-12-29T11:18:17.542Z` | `completed` |
| 3 | `VIEVALS-P07.3-REPORTING-EXPORT-IMPL` | `exec_f9d1970a8d3d11502632dcb0e95024eb` | `49437c5eca2c88b068b08530eac9836a8a050f9f` | `2026-12-30T04:01:31.316Z` | `completed` *(reconciled)* |
| 4 | `VIEVALS-P07.3-REVIEW-DECOUPLING` | `exec_3dc67ac991f89312032c86992bdaf72b` | `e1f4bcf5bddf2708df4b20862c2521543bbf1fce` | `2026-12-30T05:11:21.226Z` | `completed` *(reconciled)* |
| 5 | `VIEVALS-P07.3-EXPORT-DATA-FIDELITY` | `exec_5447be592df376d8fef2cef3344c7ce5` | `6066d545093db5f10720b11fe553346d424c322f` | `2026-12-30T09:18:09.795Z` | `completed` |
| 6 | `VIEVALS-P07.3-EXPORT-IDENTITY-STRUCTURED-FIELDS` | `exec_7c052c3e236289f69a54a7f5af240e86` | `76a7b86e25a61dc7560207ad94c1f2d602ddb8d0` | `2026-12-30T10:00:55.602Z` | `completed` *(reconciled)* |

---

## 2. Phân Tách Rõ Kết Quả Manual UAT (Người Dùng Báo Cáo) vs Bằng Chứng Tự Động

### 2.1. Báo Cáo Manual UAT Trực Tiếp Từ Người Dùng
- **Reporting & Custom Export Technical UAT (`49437c5`):** **9/9 PASS** (Reporting Dashboard, 3 chế độ Smart Report Builder, Dynamic Field Discovery, Preview, Template save/reuse, Immutable History/Hash, Excel single-line header, native numeric cells, formula guard, JSON & `_Payload_Overflow` chunking).
- **Review Decoupling UAT (`e1f4bcf`):** Ban đầu **6/7 PASS** (`RT01–RT05`, `RT07` PASS; `RT06` FAIL trên dữ liệu live FoodGo 40/52).
- **RT06 Retest sau Export Data Fidelity (`6066d54`) & Export Identity/Structured Fields (`76a7b86`):** Người dùng xác nhận **RT06 Retest 10/10 PASS** → nâng tổng kết Review Decoupling lên **7/7 PASS**.
- **Lỗi UAT mở ở Phase 7:** **0 lỗi mở**.

### 2.2. Bằng Chứng Kiểm Chứng Tự Động & Runtime Thực Tế
- **Backend static & unit/integration:** `ruff` **0 lỗi**; `pytest` toàn bộ `core/tests`, `backend/tests`, `worker/tests` đạt **211/211 passed** (ghi nhận công khai **13 warnings** hiện hữu, không làm yếu hay ẩn test).
- **Frontend static, unit & build:** `tsc --noEmit` (0), `eslint .` (0), `vitest run` **53/53 passed**, `vite build` (0).
- **PostgreSQL 16 & Docker runtime:** Migration head `0014_phase73_direct_qc_idem`, 5/5 container (`postgres`, `redis`, `backend`, `worker`, `frontend`) healthy, không replay Target hay LLM Judge trong quá trình báo cáo/export (`0` report-time Target/Judge calls).
- **Đối chiếu dữ liệu FoodGo thực tế (`fc1de7e0-d977-4642-b6a8-cfb66424a016`, 40 cases / 52 turns):**
  - Đủ 7 nhóm nghiệp vụ khớp chính xác nguồn (`normal_business` 10/10, `multi_turn` 8/17, `tool_calling` 6/6, `invalid_input` 5/5, `guardrail_injection` 5/5, `out_of_scope` 3/3, `session_reset` 3/6); `sheet_name` giữ nguyên `"Test data"`.
  - Mẫu mặc định **15 cột** (`builtin:default_15_columns`, `case_key` ở cột đầu) hoạt động đồng nhất trên cả **Ordinary** và **Independent** (completed session), bảo toàn tương thích ngược cho `13`/`14` cột và các template/export cũ.
  - Kiểm toán toàn bộ 52/52 turns thực tế xác nhận `card_render_object` và `custom_actual_chatbot_suggestion` là **0/52** trong output cuối của FoodGo (`content_blocks=0/52`, `agent_result.data` chỉ gồm `['reply', 'session_id', 'trace', 'user_id']`; 41/52 tool outputs không bị dựng thành card), đồng thời xác minh đầy đủ cơ chế configurable mapping trên positive/negative fixtures có redact secret và per-turn profile scoping.

---

## 3. Hạn Chế Đã Biết & Ranh Giới Phạm Vi (Honest Limitations)

1. **Dữ liệu `card_render_object` & `custom_actual_chatbot_suggestion` trên FoodGo hiện tại (0/52):** FoodGo hiện chỉ trả văn bản thuần (`reply`) cùng trace tool; chưa có Response Composer trả cấu trúc `cards`/`suggestions`. ViEvals giữ trống trung thực với trạng thái `not_supplied` (không bịa từ tool JSON hay câu hỏi cuối câu trả lời). Hạng mục này được xếp ưu tiên **Phase 8 P0 (`8.1`–`8.4`)**.
2. **13 Pytest warnings hiện hữu:** Được ghi nhận công khai trong log kiểm thử tự động, không che giấu hoặc tắt cảnh báo trong bước closeout.
3. **Các hạng mục chủ động hoãn ngoài MVP Phase 7 (Deferred):** Project Quality/Release Gate (`L05`, `MET11`), Regression Diff / Run Comparison (`UX17`, `MET12`), chatbot thứ 2 (IT Helpdesk), Multi-user RBAC đầy đủ, Streaming/Browser/Custom adapters, triển khai server nội bộ/CI/CD.
4. **Giới hạn vốn có từ các pha trước (bảo toàn trung thực):** Chi phí `Unknown` không có hard cap tài chính tuyệt đối; cỡ mẫu calibration blind review OJT còn nhỏ (~20 case); các file tạo cục bộ phục vụ UAT/evidence không commit vào Git.

---

## 4. Kế Hoạch Bàn Giao Phase 8 — Rich Response & Structured Evaluation (P0)

Theo **Roadmap v2.1** (`docs/product/ROADMAP.md`, `ADD-P74-ROADMAP-V21`), thứ tự ưu tiên ngay sau Phase 7 là **Phase 8 (P0)**:

1. **8.1 FoodGo Structured Response:** Xây dựng Response Composer, hợp đồng có phiên bản `reply` / `cards` / `suggestions`, kiểm chứng giá trị dẫn xuất từ tool, **không phát sinh lời gọi LLM không cần thiết**.
2. **8.2 Rich Card Rendering:** Hiển thị cards / actions / suggestions trên giao diện frontend.
3. **8.3 ViEvals Structured Response Evaluation:** Đánh giá tính đúng đắn schema/field, đối chiếu nguồn (source comparison), kiểm tra nhất quán chéo giữa Text / Card / Suggestion.
4. **8.4 End-to-End UAT:** Kiểm thử nghiệm thu đầu-cuối toàn bộ luồng từ FoodGo đến ViEvals.

### Quy Tắc Khởi Động Phase 8
- Nhánh chuẩn bị sẵn từ `dev` đã xác minh: **`feature/phase-8-rich-response`** (tạo sau khi tích hợp và push `origin/dev` hoàn tất; **0 thay đổi code Phase 8** trong closeout này).
- Bản closeout & Roadmap v2.1 **không ngầm phê duyệt** schema contract cụ thể hay code implementation của Phase 8; mỗi bước (`8.1`–`8.4`) cần lập Intent Contract riêng trước khi thực thi (`FIN15`, `FIN22`).
- Các hạng mục Phase 9+ (Release Gate, Regression Diff / Run Comparison, chatbot thứ 2, CI/CD, RBAC...) được tái lập kế hoạch sau theo nhu cầu OJT/mentor.

### Đường Dẫn Tài Liệu & Bằng Chứng Chính Thức
- Roadmap v2.1: `docs/product/ROADMAP.md`
- Phase Plan: `docs/planning/PHASE_PLAN.md`
- Thiết kế Phase 7: `docs/architecture/PHASE_7_REPORTING_EXPORT_DESIGN.md`
- Hồ sơ đóng pha & bàn giao: `docs/planning/PHASE_7_CLOSEOUT.md`
- Gói bằng chứng closeout (local, không commit Git): `evidence/p074_final_closeout/`
