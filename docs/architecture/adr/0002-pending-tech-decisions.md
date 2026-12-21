# ADR-0002: Các Lựa Chọn Công Nghệ Còn Mở Trước Phase 1 (Pending Decisions)

- **Trạng thái:** Proposed — **Pending User Approval (`DR-03`, `DR-04`, `DR-05`)**
- **Tham chiếu quyết định:** `SEC01`, `SEC03`, `AR07`, `AR16`, `AR20`, `FIN19`, `RES04`, `RES05`
- **Lưu ý Phase 0:** Tài liệu tổng hợp khuyến nghị có căn cứ và tradeoffs cho các lựa chọn kỹ thuật chưa chốt; **không tự ý áp đặt** và **chưa cài đặt package**.

---

## 1. Local Account Authentication (`SEC01`, `RES04`)

| Phương án | Ưu điểm | Nhược điểm / Tradeoff |
| :--- | :--- | :--- |
| **A. Cookie-based Session (`HttpOnly`, `SameSite=Lax`) lưu session trong PostgreSQL/Redis** *(Khuyến nghị)* | Chống XSS đánh cắp token từ `localStorage`; hỗ trợ thu hồi session ngay lập tức khi logout; tương thích tốt với SSE (`EventSource` tự gửi cookie cùng origin mà không cần đưa token lên URL query string). | Cần cấu hình CSRF protection (ví dụ `SameSite=Lax` + header kiểm tra). |
| **B. JWT Bearer Token (Access + Refresh)** | Tiện cho gọi API từ script/CLI ngoài. | `EventSource` chuẩn của trình duyệt không hỗ trợ custom `Authorization` header nên SSE phải dùng polyfill hoặc ticket ngắn hạn; dễ lộ nếu lưu ở `localStorage`. |

- **Khuyến nghị (`DR-03a`):** Dùng **Phương án A (HttpOnly Session Cookie)** cho Web UI + SSE, kết hợp **Argon2id** (`argon2-cffi`) cho password hashing; bổ sung Personal API Token ở giai đoạn sau nếu cần gọi HTTP API từ bên ngoài (CLI ở MVP gọi trực tiếp Python Core theo `AR03`).

---

## 2. Secret Store Cho Provider API Keys (`SEC03`, `RES05`)

| Phương án | Ưu điểm | Nhược điểm / Tradeoff |
| :--- | :--- | :--- |
| **A. Envelope/Symmetric Encryption tại PostgreSQL (`Fernet` / `AES-256-GCM`) với Master Key từ `env` (`VIEVALS_MASTER_KEY`)** *(Khuyến nghị cho MVP Local-First)* | Không cần thêm hạ tầng ngoài (Vault) khi chạy local Docker Compose; hỗ trợ nhập/cập nhật API key trực tiếp từ UI (đáp ứng `SUP-R5-JUDGE`) mà vẫn mã hóa ở trạng thái nghỉ (at-rest) và hỗ trợ tham chiếu `env://...` cho secret cố định. | Bảo mật phụ thuộc việc bảo vệ file `.env` / biến môi trường chứa `VIEVALS_MASTER_KEY`; cần hướng dẫn key rotation khi lên server nội bộ. |
| **B. Chỉ đọc từ Environment Variables (`.env`)** | Không lưu ciphertext trong DB. | Không đáp ứng trực tiếp luồng UI nhập API key mới & cập nhật động (`SUP-R5-JUDGE`) nếu không restart service. |
| **C. HashiCorp Vault / KMS** | Chuẩn doanh nghiệp, audit & rotation mạnh. | Quá nặng cho MVP local-first OJT; phù hợp bổ sung ở Phase 9 qua `SecretStore` interface. |

- **Khuyến nghị (`DR-03b`):** Thiết kế `SecretStore` abstraction hỗ trợ đồng thời 2 nguồn: `env_ref` (đọc biến môi trường) và `encrypted_db` (mã hóa bằng `AES-256-GCM` / `Fernet` với master key từ env), sẵn sàng thay bằng Vault/KMS ở Phase 9.

---

## 3. Ranh Giới Artifact Storage (`AR20`, `SEC09`)

- **MVP:** Dùng `ArtifactStore` interface với implementation `LocalFilesystemArtifactStore` (lưu theo cấu trúc `<data_dir>/artifacts/<project_id>/<run_id>/<sha256>.json.gz`, metadata & `is_pinned_for_bug` lưu tại PostgreSQL).
- **Phase 9:** Bổ sung `S3ArtifactStore` (MinIO / S3 nội bộ) không đổi code domain.
- **Điểm cần xác nhận (`DR-03c`):** Xác nhận bật nén `.gz` cho raw response/trace lớn và ngưỡng kích thước tối thiểu để tách từ JSONB sang file artifact (đề xuất `>= 16 KB`).

---

## 4. Ranh Giới API & Codegen Frontend (`AR16`, `AR17`)

- **Backend:** FastAPI + Pydantic v2 sinh OpenAPI 3.1 chuẩn tại `/openapi.json`.
- **Frontend Codegen (`DR-03d`):** Khuyến nghị dùng **`openapi-typescript`** + **`openapi-fetch`** (nhẹ, type-safe tuyệt đối, không sinh code thừa, dễ bọc auth/error wrapper chuẩn). Phương án thay thế: `orval` (sinh trực tiếp TanStack Query hooks nhưng cấu hình nặng hơn).

---

## 5. Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX`)

- **Trạng thái:** **Pending (`DR-05`) — Không chốt trong Phase 0.**
- **Kế hoạch:** Trước khi code màn hình UI đầu tiên ở Phase 1/2, người dùng và Antigravity sẽ thực hiện phiên riêng tham khảo **MCP Mobbin** để chọn phong cách visual và component library (ví dụ shadcn/ui + TanStack Table + TailwindCSS) rồi ghi nhận thành ADR-0003.
