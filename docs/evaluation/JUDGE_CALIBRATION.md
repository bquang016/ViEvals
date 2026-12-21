# ViEvals — Judge Calibration & Blind Review Plan

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `HV01–HV06`, `UX15`, `RES10`, `RES11`.

---

## 1. Mục Tiêu & Giới Hạn Thống Kê (`HV06`, `RES10`)

- **Mục tiêu OJT:** Đạt **`Agreement >= 80%`** giữa LLM-as-a-Judge và QC chấm độc lập trên **khoảng 20 testcase** thuộc tập kiểm chứng độc lập (`held_out`).
- **Tuyên bố minh bạch bắt buộc (`RES10`):**
  - Mốc `>= 80%` trên ~20 case là **ngưỡng nghiệm thu OJT ở quy mô mẫu nhỏ**, **KHÔNG** suy rộng thành bằng chứng chất lượng thống kê cho toàn bộ dataset sản xuất.
  - Mọi báo cáo calibration phải luôn đi kèm: **cỡ mẫu ($N$)**, **Confusion Matrix**, **False Pass count & rate**, **False Fail count & rate**, và phần ghi chú rõ **giới hạn cỡ mẫu**.

---

## 2. Quy Trình Blind Review Độc Lập (`HV01`, `HV02`, `UX15`, `RES11`)

1. **Nguyên tắc mù đơn (Blind Review):**
   - API `GET /api/v1/runs/{run_id}/review-queue` khi `was_blind = true` **loại bỏ hoàn toàn** `ai_verdict`, `ai_score`, `ai_reason` khỏi response trước khi QC submit.
   - QC chỉ nhìn thấy: hội thoại đầu vào, expected behavior/output, rule references, actual response và trace (nếu có).
2. **Submit & Lịch Sử Bất Biến:**
   - Khi QC nhấn Submit, hệ thống ghi bản ghi `human_reviews` bất biến (`was_blind = true`, `human_verdict`, `reason`, `submitted_at`).
   - Sau khi submit, UI mới hiển thị đối chiếu với `ai_verdict` và `ai_reason`.
   - Nếu QC cập nhật quyết định sau khi xem lại bằng chứng, hệ thống tạo bản ghi `human_reviews` mới liên kết `supersedes_review_id` và ghi `audit_logs`; **`AI verdict` gốc tuyệt đối không bao giờ bị ghi đè** (`HV02`, `RES11`).

---

## 3. Chiến Lược Lấy Mẫu & Tách Kênh Báo Cáo (`HV03`, `HV05`)

### 3.1. Tách 2 Kênh Lấy Mẫu (`HV03`)
| Kênh (`review_channel`) | Cách lấy mẫu | Mục đích | Quy tắc báo cáo |
| :--- | :--- | :--- | :--- |
| **`calibration_random_stratified`** | Lấy mẫu ngẫu nhiên phân tầng (Random + Stratified) theo `business_domain` / `suite` / loại tiêu chí. | Đo lường khách quan Agreement, False Pass, False Fail của Judge. | Dùng làm nguồn chính tính chỉ số Calibration & OJT Gate. |
| **`triage_critical_fail`** | Ưu tiên các case có `critical FAIL`, `FAIL`, `NOT_EVALUATED`, hoặc `EVALUATION_ERROR`. | Giúp QC nhanh chóng điều tra lỗi thật và hoàn thiện verdict vận hành. | **Báo cáo tách riêng**; không gộp chung vào mẫu ngẫu nhiên khi tính Agreement để tránh thiên lệch mẫu (selection bias). |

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
