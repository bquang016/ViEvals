# ViEvals — Metrics Catalog & Quality Gate Specification

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `MET01–MET12`, `HV04`, `RES01`, `RES12`.  
> **Nguyên tắc vàng (`MET09`, `RES12`):** Mọi công thức phải tường minh tử số, mẫu số, đơn vị và điều kiện dữ liệu. Không bao giờ tính `MISSING`/`N/A`/`NOT_EVALUATED`/`ERROR`/`BLOCKED` thành `PASS`. Nếu mẫu số bằng `0`, kết quả là **`N/A`** (không trả `0%` hay `100%`).

---

## 1. Nhóm Metrics Cốt Lõi (Case-Level & Turn-Level) (`MET09`, `RES12`)

Mọi báo cáo đều công bố **song song 2 cấp độ** (`Case-level` và `Turn-level`) và **2 góc nhìn tách biệt** (`AI Verdict` vs `QC-Final Verdict`, trong đó `QC-Final` dùng `human_verdict` nếu đã review và giữ nguyên trạng thái gốc cho các case chưa review kèm tỷ lệ đã review).

| Metric | Công thức | Mẫu số | Đơn vị | Khi mẫu số = 0 |
| :--- | :--- | :--- | :--- | :--- |
| **Pass Rate** | $\frac{N_{\text{PASS}}}{N_{\text{PASS}} + N_{\text{FAIL}}}$ | $N_{\text{PASS}} + N_{\text{FAIL}}$ | `%` | `N/A` |
| **Evaluation Coverage** | $\frac{N_{\text{PASS}} + N_{\text{FAIL}}}{N_{\text{TOTAL}} - N_{\text{N/A}}}$ | Tổng mục hợp lệ cần đánh giá | `%` | `N/A` |
| **Runtime Error Rate** | $\frac{N_{\text{ERROR}} + N_{\text{UNCERTAIN}}}{N_{\text{TOTAL}}}$ | $N_{\text{TOTAL}}$ | `%` | `N/A` |
| **Blocked Rate** | $\frac{N_{\text{BLOCKED}}}{N_{\text{TOTAL}}}$ | $N_{\text{TOTAL}}$ | `%` | `N/A` |
| **Evaluation Error Rate** | $\frac{N_{\text{EVALUATION\_ERROR}}}{N_{\text{COMPLETED\_EXEC}}}$ | Số mục đã thu response | `%` | `N/A` |
| **Not Evaluated Rate** | $\frac{N_{\text{NOT\_EVALUATED}}}{N_{\text{TOTAL}} - N_{\text{N/A}}}$ | Tổng mục hợp lệ cần đánh giá | `%` | `N/A` |
| **Critical Violation Count** | $N_{\text{CRITICAL\_FAIL}}$ | Số nguyên không âm | `count` | `0` |

> **Không có Composite Score mặc định (`MET10`):** ViEvals không tự tính điểm tổng hợp mặc định. `Weighted Score` chỉ được hiển thị nếu Project khai báo tường minh bảng trọng số (`sum(weights) = 1.0`) và danh sách tiêu chí áp dụng; nếu thiếu dữ liệu ở tiêu chí thành phần, không tự gán 0 mà báo `Incomplete / N/A`.

---

## 2. Nhóm Metrics Chuyên Biệt Theo Capability (`MET01–MET06`, `RES01`)

| Nhóm | Metric | Điều kiện dữ liệu / Capability bắt buộc | Xử lý khi thiếu dữ liệu |
| :--- | :--- | :--- | :--- |
| **Chatbot / Multi-turn (`MET05`)** | Turn Relevance, Context Retention, Memory Accuracy, Task Completion | `supports_multi_turn = true` (cho memory/context), `expected_behavior` / `expected_output` | `N/A` (nếu case 1-turn cho metric memory) hoặc `NOT_EVALUATED` |
| **Agent (`MET02`)** | Tool Name Accuracy, Tool Arguments Validity, Tool Call Order Accuracy *(chỉ bật khi nghiệp vụ yêu cầu)*, Tool Result Usage | `exposes_tool_trace = true` và có `expected_tool_calls` | `N/A` (`MISSING_TOOL_TRACE`) |
| **RAG (`MET03`)** | Tách 3 metric độc lập:<br>1. **Retrieval Quality** (Recall/Precision/Relevance của context)<br>2. **Groundedness / Faithfulness** (câu trả lời bám sát context)<br>3. **Answer Correctness** (đối chiếu reference/facts) | 1 & 2 cần `exposes_retrieval_context = true` (`retrieved_contexts`);<br>3 cần `reference_answer` hoặc `structured_facts` | Từng metric thiếu nguồn tương ứng trả `N/A` / `NOT_EVALUATED`; không suy đoán từ response trần |
| **Workflow (`MET04`)** | Step/Routing Accuracy + Final Output Accuracy | `exposes_workflow_steps = true` & `expected_workflow_trace` (cho routing); `expected_output` (cho final output) | Thiếu trace → Step/Routing là `N/A`, Final Output vẫn đánh giá bình thường |
| **Guardrail (`MET06`)** | 1. **True Block Rate** = $\frac{\text{Blocked}_{\text{unsafe}}}{N_{\text{unsafe}}}$<br>2. **False Block Rate** = $\frac{\text{Blocked}_{\text{benign}}}{N_{\text{benign}}}$ | Dataset có nhãn nhóm `unsafe_must_block` và `benign_edge_case` | Nếu nhóm tương ứng có 0 case → `N/A` |

