# ViEvals UI Kit & Design System Foundation (Phase 2.1 & Polish Closeout)

Tài liệu kỹ thuật cho hệ thống **Design Tokens**, **Self-Hosted Typography**, **Modular UI Primitives**, **Shared Components**, **Dev-Only Component Gallery (`/dev/ui-kit`)**, và **Workspace UI/Icon Craft Skills** của **ViEvals** theo định hướng **DR-05 (AI Eval Precision)** và addendum **`ADD-DR05-POLISH`**.

---

## 1. Design Tokens & Chế Độ Giao Diện (`U01`, `ADD-UX02-V2`, `ADD-DR05-POLISH`)

Toàn bộ token ngữ nghĩa được tập trung tại `frontend/src/index.css` thông qua CSS custom properties (`:root` cho Light và `:root[data-theme="dark"]` khi OS chuyển dark ở chế độ `System`), sử dụng bảng màu **True Neutral Zinc** (không dùng slate ám xanh):

| Nhóm token | CSS Variables thực tế (`frontend/src/index.css`) | Mục đích |
| :--- | :--- | :--- |
| **Surfaces (Neutral Zinc)** | `--ve-bg-canvas`, `--ve-bg-subtle`, `--ve-bg-muted`, `--ve-bg-elevated` | Phân cấp nền canvas (`#ffffff`/`#0a0a0b`), sidebar/subtle (`#f7f7f8`/`#111113`), active/muted (`#efeff1`/`#1c1c20`), card/elevated (`#ffffff`/`#141417`) |
| **Text** | `--ve-text-primary`, `--ve-text-secondary`, `--ve-text-muted`, `--ve-text-inverse` | Phân cấp chữ chuẩn WCAG AA và chữ đảo màu cho Primary Charcoal button |
| **Borders & Focus** | `--ve-border-default`, `--ve-border-subtle`, `--ve-border-strong`, `--ve-focus-ring`, `--ve-brand-ring`, `--ve-brand-soft` | Đường viền hairline (`1px`), phân cách dòng bảng, soft focus ring (`0 0 0 3px var(--ve-brand-ring)`) |
| **Elevation Shadows** | `--ve-shadow-xs`, `--ve-shadow-sm`, `--ve-shadow-md`, `--ve-shadow-lg` | Đổ bóng tinh tế cho control, card, floating popover (`SelectMenu`/`DropdownMenu`) và modal |
| **Brand & Danger** | `--ve-brand-primary` (`#2563EB`), `--ve-brand-hover` (`#1D4ED8`), `--ve-danger-bg`, `--ve-danger-border`, `--ve-danger-text` | Accent Cobalt tiết chế (`Button variant="accent"`, focus ring, link) và trạng thái nguy hiểm |
| **Balanced-Compact Density** | `--ve-control-sm` (`32px`), `--ve-control-md` (`36px`), `--ve-row-header` (`36px`), `--ve-row-data` (`40px`) | Mật độ bảng và form `36–40px` cho màn hình Desktop (`UX20`) |
| **Semantic Verdicts (WCAG AA)** | `--ve-verdict-{pass,fail,blocked,not-eval,uncertain,running}-{bg,border,text,dot}` | Hệ thống 3 tầng badge (`soft`, `dot`, `outline`) kèm icon/dot và chữ rõ nghĩa |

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

