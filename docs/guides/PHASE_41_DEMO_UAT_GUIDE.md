# ViEvals Phase 4.1 — Hướng Dẫn Demo & UAT Cho QA/QC (Bản Đơn Giản Hóa UX)

> **Phạm vi hiện tại (Phase 4.1 — Mock/Offline Only):**
> - Thực thi **100% Mock / Offline** (`$0`, không gọi API thật hay dữ liệu nội bộ công ty, **LLM Judge đang TẮT**).
> - Hệ thống hiển thị **trạng thái thực thi** (ví dụ: *Đã nhận phản hồi*, *Lỗi thực thi*, *Bị chặn*), **chưa chấm điểm PASS/FAIL** (thuộc Phase 5) và chưa thu thập trace Langfuse (thuộc Phase 4.2).
> - Hành trình cốt lõi dành cho QA/QC mới: **Nhập Excel → Kiểm tra & Lưu → Xuất bản phiên bản cố định → Chọn Mock Chatbot → Chạy kiểm thử → Đối chiếu Đầu vào / Kỳ vọng / Phản hồi thực tế**.

---

## 1. Hướng Dẫn Từng Bước (5 Phút Làm Quen)

### Bước 1: Mở hệ thống & Chọn Dự án
1. Đảm bảo PostgreSQL 16, Redis 7, Backend FastAPI, Worker (`python -m vieval_worker.main`) và Frontend Vite đang chạy cục bộ.
2. Đăng nhập bằng tài khoản cục bộ, chọn ngôn ngữ **Tiếng Việt (VI)** ở góc trên (có thể đổi sang EN bất kỳ lúc nào).
3. Ở thanh bên trái, chọn một **Dự án (Project)** (hoặc tạo dự án mới ở mục **Projects**).

### Bước 2: Đảm bảo đã có Mock Chatbot (Targets)
1. Vào mục **Targets** → bấm **Tạo Target** (nếu chưa có):
   - Đặt tên dễ nhớ (vd: `Mock Chatbot Mẫu`), chọn `REST`, môi trường `test`, URL giả lập cục bộ `http://127.0.0.1:19999/chat`.
   - Lưu để tạo **Target Version v1**.

### Bước 3: Nhập bộ câu hỏi từ Excel & Xuất bản phiên bản cố định (Datasets)
1. Vào mục **Datasets** → tạo Dataset mới (hoặc chọn Dataset bản nháp hiện có).
2. Bấm **Trình nhập dữ liệu**:
   - **Bước 1:** Tải file mẫu `.xlsx` (nếu cần) hoặc chọn file Excel tổng hợp của bạn.
   - **Bước 2:** Kiểm tra ánh xạ 5 cột chính (`external_case_key`, `title`, `turn_index`, `input_payload`, `expected_behavior`). Các cột nâng cao được thu gọn sẵn trong mục *Cột nâng cao / tùy chọn*.
   - **Bước 3:** Xem số dòng hợp lệ / lỗi và bấm **Xác nhận & Lưu các dòng hợp lệ**.
3. Nếu muốn thêm/sửa từng test case bằng tay: bấm **Thêm Test Case** hoặc **Chỉnh sửa**. Bạn chỉ cần điền **Mã Case**, **Tiêu đề**, **Câu hỏi gửi tới chatbot** và **Hành vi kỳ vọng**; các tùy chọn nâng cao (Biến, Persona, Fixture, Expected Output JSON, Assertions, Rules) được thu gọn gọn gàng bên dưới.
4. Khi đã kiểm tra xong danh sách câu hỏi, bấm **Xuất bản Snapshot** → **Xác nhận Xuất bản**:
   - *Ý nghĩa:* Chốt khóa toàn bộ test case thành một phiên bản cố định để lần chạy kiểm thử không bị thay đổi giữa chừng. Muốn sửa sau này, chỉ cần bấm **Bản nháp mới**.
5. Ngay sau khi xuất bản, bấm nút **Chuyển sang Chạy kiểm thử (Runs) →** ngay trên thanh công cụ.

### Bước 4: Tạo & Chạy kiểm thử với Mock Chatbot (Runs)
1. Trong mục **Chạy kiểm thử (Runs)**, bấm **Tạo lần chạy mới**.
2. Điền 4 thông tin cơ bản:
   - **Tên lần chạy** (vd: `Kiểm thử nhanh bộ câu hỏi mẫu`)
   - **Chế độ chạy:** giữ mặc định **Chạy Mock Chatbot ($0)**
   - **Phiên bản Dataset đã xuất bản:** chọn phiên bản vừa chốt ở Bước 3
   - **Chatbot mục tiêu (Mock Target):** chọn `Mock Chatbot Mẫu — v1`
   - *(Mục "Tùy chọn nâng cao" như số lần lặp, song song, retry, ngân sách, xác nhận manual fixture được thu gọn sẵn với giá trị mặc định an toàn.)*
3. Bấm **1. Kiểm tra trước khi chạy (Preflight)** → xác nhận trạng thái **Sẵn sàng chạy** (kiểm tra 0 gọi mạng).
4. Bấm **2. Tạo & Bắt đầu chạy**.

### Bước 5: Theo dõi tiến độ & Đối chiếu Đầu vào / Kỳ vọng / Phản hồi thực tế
1. Nhấn vào dòng lần chạy vừa tạo để mở màn hình chi tiết:
   - Thanh tiến độ và 4 ô đếm (*Lượt đã nhận phản hồi*, *Số Test Case*, *Lỗi / Bị chặn*, *Chưa chắc chắn / Đã hủy*) hiển thị ngay ở đầu trang cùng nhãn **Chưa chấm điểm · Judge tắt**.
   - Các thông tin kỹ thuật chuyên sâu (Run ID, Snapshot Hash, Phân loại chi phí, Concurrency Peak, Luồng sự kiện bền vững) được thu gọn mặc định trong mục **Chi tiết kỹ thuật & Luồng sự kiện chẩn đoán** — bấm để mở khi cần debug.
