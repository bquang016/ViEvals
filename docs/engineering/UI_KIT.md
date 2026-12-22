# ViEvals UI Kit & Design System Foundation (Phase 2.1)

Tài liệu kỹ thuật cho hệ thống **Design Tokens**, **Self-Hosted Typography**, **Modular UI Primitives**, **Shared Components**, và **Dev-Only Component Gallery (`/dev/ui-kit`)** của **ViEvals** theo định hướng **DR-05 (AI Eval Precision)**.

---

## 1. Design Tokens & Chế Độ Giao Diện (`U01`, `ADD-UX02-V2`)

Toàn bộ token ngữ nghĩa được tập trung tại `frontend/src/index.css` thông qua CSS custom properties (`:root` cho Light và `:root[data-theme="dark"]` khi OS chuyển dark ở chế độ `System`):

| Nhóm token | CSS Variables | Mục đích |
| :--- | :--- | :--- |
| **Surfaces** | `--ve-bg-canvas`, `--ve-bg-surface`, `--ve-bg-elevated`, `--ve-bg-subtle`, `--ve-bg-muted` | Phân cấp nền canvas, sidebar, card, input và hover state |
| **Text** | `--ve-text-primary`, `--ve-text-secondary`, `--ve-text-muted` | Phân cấp chữ chuẩn WCAG AA |
| **Borders** | `--ve-border-default`, `--ve-border-subtle`, `--ve-border-strong` | Đường viền card, table row, control |
| **Brand & Focus** | `--ve-brand-primary` (`#2563EB`), `--ve-brand-hover`, `--ve-brand-soft`, `--ve-focus-ring` | Nút hành động chính và focus ring bàn phím (`focus-visible`) |
| **Balanced-Compact Density** | `--ve-control-sm` (`32px`), `--ve-control-md` (`36px`), `--ve-row-compact` (`36px`), `--ve-row-comfortable` (`40px`) | Mật độ bảng và form `36–40px` cho màn hình Desktop (`UX20`) |
| **Semantic Verdicts (WCAG AA)** | `--ve-verdict-{pass,fail,blocked,not-eval,uncertain,running}-{bg,text,border}` | Trạng thái kết quả đánh giá không phụ thuộc màu sắc đơn thuần (luôn đi kèm icon & text) |

> **Quy định Theme (`ADD-UX02-V2`):** Giao diện **chỉ hỗ trợ 2 lựa chọn `Light` và `System`** (không có tùy chọn `Dark` thủ công). Ở chế độ `System`, ứng dụng tự động theo dõi `prefers-color-scheme` của hệ điều hành và cập nhật `document.documentElement.dataset.theme`.

---

## 2. Self-Hosted Typography & Licenses (`U05`, `ADD-DR05-MONO`)

ViEvals tự đóng gói font cục bộ (Local-First, **0 request ra CDN/Google Fonts ở runtime**):

| Vai trò | Font Family | Package | License | Phạm vi sử dụng |
| :--- | :--- | :--- | :--- | :--- |
| **UI Sans** | `Inter` (`Inter Variable`) | `@fontsource-variable/inter` | **SIL Open Font License 1.1 (OFL-1.1)** | Toàn bộ văn bản UI, heading, label, table (`font-variant-numeric: tabular-nums`) |
| **Code & Telemetry Mono** | `IBM Plex Mono` (`400`, `500`, `600`) | `@fontsource/ibm-plex-mono` | **SIL Open Font License 1.1 (OFL-1.1)** | Slug, ID, URL, SHA-256 hash, model ID, JSON payload, latency/metrics |

> **Ghi chú phê duyệt (`ADD-DR05-MONO`):** `IBM Plex Mono` được người dùng phê duyệt trực tiếp trong phiên DR-05 (lấy cảm hứng từ hệ thống font Plane) thay cho phương án dự kiến JetBrains Mono ban đầu. Cả hai font được import trong `frontend/src/main.tsx` và Vite bundle trực tiếp các file `.woff2` vào `frontend/dist/assets/`.

---

