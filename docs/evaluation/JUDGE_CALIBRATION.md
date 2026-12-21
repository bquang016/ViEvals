# ViEvals — Judge Calibration & Blind Review Plan

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `HV01–HV06`, `UX15`, `RES10`, `RES11`.

---

## 1. Mục Tiêu, Giới Hạn Thống Kê & Single-User MVP Limitation (`HV06`, `RES10`, `R04`)

- **Mục tiêu OJT:** Đạt **`Agreement >= 80%`** giữa LLM-as-a-Judge và QC chấm độc lập trên **khoảng 20 testcase** thuộc tập kiểm chứng độc lập (`held_out`).
- **Tuyên bố minh bạch bắt buộc (`RES10`, `R04`):**
  - Mốc `>= 80%` trên ~20 case là **ngưỡng nghiệm thu OJT ở quy mô mẫu nhỏ**, **KHÔNG** suy rộng thành bằng chứng chất lượng thống kê cho toàn bộ dataset sản xuất.
  - **Single-User MVP Limitation (`R04`):** Ở giai đoạn MVP cá nhân (`P04`), cùng một người dùng có thể vừa cấu hình rubric/chạy run vừa thực hiện blind review. Vì vậy hệ thống không thể đảm bảo độc lập tuyệt đối ở mức tổ chức như mô hình đa reviewer; quy trình bắt buộc ghi nhận rõ giới hạn này trong báo cáo calibration và tách vai trò `QA`/`Reviewer` ở Phase 9 (`SEC02`).
  - Mọi báo cáo calibration phải luôn đi kèm: **cỡ mẫu ($N$)**, **Confusion Matrix**, **False Pass count & rate**, **False Fail count & rate**, và phần ghi chú rõ **giới hạn cỡ mẫu & single-user**.

---

## 2. Quy Trình Blind Review, Chống Leakage & Truy Vết Phiên Bản (`HV01`, `HV02`, `UX15`, `RES11`, `R04`)

1. **Liên kết phiên bản & phạm vi (`R04`):**
   - Mọi bản ghi `human_reviews` bắt buộc gắn chặt với: `evaluation_run_id`, `run_snapshot_hash`, phạm vi đánh giá (`review_scope`: `case` / `turn` / `criterion`), và `criterion_code` (nếu chấm cấp tiêu chí). Nhờ đó khi chạy **re-evaluation**, lịch sử review cũ không bị gán nhầm vào lần đánh giá mới.
2. **Chống rò rỉ nhãn AI (Anti-Leakage Controls — `R04`):**
   - **Review Queue API (`GET /review-queue`):** Khi `was_blind = true` và chưa có `original_blind_verdict`, backend **cắt bỏ hoàn toàn** `ai_verdict`, `ai_score`, `ai_reason`, `ai_category` khỏi JSON payload.
   - **Queue Filter & Sorting:** Cấm lọc hoặc sắp xếp hàng đợi `calibration_random_stratified` theo `ai_verdict` hoặc `ai_score` để không làm lộ ngầm kết quả AI qua thứ tự hiển thị.
   - **Results Explorer & Exports:** Trong lúc một `evaluation_run` đang mở phiên Blind Calibration cho reviewer, màn hình `/results` và file export của phiên blind phải ẩn hoặc đánh dấu rõ trạng thái `BLIND_LOCKED` cho các case chưa submit để tránh leakage chéo qua tab khác.
3. **Immutable Original Blind Verdict vs Post-Reveal Edits (`HV02`, `RES11`, `R04`):**
   - Bản ghi submit đầu tiên trong chế độ blind được gắn cờ **`is_original_blind = true`** (bất biến vĩnh viễn) — **chỉ bản ghi này mới được dùng để tính Calibration Agreement & False Pass/Fail**.
   - Sau khi submit, UI mới mở khóa `ai_verdict` và `ai_reason`. Nếu QC chỉnh sửa lại kết luận sau khi đã thấy AI verdict, hệ thống tạo bản ghi mới với **`is_post_reveal_edit = true`** và `supersedes_review_id` (dùng cho `QC-Final Verdict` vận hành, **tuyệt đối không thay thế `original_blind_verdict`** trong thống kê calibration).
   - **`AI verdict` gốc tuyệt đối không bao giờ bị ghi đè.**
