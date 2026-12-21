# ViEvals — Engineering Standards & Workflow Governance

> **Phiên bản:** 1.0 (Phase 0 Baseline)  
> **Tham chiếu quyết định:** `AR02–AR05`, `DEV01–DEV08`, `FIN15–FIN23`, `RES08`, `RES09`.

---

## 1. Môi Trường Phát Triển & Tooling (`DEV01–DEV03`)

- **Container Infrastructure (`DEV01`):** Dùng Docker Compose trong `infrastructure/` để chạy PostgreSQL, Redis và (tùy chọn) các service nền. Hỗ trợ chạy native `backend`, `worker` và `frontend` trên máy dev (Windows/Linux/macOS) để debug nhanh.
- **Triển khai (`DEV02`):** Docker Compose cho server nội bộ trước; chỉ xem xét Kubernetes khi quy mô tổ chức thực sự yêu cầu.
- **Package Managers (`DEV03`):**
  - Python: **`uv`** (quản lý virtualenv, lockfile `uv.lock`, chạy lệnh nhất quán).
  - JavaScript / TypeScript: **`pnpm`** (lockfile `pnpm-lock.yaml`).

---

## 2. Quy Chuẩn Code & Kiến Trúc (`AR03`, `AR16–17`, `DEV04–05`)

### 2.1. Python (`backend/core/`, `backend/`, `worker/`)
- **Linter & Formatter:** `Ruff` (chuẩn hóa import, style, bugbear rules).
- **Type Safety:** Type annotations bắt buộc cho public interfaces, Pydantic v2 models và SQLAlchemy 2.0 typed mappings; kiểm tra tĩnh bằng `mypy` hoặc `pyright`.
- **Boundary Rule (`AR03`):** Cấm tuyệt đối import `fastapi` hoặc `starlette` bên trong `backend/core/`. Thêm kiểm tra tự động trong test suite để giữ ranh giới này không bị phá vỡ.
- **Database Migrations (`AR09`):** Mọi thay đổi schema đi qua `Alembic` migration có `upgrade()` và `downgrade()` rõ ràng; không chỉnh bảng thủ công.

### 2.2. Frontend (`frontend/`)
- **Stack:** React + TypeScript (`strict: true`) + Vite + TailwindCSS (`AR05`), TanStack Query + Zustand (`AR06`).
- **Contract Sync (`AR17`):** Mỗi khi Backend thay đổi OpenAPI schema, phải chạy lại lệnh sinh TypeScript types/client và kiểm tra `tsc --noEmit`.
- **i18n (`P11`):** Không hardcode chuỗi UI trực tiếp trong component; tách file ngôn ngữ `vi` (mặc định) và `en` ngay từ Phase 1.

---

## 3. Quy Trình Git, PR & Bảo Mật Repository (`P14`, `DEV06–07`, `FIN20–21`, `RES08–09`, `DR-01`)

1. **Mô hình nhánh (`DEV06`, `FIN20`, `DR-01`):**
   - `main`: Nhánh ổn định nhất (release/milestone).
   - `dev`: Nhánh tích hợp chính cho các phase/feature đã review *(chốt tên `dev` thay cho `develop` theo addendum `DR-01`)*.
   - `feature/<tên-feature>`: Nhánh làm việc cụ thể cho từng phase/task.
2. **Quy tắc Commit & Push (`FIN21`, `RES09`, `DR-01`):**
   - Chỉ được commit và push thông thường lên **nhánh được người dùng chỉ định rõ** (`feature/*` hoặc `origin/dev` khi có phê duyệt cụ thể như Phase 0.1).
   - **Cấm tuyệt đối:** Tự ý push trực tiếp vào `main`, `git push --force`, rewrite shared history, tự merge PR ngoài phạm vi được duyệt, hoặc deploy.
   - **An toàn dữ liệu:** Không bao giờ commit `.env`, API key, secret thật, dữ liệu nội bộ công ty, hay dữ liệu điều phối nội bộ vào Git; luôn dùng `git add <đường-dẫn-cụ-thể>` thay vì `git add -A`/`git add .`.
3. **PR Review & Manual Quality Gates (`RES08`):**
   - Mọi thay đổi code qua PR review; chạy đầy đủ manual quality gates (`DEV04`, `DEV05`) trước khi gửi review. CI tự động được bổ sung ở Phase 8.

---

## 4. Quy Trình Quản Trị Phase & Tài Liệu (`DEV08`, `FIN15–FIN23`)

1. **Intent Contract (`FIN15`):** Mỗi phase hoặc nhóm việc lớn phải có Intent Contract được người dùng duyệt trước khi thực thi.
2. **Quản lý Scope Change (`FIN16`):** Nếu phát hiện thay đổi phạm vi, mâu thuẫn kỹ thuật hoặc nhu cầu mở rộng ngoài Intent Contract, agent phải ghi nhận rõ **mô tả thay đổi, tác động và lý do**, rồi chờ người dùng phê duyệt.
3. **Cập nhật Tài liệu & Changelog (`DEV08`, `FIN18`, `FIN23`):**
   - Mọi thay đổi kiến trúc lớn phải đi kèm ADR đánh số tuần tự trong `docs/architecture/adr/`.
   - Cập nhật ERD, API Contract, Decision Register và Changelog đồng bộ sau mỗi phase.
   - Tài liệu viết bằng tiếng Việt rõ ràng, thuật ngữ kỹ thuật chuẩn xác, có sơ đồ Mermaid và ID trace.
4. **Phase Exit Gate (`FIN22`):** Chỉ chuyển sang phase mới sau khi hoàn tất acceptance evidence, báo cáo review trung thực và nhận xác nhận phê duyệt của người dùng.