2. Ở cột **Danh sách Test Case đã chạy**, chọn một Test Case bất kỳ.
3. Ở khung bên phải, đối chiếu trực quan từng lượt hội thoại theo đúng 3 khối rõ ràng:
   - **Đầu vào đã gửi (Input):** Câu hỏi thực tế đã gửi tới chatbot.
   - **Kỳ vọng (Expected):** Hành vi kỳ vọng / dữ liệu kỳ vọng đóng băng từ phiên bản Dataset đã chốt. Nếu test case không cấu hình kỳ vọng (hoặc không có dữ liệu kỳ vọng), hệ thống hiển thị trung thực **`Không có dữ liệu kỳ vọng`** (tuyệt đối không tự suy diễn).
   - **Phản hồi thực tế (Actual Output):** Câu trả lời mock nhận về từ chatbot.
   - *(Metadata của request, bằng chứng provenance và lịch sử thử gọi nằm trong mục thu gọn **Metadata & Chi tiết kỹ thuật** ngay dưới mỗi lượt.)*

---

## 2. Giới Hạn Đã Biết (Phase 4.1 Conditional Acceptance)

- **Chưa có tự động chấm PASS/FAIL:** Trạng thái `Đã nhận phản hồi` chỉ có nghĩa là chatbot đã trả lời thành công về mặt kỹ thuật, chưa đánh giá đúng/sai nghiệp vụ (Phase 5).
- **Chế độ Live đang khóa:** Chỉ cho phép chạy `mock` hoặc `offline` (`$0`).
- **Manual Fixture Safety Guard & Nợ kỹ thuật Fixture:** Khi một case dùng fixture yêu cầu thủ công (`manual_required` hoặc fixture có side-effect/cần recovery nâng cao), hệ thống yêu cầu xác nhận `manual_fixture_acknowledged=true` và **tuyệt đối không tự động gọi hook setup hay teardown** (bảo toàn trạng thái `manual_acknowledged` và không trừ ngân sách request). Khôi phục tự trị nâng cao cho fixture phức tạp là nợ kỹ thuật được phê duyệt cho giai đoạn sau OJT.

---

## 3. Danh Sách Kiểm Thử Thủ Công (Manual UAT Checklist Cho Người Dùng)

- [ ] **UAT-01 (Tiếng Việt nhất quán):** Bật chế độ `VI`, kiểm tra màn hình Datasets → Trình nhập Excel → Chỉnh sửa Case → Xuất bản → Runs → Chi tiết lượt đều hiển thị tiếng Việt rõ ràng; chuyển thử sang `EN` vẫn hoạt động bình thường.
- [ ] **UAT-02 (Form đơn giản trước, nâng cao sau):** Mở *Thêm Test Case* và *Tạo lần chạy mới* — xác nhận câu hỏi/kỳ vọng và chọn Dataset/Mock Target nằm ngay trên cùng; mục *Tùy chọn nâng cao* thu gọn mặc định, mở ra vẫn dùng được đầy đủ và chuyển qua *JSON nâng cao* không mất dữ liệu.
- [ ] **UAT-03 (Luồng Excel → Publish → Run):** Nhập 1 file Excel tổng hợp mẫu (có 1 case có `expected_behavior` và 1 case để trống `expected_behavior`), lưu, xuất bản Snapshot, bấm nút *Chuyển sang Chạy kiểm thử (Runs)*, tạo và chạy Mock Run.
- [ ] **UAT-04 (Đối chiếu Input / Expected / Actual):** Mở kết quả Run vừa chạy, kiểm tra case có kỳ vọng hiển thị đủ 3 khối **Đầu vào đã gửi**, **Kỳ vọng**, **Phản hồi thực tế**; kiểm tra case không có kỳ vọng hiển thị rõ **`Không có dữ liệu kỳ vọng`**; mở mục *Chi tiết kỹ thuật & Luồng sự kiện chẩn đoán* thấy đủ sự kiện và thông số.
- [ ] **UAT-05 (Pause / Resume / Cancel):** Thử bấm *Tạm dừng* → *Tiếp tục* hoặc *Hủy lần chạy* trên một Run mock nhiều case, xác nhận trạng thái và bộ đếm cập nhật chính xác.
- [ ] **UAT-06 (Workspace nhiều tab kiểu IDE — `WS01–WS06`):**
  1. Mở đồng thời tab **Datasets** và **Chạy kiểm thử (Runs)**, bấm biểu tượng *Mở trong tab riêng* trên một dòng Run để mở tab chi tiết độc lập (bấm lại không tạo tab trùng).
  2. Nhập từ khóa lọc ở tab Runs, chuyển sang tab khác rồi quay lại — xác nhận từ khóa lọc & vị trí cuộn vẫn được giữ nguyên.
  3. Bấm biểu tượng *Ghim tab* trên tab chi tiết Run, sau đó mở menu `⋯` cạnh thanh tab → chọn *Đóng tất cả tab chưa ghim* — xác nhận tab đã ghim được giữ lại.
  4. Mở modal *Tạo lần chạy mới* (chưa lưu) rồi bấm `×` đóng tab — xác nhận hộp thoại cảnh báo *"Tab đang có thay đổi chưa lưu"* xuất hiện và bấm *Quay lại* không làm mất dữ liệu.
  5. Nhấn `F5` tải lại trang — xác nhận các tab đã mở của đúng dự án được khôi phục gọn gàng; đổi sang dự án khác xác nhận không lẫn tab giữa các dự án.