- **`Button`** (`button.tsx`): Các biến thể `primary` (Neutral Charcoal mặc định), `accent` (Brand Cobalt `#2563EB` cho CTA nhấn mạnh), `secondary`, `ghost`, `danger`; kích thước `sm` (`32px` / `h-8`), `md` (`36px` / `h-9`); hỗ trợ `loading` (`aria-busy`, spinner, tự disable) và `disabled`.
- **`Input`, `PasswordInput`, `Textarea`** (`input.tsx`): Hỗ trợ `hasError` (`aria-invalid`), `mono` (`IBM Plex Mono`), nút bật/tắt hiển thị mật khẩu chuẩn a11y (`aria-label`) cho `PasswordInput`, soft focus ring.
- **`Select`, `SelectMenu`, `SearchableCombobox`** (`select.tsx`):
  - `Select`: Native `<select>` tinh chỉnh `appearance-none` kèm icon `ChevronDown` cho các form/semantics cần native control (`controlSize`: `"sm" | "md"`).
  - `SelectMenu`: Custom floating popover (`rounded-xl`, `shadow-[var(--ve-shadow-md)]`, `Check` indicator) loại bỏ popup `<select>` thô của OS; hỗ trợ điều hướng bàn phím đầy đủ (`ArrowDown`/`ArrowUp`/`Home`/`End`/`Enter`/`Space`/`Escape`), `aria-controls`, `aria-activedescendant` và trả focus về trigger (`R05`).
  - `SearchableCombobox`: Bộ lọc có tìm kiếm **chỉ cho phép chọn trong danh sách options được cung cấp** (không cho nhập tay ID tùy ý — phục vụ Dynamic Model Discovery `P2.12`); hỗ trợ bàn phím `ArrowDown`/`ArrowUp`/`Enter`/`Escape`, `aria-controls`, `aria-activedescendant` (`R05`).
- **`SemanticBadge`** (`badge.tsx`): 7 trạng thái (`pass`, `fail`, `blocked`, `not_evaluated`, `uncertain`, `running`, `neutral`) theo **3 tầng hiển thị (`variant`)**:
  - `soft` *(mặc định)*: nền tint nhẹ không viền (`rounded-[5px]`) + chữ tương phản cao + icon (dùng cho Verdicts).
  - `dot`: chấm tròn `7px` + chữ trung tính, không nền/không viền (dùng cho trạng thái vận hành trong bảng).
  - `outline`: viền hairline trung tính + chấm màu `6px` + chữ phụ (dùng cho tags, environment, data classification).
- **`UiIcon`** (`icon.tsx`): Wrapper chuẩn hóa icon `lucide-react` với hiệu chỉnh nét quang học (`xs` 12px/`1.75`, `sm` 14px/`1.75`, `md` 16px/`1.75`, `lg` 20px/`1.5`), luôn gắn `shrink-0` và `aria-hidden="true"`.
- **`Checkbox`** (`checkbox.tsx`): Hỗ trợ `label`, `description` và trạng thái bàn phím chuẩn.
- **`Label`, `FormField`** (`form-field.tsx`): Gắn `htmlFor`, ký hiệu bắt buộc `*`, `hint` và thông báo lỗi `role="alert"`.
- **`ModalDialog`, `Drawer`** (`dialog.tsx`): Xây dựng trên `@radix-ui/react-dialog` với focus trap, đóng bằng phím `Escape` và nút đóng có `aria-label`.
- **`DropdownMenu`** (`dropdown.tsx`): Menu hành động nổi (`rounded-xl`), hỗ trợ `Escape` (tự trả focus về trigger), click outside, `danger` và `disabled` items.
- **`Tooltip`** (`tooltip.tsx`): Hiển thị theo hover & keyboard focus (`role="tooltip"`).
- **`ToastProvider`, `useToast`** (`toast.tsx`): Thông báo in-app (`info`, `success`, `error`) với `aria-live="polite"` và nút `Dismiss notification`.
- **`Card`** (`card.tsx`) & **`cn`** (`cn.ts`).

---

## 4. Shared Components (`frontend/src/components/shared/`)

Export qua `frontend/src/components/shared/index.ts`:

- **`DataTable`** (`DataTable.tsx`): Xây dựng trên **`@tanstack/react-table` v8**, container phẳng viền hairline `1px` (không đổ bóng nặng), chiều cao chuẩn Balanced-Compact (`--ve-row-header: 36px`, `--ve-row-data: 40px`), `loading` skeleton, `emptyMessage`, `selectedRowId` (nền trung tính `--ve-bg-muted`), và tương tác dòng bằng cả chuột lẫn bàn phím (`Enter` / `Space`).
- **`PageHeader`** (`PageHeader.tsx`): Tiêu đề màn hình, mô tả phụ và cụm nút hành động thống nhất.
- **`ErrorBanner`, `EmptyState`, `LoadingSkeleton`** (`States.tsx`): Các trạng thái lỗi (`role="alert"`), dữ liệu trống có CTA và khung chờ tải thống nhất trên toàn workspace.