4. **Điều kiện bằng chứng cho Human QC (`R04`):**
   - QC muốn ghi nhận `QC-Final = PASS` phải xác nhận đã có đủ bằng chứng cho mọi tiêu chí `required`/`critical` áp dụng; không cho phép override thành `PASS` khi thiếu bằng chứng bắt buộc.

---

## 3. Chiến Lược Lấy Mẫu & Tách Kênh Báo Cáo (`HV03`, `HV05`, `R04`)

### 3.1. Tách 2 Kênh Lấy Mẫu (`HV03`)
| Kênh (`review_channel`) | Cách lấy mẫu | Mục đích | Quy tắc báo cáo |
| :--- | :--- | :--- | :--- |
| **`calibration_random_stratified`** | Lấy mẫu ngẫu nhiên phân tầng (Random + Stratified) theo `business_domain` / `suite` / loại tiêu chí, **không lọc theo `ai_verdict`**. | Đo lường khách quan Agreement, False Pass, False Fail của Judge (chỉ dùng `is_original_blind = true`). | Dùng làm nguồn duy nhất tính chỉ số Calibration & OJT Gate. |
| **`triage_critical_fail`** | Ưu tiên các case có `critical FAIL`, `FAIL`, `NOT_EVALUATED`, hoặc `EVALUATION_ERROR`. | Giúp QC nhanh chóng điều tra lỗi thật và hoàn thiện verdict vận hành. | **Báo cáo tách riêng**; **tuyệt đối không tính như mẫu blind đại diện** và không gộp vào Agreement mẫu ngẫu nhiên để tránh selection bias. |

### 3.2. Tách Biệt Tập Calibration vs Tập Held-Out (`HV05`, `RES10`)
- **Calibration Set (`dataset_split = 'calibration'`):** Dùng trong quá trình tinh chỉnh rubric, prompt Judge, và few-shot/structured instructions.
- **Held-Out Set (`dataset_split = 'held_out'`):** Đóng băng hoàn toàn trong lúc tinh chỉnh Judge; chỉ chạy kiểm chứng cuối cùng để đo Agreement OJT (`~20 case`) nhằm tránh overfitting rubric vào ví dụ đã biết.

---

## 4. Vòng Lặp Hiệu Chỉnh (Calibration Loop)

```mermaid
flowchart LR
    A["1. Chia Calibration Set & Held-Out Set (HV05)"] --> B["2. Chạy Judge trên Calibration Set"]
    B --> C["3. QC thực hiện Blind Review (HV01)"]
    C --> D["4. Phân tích Confusion Matrix & False Pass (HV04)"]
    D --> E{"False Pass cao / Agreement thấp?"}
    E -- "Có" --> F["5. Tinh chỉnh Rubric / Prompt / Rule Context (không nhìn Held-Out)"]
    F --> B
    E -- "Đạt ổn định" --> G["6. Chạy kiểm chứng 1 lần trên Held-Out Set (~20 case)"]
    G --> H["7. Xuất Báo cáo Calibration + Giới hạn cỡ mẫu (HV06, RES10)"]
```

### Xử lý False Pass ưu tiên cao
Trong kiểm thử QC, **False Pass** (bot sai nhưng Judge chấm `PASS`) nguy hiểm hơn False Fail. Do đó, ngay cả khi Agreement đạt `>= 80%`, mọi ca False Pass đều phải được phân loại nguyên nhân (thiếu rule context, rubric mơ hồ, judge bị đánh lừa bởi giọng điệu tự tin của bot, hoặc thiếu deterministic check) và bổ sung deterministic assertion nếu có thể (`EV08`).
