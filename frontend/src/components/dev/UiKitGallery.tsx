import { createColumnHelper } from "@tanstack/react-table";
import { ChevronDown, Info, Layers, Sparkles } from "lucide-react";
import { useState } from "react";
import { messages, type Locale } from "../../i18n/messages";
import { useAppStore, type ThemeMode } from "../../store/useAppStore";
import { DataTable, EmptyState, ErrorBanner, LoadingSkeleton, PageHeader } from "../shared";
import {
  Button,
  Card,
  Checkbox,
  Drawer,
  DropdownMenu,
  FormField,
  Input,
  ModalDialog,
  PasswordInput,
  SearchableCombobox,
  Select,
  SelectMenu,
  SemanticBadge,
  StepIndicator,
  Textarea,
  Tooltip,
  UiIcon,
  useToast,
} from "../ui";

interface SyntheticSampleRow {
  id: string;
  caseCode: string;
  target: string;
  verdict: "pass" | "fail" | "blocked" | "not_evaluated" | "uncertain" | "running";
  latencyMs: number;
}

const SYNTHETIC_ROWS: SyntheticSampleRow[] = [
  { id: "syn-1", caseCode: "SYN-001", target: "Synthetic REST", verdict: "pass", latencyMs: 142 },
  { id: "syn-2", caseCode: "SYN-002", target: "Synthetic Langflow", verdict: "fail", latencyMs: 318 },
  { id: "syn-3", caseCode: "SYN-003", target: "Synthetic REST", verdict: "blocked", latencyMs: 0 },
  {
    id: "syn-4",
    caseCode: "SYN-004",
    target: "Synthetic Workflow",
    verdict: "not_evaluated",
    latencyMs: 210,
  },
];

const SYNTHETIC_MODELS = [
  { value: "syn-deepseek-chat", label: "Synthetic DeepSeek Chat", sublabel: "syn-deepseek-chat" },
  {
    value: "syn-deepseek-reasoner",
    label: "Synthetic DeepSeek Reasoner",
    sublabel: "syn-deepseek-reasoner",
  },
  {
    value: "syn-embed-disabled",
    label: "Synthetic Embedding (Ineligible)",
    sublabel: "syn-embed-disabled",
    disabled: true,
  },
];

const colHelper = createColumnHelper<SyntheticSampleRow>();

const GALLERY_COLUMNS = [
  colHelper.accessor("caseCode", {
    header: "Case ID",
    cell: (info) => <span className="font-mono font-medium">{info.getValue()}</span>,
  }),
  colHelper.accessor("target", { header: "Target (Synthetic)" }),
  colHelper.accessor("verdict", {
    header: "Verdict",
    cell: (info) => (
      <SemanticBadge tone={info.getValue()}>{info.getValue().toUpperCase()}</SemanticBadge>
    ),
  }),
  colHelper.accessor("latencyMs", {
    header: "Latency",
    cell: (info) => <span className="font-mono tabular-nums">{info.getValue()} ms</span>,
  }),
];

/**
 * Development-only UI Kit & Design System Component Gallery (/dev/ui-kit).
 * Strictly excluded from production builds via import.meta.env.DEV (U04, UAC04).
 * Uses clearly synthetic sample data only; makes zero network requests.
 */
