---
name: ui-craft-system
description: >-
  Production SaaS and AI developer-tool UI craft rules derived from Plane, Linear,
  Braintrust, Vercel, Render, and Vapi. Use whenever designing, building, or refactoring
  frontend tokens, badges, tables, forms, dropdowns, navigation shells, or UI Kit components.
---

# UI Craft System (Precision SaaS & AI DevTools)

Follow these concrete interface rules whenever creating or modifying UI components, design tokens, or views.

## 1. Color & Surface Discipline (Neutral Zinc, Restrained Brand)

- **Use true achromatic/neutral zinc grays, not blue-tinted slate:**
  - Light surfaces: `#FFFFFF` main canvas/elevated, `#F7F7F8` sidebar/shell, `#EFEFF1` active/muted hover, `#E6E6EA` hairline border, `#F2F2F5` row divider.
  - Dark surfaces (OS-adaptive `System` mode): `#0A0A0B` canvas, `#111113` sidebar/subtle, `#161618` elevated cards, `#1F2024` active/muted, `rgba(255, 255, 255, 0.08)` hairline border.
- **Keep active navigation, selected rows, and selected options quiet:** Active sidebar items, selected table rows, and selected list/combobox options use a neutral muted fill (`var(--ve-bg-muted)`) + crisp primary text (`var(--ve-text-primary)`), **not** loud blue blocks.
- **Primary buttons default to crisp neutral charcoal (`var(--ve-text-primary)` / `var(--ve-text-inverse)`):** Reserve brand cobalt (`variant="accent"`) strictly for rare high-emphasis CTAs, clickable entity IDs/links, and focus rings (`box-shadow: 0 0 0 3px var(--ve-brand-ring)`).

## 2. Three-Tier Status & Badge Taxonomy

Never put both a saturated pastel background AND a heavy colored border on every badge. Choose the exact tier for the data type:

1. **`variant="soft"` (Borderless Soft-Tint — Verdicts & Run Outcomes):**
   - `rounded-[5px]`, **no border (`border-0`)**, low-opacity tinted fill (`10–14%` opacity) + high-contrast text (`11–12px`, `font-medium`), optional `12px` icon.
   - Use for: `PASS`, `FAIL`, `BLOCKED`, `UNCERTAIN`, `RUNNING`, `NOT_EVALUATED`.
2. **`variant="dot"` (Status Dot + Plain Text — Live Operational Status):**
   - Solid `7px` colored circle + plain neutral text (`text-[var(--ve-text-primary)]`), **zero background, zero border**.
   - Use for: table status columns (`Healthy`, `Ready`, `Error`, `Active`).
3. **`variant="outline"` (Neutral Hairline + Colored Dot — Tags & Classifications):**
   - Transparent or white fill, `1px` neutral border (`var(--ve-border-default)`), `6px` colored dot + secondary/primary text.
   - Use for: `data_classification`, `environment`, labels, categories.

## 3. Flat Precision Tables & Balanced-Compact Density

- Place tables on a flat `#FFFFFF` / `#14161A` container with a `1px` hairline border and **no heavy drop shadow**.
- Use ultra-light horizontal row dividers (`var(--ve-border-subtle)`), no vertical column lines unless rendering spreadsheet traces.
- Keep row height at `36–40px` (`--ve-row-header: 36px`, `--ve-row-data: 40px`).
- Table headers: `11px`–`12px`, muted text (`var(--ve-text-muted)`), subtle background (`var(--ve-bg-subtle)`).
- Enforce `tabular-nums` and `font-mono` on IDs, hashes, latency, counts, and timestamps.

## 4. Controls, Dropdowns & Popovers

- Toolbar secondary buttons: `28–32px` height (`h-8`), `rounded-md`/`rounded-lg`, hairline neutral border or borderless ghost with subtle hover fill.
- Never let raw browser `<select>` arrows or double borders appear. Prefer custom popover menus (`SelectMenu` / `DropdownMenu`) with `rounded-xl` floating surface, `shadow-[var(--ve-shadow-md)]`, `p-1.5`, and `Check` indicator; when a native `<select>` is required for form/test semantics, style it with `appearance-none` and a crisp custom `ChevronDown`.
- Use soft focus rings (`border-color: var(--ve-focus-ring); box-shadow: 0 0 0 3px var(--ve-brand-ring)`) instead of harsh default browser outlines.

## 5. Shell Layering

- Separate the sidebar (`var(--ve-bg-subtle)`) from the main content canvas (`var(--ve-bg-canvas)`) with a clean `1px` hairline border or a lightly framed white content panel on a `#F7F7F8` shell.
- Keep top bar height compact (`48px` / `h-12`), clean tab bar, and single-border user menu trigger.

## 6. Pre-Ship Visual Craft Checklist

Before finishing any UI change, verify:
- [ ] Zero blue-tinted slate backgrounds or blue-filled sidebar active states.
- [ ] Badges match one of the 3 tiers (`soft`, `dot`, `outline`) with no heavy colored outlines.
- [ ] Zero double borders on dropdown triggers or nested cards.
- [ ] All interactive controls have consistent `32px`/`36px` heights, `cursor-pointer`, and soft focus rings.
- [ ] Both `Light` and OS-adaptive `System` (dark) modes remain crisp and WCAG AA legible.
