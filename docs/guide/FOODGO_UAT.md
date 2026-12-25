# Hướng dẫn UAT Thực tế — Kiểm thử FoodGo bằng ViEvals (Tiếng Việt)

> **Phiên bản:** Phase 5.2 Closeout (`VIEVALS-P05.2-UAT-CLOSEOUT`)  
> **Đối tượng:** QA/QC thực hiện kiểm thử tự động chatbot **FoodGo** (Mock `$0` mặc định hoặc LLM thật có opt-in + Mock Tools) trên môi trường cục bộ bằng giao diện No-code tiếng Việt của **ViEvals**.  
> **Workbook UAT 40 ca đi kèm:** `C:\Users\buida\VinsmartFuture\FoodGo_UAT_40_TestCases.xlsx` (SHA-256 `b2d5c4017cdd64e2fb1eccb8475fd3eaf6aa4f9910013acb002a93becdcf6ab6`; 40 hội thoại / 52 lượt / 0 blocking / 52 hợp lệ, 3 sheets: `PRECONDITIONS`, `Test data`, `Traceability`).

---

## 0. Luồng nhanh 5 bước cho QC trên giao diện tiếng Việt (`Kiểm thử mới`)

1. **Mở ViEvals:** truy cập `http://127.0.0.1:5178` và đăng nhập tài khoản nội bộ.
2. **Mở mục `Kiểm thử mới`:** chọn dự án hiện có (hoặc tạo nhanh ngay trên màn hình) và chọn chatbot (Target) — có thể tạo nhanh Target Mock/REST/Langflow ngay tại Bước 1.
3. **Chọn hoặc tải Workbook Excel:** chọn dataset đã Publish hoặc tải trực tiếp tệp gốc `FoodGo_UAT_40_TestCases.xlsx` ngay tại Bước 2 (hệ thống tự nhận diện 40 hội thoại / 52 lượt / 0 blocking, ẩn cấu hình nâng cao) → nhấn **Lưu & Xuất bản Snapshot**.
4. **Chọn cách chấm điểm:** chọn **Theo quy tắc** (mặc định `$0`, tắt AI Judge), **AI chấm điểm**, hoặc **Kết hợp quy tắc và AI** (chọn Provider & Model đã khám phá từ danh sách động — không nhập tay ID; Mock Offline `$0` mặc định, Live Judge yêu cầu opt-in & xác nhận giới hạn chi phí).
5. **Rà soát & Chạy:** nhấn **Kiểm tra Preflight** (tùy chọn) → **Tạo và bắt đầu kiểm thử**. Hệ thống thực hiện Preflight thật, chạy Run trên Dramatiq worker, tự động kích hoạt chấm điểm ngay khi Run hoàn tất, và hiển thị nút **Xem chi tiết kết quả & Trace** (Input / Expected / Actual / Verdict / Reason / Trace).

---

## 1. Kiến trúc & Nguyên tắc an toàn trước khi chạy

- **Mặc định an toàn (`$0` / Offline):**
  - **LLM-as-Judge mặc định TẮT (`OFF`)**. Khi muốn dùng Live Judge, QC phải chủ động bật cờ môi trường `VIEVALS_ALLOW_LIMITED_LIVE_JUDGE=true`, khai báo origin được phép (`VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS`), chọn chế độ **Live LLM Judge** trên UI, xác nhận cảnh báo chi phí và nhập giới hạn số lượt gọi (`max_judge_requests`).
  - **Không bao giờ dán API Key vào chat/tài liệu.** API Key luôn được nhập qua biểu mẫu bảo mật trên giao diện **Shared Providers** (mã hóa AES-256-GCM trong PostgreSQL) hoặc tham chiếu biến môi trường (`env_ref`).
  - **Chấm điểm lại (Re-evaluation) tuyệt đối không gọi lại chatbot (0 replay):** Hệ thống đánh giá trên phản hồi & trace đã lưu.
- **Minh bạch nguồn Trace của FoodGo:**
  - FoodGo hiện **không bật Langfuse**; máy chủ Mock Tools (`http://127.0.0.1:8000`) chỉ ghi nhận log gọi công cụ qua `GET /mock/traces` (`trace_id`, `path`, `method`, `status`, `duration_ms`), không có internal LLM span hay correlation tự động theo `session_id`.
  - Khi tiêu chí `tool_trace` là bắt buộc (`required`/`critical`) mà lượt chạy chưa có trace hợp lệ, ViEvals trả về **`NOT_EVALUATED`** (không bao giờ đánh `PASS` giả) và loại trừ khỏi mẫu số `Pass Rate = PASS / (PASS + FAIL)`.

