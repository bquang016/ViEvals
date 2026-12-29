---
name: icon-craft-system
description: >-
  Systematic workflow for evaluating icon libraries, discovering icons without guessing,
  and applying icons with proper optical weight, stroke calibration, sizing scale, and
  accessibility. Use whenever adding, replacing, or auditing icons in frontend code,
  including when building a new button, nav item, status, or empty state that needs one.
---
 
# Icon Craft System (Selection, Discovery & Optical Calibration)
 
Follow this workflow whenever choosing an icon library, looking up icon names, or rendering icons in UI components. For layout, color tokens, and badges, see `ui-craft-system`.
 
## 1. Choosing an Icon Library (One Library Per Project)
 
If the project already has an icon library, use it. Never mix libraries in one application. When none is installed, evaluate these candidates and confirm the choice with the user before installing:
 
| Library | Native Grid & Stroke | Style Variants | Best Fit | Agent Discovery Method |
| :--- | :--- | :--- | :--- | :--- |
| `lucide-react` | `24px`, default `strokeWidth={2}` | Uniform rounded outline | B2B SaaS, AI DevTools, `shadcn/ui` | Package exports + `lucide.dev` search |
| `@phosphor-icons/react` | `256` viewBox, 6 weights | `thin`, `light`, `regular`, `bold`, `fill`, `duotone` | Inactive outline vs active fill | Package metadata & category catalog |
| `@heroicons/react` | Separate `16px`, `20px`, `24px` drawings | Micro / Solid / Outline | Dense tables and `28–32px` toolbars | `/16/solid`, `/20/solid`, `/24/solid`, `/24/outline` paths |
| `@tabler/icons-react` | `24px`, default `stroke={2}` (may override to `1.5`) | Outline + Filled | Infrastructure / network / DB tools | Package exports & Tabler catalog |
| `@coolicons/react` | `24px`, `2px` stroke | 5 styles × 3 corner radii (`sharp`/`regular`/`round`) | UIs designed around a Coolicons style + radius | `npx @coolicons/cli search`, `/llms.txt`, `@coolicons/mcp` |
 
## 2. Four-Step Icon Discovery Workflow (Never Guess Names)
 
1. **Use the library's discovery channel first:** MCP, CLI search, `/llms.txt`, or the package's type exports. Never invent or regex-swap icon names. Do not infer icon names from Mobbin screenshots.
2. **Match the semantic metaphor, not a literal synonym:**
   - Refresh / sync data -> circular refresh arrows (`RefreshCw`), **never** an image rotation icon.
   - Version / immutable snapshot -> commit/history metaphor (`GitCommitHorizontal`, `History`).
   - Health / diagnostics -> pulse/activity (`HeartPulse`, `Activity`).
   - Compare at least 2 candidates before locking an icon for a core domain concept.
3. **Enforce group geometry consistency:** Icons in one group (sidebar nav, verdict states) share stroke weight, framing style, and size.
4. **Visual verification:** Render new or swapped icons at actual size on Light and Dark surfaces, in `/dev/ui-kit` if it exists, otherwise in the running app. A passing `tsc` is not enough. If you cannot render, say the icons are unverified.
 
## 3. Size Scale & Stroke
 
Lucide strokes scale with size (`rendered = strokeWidth × size / 24`). `1.75` is a deliberately light house style, slightly thinner than `Inter 13–14px` stems.
 
| Token / Context | Size | Tailwind | Stroke Width (Lucide) | Rendered |
| :--- | :--- | :--- | :--- | :--- |
| `xs` (chevron, tab close, badge icon) | `12px` | `h-3 w-3` | `2` | `1.0px` |
| `sm` (`h-8` buttons, table actions, toast) | `14px` | `h-3.5 w-3.5` | `1.75` | `1.02px` |
| `md` (sidebar nav, `h-9` buttons, inputs) | `16px` | `h-4 w-4` | `1.75` | `1.17px` |
| `lg` (empty states, section anchors) | `20px` | `h-5 w-5` | `1.5` | `1.25px` |
 
## 4. Color, Wrapper & Accessibility
 
- **Beside plain text:** default to `text-[var(--ve-text-muted)]`; step up to `text-[var(--ve-text-primary)]` on active/hover, or a semantic color for status.
- **Inside buttons and badges:** inherit `currentColor`, so icons stay legible on filled backgrounds.
- **Centralize defaults:** Use a shared `<UiIcon icon={...} size="sm" />` primitive that sets `strokeWidth` by size, `shrink-0`, and `aria-hidden="true"`. Create it if missing.
- **Accessibility:** Decorative icons are `aria-hidden="true"`. Every icon-only `<button>` MUST have an `aria-label`.
 