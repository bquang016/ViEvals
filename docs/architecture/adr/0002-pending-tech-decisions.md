# ADR-0002: Quyết Định Công Nghệ Nền Tảng (Auth, Secret Store, Storage, API Codegen & UI)

- **Trạng thái:** **DR-03A/B/C/D Accepted (Phase 0.1/1)** | **DR-05 Accepted (Phase 1 Closeout / Phase 2)** | **DR-04 Phase 2 Scope Approved (DR04-A/B/C; Live Cloud Allowlist/Budget Pending)** | **DR-06 Pending đúng phase**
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

## 2. DR-03B — Secret Store Cho Provider & Target Keys (`SEC03`, `RES05`, `R06`, `L06`) — **ACCEPTED & VERIFIED IN PHASE 1**

- **Quyết định:** Thiết kế `SecretStore` abstraction hỗ trợ đồng thời **`env_ref`** (biến môi trường) và **Encrypted DB** dùng **AES-256-GCM duy nhất** *(đã chốt bỏ Fernet theo phê duyệt Phase 1)* với **Master Key nằm hoàn toàn ngoài DB**.
- **Chi tiết bắt buộc (đã triển khai & kiểm chứng tại `vieval_core.secrets.AesGcmSecretStore`):**
  1. **Authenticated Encryption (AES-256-GCM):** Nonce 96-bit ngẫu nhiên mỗi lần mã hóa + AAD gắn định danh `project_id`/`secret_id` hoặc `provider_id`.
  2. **Master Key ngoài DB & Fail-Closed:** Đọc từ biến môi trường (`VIEVALS_MASTER_KEY`, không lưu trong DB hay commit vào Git); fail-closed tức thì nếu key thiếu, là placeholder hoặc sai độ dài 32 bytes.
  3. **Key Rotation & Masking:** Lưu `key_version` hỗ trợ xoay vòng master key an toàn qua `VIEVALS_LEGACY_MASTER_KEYS`. API và UI chỉ nhận `masked_key_preview`, không bao giờ trả lại plaintext qua response/log/export.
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

## 5. DR-05 — Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX`) — **ACCEPTED (Phase 2 Official UI + Phase 2.1 UI Kit)**

- **Phong cách tổng thể:** **AI Eval Precision** (tham khảo cấu trúc Braintrust/Browserbase trên Mobbin, tạo visual riêng cho ViEvals, không sao chép proprietary; Desktop-only `UX20`).
- **Component Library & UI Kit (`Phase 2.1`):** **`shadcn/ui` (Radix UI primitives) + `TanStack Table v8` + `Lucide icons`** trên nền React 19 + TypeScript + Vite 6 + TailwindCSS v4. Toàn bộ design tokens tập trung trong `frontend/src/index.css`; primitives module hóa tại `frontend/src/components/ui/`; shared components (`DataTable`, `PageHeader`, `EmptyState`, `ErrorBanner`, `LoadingSkeleton`) tại `frontend/src/components/shared/`; và dev-only Component Gallery tại `/dev/ui-kit` (`import.meta.env.DEV`, bị loại khỏi production build). Xem chi tiết tại [UI_KIT.md](../../engineering/UI_KIT.md).
- **Navigation & Workspace Tabs:** Collapsible Left Sidebar (`240px` ↔ `56px` icon rail) + IDE-style Workspace Tab Bar (`UX03`) + Top Bar (`VI/EN` mặc định `vi`, chỉ `Light`/`System` theo `ADD-UX02-V2`, thông báo in-app, user menu).
- **Design Tokens & Self-Hosted Typography (`ADD-DR05-MONO`, `ADD-DR05-POLISH`):** Khởi đầu từ Neutral Slate + Cobalt Blue (`#2563EB`), được tinh chỉnh qua addendum **`ADD-DR05-POLISH`** (user phê duyệt trong Phase 2.1 Closeout) sang bảng màu **True Neutral Zinc** (không ám xanh), nút `primary` mặc định **Neutral Charcoal** và giữ **Cobalt `#2563EB`** tiết chế cho `variant="accent"`, focus ring và liên kết; hệ thống 3 tầng `SemanticBadge` (`soft`, `dot`, `outline`), `SelectMenu` custom popover, `UiIcon` hiệu chỉnh stroke quang học (`1.75`/`1.5`), cùng 2 workspace skills đã duyệt (`.agents/skills/ui-craft-system/SKILL.md`, `.agents/skills/icon-craft-system/SKILL.md`). Giữ nguyên **`Inter`** (`@fontsource-variable/inter`, SIL OFL 1.1) + **`IBM Plex Mono`** (`@fontsource/ibm-plex-mono`, SIL OFL 1.1 — người dùng phê duyệt trực tiếp thay cho JetBrains Mono), tự đóng gói local 100% (0 request Google Fonts/CDN lúc runtime), `antialiased`, `tabular-nums`, Semantic Verdict Badges chuẩn WCAG AA (`PASS`/`FAIL`/`BLOCKED`/`NOT_EVALUATED`/`UNCERTAIN`/`RUNNING`).
- **Login Page & Density:** Split 2 cột sáng thoáng theo cấu trúc Productboard (chỉ local account, không SSO/Sign-up, showcase Local-First AI Evaluation riêng cho ViEvals) + mật độ **Balanced-Compact (`36–40px` row height)**.

---

## 6. DR-04 Phase 2 Scope & Các Quyết Định Vẫn Giữ Pending Đúng Phase

| DR-ID | Nội dung | Trạng thái | Thời điểm chốt |
| :--- | :--- | :--- | :--- |
| **`DR-04` (Phase 2 Scope)** | `DR04-A`: Hỗ trợ 5 loại provider first-class (`openai`, `anthropic`, `gemini`, `deepseek`, `openai_compatible`) kèm Dynamic Model Discovery; `DR04-B`: Chỉ gọi mock hoặc local/FoodGo đã xác minh không phát sinh cloud/phí; `DR04-C`: Ngân sách Phase 2 = **`$0`**, cấm tuyệt đối gọi live cloud API. | **Approved (P2 Scope)**; Live cloud allowlist & live smoke budget **Pending** | Trước live smoke Phase 5 |
| **`DR-05`** | Visual Design & Component Library (`AR07`, `FIN19`, `SUP-R2-UX`) — đã chốt trực tiếp cùng user qua Mobbin. | **Accepted (Phase 2)** | Đã chốt & triển khai ở Phase 2 |
| **`DR-06`** | Target JSON AI thật độc lập cho demo reuse (`FIN09`) & ngưỡng Quality Gate cụ thể từng project (`MET11`). *(Phase 2 mới có synthetic JSON target mock.)* | **Pending** | Trước Phase 4 / Phase 7 |
