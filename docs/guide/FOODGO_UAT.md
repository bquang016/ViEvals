# Hướng dẫn nhanh cho QC — Kiểm thử chatbot thật trên ViEvals

> **Giao diện ViEvals:** `http://127.0.0.1:5178` (Backend API `http://127.0.0.1:8100`)  
> **Workbook mẫu 40 ca:** `C:\Users\buida\VinsmartFuture\FoodGo_UAT_40_TestCases.xlsx` (40 hội thoại, 52 lượt, 0 blocking).

## 1. Khởi động nhanh (1 lệnh)
Đảm bảo FoodGo (`http://127.0.0.1:8000` và Langflow `http://127.0.0.1:7860`) đang chạy, sau đó khởi động ViEvals:
```powershell
cd C:\Users\buida\VinsmartFuture\ViEvals
docker compose --env-file .env --env-file .env.uat -f infrastructure\docker-compose.yml up -d
```

## 2. Quy trình 5 bước trên giao diện tiếng Việt (`Kiểm thử mới`)
1. **Chọn hoặc tạo Dự án:** đăng nhập `http://127.0.0.1:5178` → mở mục **Kiểm thử mới** → chọn dự án có sẵn hoặc tạo nhanh.
2. **Kết nối Chatbot:** chọn Target có sẵn hoặc bấm **Tạo chatbot nhanh**:
   - Với Langflow trên máy host Windows: chọn loại `Langflow`, dán URL đầy đủ dạng `http://host.docker.internal:7860/api/v1/run/<FLOW_ID>` (ví dụ FoodGo: `http://host.docker.internal:7860/api/v1/run/0634d967-34ca-47fb-9e1e-5160ca33a525`).
3. **Chọn hoặc tải Excel:** chọn bộ dữ liệu đã xuất bản hoặc tải trực tiếp tệp `.xlsx` → hệ thống tự nhận diện 40 hội thoại / 52 lượt / 0 blocking → bấm **Lưu & Xuất bản Snapshot**.
4. **Chọn cách chấm điểm:**
   - **Theo quy tắc:** chỉ chấm quy tắc tất định (tắt AI Judge).
   - **AI chấm điểm** hoặc **Kết hợp quy tắc và AI:** chọn Provider (API Key đã mã hóa trong **Shared Providers**) và Model từ danh sách đã khám phá (không nhập tay ID).
5. **Rà soát và chạy:** bấm **Tạo và bắt đầu kiểm thử**. Quá trình chạy và chấm điểm diễn ra bền vững trên worker nền — bạn có thể đóng hoặc tải lại trang mà không làm trùng lượt chấm.

## 3. Đọc kết quả, Trace và xử lý lỗi thường gặp
- **Xem kết quả:** mở Run → lọc theo `PASS` / `FAIL` / `Chưa đánh giá` / `Lỗi chấm điểm`. Mỗi lượt hiển thị rõ **Đầu vào đã gửi**, **Kỳ vọng**, **Phản hồi thực tế**, **Đánh giá tự động** (kèm lý do) và **Trace**. Chi tiết kỹ thuật / JSON được thu gọn mặc định.
- **Chấm điểm lại không gọi lại bot:** bấm **Chấm điểm** trên màn hình Run để chạy lại đánh giá trên phản hồi đã lưu (0 lần gọi chatbot).
- **Trace của FoodGo:** FoodGo hiện chưa bật Langfuse; nếu chưa cấu hình nguồn Trace thật có correlation theo phiên, hệ thống hiển thị trung thực **Không tìm thấy trace / Chưa cấu hình** và các tiêu chí yêu cầu `tool_trace` trả về **Chưa đánh giá** (không bao giờ báo `PASS` giả).
- **Lỗi phổ biến:**
  - `TIMEOUT_UNKNOWN`: chatbot phản hồi quá thời gian chờ — kiểm tra Langflow/LLM hoặc tăng timeout trong phần **Nâng cao**.
  - `AUTH_FAILED` (401/403): cập nhật lại API Key trong mục **Shared Providers** rồi bấm **Làm mới danh sách Model**.
