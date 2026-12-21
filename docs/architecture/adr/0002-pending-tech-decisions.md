# ADR-0002: Quyết Định Công Nghệ Nền Tảng (Auth, Secret Store, Storage, API Codegen & UI)

- **Trạng thái:** **DR-03A/B/C/D Accepted (Phase 0.1)** | **DR-04, DR-05, DR-06 Pending đúng phase**
- **Tham chiếu quyết định:** `SEC01`, `SEC03`, `AR07`, `AR16`, `AR17`, `AR20`, `FIN19`, `RES04`, `RES05`, `R06`
- **Lưu ý Phase 0 / 0.1:** Đặc tả kiến trúc và hợp đồng kỹ thuật; **chưa cài đặt package** và **chưa triển khai code**.

---

## 1. DR-03A — Local Account Authentication & CSRF (`SEC01`, `RES04`, `R06`) — **ACCEPTED**

- **Quyết định:** Sử dụng **HttpOnly Session Cookie** + **Argon2id** (password hashing) + **CSRF Protection**.
- **Chi tiết bắt buộc (xử lý `R06`):**
  1. **Cookie flags:** `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` (tự bật khi chạy HTTPS/server nội bộ; cấu hình rõ cho localhost dev).
  2. **Session lifecycle:** Lưu session trong PostgreSQL (hoặc Redis kèm revocation index) có `expires_at` (absolute timeout) và `last_seen_at` (idle timeout). Hỗ trợ **revocation tức thì** khi logout/đổi mật khẩu và **session ID rotation** ngay sau khi đăng nhập thành công (chống session fixation).
  3. **Bootstrap tài khoản ban đầu:** Không hardcode mật khẩu mặc định trong repository; khởi tạo tài khoản admin cục bộ lần đầu qua CLI bootstrap command hoặc biến môi trường một lần (`VIEVALS_BOOTSTRAP_ADMIN_*`) và bắt buộc đổi/xóa biến sau khi khởi tạo.
  4. **CSRF Protection:** Mọi request thay đổi trạng thái (`POST`/`PUT`/`PATCH`/`DELETE`) sử dụng cơ chế **Double-Submit CSRF Token** (cookie đọc được + header `X-CSRF-Token`) kết hợp kiểm tra `Origin`/`Referer` trùng khớp origin cho phép.
  5. **SSE Auth:** `EventSource` gửi kèm `HttpOnly` session cookie cùng origin; backend bắt buộc xác thực session và kiểm tra quyền sở hữu `project_id` trước khi mở stream (`R09`).

---

## 2. DR-03B — Secret Store Cho Provider & Target Keys (`SEC03`, `RES05`, `R06`) — **ACCEPTED**

- **Quyết định:** Thiết kế `SecretStore` abstraction hỗ trợ đồng thời **`env_ref`** (biến môi trường) và **Encrypted DB** (Authenticated Encryption tại PostgreSQL) với **Master Key nằm hoàn toàn ngoài DB**.
- **Chi tiết bắt buộc (xử lý `R06`):**
  1. **Authenticated Encryption:** Sử dụng `AES-256-GCM` (hoặc `Fernet` kèm HMAC-SHA256) với nonce/IV ngẫu nhiên mỗi bản ghi và AAD (Associated Authenticated Data) gắn `secret_id`/`provider_id`.
  2. **Master Key ngoài DB:** Đọc từ biến môi trường (`VIEVALS_MASTER_KEY`, không bao giờ lưu trong DB hay commit vào Git).
  3. **Key Rotation & Masking:** Mỗi bản ghi secret lưu `key_version` để hỗ trợ xoay vòng master key (re-encrypt batch an toàn mà không lộ plaintext). API và UI chỉ hiển thị `masked_key_preview`, không bao giờ trả lại plaintext sau khi lưu.
  4. **Mở rộng tương lai:** Giữ interface `SecretStore` để cắm HashiCorp Vault/KMS ở Phase 9 nếu triển khai enterprise.

---

## 3. DR-03C — Artifact Storage Boundary (`AR20`, `SEC09`, `R05`, `R06`) — **ACCEPTED**

- **Quyết định:** **Local Filesystem** thông qua `ArtifactStore` interface + **PostgreSQL metadata** (`artifact_refs`), sẵn sàng thay bằng S3-compatible storage ở Phase 9.
- **Chi tiết bắt buộc (xử lý `R05`, `R06`):**
  1. **Lưu trữ:** Cấu trúc `<artifact_root>/<project_id>/<run_id>/<artifact_uuid>.json.gz` (nén gzip cho payload lớn `>= 16 KB`).
  2. **Truy cập an toàn:** Cấm tuyệt đối mount/serve trực tiếp thư mục artifact dưới dạng static files. Mọi thao tác đọc/tải phải đi qua authorized API `/api/v1/artifacts/{artifact_id}`, kiểm tra `project_id` ownership, quyền `read_raw_artifacts` (nếu xem bản chưa mask), lookup bằng UUID từ DB và kiểm tra canonical path chống path traversal.
  3. **Controlled Retention:** Khi retention xóa file vật lý hết hạn (bỏ qua file có `is_pinned_for_bug = true`), giữ nguyên bản ghi `artifact_refs` với `purged_at`, `purge_reason` và ghi `audit_logs`.

---

## 4. DR-03D — OpenAPI Codegen & Typed HTTP Client (`AR16`, `AR17`) — **ACCEPTED**

- **Quyết định:** Dùng **`openapi-typescript`** sinh TypeScript types từ OpenAPI 3.1 của FastAPI kết hợp **typed HTTP client** (`openapi-fetch` hoặc thin typed wrapper) tích hợp sẵn credentials (`credentials: "include"`), header `X-CSRF-Token`, và error normalization chuẩn hóa theo `API_CONTRACT.md`.

---

## 5. Các Quyết Định Vẫn Giữ Pending Đúng Phase (`DR-04`, `DR-05`, `DR-06`)

| DR-ID | Nội dung | Trạng thái | Thời điểm chốt |
| :--- | :--- | :--- | :--- |
| **`DR-04`** | Danh sách Provider/Model công ty cho phép & ngân sách Live Smoke Test (`P13`, `FIN14`). | **Pending** | Trước Phase 2 / Phase 5 |
| **`DR-05`** | Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX`) — chốt riêng cùng Antigravity + MCP Mobbin. | **Pending** | Trước khi code UI (Phase 1/2) |
| **`DR-06`** | Target JSON AI độc lập chứng minh reuse (`FIN09`) & ngưỡng Quality Gate cụ thể từng project (`MET11`). | **Pending** | Trước Phase 4 / Phase 7 |