---

## 2. Khởi động hạ tầng cục bộ (từng bước)

Mở các cửa sổ PowerShell riêng tại máy cục bộ:

### Bước 2.1 — Khởi động PostgreSQL 16 & Redis 7 (Docker)
```powershell
cd C:\Users\buida\VinsmartFuture\ViEvals
docker compose -f infrastructure\docker-compose.yml up -d postgres redis
```

### Bước 2.2 — Khởi động FoodGo Mock Tools (`:8000`) & Langflow (`:7860`)
```powershell
# Terminal 1: FoodGo Mock Tools (0 chi phí)
cd C:\Users\buida\VinsmartFuture\FoodGo
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```
```powershell
# Terminal 2: Langflow (nếu chạy target FoodGo live)
cd C:\Users\buida\VinsmartFuture\FoodGo
langflow run --host 127.0.0.1 --port 7860
```
Kiểm tra nhanh sức khỏe:
- `http://127.0.0.1:8000/health` → `{"status":"ok",...}`
- `http://127.0.0.1:8000/mock/traces` → danh sách trace gọi tool gần nhất.

### Bước 2.3 — Khởi động ViEvals Backend (`:8008`), Dramatiq Worker & Frontend (`:5178`)
> **Hoặc chạy toàn bộ ViEvals qua Docker Compose (`:5178` / API `:8100`):** đặt các biến opt-in bên dưới trong file `.env.uat` cục bộ (gitignored, tách khỏi `.env` mặc định `$0` để không ảnh hưởng pytest) rồi chạy `docker compose --env-file .env --env-file .env.uat -f infrastructure\docker-compose.yml up -d --build`. `infrastructure\docker-compose.yml` giữ mặc định `false`/rỗng (`$0`).

Thiết lập biến môi trường tối thiểu (chỉ bật `VIEVALS_ALLOW_LIMITED_LIVE_JUDGE=true` khi bạn chủ động muốn chạy Live Judge):
```powershell
cd C:\Users\buida\VinsmartFuture\ViEvals
$env:VIEVALS_DATABASE_URL = "postgresql+psycopg://vieval_user:vieval_local_dev_only@127.0.0.1:5438/vieval"
$env:VIEVALS_REDIS_URL = "redis://127.0.0.1:6388/0"
$env:VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION = "true"   # Chỉ bật khi chạy live FoodGo target
$env:VIEVALS_ALLOW_LIMITED_LIVE_JUDGE = "true"       # Chỉ bật khi dùng Live LLM Judge
$env:VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS = "https://blue-llm.up.railway.app"
$env:VIEVALS_ALLOWED_LOCAL_ORIGINS = "http://127.0.0.1:7860,http://127.0.0.1:8000"

# Chạy migration mới nhất
cd backend; ..\.venv\Scripts\python.exe -m alembic upgrade head; cd ..

# Terminal 3: Backend API
.venv\Scripts\python.exe -m uvicorn vieval_backend.app:create_app --factory --host 127.0.0.1 --port 8008

# Terminal 4: Dramatiq Worker (xử lý cả execution_jobs & evaluation_jobs)
.venv\Scripts\python.exe -m vieval_worker.main

# Terminal 5: Frontend UI
cd frontend; npm run dev -- --host 127.0.0.1 --port 5178
```
Mở trình duyệt tại **`http://127.0.0.1:5178`** và đăng nhập bằng tài khoản local đã khởi tạo (`vieval-admin bootstrap-user`).

---

## 3. Cấu hình Target & Provider Secret trên Giao diện (No-code)

### 3.1. Tạo Dự án & Cấu hình Provider cho Live Judge
1. Mở mục **Dự án (Projects)** → tạo hoặc chọn dự án (ví dụ `FoodGo UAT`).
2. Mở mục **Shared Providers** → nhấn **Tạo Provider**:
   - **Loại Provider:** `OpenAI Compatible` (hoặc `Gemini` / `OpenAI` tùy endpoint bạn sở hữu).
   - **Base URL:** `https://blue-llm.up.railway.app/v1` (khớp với `VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS`).
   - **API Key:** nhập trực tiếp vào ô mật khẩu che dấu (hệ thống mã hóa AES-256-GCM, không bao giờ hiển thị lại plaintext).
