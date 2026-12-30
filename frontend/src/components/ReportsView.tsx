import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, FileSpreadsheet, RefreshCw, Search } from "lucide-react";
import { useState } from "react";
import { apiFetch, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import {
  ReportTemplateModal,
  type RowGranularity,
  type VerdictSource,
} from "./ReportTemplateModal";
import { ErrorBanner } from "./shared";
import {
  Button,
  Input,
  SelectMenu,
  SemanticBadge,
  UiIcon,
  type SemanticBadgeTone,
} from "./ui";

interface RunReportPayload {
  run: {
    id: string;
    project_id: string;
    name: string;
    status: string;
    run_mode: string;
    snapshot_hash: string;
    total_cases: number;
    total_turns: number;
  };
  verdict_source: VerdictSource;
  row_granularity: RowGranularity;
  blind_review: {
    is_active: boolean;
    pending_case_count: number;
  };
  metrics: {
    total_items: number;
    evaluated_count: number;
    pass_count: number;
    fail_count: number;
    pass_rate: number | null;
    status_counts: Record<string, number>;
    category_breakdown: Array<{
      category: string;
      total: number;
      evaluated: number;
      pass_count: number;
      fail_count: number;
      pass_rate: number | null;
    }>;
    latency_ms: {
      count: number;
      p50: number | null;
      p95: number | null;
      p99: number | null;
      max: number | null;
    };
    reliability: {
      total_turns: number;
      error_count: number;
      blocked_count: number;
      uncertain_count: number;
      cancelled_count: number;
      retried_turns: number;
      parse_fail_count: number;
    };
    cost_and_tokens: {
      cost_usd: {
        status: "known" | "partial" | "unknown";
        total: number | null;
        known_turns: number;
        unknown_turns: number;
      };
      tokens: {
        status: "known" | "partial" | "unknown";
        total: number | null;
        known_turns: number;
      };
    };
    trace_coverage: {
      total: number;
      collected: number;
      imported_offline: number;
      partial: number;
      missing: number;
      error: number;
      not_configured: number;
      coverage_rate: number | null;
    };
  };
}

interface ReportRowsResponse {
  total: number;
  limit: number;
  offset: number;
  is_blind_active: boolean;
  items: Array<{
    case_execution_id: string;
    turn_execution_id: string;
    external_case_key: string;
    title: string;
    category: string;
    turn_index: number;
    input_text: string;
    expected_behavior: string;
    response_preview: string;
    trace_id: string | null;
    trace_status: string;
    latency_ms: number | null;
    execution_status?: string;
    evaluation_status?: string;
    human_review_status?: string;
    qc_provenance?: string;
    status: string;
    pic: string;
    reason: string;
    verdict_source: string;
    verdict_grain: string;
    is_blind_masked: boolean;
  }>;
}

const REPORT_STATUSES = [
  "PASS",
  "FAIL",
  "ERROR",
  "BLOCKED",
  "UNCERTAIN",
  "CANCELLED",
  "PENDING",
  "NOT_EVALUATED",
  "N/A",
] as const;

function reportStatusTone(st: string): SemanticBadgeTone {
  switch (st) {
    case "PASS":
      return "pass";
    case "FAIL":
    case "ERROR":
      return "fail";
    case "BLOCKED":
      return "blocked";
    case "UNCERTAIN":
    case "PENDING":
      return "uncertain";
    default:
      return "neutral";
  }
}

function fmtPct(ratio: number | null): string {
  if (ratio === null || Number.isNaN(ratio)) return "—";
  return `${(ratio * 100).toFixed(1)}%`;
}

function fmtMs(ms: number | null): string {
  if (ms === null || Number.isNaN(ms)) return "—";
  return `${Math.round(ms)}ms`;
}

export function ReportsView({
  projectId,
  runId,
  runName,
}: {
  projectId: string;
  runId: string;
  runName: string;
}) {
  const { locale } = useAppStore();
  const t = messages[locale];

  const [verdictSource, setVerdictSource] = useState<VerdictSource>("qc_override_or_ai");
  const [granularity, setGranularity] = useState<RowGranularity>("turn");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [builderOpen, setBuilderOpen] = useState<boolean>(false);

  const reportQuery = useQuery({
    queryKey: ["run-report", runId, verdictSource, granularity],
    enabled: Boolean(runId),
    queryFn: () =>
      apiFetch<RunReportPayload>(
        `/api/v1/runs/${runId}/report?verdict_source=${verdictSource}&row_granularity=${granularity}`,
      ),
  });

  const rowsQuery = useQuery({
    queryKey: ["run-report-rows", runId, verdictSource, granularity, statusFilter, search],
    enabled: Boolean(runId),
    queryFn: () => {
      const qs = new URLSearchParams({
        verdict_source: verdictSource,
        row_granularity: granularity,
        limit: "50",
        offset: "0",
      });
      if (statusFilter) qs.set("status", statusFilter);
      if (search.trim()) qs.set("search", search.trim());
      return apiFetch<ReportRowsResponse>(`/api/v1/runs/${runId}/report/rows?${qs.toString()}`);
    },
  });

  const data = reportQuery.data;
  const metrics = data?.metrics;

  const costDisplay = () => {
    if (!metrics) return "—";
    const c = metrics.cost_and_tokens.cost_usd;
    if (c.status === "unknown") return t.reportCostUnknown;
    if (c.status === "partial") return `$${(c.total ?? 0).toFixed(4)} (${t.reportCostPartial})`;
    if ((c.total ?? 0) === 0) return t.reportCostZero;
    return `$${(c.total ?? 0).toFixed(4)}`;
  };

  return (
    <div className="space-y-4" data-testid="run-report-dashboard">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="w-52">
            <SelectMenu
              ariaLabel={t.reportVerdictSource}
              value={verdictSource}
              onChange={(v) => setVerdictSource(v as VerdictSource)}
              options={[
                { value: "qc_override_or_ai", label: t.reportVerdictQcOrAi },
                { value: "hybrid_ai", label: t.reportVerdictHybridAi },
                { value: "rule_only", label: t.reportVerdictRuleOnly },
                { value: "llm_judge", label: t.reportVerdictLlmJudge },
                { value: "qc_final_strict", label: t.reportVerdictQcOnly },
              ]}
            />
          </div>
          <div className="w-44">
            <SelectMenu
              ariaLabel={t.reportGranularity}
              value={granularity}
              onChange={(v) => setGranularity(v as RowGranularity)}
              options={[
                { value: "turn", label: t.reportGranularityTurn },
                { value: "case", label: t.reportGranularityCase },
              ]}
            />
          </div>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              void reportQuery.refetch();
              void rowsQuery.refetch();
            }}
            aria-label="Refresh report"
          >
            <UiIcon icon={RefreshCw} size="sm" />
          </Button>
        </div>

        <Button
          size="sm"
          variant="primary"
          onClick={() => setBuilderOpen(true)}
          data-testid="open-report-builder-btn"
        >
          <UiIcon icon={FileSpreadsheet} size="sm" />
          {t.reportOpenBuilderBtn}
        </Button>
      </div>

      {reportQuery.error && <ErrorBanner message={normalizeApiError(reportQuery.error).message} />}

      {data?.blind_review.is_active && (
        <div
          data-testid="report-blind-banner"
          className="flex items-start gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs text-[var(--ve-text-primary)]"
        >
          <UiIcon icon={AlertTriangle} size="sm" className="mt-0.5 text-[var(--ve-verdict-uncertain-dot)]" />
          <span>
            {t.reportBlindBanner} ({data.blind_review.pending_case_count})
          </span>
        </div>
      )}

      {/* KPI Metric Cards */}
      {metrics && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3">
            <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
              {t.reportPassRate}
            </div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-[var(--ve-text-primary)]">
              {fmtPct(metrics.pass_rate)}
            </div>
            <div className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {metrics.pass_count}/{metrics.evaluated_count} {t.reportEvaluatedDenom}
            </div>
          </div>

          <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3">
            <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
              {t.reportTraceCoverage}
            </div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-[var(--ve-text-primary)]">
              {fmtPct(metrics.trace_coverage.coverage_rate)}
            </div>
            <div className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {metrics.trace_coverage.collected + metrics.trace_coverage.imported_offline}/
              {metrics.trace_coverage.total} · {metrics.trace_coverage.missing} missing
            </div>
          </div>

          <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3">
            <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
              {t.reportLatencyTitle}
            </div>
            <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-[var(--ve-text-primary)]">
              {fmtMs(metrics.latency_ms.p50)} / {fmtMs(metrics.latency_ms.p95)} /{" "}
              {fmtMs(metrics.latency_ms.p99)}
            </div>
            <div className="mt-1 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              n={metrics.latency_ms.count} · max {fmtMs(metrics.latency_ms.max)}
            </div>
          </div>

          <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3">
            <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
              {t.reportReliabilityTitle}
            </div>
            <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-[var(--ve-text-primary)]">
              {metrics.reliability.error_count} err · {metrics.reliability.blocked_count} blk
            </div>
            <div className="mt-1 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {metrics.reliability.uncertain_count} unc · {metrics.reliability.retried_turns} retries
            </div>
          </div>

          <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3">
            <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
              {t.reportCostTokensTitle}
            </div>
            <div className="mt-1 text-sm font-semibold text-[var(--ve-text-primary)]">
              {costDisplay()}
            </div>
            <div className="mt-1 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              Tokens:{" "}
              {metrics.cost_and_tokens.tokens.status === "unknown"
                ? t.reportCostUnknown
                : (metrics.cost_and_tokens.tokens.total ?? 0).toLocaleString()}
            </div>
          </div>
        </div>
      )}

      {/* 9-Status Interactive Filter Strip */}
      {metrics && (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setStatusFilter("")}
            className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs transition-colors ${
              statusFilter === ""
                ? "border-[var(--ve-border-strong)] bg-[var(--ve-bg-muted)] font-medium text-[var(--ve-text-primary)]"
                : "border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)]"
            }`}
          >
            {t.reportAllStatuses} ({metrics.total_items})
          </button>
          {REPORT_STATUSES.map((st) => {
            const count = metrics.status_counts[st] ?? 0;
            if (count === 0 && statusFilter !== st) return null;
            return (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(statusFilter === st ? "" : st)}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition-colors ${
                  statusFilter === st
                    ? "border-[var(--ve-border-strong)] bg-[var(--ve-bg-muted)] font-medium text-[var(--ve-text-primary)]"
                    : "border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] hover:bg-[var(--ve-bg-subtle)]"
                }`}
              >
                <SemanticBadge variant="soft" tone={reportStatusTone(st)}>
                  {st}
                </SemanticBadge>
                <span className="font-mono tabular-nums text-[var(--ve-text-secondary)]">
                  {count}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* Category Breakdown Table */}
      {metrics && metrics.category_breakdown.length > 0 && (
        <div className="overflow-hidden rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
          <div className="border-b border-[var(--ve-border-subtle)] px-3 py-2 text-xs font-medium text-[var(--ve-text-primary)]">
            {t.reportCategoryBreakdown}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="h-9 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                  <th className="px-3">{t.reportCategoryCol}</th>
                  <th className="px-3 text-right">{t.reportEvaluatedCol}</th>
                  <th className="px-3 text-right">{t.reportPassCol}</th>
                  <th className="px-3 text-right">{t.reportFailCol}</th>
                  <th className="px-3 text-right">{t.reportPassRateCol}</th>
                </tr>
              </thead>
              <tbody>
                {metrics.category_breakdown.map((cat) => (
                  <tr
                    key={cat.category}
                    className="h-10 border-b border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]"
                  >
                    <td className="px-3 font-medium text-[var(--ve-text-primary)]">
                      {cat.category}
                    </td>
                    <td className="px-3 text-right font-mono tabular-nums">
                      {cat.evaluated}/{cat.total}
                    </td>
                    <td className="px-3 text-right font-mono tabular-nums">{cat.pass_count}</td>
                    <td className="px-3 text-right font-mono tabular-nums">{cat.fail_count}</td>
                    <td className="px-3 text-right font-mono tabular-nums">
                      {fmtPct(cat.pass_rate)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Row-level Drill-down Table */}
      <div className="overflow-hidden rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] px-3 py-2">
          <div className="text-xs font-medium text-[var(--ve-text-primary)]">
            {t.reportRowsTitle}{" "}
            {rowsQuery.data && (
              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                ({rowsQuery.data.total})
              </span>
            )}
          </div>
          <div className="relative w-64">
            <UiIcon
              icon={Search}
              size="sm"
              className="pointer-events-none absolute left-2.5 top-2 text-[var(--ve-text-muted)]"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.reportSearchPlaceholder}
              className="pl-8"
              data-testid="report-rows-search"
            />
          </div>
        </div>
        <div className="max-h-96 overflow-x-auto overflow-y-auto">
          {rowsQuery.data && rowsQuery.data.items.length > 0 ? (
            <table className="w-full min-w-[780px] border-collapse text-left text-xs">
              <thead className="sticky top-0 z-10 bg-[var(--ve-bg-subtle)]">
                <tr className="h-9 border-b border-[var(--ve-border-default)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                  <th className="px-3">Case / Turn</th>
                  <th className="px-3">{t.reportCategoryCol}</th>
                  <th className="px-3">Input / Response</th>
                  <th className="px-3">Trace ID</th>
                  <th className="px-3">{t.reportExecStatusCol}</th>
                  <th className="px-3">{t.reportEvalStatusCol}</th>
                  <th className="px-3">{t.reportReviewStatusCol}</th>
                  <th className="px-3">PIC &amp; Reason</th>
                </tr>
              </thead>
              <tbody>
                {rowsQuery.data.items.map((row) => {
                  const reviewLabelMap: Record<string, string> = {
                    none: t.reportReviewStatusNone,
                    direct_qc: t.reportReviewStatusDirectQc,
                    blind_pending: t.reportReviewStatusBlindPending,
                    blind_submitted: t.reportReviewStatusBlindSubmitted,
                    qc_finalized: t.reportReviewStatusQcFinalized,
                    excluded: t.reportReviewStatusExcluded,
                  };
                  const execSt = row.execution_status ?? "completed";
                  const evalSt = row.evaluation_status ?? row.status;
                  const revSt = row.human_review_status ?? "none";
                  return (
                    <tr
                      key={`${row.case_execution_id}-${row.turn_execution_id}`}
                      className="h-10 border-b border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]"
                    >
                      <td className="whitespace-nowrap px-3 font-mono text-[11px] text-[var(--ve-text-primary)]">
                        {row.external_case_key} #{row.turn_index}
                      </td>
                      <td className="whitespace-nowrap px-3 text-[var(--ve-text-secondary)]">
                        {row.category}
                      </td>
                      <td className="max-w-[240px] px-3">
                        <div className="truncate font-medium text-[var(--ve-text-primary)]" title={row.input_text}>
                          {row.input_text || "—"}
                        </div>
                        <div
                          className="truncate text-[11px] text-[var(--ve-text-muted)]"
                          title={row.response_preview}
                        >
                          {row.response_preview || "—"}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 font-mono text-[11px] text-[var(--ve-text-muted)]">
                        {row.trace_id ? row.trace_id.slice(0, 14) : "—"}
                      </td>
                      <td className="whitespace-nowrap px-3">
                        <SemanticBadge
                          variant="dot"
                          tone={execSt === "completed" ? "pass" : reportStatusTone(execSt.toUpperCase())}
                        >
                          {execSt}
                        </SemanticBadge>
                      </td>
                      <td className="whitespace-nowrap px-3">
                        <SemanticBadge variant="soft" tone={reportStatusTone(evalSt)}>
                          {evalSt}
                        </SemanticBadge>
                      </td>
                      <td className="whitespace-nowrap px-3">
                        <SemanticBadge
                          variant="outline"
                          tone={revSt === "blind_pending" ? "uncertain" : "neutral"}
                        >
                          {reviewLabelMap[revSt] ?? revSt}
                        </SemanticBadge>
                      </td>
                      <td className="max-w-[240px] px-3">
                        <div className="truncate text-[11px] font-medium text-[var(--ve-text-primary)]">
                          {row.pic || "—"}
                        </div>
                        <div
                          className="truncate text-[11px] text-[var(--ve-text-muted)]"
                          title={row.reason}
                        >
                          {row.reason || "—"}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <div className="p-6 text-center text-xs text-[var(--ve-text-muted)]">
              {t.reportNoRows}
            </div>
          )}
        </div>
      </div>

      <ReportTemplateModal
        open={builderOpen}
        onClose={() => setBuilderOpen(false)}
        projectId={projectId}
        runId={runId}
        runName={runName}
      />
    </div>
  );
}