export function UiKitGallery() {
  const { locale, theme, setLocale, setTheme } = useAppStore();
  const t = messages[locale];
  const { pushToast } = useToast();

  const [dialogOpen, setDialogOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedRowId, setSelectedRowId] = useState<string | null>("syn-1");
  const [selectedModel, setSelectedModel] = useState<string | null>("syn-deepseek-chat");
  const [checked, setChecked] = useState(true);
  const [tableLoading, setTableLoading] = useState(false);
  const [selectedEnv, setSelectedEnv] = useState("test");

  return (
    <main
      data-testid="dev-ui-kit-gallery"
      className="min-h-screen bg-[var(--ve-bg-subtle)] p-6 text-[var(--ve-text-primary)]"
    >
      <div className="mx-auto max-w-5xl space-y-6">
        <PageHeader
          title="ViEvals UI Kit Gallery (Development Only)"
          subtitle="DR-05 AI Eval Precision · Self-hosted Inter + IBM Plex Mono · Light/System only · Synthetic sample data (0 network calls)"
          actions={
            <>
              <Select
                controlSize="sm"
                aria-label={t.language}
                value={locale}
                onChange={(e) => setLocale(e.target.value as Locale)}
              >
                <option value="vi">VI</option>
                <option value="en">EN</option>
              </Select>
              <Select
                controlSize="sm"
                aria-label={t.theme}
                value={theme}
                onChange={(e) => setTheme(e.target.value as ThemeMode)}
              >
                <option value="system">{t.themeSystem}</option>
                <option value="light">{t.themeLight}</option>
              </Select>
            </>
          }
        />

        {/* Typography, 3-Tier Badges & Icon Optical Scale */}
        <Card className="space-y-4 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <UiIcon icon={Layers} size="md" className="text-[var(--ve-text-muted)]" />
            <span>Typography, 3-Tier Status Badges & Custom Popover Select</span>
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <p className="text-lg font-semibold">
                Inter Variable — Tiêu đề tiếng Việt sắc nét (Đánh giá AI)
              </p>
              <p className="text-xs text-[var(--ve-text-secondary)]">
                Thống nhất 1 font chữ duy nhất (Inter Variable) với số liệu thẳng hàng tabular-nums:{" "}
                <span className="tabular-nums">99.42% · 1,000 cases · 142ms</span>
              </p>
              <div className="space-y-2 pt-1">
                <span className="block text-[11px] font-medium text-[var(--ve-text-muted)]">
                  Portal SelectMenu — biến thể Pill (chấm màu), Rich (mô tả + badge) & Searchable
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <SelectMenu
                    ariaLabel="Sample environment"
                    variant="pill"
                    value={selectedEnv}
                    onChange={setSelectedEnv}
                    className="w-48"
                    options={[
                      { value: "test", label: "Môi trường Test", dotTone: "pass" },
                      { value: "staging", label: "Môi trường Staging", dotTone: "uncertain" },
                      { value: "production", label: "Production", dotTone: "blocked" },
                    ]}
                  />
                  <SelectMenu
                    ariaLabel="Sample rich searchable select"
                    variant="rich"
                    searchable
                    value={selectedEnv}
                    onChange={setSelectedEnv}
                    className="w-60"
                    options={[
                      {
                        value: "test",
                        label: "Theo quy tắc",
                        description: "Chấm nhanh bằng biểu thức và đối chiếu chuẩn",
                        badge: "Nhanh",
                        badgeTone: "pass",
                      },
                      {
                        value: "staging",
                        label: "Kết hợp quy tắc và AI",
                        description: "Kiểm tra điều kiện cứng rồi dùng LLM Judge",
                        badge: "Khuyên dùng",
                        badgeTone: "running",
                      },
                      {
                        value: "production",
                        label: "AI chấm điểm",
                        description: "Đánh giá ngữ nghĩa theo kỳ vọng",
                        badge: "Live",
                        badgeTone: "uncertain",
                      },
                    ]}
                  />
                </div>
              </div>
            </div>
            <div className="space-y-3">
              <div>
                <p className="mb-1.5 text-[11px] font-medium text-[var(--ve-text-muted)]">
                  Tier 1 — Borderless Soft-Tint (Verdicts)
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <SemanticBadge tone="pass">PASS</SemanticBadge>
                  <SemanticBadge tone="fail">FAIL</SemanticBadge>
                  <SemanticBadge tone="blocked">BLOCKED</SemanticBadge>
                  <SemanticBadge tone="not_evaluated">NOT_EVALUATED</SemanticBadge>
                  <SemanticBadge tone="uncertain">UNCERTAIN</SemanticBadge>
                  <SemanticBadge tone="running">RUNNING</SemanticBadge>
                </div>
              </div>
              <div>
                <p className="mb-1.5 text-[11px] font-medium text-[var(--ve-text-muted)]">
                  Tier 2 — Dot + Plain Text (Operational Status)
                </p>
                <div className="flex flex-wrap items-center gap-4">
                  <SemanticBadge tone="pass" variant="dot">Ready</SemanticBadge>
                  <SemanticBadge tone="running" variant="dot">Running</SemanticBadge>
                  <SemanticBadge tone="blocked" variant="dot">Degraded</SemanticBadge>
                  <SemanticBadge tone="fail" variant="dot">Error</SemanticBadge>
                </div>
              </div>
              <div>
                <p className="mb-1.5 text-[11px] font-medium text-[var(--ve-text-muted)]">
                  Tier 3 — Neutral Hairline Outline + Dot (Tags & Classifications)
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <SemanticBadge tone="neutral" variant="outline">internal</SemanticBadge>
                  <SemanticBadge tone="running" variant="outline">chatbot</SemanticBadge>
                  <SemanticBadge tone="uncertain" variant="outline">langflow</SemanticBadge>
                  <SemanticBadge tone="blocked" variant="outline">production</SemanticBadge>
                </div>
              </div>
            </div>
          </div>
        </Card>

        {/* Buttons, Dropdown, Tooltip, Dialog, Drawer, Toast */}
        <Card className="space-y-4 p-4">
          <p className="text-xs font-semibold">Interactive Primitives</p>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" size="sm">
              Primary
            </Button>
            <Button variant="accent" size="sm">
              Accent
            </Button>
            <Button variant="secondary" size="sm">
              Secondary
            </Button>
            <Button variant="ghost" size="sm">
              Ghost
            </Button>
            <Button variant="danger" size="sm">
              Danger
            </Button>
            <Button variant="primary" size="sm" loading>
              Loading
            </Button>
            <Button variant="secondary" size="sm" disabled>
              Disabled
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setDialogOpen(true)}>
              Open Dialog
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setDrawerOpen(true)}>
              Open Drawer
            </Button>
            <DropdownMenu
              triggerLabel="Sample actions menu"
              trigger={
                <span className="inline-flex items-center gap-1">
                  Menu <UiIcon icon={ChevronDown} size="sm" className="text-[var(--ve-text-muted)]" />
                </span>
              }
              items={[
                {
                  id: "toast-ok",
                  label: "Trigger Success Toast",
                  onSelect: () =>
                    pushToast({
                      tone: "success",
                      title: "Synthetic Check Passed",
                      description: "No network requests were made.",
                    }),
                },
                {
                  id: "toast-err",
                  label: "Trigger Error Toast",
                  danger: true,
                  onSelect: () =>
                    pushToast({
                      tone: "error",
                      title: "Synthetic Error Preview",
                      description: "Sanitized error banner state.",
                    }),
                },
              ]}
            />
            <Tooltip content="Self-hosted Inter + IBM Plex Mono · Zero CDN calls">
              <span
                tabIndex={0}
                className="inline-flex h-8 cursor-default items-center gap-1.5 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2.5 text-xs font-medium text-[var(--ve-text-secondary)] shadow-[var(--ve-shadow-xs)]"
              >
                <UiIcon icon={Info} size="sm" className="text-[var(--ve-text-muted)]" /> Hover/Focus Tooltip
              </span>
            </Tooltip>
          </div>
        </Card>

        {/* Form Controls & Searchable Combobox */}
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card className="space-y-3 p-4">
            <p className="text-xs font-semibold">Form Controls & Validation States</p>
            <FormField label="Standard Input" htmlFor="gal-input" hint="Balanced-compact 36px height">
              <Input id="gal-input" placeholder="Synthetic target name" />
            </FormField>
            <FormField
              label="Validation Error Input"
              htmlFor="gal-err"
              error="Field is required (synthetic error state)."
              required
            >
              <Input id="gal-err" hasError defaultValue="invalid" />
            </FormField>
            <FormField label="Password Input (Masked)" htmlFor="gal-pw">
              <PasswordInput id="gal-pw" defaultValue="SyntheticPass!99" />
            </FormField>
            <FormField label="JSON Textarea (IBM Plex Mono)" htmlFor="gal-json">
              <Textarea id="gal-json" rows={2} mono defaultValue='{"synthetic": true}' />
            </FormField>
            <div className="space-y-2 pt-1">
              <Checkbox
                label="Enable optional deterministic check"
                description="LLM Judge stays OFF by default (FIN05)."
                checked={checked}
                onChange={(e) => setChecked(e.target.checked)}
              />
              <Checkbox label="Disabled custom checkbox" disabled />
            </div>
          </Card>

          <Card className="space-y-3 p-4">
            <p className="text-xs font-semibold">Searchable Combobox (Discovered Models Only)</p>
            <SearchableCombobox
              ariaLabel="Gallery model selector"
              options={SYNTHETIC_MODELS}
              value={selectedModel}
              onSelect={setSelectedModel}
              placeholder="Filter synthetic models..."
            />
            <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
              Selected: {selectedModel ?? "none"}
            </p>
          </Card>
        </div>

        {/* Step Indicator / Progress Steps */}
        <Card className="space-y-4 p-4">
          <p className="text-xs font-semibold">StepIndicator (Progress Steps · vertical & horizontal)</p>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
            <StepIndicator
              orientation="vertical"
              showProgressBar
              progressLabel="Bước 2 / 4"
              steps={[
                { id: 1, title: "Chọn chatbot", summary: "FoodGo Langflow · v1", status: "completed" },
                { id: 2, title: "Bộ dữ liệu", description: "Chọn hoặc tải workbook", status: "current" },
                { id: 3, title: "Cách chấm điểm", description: "Hoàn thành bước 2 trước", status: "locked" },
                { id: 4, title: "Rà soát và chạy", description: "Hoàn thành bước 3 trước", status: "locked" },
              ]}
            />
            <StepIndicator
              orientation="horizontal"
              showProgressBar
              progressLabel="Bước 2 / 4"
              steps={[
                { id: 1, title: "Chọn chatbot", summary: "FoodGo · v1", status: "completed" },
                { id: 2, title: "Bộ dữ liệu", description: "Đang thiết lập", status: "current" },
                { id: 3, title: "Cách chấm điểm", status: "locked" },
                { id: 4, title: "Rà soát và chạy", status: "locked" },
              ]}
            />
          </div>
        </Card>

        {/* Shared TanStack Table v8 DataTable */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold">Shared DataTable (TanStack Table v8 · 36/40px)</p>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setTableLoading((v) => !v)}
            >
              {tableLoading ? "Show Data" : "Preview Loading Skeleton"}
            </Button>
          </div>
          <DataTable
            data={SYNTHETIC_ROWS}
            columns={GALLERY_COLUMNS}
            loading={tableLoading}
            selectedRowId={selectedRowId}
            getRowId={(r) => r.id}
            onRowClick={(r) => setSelectedRowId(r.id)}
          />
        </div>

        {/* Shared States */}
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <EmptyState
            title="Empty State Preview"
            description="No synthetic records matched the current filter."
            action={
              <Button size="sm" variant="secondary">
                <Sparkles className="h-3.5 w-3.5" /> Reset Filter
              </Button>
            }
          />
          <Card className="space-y-2 p-4">
            <p className="text-xs font-semibold">Loading Skeleton</p>
            <LoadingSkeleton rows={3} />
          </Card>
          <Card className="space-y-2 p-4">
            <p className="text-xs font-semibold">Error Banner</p>
            <ErrorBanner message="SYNTHETIC_ERROR: Standardized sanitized error preview." />
          </Card>
        </div>
      </div>

      <ModalDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        title="Synthetic Modal Dialog"
        description="Keyboard Escape & focus trap powered by Radix Dialog."
      >
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="secondary" onClick={() => setDialogOpen(false)}>
            Close
          </Button>
        </div>
      </ModalDialog>

      <Drawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        title="Synthetic Inspection Drawer"
        description="Slide-over drawer pattern ready for trace & verdict details (supports custom bodyClassName for split-pane layouts)."
        bodyClassName="p-5"
      >
        <p className="text-xs text-[var(--ve-text-secondary)]">
          Synthetic drawer content — preserves focus management, header truncation, and Escape key close.
        </p>
      </Drawer>
    </main>
  );
}