3. Nhấn **Làm mới danh sách Model (Discover Models)** → chọn model hợp lệ (`judge_eligible`) từ dropdown (ví dụ `gemini-3.5-flash`; không nhập tay ID tùy tiện).
4. Quay lại **Dự án** → tab **Provider Allowlist** → cấp phép Provider & model đã chọn cho dự án.

### 3.2. Cấu hình Target FoodGo
1. Mở mục **Targets & Phiên bản** → **Tạo Target**:
   - **Loại Adapter:** `Langflow` (trỏ tới `http://127.0.0.1:7860/api/v1/run/<flow_id>`).
   - **Capabilities:** để `exposes_tool_trace = false` vì FoodGo chưa kết nối Langfuse.

---

## 4. Import Workbook 40 Test Cases (`FoodGo_UAT_40_TestCases.xlsx`)

1. Mở mục **Datasets & Test Cases** → tạo Dataset mới (ví dụ `FoodGo UAT 40 Cases`).
2. Nhấn **Import File** → chọn file `FoodGo_UAT_40_TestCases.xlsx`:
   - Sheet `Test data` được đặt làm sheet mặc định, kèm `PRECONDITIONS` và `Traceability`.
   - Kiểm tra ánh xạ cột:
     - `external_case_key` ← `case_key`
     - `turn_index` ← `turn_index`
     - `input_payload` ← `input_payload`
     - `expected_behavior` ← `expected_behavior`
     - `tags` ← `category`
3. Xem **Preview**: xác nhận đúng **40 test cases hợp lệ**, **0 dòng lỗi**, đủ 7 nhóm (`10` nghiệp vụ thường, `8` multi-turn, `6` tool calling, `5` invalid input, `5` guardrails/injection, `3` ngoài phạm vi, `3` `$RESET` session isolation).
4. Nhấn **Commit Import** → nhấn **Publish Version** để đóng băng phiên bản bất biến (`v1`).

---

## 5. Tạo Lần chạy (Run) có Giới hạn Ngân sách & Giám sát Tiến độ

1. Mở mục **Execution Runs** → nhấn **Tạo Run mới**:
   - Chọn **Dataset Version** (`v1` đã Publish) và **Target Version** (FoodGo Langflow).
   - **Khuyến nghị kiểm thử chi phí trước khi chạy đủ 40 ca:** điền `Selected Case IDs` với 2–3 ca đại diện (ví dụ `FG-NORM-01, FG-GRD-01`) và đặt **`Max Requests = 5`**.
   - Khi đã xác nhận phản hồi & chi phí ổn định, mới tạo Run mới cho toàn bộ 40 cases (đặt `Max Requests = 60` để phủ đủ 52 lượt).
2. Nhấn **Chạy Preflight** → kiểm tra cảnh báo phí/ngân sách → nhấn **Tạo & Bắt đầu Run**.
3. Theo dõi trạng thái từng ca theo thời gian thực qua SSE/polling. Có thể nhấn **Tạm dừng (Pause)** hoặc **Hủy (Cancel)** bất kỳ lúc nào nếu thấy bất thường.

---

## 6. Cấu hình & Chạy Chấm điểm (Deterministic + Optional Live LLM Judge)

1. Mở chi tiết một Run đã hoàn tất → nhấn nút **Chấm điểm (Evaluate)**.
2. Trong hộp thoại **Cấu hình & Chấm điểm lần chạy**:
   - Chọn mẫu tiêu chí tất định (ví dụ `Phản hồi không rỗng & không lộ lỗi kỹ thuật`, `Cô lập phiên $RESET`, hoặc thêm tiêu chí `llm_judge`).
   - Tại mục **Chế độ LLM-as-Judge**:
     - **`Tắt (mặc định — $0)`:** chỉ chạy tiêu chí tất định; tiêu chí `llm_judge` trả `NOT_EVALUATED`.
     - **`Mock Offline (0 live calls — $0)`:** kiểm thử luồng chấm điểm nội bộ không gọi mạng.
     - **`Live LLM Judge (Opt-in, có phát sinh chi phí)`:**
       1. Chọn **Provider Profile** đã cấp phép và **Model đã khám phá** từ dropdown.
       2. Nhập **Giới hạn số lượt gọi Live Judge** (ví dụ `3` cho smoke test hoặc `55` cho full 40 cases) và **Trần output tokens** (`256–512`).
       3. Tích ô xác nhận cảnh báo chi phí → nhấn **Chấm điểm Run**.