## 3. Modular UI Primitives (`frontend/src/components/ui/`)

Thay thế file `ui.tsx` nguyên khối trước đây, toàn bộ primitives được tách module hóa và export thống nhất qua `frontend/src/components/ui/index.ts`:

- **`Button`** (`button.tsx`): Các biến thể `primary`, `secondary`, `ghost`, `danger`, `outline`; kích thước `sm` (`32px`), `md` (`36px`), `icon`; hỗ trợ `loading` (`aria-busy`, spinner, tự disable) và `disabled`.
- **`Input`, `PasswordInput`, `Textarea`** (`input.tsx`): Hỗ trợ `hasError` (`aria-invalid`), nút bật/tắt hiển thị mật khẩu chuẩn a11y (`aria-label`) cho `PasswordInput`.
- **`Select`, `SearchableCombobox`** (`select.tsx`): `SearchableCombobox` hỗ trợ lọc theo từ khóa và **chỉ cho phép chọn trong danh sách options được cung cấp** (không cho nhập tay ID tùy ý, phục vụ Dynamic Model Discovery `P2.12`).
- **`Checkbox`** (`checkbox.tsx`): Hỗ trợ `label`, `description` và trạng thái bàn phím chuẩn.
- **`Label`, `FormField`** (`form-field.tsx`): Gắn `htmlFor`, ký hiệu bắt buộc `*`, `hint` và thông báo lỗi `role="alert"`.
- **`ModalDialog`, `Drawer`** (`dialog.tsx`): Xây dựng trên `@radix-ui/react-dialog` với focus trap, đóng bằng phím `Escape` và nút đóng có `aria-label`.
- **`DropdownMenu`** (`dropdown.tsx`): Menu hành động hỗ trợ `Escape`, click outside, `danger` và `disabled` items.
- **`Tooltip`** (`tooltip.tsx`): Hiển thị theo hover & keyboard focus (`role="tooltip"`).
- **`ToastProvider`, `useToast`** (`toast.tsx`): Thông báo in-app (`info`, `success`, `error`) với `aria-live="polite"` và nút `Dismiss notification`.
- **`SemanticBadge`** (`badge.tsx`): 7 trạng thái `pass`, `fail`, `blocked`, `not_evaluated`, `uncertain`, `running`, `neutral`.
- **`Card`** (`card.tsx`) & **`cn`** (`cn.ts`).

---

## 4. Shared Components (`frontend/src/components/shared/`)

Export qua `frontend/src/components/shared/index.ts`:

- **`DataTable`** (`DataTable.tsx`): Xây dựng trên **`@tanstack/react-table` v8**, hỗ trợ mật độ `compact` (`36px`) / `comfortable` (`40px`), `loading` skeleton, `emptyMessage`, và tương tác dòng bằng cả chuột lẫn bàn phím (`Enter` / `Space`).
- **`PageHeader`** (`PageHeader.tsx`): Tiêu đề màn hình, mô tả phụ và cụm nút hành động thống nhất.
- **`ErrorBanner`, `EmptyState`, `LoadingSkeleton`** (`States.tsx`): Các trạng thái lỗi (`role="alert"`), dữ liệu trống có CTA và khung chờ tải thống nhất trên toàn workspace.

---

## 5. Dev-Only Component Gallery (`/dev/ui-kit`) (`U04`, `UAC04`)

- **Đường dẫn (chỉ hoạt động khi chạy Vite Dev Server):** `http://127.0.0.1:5178/dev/ui-kit`
- **Cơ chế cách ly Production:** Route và dynamic `React.lazy(() => import("./components/dev/UiKitGallery"))` được bảo vệ chặt sau nhánh `import.meta.env.DEV` trong `frontend/src/App.tsx`. Khi chạy `vite build`, Rollup loại bỏ hoàn toàn module `UiKitGallery` khỏi `frontend/dist/`.
- **Dữ liệu & Mạng:** Chỉ dùng dữ liệu synthetic nội bộ, không yêu cầu đăng nhập và phát sinh **0 network request**.