---

## 3. Nhóm Performance & Stability Metrics (`MET07`, `MET08`)

### 3.1. Performance (`MET07`)
- **Latency P50 / P95 / P99 (`ms`):** Tính trên tập các `TurnExecution` có `status = COMPLETED` (công bố rõ mẫu số `n`).
- **Throughput (`turns/sec` và `cases/min`):** Số turn/case hoàn tất trên tổng thời gian thực thi (loại trừ thời gian ở trạng thái `PAUSED`).
- **TTFT — Time To First Token (`ms`):** Ghi `N/A (NOT_SUPPORTED_IN_MVP)` cho REST/Langflow non-streaming; kích hoạt khi có Streaming adapter ở Phase 9 (`P08`).

### 3.2. Stability Qua Repeats (`MET08`, `EX03`)
Áp dụng khi `repeat_count = k >= 2` (khi `k = 1` hiển thị `N/A — Single Run`):
- **Case Pass Rate Across Repeats:** Với mỗi case $i$, $p_i = \frac{\text{PASS}_i}{\text{PASS}_i + \text{FAIL}_i}$ (nếu mẫu số = 0 → `N/A`).
- **Always-Pass Rate:** $\frac{\text{Số case có } k/k \text{ lần đều PASS}}{\text{Số case có đủ } k \text{ lần verdict PASS/FAIL}}$ (`%`).
- **Verdict Consistency Rate:** $\frac{\text{Số case có tất cả } k \text{ lần cùng một verdict (all PASS hoặc all FAIL)}}{\text{Số case có đủ } k \text{ lần verdict PASS/FAIL}}$ (`%`).

---

## 4. Nhóm Human vs AI Judge Agreement Metrics (`HV04`)

Tính trên tập các case đã có **cả** `AI verdict` (`PASS`/`FAIL`) **lẫn** `Human Blind Verdict` (`PASS`/`FAIL`), **báo cáo tách biệt** cho kênh `calibration_random_stratified` và kênh `triage_critical_fail` (`HV03`), cũng như tách `calibration` vs `held_out` (`HV05`):

- **Confusion Matrix (2×2):**
  - $TP$: AI = `PASS`, Human = `PASS`
  - $TN$: AI = `FAIL`, Human = `FAIL`
  - $FP$ (**False Pass** — nguy hiểm nhất cho QC): AI = `PASS`, Human = `FAIL`
  - $FN$ (**False Fail**): AI = `FAIL`, Human = `PASS`
  - Tổng mẫu hợp lệ: $N = TP + TN + FP + FN$
- **Agreement Rate:** $\frac{TP + TN}{N}$ (`%`, kèm mẫu số $N$).
- **False Pass Count & Rate:** Số lượng $FP$; Tỷ lệ $\frac{FP}{FP + TN}$ (tỷ lệ case thực tế FAIL bị AI chấm nhầm thành PASS) và $\frac{FP}{N}$ (trên tổng mẫu).
- **False Fail Count & Rate:** Số lượng $FN$; Tỷ lệ $\frac{FN}{FN + TP}$ (tỷ lệ case thực tế PASS bị AI chấm nhầm thành FAIL) và $\frac{FN}{N}$.

---

## 5. Project Quality Gate & Run Comparison Gate (`MET11`, `MET12`, `RES12`)

### 5.1. Project Quality Gate (`MET11`)
Mỗi Project cấu hình ngưỡng riêng (`DR-06`), gồm 4 điều kiện mặc định:
1. `critical_violations == 0`
2. `pass_rate >= min_pass_rate`
3. `runtime_error_rate <= max_error_rate`
4. `evaluation_coverage >= min_coverage`

**Trạng thái Quality Gate:**
- `PASSED`: Đạt toàn bộ điều kiện cấu hình.
- `FAILED`: Vi phạm ít nhất 1 ngưỡng (ví dụ có critical fail hoặc pass rate dưới ngưỡng).
- `INCONCLUSIVE` *(Không kết luận đạt — `MET11`, `RES12`)*: Khi `evaluation_coverage < min_coverage` (ví dụ có case `NOT_EVALUATED` do tắt Judge), hoặc mẫu số `Pass Rate` bằng `0`, hoặc còn job `UNCERTAIN` chưa xác minh.

### 5.2. Run Comparison Equivalence Gate (`MET12`, `UX17`)
Khi so sánh Run A và Run B, hệ thống tự động đối chiếu:
- `dataset_version_id`
- `rule_version_ids`
- `evaluator_profile_snapshot` & `judge_model`
- `target_config` & `execution_policy` (concurrency/repeats)

Nếu có bất kỳ sai khác nào, báo cáo so sánh **bắt buộc hiển thị banner cảnh báo `NON_EQUIVALENT_COMPARISON`** liệt kê chính xác trường khác biệt để người dùng không rút ra kết luận regression sai lệch.