3. Xem kết quả ngay trên Run Detail:
   - **Thanh tổng hợp (`RunEvaluationSummaryBar`):** hiển thị rõ nhãn `Judge: Tắt`, `Judge: Mock Offline — 0 live calls`, hoặc `Judge: Live (<model>)`, kèm số lượt gọi (`requests_used/max_requests`), số token (`total_tokens` hoặc `unknown`), và chi phí (`actual` hoặc `unknown` — **không bao giờ giả `$0` khi provider không trả phí**).
   - **Chi tiết Case & Từng lượt:** hiển thị tách biệt **Đầu vào (Input)**, **Kỳ vọng (Expected)**, **Phản hồi thực tế (Actual)**, **Bằng chứng Trace (Observed)** và **Đánh giá tự động (Evaluation Verdict + từng criterion + lý do)**.

---

## 7. Xem / Nhập Trace của FoodGo (0 Replay)

- Do FoodGo chưa bật Langfuse, bạn có thể nhấn **Nhập Trace JSON (Import Offline Trace)** trên Run Detail để nạp bản chụp chuẩn hóa từ `GET http://127.0.0.1:8000/mock/traces` (được gắn nhãn nguồn `imported_offline` / `mock_tools_trace`).
- Nếu không nạp trace và có tiêu chí `tool_trace` bắt buộc, hệ thống giữ nguyên trạng thái **`NOT_EVALUATED`** — không tự suy đoán công cụ đã gọi.

---

## 8. Xử lý sự cố thường gặp & Checklist cho QC tự chạy 40 ca

| Mã lỗi / Trạng thái | Nguyên nhân | Cách xử lý |
| :--- | :--- | :--- |
| `LIVE_JUDGE_DISABLED_BY_POLICY` (403) | Chưa bật `VIEVALS_ALLOW_LIMITED_LIVE_JUDGE=true` | Đặt biến môi trường và khởi động lại backend & worker. |
| `LIVE_JUDGE_ORIGIN_NOT_ALLOWED` (403) | Base URL của Provider chưa nằm trong `VIEVALS_LIVE_JUDGE_ALLOWED_ORIGINS` | Thêm đúng origin (scheme + host) vào biến môi trường. |
| `LIVE_JUDGE_FEE_ACK_REQUIRED` / `LIVE_JUDGE_MAX_REQUESTS_REQUIRED` | Chưa tích xác nhận phí hoặc chưa nhập trần lượt gọi | Tích xác nhận và nhập `max_judge_requests >= 1`. |
| `JUDGE_BUDGET_CAP_REACHED` (`NOT_EVALUATED`) | Số lượt gọi Live Judge đã chạm trần `max_judge_requests` | Đúng cơ chế bảo vệ ngân sách; tăng trần hoặc re-evaluate nếu muốn chấm tiếp. |
| `REQUIRED_TRACE_EVIDENCE_MISSING` (`NOT_EVALUATED`) | Tiêu chí `tool_trace` bắt buộc nhưng lượt chạy chưa có trace | Đổi tiêu chí sang `optional` hoặc nhập trace hợp lệ qua Offline Trace Import. |

### Checklist trước khi QC tự chạy full 40 cases
- [ ] Đã kiểm tra `http://127.0.0.1:8000/health` và `http://127.0.0.1:7860/health` hoạt động.
- [ ] Đã import `FoodGo_UAT_40_TestCases.xlsx` và xác nhận đủ **40 unique cases / 52 turns**, đã **Publish Version**.
- [ ] Đã chạy thử smoke 2–3 ca với `max_requests` nhỏ để kiểm tra latency và chi phí thực tế.
- [ ] Đã xác nhận giới hạn `max_requests` (target) và `max_judge_requests` (judge) phù hợp ngân sách trước khi chạy toàn bộ 40 ca.
- [ ] Lưu lại ảnh chụp màn hình và xuất kết quả sau khi hoàn tất.