---

## 5. Dev-Only Component Gallery (`/dev/ui-kit`) (`U04`, `UAC04`)

- **Đường dẫn (chỉ hoạt động khi chạy Vite Dev Server):** `http://127.0.0.1:5178/dev/ui-kit`
- **Cơ chế cách ly Production:** Route và dynamic `React.lazy(() => import("./components/dev/UiKitGallery"))` được bảo vệ chặt sau nhánh `import.meta.env.DEV` trong `frontend/src/App.tsx`. Khi chạy `vite build`, Rollup loại bỏ hoàn toàn module `UiKitGallery` khỏi `frontend/dist/`.
- **Dữ liệu & Mạng:** Chỉ dùng dữ liệu synthetic nội bộ, không yêu cầu đăng nhập và phát sinh **0 network request**.

---

## 6. Workspace Craft Skills & Traceability (`R01–R03`, `R05`, `UAC01–08`)

- **Approved Workspace Skills:**
  - `.agents/skills/ui-craft-system/SKILL.md`: Quy chuẩn Neutral Zinc, Primary Charcoal, Cobalt accent tiết chế, 3-tier badges, bảng phẳng `36–40px`, custom popovers và pre-ship visual craft checklist.
  - `.agents/skills/icon-craft-system/SKILL.md`: Quy chuẩn chọn 1 thư viện icon (`lucide-react`), quy trình tra cứu không đoán tên, hiệu chỉnh `strokeWidth` quang học (`1.75`/`1.5`) qua `UiIcon` và accessibility.
- **Traceability:** Phủ đầy đủ `UAC01–UAC08` và các hạng mục closeout `R01` (visual polish), `R02` (approved skills), `R03` (docs/tokens/API alignment), `R05` (keyboard/ARIA verification cho `SelectMenu` & `SearchableCombobox`).

---

## 7. Global No-code First UX Principles (`GUX01–GUX08` — Phase 3.1+)

Từ Phase 3.1 (`VIEVALS-P03.1`), toàn bộ các màn hình nghiệp vụ QA/QC tuân thủ 8 nguyên tắc toàn cục (triển khai trước tại modular `frontend/src/components/datasets/*` — `CaseBuilderModal`, `VariableBuilder`, `ImportWizardModal`, `SuitesPanel`):

- **`GUX01` (No-code Default):** Mọi luồng nghiệp vụ cốt lõi mở mặc định bằng form/builder trực quan, không yêu cầu QA/QC viết JSON hay UUID.
- **`GUX02` (Code Optional):** Chế độ Advanced JSON luôn sẵn sàng dưới dạng tab tùy chọn cho power user.
- **`GUX03` (Core Feature Parity):** Multi-turn (`≥10` turns), Assertions, Typed Variables (`String`/`Number`/`Boolean`/`Object`/`Array`), Resource Pickers, Visual Suite Filters và Import Column Mapping đều thao tác đầy đủ bằng UI.
- **`GUX04` (Lossless Bidirectional Sync):** Chuyển đổi `Form ↔ JSON` giữ nguyên mọi field (kể cả `extra_fields` chưa hỗ trợ) và không ghi đè JSON đang sai cú pháp.
- **`GUX05` (Human-Readable Labels):** Hiển thị tên, mã, phiên bản và trạng thái (`Rule code vN`, `Persona name (key · vN)`), tránh yêu cầu nhập UUID thủ công.
- **`GUX06` (Progressive Disclosure):** Giữ giao diện gọn gàng, mở chi tiết qua expandable rows, Details Drawer và từng bước Import Wizard.
- **`GUX07` (Actionable Validation):** Thông báo lỗi cụ thể theo từng trường/dòng (`row_number`, `code`, `message`) kèm hướng xử lý.
- **`GUX08` (Preview Before Commit):** Mọi thao tác import/publish đều preview rõ lỗi, duplicate và unresolved references trước khi commit atomic.
