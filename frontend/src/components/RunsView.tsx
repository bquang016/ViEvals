import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  BarChart3,
  Bot,
  ChevronLeft,
  ChevronRight,
  Database,
  ExternalLink,
  FileSpreadsheet,
  FileUp,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Settings2,
  Square,
  Target,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiClient, apiFetch, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { buildCanonicalTabId, useAppStore } from "../store/useAppStore";
import {
  CaseEvaluationSection,
  EvaluationConfigModal,
  RunEvaluationSummaryBar,
  TurnEvaluationSection,
  verdictTone,
  type RunEvaluationOverview,
} from "./evaluations/EvaluationPanels";
import {
  OfflineTraceImportModal,
  TraceConfigModal,
  TurnTraceEvidenceSection,
  type RunTraceSummary,
  type TraceConnectorItem,
  type TraceProfileItem,
} from "./runs/TraceEvidencePanels";
import { ReportTemplateModal } from "./ReportTemplateModal";
import { ReportsView } from "./ReportsView";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Checkbox,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  Textarea,
  UiIcon,
  type SemanticBadgeTone,
} from "./ui";

type RunSummary = components["schemas"]["RunSummaryOut"];
type RunDetail = components["schemas"]["RunDetailOut"];
type RunPreflight = components["schemas"]["RunPreflightResponse"];
type CaseExec = components["schemas"]["CaseExecutionOut"];
type TurnExec = components["schemas"]["TurnExecutionOut"];
type RunEventItem = components["schemas"]["RunEventOut"];

const TERMINAL_RUN_STATES = new Set([
  "completed",
  "completed_with_errors",
  "failed",
  "cancelled",
]);

function statusTone(status: string): SemanticBadgeTone {
  switch (status) {
    case "completed":
      return "pass";
    case "running":
    case "queued":
    case "leased":
      return "running";
    case "paused":
    case "retry_wait":
    case "uncertain":
      return "uncertain";
    case "blocked":
      return "blocked";
    case "error":
    case "failed":
    case "completed_with_errors":
      return "fail";
    default:
      return "neutral";
  }
}

function formatStatusLabel(status: string, locale: string): string {
  if (locale !== "vi") {
    switch (status) {
      case "completed":
        return "Completed";
      case "completed_with_errors":
        return "Completed w/ Errors";
      case "running":
        return "Running";
      case "paused":
        return "Paused";
      case "queued":
        return "Queued";
      case "leased":
        return "Leased";
      case "retry_wait":
        return "Retry Wait";
      case "error":
        return "Execution Error";
      case "failed":
        return "Failed";
      case "blocked":
        return "Blocked";
      case "uncertain":
        return "Uncertain";
      case "cancelled":
        return "Cancelled";
      case "draft":
        return "Draft";
      default:
        return status;
    }
  }
  switch (status) {
    case "completed":
      return "Đã nhận phản hồi";
    case "completed_with_errors":
      return "Hoàn tất có lỗi";
    case "running":
      return "Đang chạy";
    case "paused":
      return "Đang tạm dừng";
    case "queued":
      return "Đang chờ";
    case "leased":
      return "Đang xử lý";
    case "retry_wait":
      return "Chờ thử lại";
    case "error":
      return "Lỗi thực thi";
    case "failed":
      return "Thất bại";
    case "blocked":
      return "Bị chặn";
    case "uncertain":
      return "Chưa chắc chắn";
    case "cancelled":
      return "Đã hủy";
    case "draft":
      return "Bản nháp";
    default:
      return status;
  }
}

function extractReadableInput(resolvedInput: Record<string, unknown> | null | undefined): {
  kind: "text" | "json" | "empty";
  content: string;
} {
  if (!resolvedInput || typeof resolvedInput !== "object") {
    return { kind: "empty", content: "" };
  }
  const keys = Object.keys(resolvedInput);
  if (keys.length === 0) {
    return { kind: "empty", content: "{}" };
  }
  for (const key of ["input_value", "text", "input", "message", "question", "query", "prompt"]) {
    const val = resolvedInput[key];
    if (typeof val === "string") {
      return { kind: "text", content: val };
    }
  }
  return { kind: "json", content: JSON.stringify(resolvedInput, null, 2) };
}

export function RunsView({
  tabId,
  isTabActive = true,
  initialRunId,
}: {
  tabId?: string;
  isTabActive?: boolean;
  initialRunId?: string;
} = {}) {
  const queryClient = useQueryClient();
  const { activeProjectId, locale, openTab, setTabDirty } = useAppStore();
  const qc = messages[locale];

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [modeFilter, setModeFilter] = useState<string>("");
  const [searchText, setSearchText] = useState<string>("");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(initialRunId ?? null);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [caseStatusFilter, setCaseStatusFilter] = useState<string>("");
  const [caseVerdictFilter, setCaseVerdictFilter] = useState<string>("");
  const [isCaseListCollapsed, setIsCaseListCollapsed] = useState<boolean>(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Create Run Modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [createMode, setCreateMode] = useState<"nocode" | "json">("nocode");
  const [runName, setRunName] = useState("Lần chạy kiểm thử");
  const [datasetVersionId, setDatasetVersionId] = useState("");
  const [targetVersionId, setTargetVersionId] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [traceConnectorId, setTraceConnectorId] = useState("");
  const [traceProfileId, setTraceProfileId] = useState("");
  const [traceConfigOpen, setTraceConfigOpen] = useState(false);
  const [offlineTraceOpen, setOfflineTraceOpen] = useState(false);
  const [evalModalOpen, setEvalModalOpen] = useState(false);
  const [runMode, setRunMode] = useState<"mock" | "offline" | "live">("live");
  const [concurrencyLimit, setConcurrencyLimit] = useState("5");
  const [requestTimeoutSec, setRequestTimeoutSec] = useState("30");
  const [maxSafeRetries, setMaxSafeRetries] = useState("2");
  const [repeats, setRepeats] = useState("1");
  const [maxRequests, setMaxRequests] = useState("");
  const [executionBudgetCapUsd, setExecutionBudgetCapUsd] = useState("");
  const [evaluationBudgetCapUsd, setEvaluationBudgetCapUsd] = useState("");
  const [totalBudgetCapUsd, setTotalBudgetCapUsd] = useState("");
  const [selectedCaseIdsText, setSelectedCaseIdsText] = useState("");
  const [evaluatorProfileRefsText, setEvaluatorProfileRefsText] = useState("");
  const [manualFixtureAck, setManualFixtureAck] = useState(false);
  const [unknownCostOptIn, setUnknownCostOptIn] = useState(true);
  const [advancedJsonText, setAdvancedJsonText] = useState("");
  const [advancedJsonError, setAdvancedJsonError] = useState<string | null>(null);
  const [preflightResult, setPreflightResult] = useState<RunPreflight | null>(null);
  const preservedTopExtraRef = useRef<Record<string, unknown>>({});
  const preservedPolicyExtraRef = useRef<Record<string, unknown>>({});

  // Offline Import Modal state
  const [offlineOpen, setOfflineOpen] = useState(false);
  const [offlineName, setOfflineName] = useState("Offline Imported Run");
  const [offlineDatasetVersionId, setOfflineDatasetVersionId] = useState("");
  const [offlineFormat, setOfflineFormat] = useState<"json" | "jsonl" | "csv" | "xlsx">("json");
  const [offlineFilename, setOfflineFilename] = useState("responses.json");
  const [offlineRawText, setOfflineRawText] = useState(
    '[{"external_case_key":"CASE-001","turn_index":1,"actual_response":"Synthetic offline reply"}]',
  );
  const [offlineCaseCol, setOfflineCaseCol] = useState("external_case_key");
  const [offlineTurnCol, setOfflineTurnCol] = useState("turn_index");
  const [offlineRespCol, setOfflineRespCol] = useState("actual_response");
  const [offlinePreview, setOfflinePreview] = useState<Record<string, unknown> | null>(null);

  // Durable SSE + Polling state (L03, R23)
  const [runDetailTab, setRunDetailTab] = useState<"execution" | "report">("execution");
  const [reportExportOpen, setReportExportOpen] = useState(false);
  const [directQcVerdict, setDirectQcVerdict] = useState<"PASS" | "FAIL" | "UNKNOWN" | "EXCLUDED">("PASS");
  const [directQcReason, setDirectQcReason] = useState("");
  const [directQcSuccessMsg, setDirectQcSuccessMsg] = useState<string | null>(null);
  const [streamMode, setStreamMode] = useState<"idle" | "sse" | "polling">("idle");
  const [liveEvents, setLiveEvents] = useState<RunEventItem[]>([]);
  const [seenSeqCount, setSeenSeqCount] = useState<number>(0);
  const [contiguousCursor, setContiguousCursor] = useState<number>(0);
  const seenEventSeqRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);

  const traceConnectorsQuery = useQuery<TraceConnectorItem[]>({
    queryKey: ["trace-connectors", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: () =>
      apiFetch<TraceConnectorItem[]>(`/api/v1/projects/${activeProjectId}/trace-connectors`),
  });

  const defaultProjectTraceConnectorId = useMemo(() => {
    const list = (traceConnectorsQuery.data ?? []).filter((c) => c.is_active);
    const live = list.find((c) =>
      ["langflow_monitor", "langfuse_live", "generic_json_http"].includes(c.connector_type),
    );
    return (live ?? list[0])?.id ?? null;
  }, [traceConnectorsQuery.data]);

  const traceProfilesQuery = useQuery<TraceProfileItem[]>({
    queryKey: ["trace-profiles", activeProjectId],
    enabled: Boolean(activeProjectId) && (createOpen || traceConfigOpen),
    queryFn: () =>
      apiFetch<TraceProfileItem[]>(`/api/v1/projects/${activeProjectId}/trace-profiles`),
  });

  const runTraceSummaryQuery = useQuery<RunTraceSummary>({
    queryKey: ["run-trace-summary", selectedRunId],
    enabled: Boolean(selectedRunId),
    queryFn: () => apiFetch<RunTraceSummary>(`/api/v1/runs/${selectedRunId}/traces/summary`),
  });

  const directQcQuery = useQuery<{
    run_id: string;
    total_records: number;
    by_case: Record<
      string,
      Array<{
        id: string;
        human_verdict: string;
        reviewer_name: string;
        reason: string;
        submitted_at: string;
        provenance: string;
      }>
    >;
  }>({
    queryKey: ["run-direct-qc", selectedRunId],
    enabled: Boolean(selectedRunId),
    queryFn: () => apiFetch(`/api/v1/runs/${selectedRunId}/direct-qc`),
  });

  const directQcMutation = useMutation({
    mutationFn: async (caseExecId: string) => {
      const existingCount = directQcQuery.data?.by_case?.[caseExecId]?.length ?? 0;
      return apiFetch(`/api/v1/runs/${selectedRunId}/case-executions/${caseExecId}/direct-qc`, {
        method: "POST",
        body: JSON.stringify({
          human_verdict: directQcVerdict,
          reason: directQcReason.trim(),
          notes: "",
          expected_review_count: existingCount,
          idempotency_key: `direct-qc-${caseExecId}-${existingCount}-${Date.now()}`,
        }),
      });
    },
    onSuccess: () => {
      setDirectQcReason("");
      setDirectQcSuccessMsg(qc.directQcSavedToast);
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["run-direct-qc", selectedRunId] });
      void queryClient.invalidateQueries({ queryKey: ["run-report", selectedRunId] });
      void queryClient.invalidateQueries({ queryKey: ["run-report-rows", selectedRunId] });
    },
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  const bulkTraceRefetchMutation = useMutation({
    mutationFn: (runId: string) => {
      const hasUnconfigured = (runTraceSummaryQuery.data?.status_counts?.not_configured ?? 0) > 0;
      const overrideId =
        hasUnconfigured && defaultProjectTraceConnectorId
          ? defaultProjectTraceConnectorId
          : undefined;
      return apiFetch<Record<string, unknown>>(`/api/v1/runs/${runId}/traces/refetch`, {
        method: "POST",
        body: JSON.stringify({
          scope: overrideId ? "all" : "missing_or_error",
          execute_sync: true,
          ...(overrideId ? { connector_override_id: overrideId } : {}),
        }),
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["run-trace-summary", selectedRunId] });
      void queryClient.invalidateQueries({ queryKey: ["turn-trace", selectedRunId] });
      void queryClient.invalidateQueries({ queryKey: ["case-turns"] });
    },
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  const runsQuery = useQuery({
    queryKey: ["runs", activeProjectId, statusFilter, modeFilter, searchText],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/runs", {
        params: {
          path: { project_id: activeProjectId! },
          query: {
            status: statusFilter || undefined,
            run_mode: modeFilter || undefined,
            search: searchText || undefined,
            page: 1,
            page_size: 50,
          },
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  // Load published dataset versions & target versions for no-code selectors (no raw UUID entry)
  const datasetsQuery = useQuery({
    queryKey: ["runs-datasets", activeProjectId],
    enabled: Boolean(activeProjectId) && (createOpen || offlineOpen),
    queryFn: async () => {
      const { data: datasets, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/datasets",
        { params: { path: { project_id: activeProjectId! } } },
      );
      if (error || !datasets) return [];
      const versionOptions: { value: string; label: string }[] = [];
      for (const ds of datasets) {
        const { data: vers } = await apiClient.GET("/api/v1/datasets/{dataset_id}/versions", {
          params: { path: { dataset_id: ds.id } },
        });
        for (const v of vers ?? []) {
          if (v.status === "published" && v.is_immutable) {
            versionOptions.push({
              value: v.id,
              label: `${ds.name} — v${v.version_number} (${locale === "vi" ? "Đã xuất bản" : "Published"})`,
            });
          }
        }
      }
      return versionOptions;
    },
  });

  const targetsQuery = useQuery({
    queryKey: ["runs-targets", activeProjectId],
    enabled: Boolean(activeProjectId) && createOpen,
    queryFn: async () => {
      const { data: targets, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/targets",
        { params: { path: { project_id: activeProjectId! } } },
      );
      if (error || !targets) return [];
      const versionOptions: { value: string; label: string }[] = [];
      for (const tg of targets) {
        const { data: vers } = await apiClient.GET("/api/v1/targets/{target_id}/versions", {
          params: { path: { target_id: tg.id } },
        });
        for (const v of vers ?? []) {
          versionOptions.push({
            value: v.id,
            label: `${tg.name} (${tg.adapter_type}) — v${v.version_number}`,
          });
        }
      }
      return versionOptions;
    },
  });

  const suitesQuery = useQuery({
    queryKey: ["runs-suites", activeProjectId],
    enabled: Boolean(activeProjectId) && createOpen,
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/suites", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) return [];
      return data.map((s) => ({ value: s.id, label: `${s.name} (${s.suite_type})` }));
    },
  });

  const runDetailQuery = useQuery({
    queryKey: ["run-detail", selectedRunId],
    enabled: Boolean(selectedRunId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/runs/{run_id}", {
        params: { path: { run_id: selectedRunId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const runEvaluationsQuery = useQuery({
    queryKey: ["run-evaluations", selectedRunId],
    queryFn: () => apiFetch<RunEvaluationOverview>(`/api/v1/runs/${selectedRunId}/evaluations`),
    enabled: Boolean(selectedRunId),
    refetchInterval: (query) => {
      const st = query.state.data?.latest_job?.status;
      return st === "queued" || st === "running" ? 2000 : false;
    },
  });

  const casesQuery = useQuery({
    queryKey: ["run-cases", selectedRunId, caseStatusFilter],
    enabled: Boolean(selectedRunId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/runs/{run_id}/case-executions", {
        params: {
          path: { run_id: selectedRunId! },
          query: {
            status: caseStatusFilter || undefined,
            page: 1,
            page_size: 100,
          },
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const turnsQuery = useQuery({
    queryKey: ["case-turns", selectedCaseId],
    enabled: Boolean(selectedCaseId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/case-executions/{case_exec_id}/turns", {
        params: { path: { case_exec_id: selectedCaseId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const filteredCases = useMemo(() => {
    const items = casesQuery.data?.items ?? [];
    if (!caseVerdictFilter) return items;
    return items.filter((ce: CaseExec) => {
      const v = runEvaluationsQuery.data?.case_results?.[ce.id]?.verdict ?? "NOT_EVALUATED";
      return v === caseVerdictFilter;
    });
  }, [casesQuery.data, caseVerdictFilter, runEvaluationsQuery.data]);

  const selectedCaseIndex = useMemo(
    () => filteredCases.findIndex((c) => c.id === selectedCaseId),
    [filteredCases, selectedCaseId],
  );

  const selectedCaseExec = useMemo(
    () => (casesQuery.data?.items ?? []).find((c) => c.id === selectedCaseId) ?? null,
    [casesQuery.data, selectedCaseId],
  );

  const snapshotDatasetId = useMemo(() => {
    const dv = runDetailQuery.data?.config_snapshot?.dataset_version as
      | { dataset_id?: unknown }
      | undefined;
    return typeof dv?.dataset_id === "string" && dv.dataset_id.length > 0 ? dv.dataset_id : null;
  }, [runDetailQuery.data]);

  // Read frozen immutable test case expected fields via existing read contract (zero backend API change — UX04)
  const frozenCaseQuery = useQuery({
    queryKey: ["run-frozen-case", snapshotDatasetId, selectedCaseExec?.test_case_id],
    enabled: Boolean(snapshotDatasetId && selectedCaseExec?.test_case_id),
    retry: false,
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/datasets/{dataset_id}/cases/{case_id}", {
        params: {
          path: {
            dataset_id: snapshotDatasetId!,
            case_id: selectedCaseExec!.test_case_id,
          },
        },
      });
      if (error || !data) return null;
      return data;
    },
  });

  // Track unsaved modal work on this tab so closing warns before discard (WS03/WS04)
  useEffect(() => {
    if (!tabId) return;
    setTabDirty(tabId, createOpen || offlineOpen);
    return () => setTabDirty(tabId, false);
  }, [tabId, createOpen, offlineOpen, setTabDirty]);

  // Reset event buffer when switching selected run
  useEffect(() => {
    seenEventSeqRef.current = new Set();
    lastSeqRef.current = 0;
    setLiveEvents([]);
    setSeenSeqCount(0);
    setContiguousCursor(0);
    setSelectedCaseId(null);
  }, [selectedRunId]);

  const activeRunStatus = runDetailQuery.data?.status;

  // Durable SSE subscription + automatic 2s REST polling fallback with dedup (L03, R23, P41-D06)
  // Pauses background polling/SSE when tab is inactive to avoid hidden ongoing requests (WS03).
  useEffect(() => {
    if (!selectedRunId || !isTabActive) {
      if (!selectedRunId) setStreamMode("idle");
      return undefined;
    }

    let closed = false;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let es: EventSource | null = null;

    const ingestEvents = (incoming: RunEventItem[]) => {
      const fresh: RunEventItem[] = [];
      for (const ev of incoming) {
        if (!seenEventSeqRef.current.has(ev.run_event_seq)) {
          seenEventSeqRef.current.add(ev.run_event_seq);
          fresh.push(ev);
        }
      }
      // Advance contiguous cursor strictly without skipping gaps (R06, IA410-06, L03)
      while (seenEventSeqRef.current.has(lastSeqRef.current + 1)) {
        lastSeqRef.current += 1;
      }
      setSeenSeqCount(seenEventSeqRef.current.size);
      setContiguousCursor(lastSeqRef.current);
      if (fresh.length > 0) {
        setLiveEvents((prev) =>
          [...prev, ...fresh]
            .sort((a, b) => a.run_event_seq - b.run_event_seq)
            .slice(-200),
        );
        void queryClient.invalidateQueries({ queryKey: ["run-detail", selectedRunId] });
        void queryClient.invalidateQueries({ queryKey: ["run-cases", selectedRunId] });
        void queryClient.invalidateQueries({ queryKey: ["case-turns"] });
        void queryClient.invalidateQueries({ queryKey: ["run-evaluations", selectedRunId] });
        void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
      }
    };

    const pollOnce = async () => {
      // Drain all paginated history pages until caught up to last_event_seq (R06, IA410-06)
      let cursor = lastSeqRef.current;
      for (let pageGuard = 0; pageGuard < 50 && !closed; pageGuard += 1) {
        const { data } = await apiClient.GET("/api/v1/runs/{run_id}/events/history", {
          params: {
            path: { run_id: selectedRunId },
            query: { after_seq: cursor, limit: 200 },
          },
        });
        if (!data || closed) break;
        ingestEvents(data.items);
        if (data.items.length < 200) break;
        const lastItem = data.items[data.items.length - 1];
        if (!lastItem || lastItem.run_event_seq <= cursor) break;
        cursor = lastItem.run_event_seq;
      }
    };

    // Always catch up from persisted PG history immediately on mount/refresh
    void pollOnce();

    if (activeRunStatus && TERMINAL_RUN_STATES.has(activeRunStatus)) {
      setStreamMode("idle");
      return () => {
        closed = true;
      };
    }

    const startPollingFallback = () => {
      if (closed || pollTimer) return;
      setStreamMode("polling");
      pollTimer = setInterval(() => {
        void pollOnce();
      }, 2000);
    };

    if (typeof EventSource !== "undefined") {
      try {
        const apiBase = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";
        const url = `${apiBase}/api/v1/runs/${encodeURIComponent(selectedRunId)}/events?last_event_id=${lastSeqRef.current}`;
        es = new EventSource(url, { withCredentials: true });
        es.onopen = () => {
          if (!closed) setStreamMode("sse");
        };
        const handleMessage = (evt: MessageEvent) => {
          try {
            const parsed = JSON.parse(String(evt.data)) as RunEventItem;
            ingestEvents([parsed]);
          } catch {
            // ignore malformed heartbeat
          }
        };
        es.onmessage = handleMessage;
        for (const evType of [
          "run_created",
          "run_started",
          "run_paused",
          "run_resumed",
          "run_cancelled",
          "run_finished",
          "turn_leased",
          "turn_completed",
          "turn_error",
          "turn_blocked",
          "turn_uncertain",
          "turn_retry_wait",
          "turn_lease_recovered",
        ]) {
          es.addEventListener(evType, handleMessage as EventListener);
        }
        es.onerror = () => {
          es?.close();
          es = null;
          startPollingFallback();
        };
      } catch {
        startPollingFallback();
      }
    } else {
      startPollingFallback();
    }

    return () => {
      closed = true;
      es?.close();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [selectedRunId, isTabActive, activeRunStatus, activeProjectId, queryClient]);

  const parseStrictInt = (raw: string, fallback: number, min: number, max: number): number => {
    const trimmed = raw.trim();
    if (trimmed === "") return fallback;
    const num = Number(trimmed);
    if (!Number.isInteger(num)) return fallback;
    return Math.max(min, Math.min(max, num));
  };

  const parseStrictFloat = (raw: string, fallback: number, min: number, max: number): number => {
    const trimmed = raw.trim();
    if (trimmed === "") return fallback;
    const num = Number(trimmed);
    if (!Number.isFinite(num)) return fallback;
    return Math.max(min, Math.min(max, num));
  };

  const buildPreflightPayload = () => {
    const selectedCases = selectedCaseIdsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const evalRefs = evaluatorProfileRefsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      ...preservedTopExtraRef.current,
      name: runName || "Execution Run",
      dataset_version_id: datasetVersionId,
      target_version_id: runMode === "offline" ? null : targetVersionId || null,
      run_mode: runMode,
      suite_id: suiteId || null,
      selected_case_ids: selectedCases.length > 0 ? selectedCases : null,
      ...(traceConnectorId ? { trace_connector_id: traceConnectorId } : {}),
      ...(traceProfileId ? { trace_extraction_profile_id: traceProfileId } : {}),
      policy: {
        ...preservedPolicyExtraRef.current,
        concurrency_limit: parseStrictInt(concurrencyLimit, 5, 1, 20),
        request_timeout_sec: parseStrictFloat(requestTimeoutSec, 30, 1, 120),
        max_safe_retries: parseStrictInt(maxSafeRetries, 2, 0, 5),
        repeats: parseStrictInt(repeats, 1, 1, 50),
        lease_duration_sec: 90,
        lease_heartbeat_sec: 10,
        execution_budget_cap_usd: executionBudgetCapUsd.trim() || null,
        evaluation_budget_cap_usd: evaluationBudgetCapUsd.trim() || null,
        total_budget_cap_usd: totalBudgetCapUsd.trim() || null,
        max_requests: maxRequests.trim() ? Number(maxRequests) : null,
        manual_fixture_acknowledged: manualFixtureAck,
        unknown_cost_opt_in: unknownCostOptIn,
        judge_enabled: false,
        evaluator_profile_refs: evalRefs,
      },
    };
  };

  const switchToJsonMode = () => {
    setAdvancedJsonText(JSON.stringify(buildPreflightPayload(), null, 2));
    setAdvancedJsonError(null);
    setCreateMode("json");
  };

  const switchToNoCodeMode = () => {
    try {
      const rawParsed = JSON.parse(advancedJsonText) as Record<string, unknown>;
      if (!rawParsed || typeof rawParsed !== "object" || Array.isArray(rawParsed)) {
        setAdvancedJsonError("Root JSON payload must be an object.");
        return;
      }
      const knownTop = new Set([
        "name",
        "dataset_version_id",
        "target_version_id",
        "run_mode",
        "suite_id",
        "selected_case_ids",
        "trace_connector_id",
        "trace_extraction_profile_id",
        "policy",
      ]);
      const extraTop: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(rawParsed)) {
        if (!knownTop.has(k)) extraTop[k] = v;
      }
      preservedTopExtraRef.current = extraTop;

      if (typeof rawParsed.name === "string") setRunName(rawParsed.name);
      if (typeof rawParsed.dataset_version_id === "string")
        setDatasetVersionId(rawParsed.dataset_version_id);
      if (typeof rawParsed.target_version_id === "string")
        setTargetVersionId(rawParsed.target_version_id);
      if (rawParsed.suite_id !== undefined)
        setSuiteId(rawParsed.suite_id ? String(rawParsed.suite_id) : "");
      if (rawParsed.trace_connector_id !== undefined)
        setTraceConnectorId(
          rawParsed.trace_connector_id ? String(rawParsed.trace_connector_id) : "",
        );
      if (rawParsed.trace_extraction_profile_id !== undefined)
        setTraceProfileId(
          rawParsed.trace_extraction_profile_id
            ? String(rawParsed.trace_extraction_profile_id)
            : "",
        );
      if (
        rawParsed.run_mode === "mock" ||
        rawParsed.run_mode === "offline" ||
        rawParsed.run_mode === "live"
      ) {
        setRunMode(rawParsed.run_mode);
      }
      if (Array.isArray(rawParsed.selected_case_ids)) {
        setSelectedCaseIdsText(rawParsed.selected_case_ids.map(String).join(", "));
      } else if (rawParsed.selected_case_ids === null) {
        setSelectedCaseIdsText("");
      }

      if (rawParsed.policy && typeof rawParsed.policy === "object" && !Array.isArray(rawParsed.policy)) {
        const pol = rawParsed.policy as Record<string, unknown>;
        const knownPol = new Set([
          "concurrency_limit",
          "request_timeout_sec",
          "max_safe_retries",
          "repeats",
          "lease_duration_sec",
          "lease_heartbeat_sec",
          "execution_budget_cap_usd",
          "evaluation_budget_cap_usd",
          "total_budget_cap_usd",
          "max_requests",
          "manual_fixture_acknowledged",
          "unknown_cost_opt_in",
          "judge_enabled",
          "evaluator_profile_refs",
        ]);
        const extraPol: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(pol)) {
          if (!knownPol.has(k)) extraPol[k] = v;
        }
        preservedPolicyExtraRef.current = extraPol;

        if (pol.concurrency_limit !== undefined) setConcurrencyLimit(String(pol.concurrency_limit));
        if (pol.request_timeout_sec !== undefined)
          setRequestTimeoutSec(String(pol.request_timeout_sec));
        if (pol.max_safe_retries !== undefined) setMaxSafeRetries(String(pol.max_safe_retries));
        if (pol.repeats !== undefined) setRepeats(String(pol.repeats));
        setMaxRequests(pol.max_requests != null ? String(pol.max_requests) : "");
        setExecutionBudgetCapUsd(
          pol.execution_budget_cap_usd != null ? String(pol.execution_budget_cap_usd) : "",
        );
        setEvaluationBudgetCapUsd(
          pol.evaluation_budget_cap_usd != null ? String(pol.evaluation_budget_cap_usd) : "",
        );
        setTotalBudgetCapUsd(
          pol.total_budget_cap_usd != null ? String(pol.total_budget_cap_usd) : "",
        );
        setManualFixtureAck(Boolean(pol.manual_fixture_acknowledged));
        setUnknownCostOptIn(Boolean(pol.unknown_cost_opt_in));
        if (Array.isArray(pol.evaluator_profile_refs)) {
          setEvaluatorProfileRefsText(pol.evaluator_profile_refs.map(String).join(", "));
        }
      }
      setAdvancedJsonError(null);
      setCreateMode("nocode");
    } catch {
      setAdvancedJsonError("Invalid JSON syntax; fix JSON before switching back to No-code form.");
    }
  };

  const preflightMutation = useMutation({
    mutationFn: async () => {
      setActionError(null);
      const body =
        createMode === "json"
          ? (JSON.parse(advancedJsonText) as ReturnType<typeof buildPreflightPayload>)
          : buildPreflightPayload();
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/runs/preflight", {
        params: { path: { project_id: activeProjectId! } },
        body,
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (data) => setPreflightResult(data),
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const createRunMutation = useMutation({
    mutationFn: async () => {
      if (!preflightResult?.preflight_token) {
        throw new Error("Run preflight first.");
      }
      const base =
        createMode === "json"
          ? (JSON.parse(advancedJsonText) as ReturnType<typeof buildPreflightPayload>)
          : buildPreflightPayload();
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          ...base,
          preflight_token: preflightResult.preflight_token,
          auto_start: true,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (data) => {
      setCreateOpen(false);
      setPreflightResult(null);
      if (tabId) {
        openTab({
          id: buildCanonicalTabId("runs", activeProjectId, data.id),
          kind: "runs",
          titleKey: "navRuns",
          label: data.name,
          projectId: activeProjectId ?? undefined,
          resourceId: data.id,
          closable: true,
        });
      } else {
        setSelectedRunId(data.id);
      }
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const lifecycleMutation = useMutation({
    mutationFn: async ({
      runId,
      action,
    }: {
      runId: string;
      action: "start" | "pause" | "resume" | "cancel";
    }) => {
      setActionError(null);
      const pathMap = {
        start: "/api/v1/runs/{run_id}/start",
        pause: "/api/v1/runs/{run_id}/pause",
        resume: "/api/v1/runs/{run_id}/resume",
        cancel: "/api/v1/runs/{run_id}/cancel",
      } as const;
      const { data, error } = await apiClient.POST(pathMap[action], {
        params: { path: { run_id: runId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["run-detail", selectedRunId] });
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const rerunMutation = useMutation({
    mutationFn: async ({
      runId,
      scope,
    }: {
      runId: string;
      scope: "errors" | "blocked" | "uncertain" | "all";
    }) => {
      setActionError(null);
      const { data, error } = await apiClient.POST("/api/v1/runs/{run_id}/rerun", {
        params: { path: { run_id: runId } },
        body: { scope, auto_start: true },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (child) => {
      setSelectedRunId(child.id);
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const offlinePreviewMutation = useMutation({
    mutationFn: async () => {
      setActionError(null);
      const b64 = btoa(unescape(encodeURIComponent(offlineRawText)));
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/runs/offline/preview",
        {
          params: { path: { project_id: activeProjectId! } },
          body: {
            dataset_version_id: offlineDatasetVersionId,
            filename: offlineFilename,
            file_format: offlineFormat,
            content_b64: b64,
            mapping: {
              case_key_column: offlineCaseCol,
              turn_index_column: offlineTurnCol,
              response_column: offlineRespCol,
              trace_ref_column: "trace_id",
              external_verdict_column: "eval_final_status",
              http_status_column: "http_status",
            },
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (data) => setOfflinePreview(data),
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const offlineImportMutation = useMutation({
    mutationFn: async () => {
      const b64 = btoa(unescape(encodeURIComponent(offlineRawText)));
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/runs/offline/import",
        {
          params: { path: { project_id: activeProjectId! } },
          body: {
            name: offlineName,
            dataset_version_id: offlineDatasetVersionId,
            filename: offlineFilename,
            file_format: offlineFormat,
            content_b64: b64,
            provenance_label: "offline_import",
            mapping: {
              case_key_column: offlineCaseCol,
              turn_index_column: offlineTurnCol,
              response_column: offlineRespCol,
              trace_ref_column: "trace_id",
              external_verdict_column: "eval_final_status",
              http_status_column: "http_status",
            },
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (run) => {
      setOfflineOpen(false);
      setOfflinePreview(null);
      setSelectedRunId(run.id);
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setActionError(`${norm.code}: ${norm.message}`);
    },
  });

  const runDetail: RunDetail | undefined = runDetailQuery.data;
  const progressPct = useMemo(() => {
    if (!runDetail || runDetail.total_turns <= 0) return 0;
    const finished =
      runDetail.completed_turns +
      runDetail.error_turns +
      runDetail.blocked_turns +
      runDetail.uncertain_turns +
      runDetail.cancelled_turns;
    return Math.min(100, Math.round((finished / runDetail.total_turns) * 100));
  }, [runDetail]);

  if (!activeProjectId) {
    return (
      <EmptyState
        title={locale === "vi" ? "Chưa chọn dự án" : "No project selected"}
        description={
          locale === "vi"
            ? "Chọn một dự án ở thanh bên để quản lý và theo dõi Execution Runs."
            : "Select a project in the sidebar to manage and monitor Execution Runs."
        }
      />
    );
  }

  const isDedicatedRunTab = Boolean(initialRunId);

  const openRunInDedicatedTab = (r: { id: string; name: string }, preview = true) => {
    if (tabId) {
      openTab({
        id: buildCanonicalTabId("runs", activeProjectId, r.id),
        kind: "runs",
        titleKey: "navRuns",
        label: r.name,
        projectId: activeProjectId ?? undefined,
        resourceId: r.id,
        closable: true,
        isPreview: preview,
      });
    } else {
      setSelectedRunId(r.id);
    }
  };

  const isVi = locale === "vi";

  return (
    <div className="space-y-3" data-testid="runs-workspace">
      {!isDedicatedRunTab && (
        <>
          <PageHeader
            title={qc.navRuns}
            subtitle={qc.qcRunListSubtitle}
            actions={
              <div className="flex items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  data-testid="open-trace-config-btn"
                  onClick={() => setTraceConfigOpen(true)}
                >
                  <Settings2 className="mr-1.5 h-3.5 w-3.5" />
                  {isVi ? "Cấu hình Trace" : "Trace Settings"}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  data-testid="open-offline-import-btn"
                  onClick={() => {
                    setOfflinePreview(null);
                    setOfflineOpen(true);
                  }}
                >
                  <FileUp className="mr-1.5 h-3.5 w-3.5" />
                  {isVi ? "Nhập phản hồi Offline" : "Import Offline Responses"}
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  data-testid="open-create-run-btn"
                  onClick={() => {
                    setPreflightResult(null);
                    setCreateMode("nocode");
                    setCreateOpen(true);
                  }}
                >
                  <Plus className="mr-1.5 h-3.5 w-3.5" />
                  {isVi ? "Tạo lần chạy mới" : "New Run"}
                </Button>
              </div>
            }
          />

          {actionError && <ErrorBanner message={actionError} />}

          {/* Compact Single-Row Filter Toolbar (Linear/Airtable style) */}
          <div className="flex flex-wrap items-center gap-2 border-b border-[var(--ve-border-default)] pb-2.5">
            <div className="w-56">
              <Input
                placeholder={isVi ? "Tìm theo tên lần chạy..." : "Search runs..."}
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                aria-label="Search runs"
              />
            </div>
            <div className="w-48">
              <SelectMenu
                ariaLabel="Filter status"
                value={statusFilter}
                onChange={setStatusFilter}
                options={[
                  { value: "", label: isVi ? "Mọi trạng thái" : "All statuses" },
                  { value: "running", label: formatStatusLabel("running", locale) },
                  { value: "paused", label: formatStatusLabel("paused", locale) },
                  { value: "completed", label: formatStatusLabel("completed", locale) },
                  {
                    value: "completed_with_errors",
                    label: formatStatusLabel("completed_with_errors", locale),
                  },
                  { value: "cancelled", label: formatStatusLabel("cancelled", locale) },
                ]}
              />
            </div>
            <div className="w-36">
              <SelectMenu
                ariaLabel="Filter mode"
                value={modeFilter}
                onChange={setModeFilter}
                options={[
                  { value: "", label: isVi ? "Mọi chế độ" : "All modes" },
                  { value: "mock", label: isVi ? "Mock ($0)" : "Mock" },
                  { value: "offline", label: "Offline" },
                ]}
              />
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void runsQuery.refetch()}
              aria-label="Refresh runs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          </div>

          {/* Flat Full-Width Runs Table (Sticky header + horizontal/vertical scroll — Option A + WS06) */}
          <div className="overflow-hidden rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
            {runsQuery.data && runsQuery.data.items.length > 0 ? (
              <div className="max-h-[68vh] overflow-x-auto overflow-y-auto">
                <table className="w-full min-w-[680px] border-collapse text-left text-xs">
                  <thead className="sticky top-0 z-10">
                    <tr className="h-9 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                      <th className="whitespace-nowrap px-3">{isVi ? "Lần chạy" : "Run"}</th>
                      <th className="whitespace-nowrap px-3">{isVi ? "Chế độ" : "Mode"}</th>
                      <th className="whitespace-nowrap px-3">
                        {isVi ? "Trạng thái thực thi" : "Execution Status"}
                      </th>
                      <th className="whitespace-nowrap px-3">
                        {isVi ? "Tiến độ (Lượt)" : "Progress (Turns)"}
                      </th>
                      <th className="whitespace-nowrap px-3">
                        {isVi ? "Lỗi / Bị chặn / Chưa chắc" : "Errors / Blocked / Uncertain"}
                      </th>
                      <th className="whitespace-nowrap px-3 text-right">
                        {isVi ? "Mở" : "Open"}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {runsQuery.data.items.map((r: RunSummary) => {
                      const isSel = selectedRunId === r.id;
                      return (
                        <tr
                          key={r.id}
                          onClick={() => openRunInDedicatedTab(r, true)}
                          onDoubleClick={() => openRunInDedicatedTab(r, false)}
                          data-testid={`run-row-${r.id}`}
                          className={`h-10 cursor-pointer border-b border-[var(--ve-border-subtle)] transition-colors ${
                            isSel
                              ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                              : "hover:bg-[var(--ve-bg-subtle)]"
                          }`}
                        >
                          <td className="px-3 font-medium">
                            <div>{r.name}</div>
                            {r.parent_run_id && (
                              <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                                {isVi
                                  ? `← chạy lại từ ${r.parent_run_id.slice(0, 8)}`
                                  : `← rerun of ${r.parent_run_id.slice(0, 8)}`}
                              </div>
                            )}
                          </td>
                          <td className="px-3">
                            <SemanticBadge variant="outline" tone="neutral">
                              {r.run_mode === "mock" ? "Mock" : r.run_mode}
                            </SemanticBadge>
                          </td>
                          <td className="px-3">
                            <SemanticBadge variant="soft" tone={statusTone(r.status)}>
                              {formatStatusLabel(r.status, locale)}
                            </SemanticBadge>
                          </td>
                          <td className="px-3 font-mono tabular-nums">
                            {r.completed_turns}/{r.total_turns} ({r.total_cases} cases)
                          </td>
                          <td className="px-3 font-mono tabular-nums text-[var(--ve-text-muted)]">
                            {r.error_turns} {isVi ? "lỗi" : "err"} · {r.blocked_turns}{" "}
                            {isVi ? "chặn" : "blk"} · {r.uncertain_turns}{" "}
                            {isVi ? "chưa chắc" : "unc"}
                          </td>
                          <td className="px-3 text-right">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <button
                                type="button"
                                data-testid={`open-run-tab-${r.id}`}
                                title={isVi ? "Mở trong tab riêng" : "Open in dedicated tab"}
                                aria-label={
                                  isVi ? `Mở tab riêng: ${r.name}` : `Open tab for ${r.name}`
                                }
                                onClick={(e) => {
                                  e.stopPropagation();
                                  openRunInDedicatedTab(r, false);
                                }}
                                className="cursor-pointer rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </button>
                              <ChevronRight className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-6">
                <EmptyState
                  title={isVi ? "Chưa có lần chạy kiểm thử nào" : "No execution runs yet"}
                  description={
                    isVi
                      ? 'Nhấn "Tạo lần chạy mới" để chọn phiên bản Dataset đã xuất bản và Mock Chatbot, sau đó bắt đầu chạy.'
                      : 'Click "New Run" to select a published Dataset version and a Mock Chatbot, then start execution.'
                  }
                />
              </div>
            )}
          </div>
        </>
      )}

      {/* Flat Full-Height Run Detail Workspace (Linear + Postman style — Option A + Option B) */}
      {runDetail && (
        <div className="space-y-3" data-testid="run-detail-panel">
          {isDedicatedRunTab && actionError && <ErrorBanner message={actionError} />}
          <div className="space-y-2.5 border-b border-[var(--ve-border-default)] pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                  {runDetail.name}
                </h2>
                <SemanticBadge variant="soft" tone={statusTone(runDetail.status)}>
                  {formatStatusLabel(runDetail.status, locale)}
                </SemanticBadge>
                <SemanticBadge variant="outline" tone="neutral">
                  {runEvaluationsQuery.data?.has_evaluation && runEvaluationsQuery.data.latest_job
                    ? runEvaluationsQuery.data.latest_job.judge_mode === "live_authorized"
                      ? isVi
                        ? "Đã chấm điểm · Judge Live"
                        : "Evaluated · Live Judge"
                      : runEvaluationsQuery.data.latest_job.judge_enabled
                        ? isVi
                          ? "Đã chấm điểm · Judge Mock"
                          : "Evaluated · Mock Judge"
                        : isVi
                          ? "Đã chấm điểm · Judge tắt"
                          : "Evaluated · Judge OFF"
                    : isVi
                      ? "Chưa chấm điểm · Judge tắt"
                      : "Not Evaluated · Judge OFF"}
                </SemanticBadge>
                {runTraceSummaryQuery.data && (
                  <SemanticBadge
                    variant="outline"
                    tone="neutral"
                    data-testid="run-trace-summary-badge"
                  >
                    {runTraceSummaryQuery.data.status_counts.not_configured === runTraceSummaryQuery.data.total_turns
                      ? qc.qcTraceNotConfigured
                      : isVi
                      ? `Trace: ${
                          (runTraceSummaryQuery.data.status_counts.collected ?? 0) +
                          (runTraceSummaryQuery.data.status_counts.imported_offline ?? 0)
                        }/${runTraceSummaryQuery.data.total_turns} đã có · ${
                          runTraceSummaryQuery.data.status_counts.missing ?? 0
                        } thiếu`
                      : `Traces: ${
                          (runTraceSummaryQuery.data.status_counts.collected ?? 0) +
                          (runTraceSummaryQuery.data.status_counts.imported_offline ?? 0)
                        }/${runTraceSummaryQuery.data.total_turns} collected · ${
                          runTraceSummaryQuery.data.status_counts.missing ?? 0
                        } missing`}
                  </SemanticBadge>
                )}
                <SemanticBadge
                  variant="dot"
                  tone={
                    streamMode === "sse"
                      ? "pass"
                      : streamMode === "polling"
                        ? "uncertain"
                        : "neutral"
                  }
                >
                  {streamMode === "sse"
                    ? isVi
                      ? "Cập nhật trực tiếp"
                      : "SSE Live"
                    : streamMode === "polling"
                      ? isVi
                        ? "Đồng bộ định kỳ (2s)"
                        : "Polling 2s"
                      : isVi
                        ? "Đã đồng bộ"
                        : "Synced"}
                </SemanticBadge>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  size="sm"
                  variant={runDetailTab === "report" ? "primary" : "secondary"}
                  data-testid="run-detail-toggle-report"
                  onClick={() =>
                    setRunDetailTab((prev) => (prev === "report" ? "execution" : "report"))
                  }
                >
                  <UiIcon icon={BarChart3} size="xs" />
                  {runDetailTab === "report" ? qc.reportExecutionTabLabel : qc.reportTabLabel}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="run-detail-open-export"
                  onClick={() => setReportExportOpen(true)}
                >
                  <UiIcon icon={FileSpreadsheet} size="xs" />
                  {qc.reportExportBtn}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="run-detail-open-trace-config"
                  onClick={() => setTraceConfigOpen(true)}
                >
                  <Settings2 className="mr-1 h-3 w-3" />
                  {isVi ? "Cấu hình Trace" : "Configure Trace"}
                </Button>
                {runDetail.status === "draft" && (
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() =>
                      lifecycleMutation.mutate({ runId: runDetail.id, action: "start" })
                    }
                  >
                    <Play className="mr-1 h-3 w-3" /> {isVi ? "Bắt đầu chạy" : "Start"}
                  </Button>
                )}
                {runDetail.status === "running" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      lifecycleMutation.mutate({ runId: runDetail.id, action: "pause" })
                    }
                  >
                    <Pause className="mr-1 h-3 w-3" /> {isVi ? "Tạm dừng" : "Pause"}
                  </Button>
                )}
                {runDetail.status === "paused" && (
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() =>
                      lifecycleMutation.mutate({ runId: runDetail.id, action: "resume" })
                    }
                  >
                    <Play className="mr-1 h-3 w-3" /> {isVi ? "Tiếp tục" : "Resume"}
                  </Button>
                )}
                {!TERMINAL_RUN_STATES.has(runDetail.status) && (
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() =>
                      lifecycleMutation.mutate({ runId: runDetail.id, action: "cancel" })
                    }
                  >
                    <Square className="mr-1 h-3 w-3" /> {isVi ? "Hủy lần chạy" : "Cancel"}
                  </Button>
                )}
                {runDetail.run_mode !== "offline" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="bulk-refetch-trace-btn"
                    disabled={bulkTraceRefetchMutation.isPending}
                    onClick={() => bulkTraceRefetchMutation.mutate(runDetail.id)}
                  >
                    <Database className="mr-1 h-3 w-3" />
                    {isVi ? "Lấy lại Trace thiếu" : "Re-fetch Missing Traces"}
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="open-offline-trace-import-btn"
                  onClick={() => setOfflineTraceOpen(true)}
                >
                  <FileUp className="mr-1 h-3 w-3" />
                  {isVi ? "Nhập Trace JSON" : "Import Trace JSON"}
                </Button>
                <Button
                  size="sm"
                  variant="primary"
                  data-testid="open-evaluate-run-btn"
                  onClick={() => setEvalModalOpen(true)}
                >
                  {isVi ? "Chấm điểm" : "Evaluate run"}
                </Button>
                {runDetail.run_mode !== "offline" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => rerunMutation.mutate({ runId: runDetail.id, scope: "all" })}
                  >
                    <RotateCcw className="mr-1 h-3 w-3" />{" "}
                    {isVi ? "Chạy lại toàn bộ" : "Rerun All (New Session)"}
                  </Button>
                )}
                {runDetail.run_mode !== "offline" && runDetail.error_turns > 0 && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => rerunMutation.mutate({ runId: runDetail.id, scope: "errors" })}
                  >
                    <RotateCcw className="mr-1 h-3 w-3" />{" "}
                    {isVi ? "Chạy lại lượt lỗi" : "Rerun Errors"}
                  </Button>
                )}
              </div>
            </div>

            {/* Phase 5 Hybrid Evaluation Summary Bar (PASS / FAIL / NOT_EVALUATED / N/A / Pass Rate) */}
            <RunEvaluationSummaryBar overview={runEvaluationsQuery.data} locale={locale} />

            {/* Compact Single-Line Metrics Strip + Slim Progress Bar (Postman/Linear style — no 4-box KPI bloat) */}
            <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--ve-text-secondary)]">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span>
                  {isVi ? "Lượt:" : "Turns:"}{" "}
                  <strong className="font-mono tabular-nums text-[var(--ve-text-primary)]">
                    {runDetail.completed_turns}/{runDetail.total_turns}
                  </strong>
                </span>
                <span>
                  {isVi ? "Cases:" : "Cases:"}{" "}
                  <strong className="font-mono tabular-nums text-[var(--ve-text-primary)]">
                    {runDetail.completed_cases}/{runDetail.total_cases}
                  </strong>
                </span>
                <span>
                  {isVi ? "Lỗi / Bị chặn:" : "Error / Blocked:"}{" "}
                  <strong className="font-mono tabular-nums text-[var(--ve-text-primary)]">
                    {runDetail.error_turns} / {runDetail.blocked_turns}
                  </strong>
                </span>
                <span>
                  {isVi ? "Chưa chắc / Hủy:" : "Uncertain / Cancelled:"}{" "}
                  <strong className="font-mono tabular-nums text-[var(--ve-text-primary)]">
                    {runDetail.uncertain_turns} / {runDetail.cancelled_turns}
                  </strong>
                </span>
              </div>
              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                {progressPct}%
              </span>
            </div>

            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--ve-bg-muted)]">
              <div
                className="h-full bg-[var(--ve-text-primary)] transition-all"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            {/* Collapsed Technical Diagnostics & Event Stream (UX05) */}
            <details
              data-testid="run-diagnostics-panel"
              className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs"
            >
              <summary
                data-testid="run-diagnostics-toggle"
                className="cursor-pointer text-[11px] font-medium text-[var(--ve-text-secondary)]"
              >
                {isVi
                  ? `Chi tiết kỹ thuật & Luồng sự kiện chẩn đoán (${seenSeqCount} sự kiện · Snapshot ${runDetail.snapshot_hash.slice(0, 8)})`
                  : `Technical Diagnostics & Event Stream (${seenSeqCount} events · Snapshot ${runDetail.snapshot_hash.slice(0, 8)})`}
              </summary>
              <div className="mt-2.5 space-y-2.5">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-[var(--ve-text-muted)]">
                  <span>Run: {runDetail.id}</span>
                  <span>Snapshot: {runDetail.snapshot_hash.slice(0, 16)}</span>
                  <span>Events: #{runDetail.last_event_seq}</span>
                  <span>
                    {isVi ? "Chi phí:" : "Cost:"}{" "}
                    {runDetail.budget_ledger?.cost_classification ?? "synthetic_zero"}
                  </span>
                  <span>
                    Concurrency: {runDetail.budget_ledger?.active_concurrency ?? 0}/
                    {runDetail.budget_ledger?.max_concurrency ?? runDetail.concurrency_limit} (peak{" "}
                    {runDetail.budget_ledger?.peak_concurrency ?? 0})
                  </span>
                  <span>
                    Requests: {runDetail.budget_ledger?.completed_requests ?? 0}/
                    {runDetail.budget_ledger?.max_requests ?? 0}
                  </span>
                </div>

                {liveEvents.length > 0 && (
                  <div
                    data-testid="durable-event-feed"
                    data-seen-seq-count={String(seenSeqCount)}
                    data-contiguous-cursor={String(contiguousCursor)}
                    data-stream-mode={streamMode}
                    className="rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-2"
                  >
                    <div className="mb-1 text-[11px] font-semibold">
                      {isVi
                        ? "Luồng sự kiện bền vững (chống trùng theo run_event_seq)"
                        : "Durable Run Event Stream (Deduplicated by run_event_seq)"}
                    </div>
                    <div className="max-h-36 space-y-1 overflow-y-auto font-mono text-[11px]">
                      {liveEvents
                        .slice()
                        .reverse()
                        .slice(0, 20)
                        .map((ev) => (
                          <div
                            key={ev.run_event_seq}
                            className="flex items-center justify-between border-b border-[var(--ve-border-subtle)] py-1"
                          >
                            <span>
                              #{ev.run_event_seq} · {ev.event_type}
                            </span>
                            <span className="text-[10px] text-[var(--ve-text-muted)]">
                              {ev.created_at}
                            </span>
                          </div>
                        ))}
                    </div>
                  </div>
                )}
              </div>
            </details>
          </div>

          {runDetailTab === "report" && activeProjectId ? (
            <ReportsView
              projectId={activeProjectId}
              runId={runDetail.id}
              runName={runDetail.name}
            />
          ) : (
          /* Full-Height Hairline Master-Detail Split with Collapsible Case Sidebar (Braintrust style) */
          <div className="grid grid-cols-1 overflow-hidden rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] lg:grid-cols-12">
            {!isCaseListCollapsed && (
              <div
                data-testid="case-list-panel"
                className="border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)]/40 p-3 lg:col-span-4 lg:border-r lg:border-b-0"
              >
                <div className="mb-2.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <h4 className="text-xs font-semibold text-[var(--ve-text-primary)]">
                      {isVi ? "Danh sách Test Case" : "Case executions"}
                    </h4>
                    <span className="rounded-full bg-[var(--ve-bg-muted)] px-2 py-0.5 text-[11px] font-medium tabular-nums text-[var(--ve-text-secondary)]">
                      {filteredCases.length}
                    </span>
                  </div>
                  <Button
                    size="sm"
                    variant="ghost"
                    data-testid="collapse-case-list-btn"
                    aria-label={isVi ? "Thu gọn danh sách Test Case" : "Collapse test case list"}
                    onClick={() => setIsCaseListCollapsed(true)}
                  >
                    <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="hidden xl:inline">{isVi ? "Thu gọn" : "Hide"}</span>
                  </Button>
                </div>
                <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
                  <SelectMenu
                    ariaLabel="Filter verdicts"
                    testId="case-verdict-filter"
                    variant="pill"
                    size="sm"
                    value={caseVerdictFilter}
                    onChange={setCaseVerdictFilter}
                    className="min-w-[126px] flex-1"
                    options={[
                      { value: "", label: isVi ? "Mọi kết quả" : "All verdicts" },
                      { value: "PASS", label: "PASS", dotTone: "pass" },
                      { value: "FAIL", label: "FAIL", dotTone: "fail" },
                      {
                        value: "NOT_EVALUATED",
                        label: isVi ? "Chưa đánh giá" : "Not evaluated",
                        dotTone: "neutral",
                      },
                      {
                        value: "EVALUATION_ERROR",
                        label: isVi ? "Lỗi chấm điểm" : "Eval error",
                        dotTone: "fail",
                      },
                      { value: "N/A", label: "N/A", dotTone: "neutral" },
                    ]}
                  />
                  <SelectMenu
                    ariaLabel="Filter cases"
                    variant="pill"
                    size="sm"
                    value={caseStatusFilter}
                    onChange={setCaseStatusFilter}
                    className="min-w-[126px] flex-1"
                    options={[
                      { value: "", label: isVi ? "Mọi trạng thái" : "All statuses" },
                      {
                        value: "completed",
                        label: formatStatusLabel("completed", locale),
                        dotTone: "pass",
                      },
                      {
                        value: "running",
                        label: formatStatusLabel("running", locale),
                        dotTone: "running",
                      },
                      {
                        value: "error",
                        label: formatStatusLabel("error", locale),
                        dotTone: "fail",
                      },
                      {
                        value: "blocked",
                        label: formatStatusLabel("blocked", locale),
                        dotTone: "blocked",
                      },
                      {
                        value: "uncertain",
                        label: formatStatusLabel("uncertain", locale),
                        dotTone: "uncertain",
                      },
                    ]}
                  />
                </div>
                <div className="max-h-[66vh] divide-y divide-[var(--ve-border-subtle)] overflow-y-auto rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-canvas)]">
                  {filteredCases.map((ce: CaseExec) => {
                    const totalTurns = ce.total_turns ?? 0;
                    const completedTurns = ce.completed_turns ?? 0;
                    const loadedTurnsForCase =
                      selectedCaseId === ce.id ? (turnsQuery.data ?? []) : null;
                    const hasIncompleteLoadedTurn = Boolean(
                      loadedTurnsForCase &&
                        loadedTurnsForCase.length > 0 &&
                        loadedTurnsForCase.some((t) => t.status !== "completed"),
                    );
                    const effectiveStatus =
                      ce.status === "completed" &&
                      ((totalTurns > 0 && completedTurns < totalTurns) || hasIncompleteLoadedTurn)
                        ? "running"
                        : ce.status;
                    return (
                  <button
                    key={ce.id}
                    type="button"
                    data-testid={`case-exec-row-${ce.external_case_key}`}
                    onClick={() => setSelectedCaseId(ce.id)}
                    className={`flex w-full cursor-pointer items-center justify-between px-2.5 py-2 text-left text-xs transition-colors ${
                      selectedCaseId === ce.id
                        ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                        : "hover:bg-[var(--ve-bg-subtle)]"
                    }`}
                  >
                    <div className="min-w-0 pr-2">
                      <div className="truncate font-medium">
                        {ce.external_case_key}
                        {ce.repeat_index > 1 ? ` (lần ${ce.repeat_index})` : ""}
                      </div>
                      {totalTurns > 1 && (
                        <div className="font-mono text-[10px] tabular-nums text-[var(--ve-text-muted)]">
                          {isVi
                            ? `${completedTurns}/${totalTurns} lượt đã nhận phản hồi`
                            : `${completedTurns}/${totalTurns} turns completed`}
                        </div>
                      )}
                      {ce.fixture_status !== "not_required" && (
                        <div className="text-[10px] text-[var(--ve-text-muted)]">
                          Fixture: {ce.fixture_status}
                        </div>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {runEvaluationsQuery.data?.case_results?.[ce.id] && (
                        <SemanticBadge
                          variant="soft"
                          tone={verdictTone(runEvaluationsQuery.data.case_results[ce.id].verdict)}
                        >
                          {runEvaluationsQuery.data.case_results[ce.id].verdict}
                        </SemanticBadge>
                      )}
                      <SemanticBadge variant="soft" tone={statusTone(effectiveStatus)}>
                        {formatStatusLabel(effectiveStatus, locale)}
                      </SemanticBadge>
                    </div>
                  </button>
                    );
                  })}
              </div>
            </div>
            )}

            <div className={isCaseListCollapsed ? "p-4 lg:col-span-12" : "p-4 lg:col-span-8"}>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  {isCaseListCollapsed && (
                    <Button
                      size="sm"
                      variant="secondary"
                      data-testid="expand-case-list-btn"
                      onClick={() => setIsCaseListCollapsed(false)}
                    >
                      <PanelLeftOpen className="h-3.5 w-3.5" aria-hidden="true" />
                      {isVi ? "Mở danh sách" : "Show list"}
                    </Button>
                  )}
                  <h4 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                    {isVi ? "Chi tiết từng lượt" : "Turn details"}
                  </h4>
                  {selectedCaseExec && (
                    <span className="rounded-md bg-[var(--ve-bg-muted)] px-2 py-0.5 text-xs font-medium text-[var(--ve-text-primary)]">
                      {selectedCaseExec.external_case_key}
                    </span>
                  )}
                </div>
                {filteredCases.length > 1 && selectedCaseIndex >= 0 && (
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs tabular-nums text-[var(--ve-text-muted)]">
                      {selectedCaseIndex + 1} / {filteredCases.length}
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={isVi ? "Ca trước" : "Previous case"}
                      disabled={selectedCaseIndex <= 0}
                      onClick={() => {
                        const prev = filteredCases[selectedCaseIndex - 1];
                        if (prev) setSelectedCaseId(prev.id);
                      }}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={isVi ? "Ca tiếp theo" : "Next case"}
                      disabled={selectedCaseIndex >= filteredCases.length - 1}
                      onClick={() => {
                        const next = filteredCases[selectedCaseIndex + 1];
                        if (next) setSelectedCaseId(next.id);
                      }}
                    >
                      <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                )}
              </div>
              {selectedCaseId && turnsQuery.data ? (
                <div className="max-h-[64vh] space-y-3 overflow-y-auto pr-1">
                  <CaseEvaluationSection
                    caseExecutionId={selectedCaseId}
                    overview={runEvaluationsQuery.data}
                    locale={locale}
                  />
                  {runEvaluationsQuery.data?.case_results?.[selectedCaseId]?.verdict !==
                    "BLIND_LOCKED" && (
                    <div
                      data-testid="direct-qc-panel"
                      className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)]/60 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-[var(--ve-text-primary)]">
                            {qc.directQcTitle}
                          </div>
                          <div className="text-[11px] text-[var(--ve-text-muted)]">
                            {qc.directQcProvenanceNote}
                          </div>
                        </div>
                        {(directQcQuery.data?.by_case?.[selectedCaseId]?.length ?? 0) > 0 && (
                          <SemanticBadge variant="outline" tone="neutral">
                            {qc.directQcHistoryLabel}:{" "}
                            {directQcQuery.data?.by_case?.[selectedCaseId]?.length ?? 0}
                          </SemanticBadge>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="w-36">
                          <SelectMenu
                            ariaLabel={qc.directQcVerdictLabel}
                            value={directQcVerdict}
                            onChange={(v) =>
                              setDirectQcVerdict(
                                v as "PASS" | "FAIL" | "UNKNOWN" | "EXCLUDED",
                              )
                            }
                            options={[
                              { value: "PASS", label: "PASS" },
                              { value: "FAIL", label: "FAIL" },
                              { value: "UNKNOWN", label: "UNKNOWN" },
                              { value: "EXCLUDED", label: "EXCLUDED" },
                            ]}
                          />
                        </div>
                        <Input
                          value={directQcReason}
                          onChange={(e) => setDirectQcReason(e.target.value)}
                          placeholder={qc.directQcReasonPlaceholder}
                          className="h-8 flex-1 text-xs"
                          data-testid="direct-qc-reason-input"
                        />
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={directQcMutation.isPending}
                          onClick={() => directQcMutation.mutate(selectedCaseId)}
                          data-testid="direct-qc-submit-btn"
                        >
                          {qc.directQcSaveBtn}
                        </Button>
                      </div>
                      {directQcSuccessMsg && (
                        <div className="text-[11px] text-[var(--ve-success-text)]">
                          {directQcSuccessMsg}
                        </div>
                      )}
                      {(directQcQuery.data?.by_case?.[selectedCaseId]?.length ?? 0) > 0 && (
                        <div className="space-y-1 border-t border-[var(--ve-border-subtle)] pt-2">
                          {(directQcQuery.data?.by_case?.[selectedCaseId] ?? []).map((rec) => (
                            <div
                              key={rec.id}
                              className="flex flex-wrap items-center justify-between gap-2 text-[11px]"
                            >
                              <div className="flex items-center gap-1.5">
                                <SemanticBadge variant="soft" tone={verdictTone(rec.human_verdict)}>
                                  {rec.human_verdict}
                                </SemanticBadge>
                                <span className="font-medium text-[var(--ve-text-primary)]">
                                  {rec.reviewer_name}
                                </span>
                                <span className="text-[var(--ve-text-secondary)]">
                                  {rec.reason || "—"}
                                </span>
                              </div>
                              <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                                {rec.provenance}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {turnsQuery.data.map((trn: TurnExec) => {
                    const inputDisplay = extractReadableInput(trn.resolved_input);
                    const frozenTurn = frozenCaseQuery.data?.turns?.find(
                      (ft) => trn.test_turn_id ? ft.id === trn.test_turn_id : ft.turn_index === trn.turn_index,
                    );
                    const hasExpBehavior =
                      frozenTurn != null && frozenTurn.expected_behavior !== null && frozenTurn.expected_behavior !== undefined;
                    const hasExpOutput =
                      frozenTurn != null && frozenTurn.expected_output !== null && frozenTurn.expected_output !== undefined;
                    const caseExpectedObj =
                      frozenCaseQuery.data?.case_expected &&
                      Object.keys(frozenCaseQuery.data.case_expected).length > 0
                        ? frozenCaseQuery.data.case_expected
                        : null;
                    const hasAnyExpected = hasExpBehavior || hasExpOutput || Boolean(caseExpectedObj);
                    const provenance = (trn.usage_metadata?.evidence_provenance ?? null) as Record<
                      string,
                      unknown
                    > | null;

                    return (
                      <div
                        key={trn.id}
                        data-testid={`turn-detail-${trn.turn_index}`}
                        className="space-y-2.5 rounded-md border border-[var(--ve-border-default)] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono font-semibold">
                              {isVi ? `Lượt ${trn.turn_index}` : `Turn ${trn.turn_index}`}
                            </span>
                            <SemanticBadge variant="soft" tone={statusTone(trn.status)}>
                              {formatStatusLabel(trn.status, locale)}
                            </SemanticBadge>
                            {trn.http_status != null && (
                              <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                                HTTP {trn.http_status}
                              </span>
                            )}
                            {trn.latency_ms != null && (
                              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                                {trn.latency_ms.toFixed(1)} ms
                              </span>
                            )}
                          </div>
                        </div>

                        {/* 1. Input — distinct header strip with MessageSquare icon */}
                        <div
                          className="overflow-hidden rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)]/50"
                          data-testid={`turn-${trn.turn_index}-input`}
                        >
                          <div className="flex items-center gap-1.5 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--ve-text-primary)]">
                            <MessageSquare className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                            <span>{isVi ? "Đầu vào đã gửi" : "Input sent"}</span>
                          </div>
                          <div className="p-3 text-[13px] leading-relaxed text-[var(--ve-text-primary)] whitespace-pre-wrap">
                            {inputDisplay.kind === "empty" ? (
                              <span className="italic text-[var(--ve-text-muted)]">
                                {isVi ? "(Đầu vào rỗng)" : "(Empty input)"}
                              </span>
                            ) : inputDisplay.kind === "json" ? (
                              <pre className="text-xs">{inputDisplay.content}</pre>
                            ) : (
                              inputDisplay.content
                            )}
                          </div>
                        </div>

                        {/* 2 & 3. Side-by-side Expected vs Actual comparison for instant visual scanning */}
                        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                          <div
                            className="flex flex-col overflow-hidden rounded-lg border border-[var(--ve-border-default)] border-l-[3px] border-l-[var(--ve-border-strong)] bg-[var(--ve-bg-subtle)]/35"
                            data-testid={`turn-${trn.turn_index}-expected`}
                          >
                            <div className="flex items-center gap-1.5 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--ve-text-secondary)]">
                              <Target className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                              <span>{isVi ? "Kỳ vọng" : "Expected"}</span>
                            </div>
                            <div className="flex-1 p-3 text-[13px] leading-relaxed text-[var(--ve-text-primary)] whitespace-pre-wrap">
                              {frozenCaseQuery.isLoading ? (
                                <span className="text-[var(--ve-text-muted)]">
                                  {isVi
                                    ? "Đang tải dữ liệu kỳ vọng từ snapshot..."
                                    : "Loading frozen expected snapshot..."}
                                </span>
                              ) : !hasAnyExpected ? (
                                <span className="italic text-[var(--ve-text-muted)]">
                                  {isVi
                                    ? "Không có dữ liệu kỳ vọng"
                                    : "No expected data available"}
                                </span>
                              ) : (
                                <div className="space-y-2">
                                  {hasExpBehavior && (
                                    <div>
                                      {frozenTurn.expected_behavior === "" ? (
                                        <span className="italic text-[var(--ve-text-muted)]">
                                          {isVi
                                            ? "(Hành vi kỳ vọng được cấu hình là chuỗi rỗng)"
                                            : "(Configured empty expected behavior)"}
                                        </span>
                                      ) : (
                                        frozenTurn.expected_behavior
                                      )}
                                    </div>
                                  )}
                                  {(hasExpOutput || caseExpectedObj) && (
                                    <details className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-canvas)] p-2 text-xs">
                                      <summary className="cursor-pointer font-medium text-[var(--ve-text-muted)]">
                                        {qc.qcExpectedDetails}
                                      </summary>
                                      <div className="mt-2 space-y-2">
                                        {hasExpOutput && (
                                          <pre className="whitespace-pre-wrap break-words text-xs">{JSON.stringify(frozenTurn.expected_output, null, 2)}</pre>
                                        )}
                                        {caseExpectedObj && (
                                          <div>
                                            <div className="mb-1 font-medium text-[var(--ve-text-secondary)]">{qc.qcExpectedCase}</div>
                                            <pre className="whitespace-pre-wrap break-words text-xs">{JSON.stringify(caseExpectedObj, null, 2)}</pre>
                                          </div>
                                        )}
                                      </div>
                                    </details>
                                  )}
                                </div>
                              )}
                            </div>
                          </div>

                          <div
                            className="flex flex-col overflow-hidden rounded-lg border border-[var(--ve-border-default)] border-l-[3px] border-l-[var(--ve-brand-primary)] bg-[var(--ve-bg-canvas)]"
                            data-testid={`turn-${trn.turn_index}-actual`}
                          >
                            <div className="flex items-center gap-1.5 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-brand-soft)]/50 px-3 py-1.5 text-xs font-semibold text-[var(--ve-text-primary)]">
                              <Bot className="h-3.5 w-3.5 text-[var(--ve-brand-primary)]" aria-hidden="true" />
                              <span>{isVi ? "Phản hồi thực tế" : "Actual output"}</span>
                            </div>
                            <div className="flex-1 p-3 text-[13px] leading-relaxed text-[var(--ve-text-primary)] whitespace-pre-wrap">
                              {trn.response_preview ? (
                                trn.response_preview
                              ) : (
                                <span className="italic text-[var(--ve-text-muted)]">
                                  {isVi
                                    ? "Không có phản hồi (trống hoặc lỗi thực thi)"
                                    : "No response preview (empty or execution error)"}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* 5. Hybrid Evaluation Result (Phase 5 R12 — strictly separated from Expected & Observed) */}
                        <TurnEvaluationSection
                          turnExecutionId={trn.id}
                          turnIndex={trn.turn_index}
                          overview={runEvaluationsQuery.data}
                          locale={locale}
                        />

                        {/* 4. Observed Trace Evidence (Phase 4.2 R11 — strictly separated from Expected & Evaluation) */}
                        <TurnTraceEvidenceSection
                          runId={runDetail.id}
                          turnExecutionId={trn.id}
                          turnIndex={trn.turn_index}
                          traceStatus={trn.trace_status}
                          locale={locale}
                          fallbackConnectorId={defaultProjectTraceConnectorId}
                          onRefetched={() => {
                            void queryClient.invalidateQueries({
                              queryKey: ["case-turns", selectedCaseId],
                            });
                          }}
                        />

                        {trn.external_verdict_raw && (
                          <div className="text-[11px] text-[var(--ve-text-muted)]">
                            {isVi ? "Nhãn đánh giá ngoài: " : "External verdict: "}
                            <span className="font-mono">{trn.external_verdict_raw}</span> (
                            {trn.external_verdict_provenance})
                          </div>
                        )}

                        {(trn.error_code || trn.blocked_reason) && (
                          <div className="flex items-start gap-1.5 rounded border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] p-2 text-[11px] text-[var(--ve-danger-text)]">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <div>
                              <span className="font-mono font-semibold">{trn.error_code}</span>:{" "}
                              {trn.blocked_reason || trn.error_message}
                            </div>
                          </div>
                        )}

                        {/* Collapsed Turn Metadata, Provenance & Attempt Diagnostics (UX04 / UX05) */}
                        <details
                          data-testid={`turn-${trn.turn_index}-diagnostics`}
                          className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-[11px]"
                        >
                          <summary className="cursor-pointer font-medium text-[var(--ve-text-muted)]">
                            {isVi
                              ? `Metadata & Chi tiết kỹ thuật (${trn.attempt_count} lần gọi · parse: ${trn.parse_status})`
                              : `Metadata & Technical Details (${trn.attempt_count} attempt(s) · parse: ${trn.parse_status})`}
                          </summary>
                          <div className="mt-2 space-y-2">
                            <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                              parse={trn.parse_status} · attempts={trn.attempt_count} · epoch=
                              {trn.lease_epoch} · trace={trn.trace_status} · continuity=
                              {trn.session_continuity_status}
                            </div>
                            {provenance && (
                              <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                                provenance: req={String(provenance.request_provenance ?? "n/a")} ·
                                resp={String(provenance.response_provenance ?? "n/a")}
                              </div>
                            )}
                            {trn.request_metadata &&
                              Object.keys(trn.request_metadata).length > 0 && (
                                <div>
                                  <div className="text-[10px] font-medium text-[var(--ve-text-muted)]">
                                    Request Metadata
                                  </div>
                                  <pre className="mt-0.5 overflow-x-auto rounded bg-[var(--ve-bg-elevated)] p-1.5 font-mono text-[10px]">
                                    {JSON.stringify(trn.request_metadata, null, 2)}
                                  </pre>
                                </div>
                              )}
                            {trn.attempts.length > 0 && (
                              <div className="space-y-1">
                                <div className="text-[10px] font-medium text-[var(--ve-text-muted)]">
                                  {isVi ? "Lịch sử thử gọi (Attempts)" : "Attempt History"}
                                </div>
                                {trn.attempts.map((a) => (
                                  <div
                                    key={a.id}
                                    className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--ve-bg-elevated)] px-2 py-1 font-mono text-[10px]"
                                  >
                                    <span>
                                      #{a.attempt_no} ({a.outcome}) · ep={a.lease_epoch} ·{" "}
                                      {a.request_correlation_id}
                                    </span>
                                    <span>
                                      {a.http_status != null ? `HTTP ${a.http_status}` : "no-http"}{" "}
                                      ·{" "}
                                      {a.latency_ms != null
                                        ? `${a.latency_ms.toFixed(1)}ms`
                                        : "n/a"}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </details>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="py-8 text-center text-xs text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Chọn một Test Case ở cột bên trái để xem Đầu vào đã gửi, Kỳ vọng và Phản hồi thực tế của chatbot."
                    : "Select a Case Execution on the left to inspect Input Sent, Expected, and Actual Output."}
                </div>
              )}
            </div>
          </div>
          )}
        </div>
      )}

      {runDetail && activeProjectId && (
        <ReportTemplateModal
          open={reportExportOpen}
          onClose={() => setReportExportOpen(false)}
          projectId={activeProjectId}
          runId={runDetail.id}
          runName={runDetail.name}
        />
      )}

      {/* Create Run Modal (Basic-First + Progressive Disclosure + Lossless JSON — UX02, GUX01..08) */}
      <ModalDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title={isVi ? "Tạo lần chạy kiểm thử mới" : "Create Execution Run"}
        className="max-w-2xl"
      >
        <div className="space-y-3">
          <div className="flex items-center justify-between border-b border-[var(--ve-border-default)] pb-2">
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant={createMode === "nocode" ? "primary" : "ghost"}
                onClick={createMode === "json" ? switchToNoCodeMode : undefined}
              >
                {isVi ? "Biểu mẫu No-code" : "No-code Form"}
              </Button>
              <Button
                size="sm"
                variant={createMode === "json" ? "primary" : "ghost"}
                onClick={createMode === "nocode" ? switchToJsonMode : undefined}
              >
                {isVi ? "JSON nâng cao" : "Advanced JSON"}
              </Button>
            </div>
            <SemanticBadge variant="outline" tone="neutral">
              {qc.qcRunModeHint}
            </SemanticBadge>
          </div>

          {advancedJsonError && <ErrorBanner message={advancedJsonError} />}

          {createMode === "nocode" ? (
            <div className="space-y-3">
              {/* Required Basic Fields First (UX02) */}
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <FormField label={isVi ? "Tên lần chạy" : "Run Name"} required>
                  <Input value={runName} onChange={(e) => setRunName(e.target.value)} />
                </FormField>
                <FormField label={isVi ? "Chế độ chạy" : "Execution Mode"}>
                  <SelectMenu
                    ariaLabel="Run mode"
                    value={runMode}
                    onChange={(v) => setRunMode(v as "mock" | "offline" | "live")}
                    options={[
                      {
                        value: "mock",
                        label: qc.qcMockExecution,
                      },
                      {
                        value: "live",
                        label: qc.qcLiveExecution,
                      },
                    ]}
                  />
                </FormField>
                {runMode === "live" && (
                  <div
                    data-testid="live-cost-notice"
                    className="col-span-full rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-secondary)]"
                  >
                    {qc.qcLiveCostNotice}
                  </div>
                )}
                <FormField
                  label={isVi ? "Phiên bản Dataset đã xuất bản" : "Published Dataset Version"}
                  required
                >
                  <SelectMenu
                    ariaLabel="Published dataset version"
                    placeholder={
                      isVi ? "Chọn phiên bản Dataset đã chốt..." : "Select published dataset version..."
                    }
                    value={datasetVersionId}
                    onChange={setDatasetVersionId}
                    options={datasetsQuery.data ?? []}
                  />
                </FormField>
                <FormField label={qc.qcTargetVersion} required>
                  <SelectMenu
                    ariaLabel="Target version"
                    placeholder={isVi ? "Chọn phiên bản Chatbot..." : "Select target version..."}
                    value={targetVersionId}
                    onChange={setTargetVersionId}
                    options={targetsQuery.data ?? []}
                  />
                </FormField>
              </div>

              {/* Optional / Advanced Run Settings Collapsed by Default (UX02) */}
              <details
                data-testid="advanced-run-options"
                className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs"
              >
                <summary
                  data-testid="advanced-run-options-toggle"
                  className="cursor-pointer font-medium text-[var(--ve-text-secondary)]"
                >
                  {isVi
                    ? "Tùy chọn nâng cao (Suite, Lặp lại, Song song, Retry, Ngân sách, Fixture — không bắt buộc)"
                    : "Advanced Options (Suite, Repeats, Concurrency, Retries, Budget, Fixtures — optional)"}
                </summary>
                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <FormField label={isVi ? "Lọc theo Suite (tùy chọn)" : "Optional Suite Filter"}>
                    <SelectMenu
                      ariaLabel="Suite filter"
                      placeholder={isVi ? "Tất cả test case hợp lệ" : "All non-archived cases"}
                      value={suiteId}
                      onChange={setSuiteId}
                      options={[
                        { value: "", label: isVi ? "Tất cả test case hợp lệ" : "All non-archived cases" },
                        ...(suitesQuery.data ?? []),
                      ]}
                    />
                  </FormField>
                  <FormField label={qc.qcTraceConnection}>
                    <SelectMenu
                      ariaLabel="Trace connector"
                      placeholder={qc.traceAutoByTarget}
                      value={traceConnectorId}
                      onChange={setTraceConnectorId}
                      options={[
                        { value: "", label: qc.traceAutoByTarget },
                        { value: "none", label: qc.traceDisableForRun },
                        ...(traceConnectorsQuery.data ?? []).map((c) => ({
                          value: c.id,
                          label: `${c.name} (${c.connector_type})`,
                        })),
                      ]}
                    />
                  </FormField>
                  <FormField label={isVi ? "Cấu hình trích xuất Trace (tùy chọn)" : "Trace Extraction Profile (optional)"}>
                    <SelectMenu
                      ariaLabel="Trace extraction profile"
                      placeholder={isVi ? "Mặc định Langfuse Preset" : "Default Langfuse Preset"}
                      value={traceProfileId}
                      onChange={setTraceProfileId}
                      options={[
                        { value: "", label: isVi ? "Mặc định Langfuse Preset" : "Default Langfuse Preset" },
                        ...(traceProfilesQuery.data ?? []).map((p) => ({
                          value: p.id,
                          label: `${p.name} (v${p.version_number})`,
                        })),
                      ]}
                    />
                  </FormField>
                  <FormField
                    label={
                      isVi ? "Số lần lặp (tổng ≤ 1000 cases)" : "Repeats (total <= 1000 cases)"
                    }
                  >
                    <Input
                      type="number"
                      min={1}
                      max={50}
                      value={repeats}
                      onChange={(e) => setRepeats(e.target.value)}
                    />
                  </FormField>
                  <FormField label={isVi ? "Giới hạn chạy song song (1–20)" : "Concurrency Limit (1–20)"}>
                    <Input
                      type="number"
                      min={1}
                      max={20}
                      value={concurrencyLimit}
                      onChange={(e) => setConcurrencyLimit(e.target.value)}
                    />
                  </FormField>
                  <FormField label={isVi ? "Thời gian chờ mỗi request (1–120s)" : "Request Timeout (1–120s)"}>
                    <Input
                      type="number"
                      min={1}
                      max={120}
                      value={requestTimeoutSec}
                      onChange={(e) => setRequestTimeoutSec(e.target.value)}
                    />
                  </FormField>
                  <FormField label={isVi ? "Số lần thử lại an toàn (0–5)" : "Max Safe Retries (0–5)"}>
                    <Input
                      type="number"
                      min={0}
                      max={5}
                      value={maxSafeRetries}
                      onChange={(e) => setMaxSafeRetries(e.target.value)}
                    />
                  </FormField>
                  <FormField label={isVi ? "Giới hạn số request (tùy chọn)" : "Max Requests Cap (optional)"}>
                    <Input
                      type="number"
                      min={1}
                      placeholder={isVi ? "Tự động" : "Auto"}
                      value={maxRequests}
                      onChange={(e) => setMaxRequests(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label={
                      isVi ? "Ngân sách thực thi USD (tùy chọn)" : "Execution Budget Cap USD (optional)"
                    }
                  >
                    <Input
                      type="text"
                      placeholder="e.g. 5.00"
                      value={executionBudgetCapUsd}
                      onChange={(e) => setExecutionBudgetCapUsd(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label={isVi ? "Tổng ngân sách USD (tùy chọn)" : "Total Budget Cap USD (optional)"}
                  >
                    <Input
                      type="text"
                      placeholder="e.g. 10.00"
                      value={totalBudgetCapUsd}
                      onChange={(e) => setTotalBudgetCapUsd(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label={
                      isVi
                        ? "Chỉ chạy các Case ID cụ thể (phân tách dấu phẩy)"
                        : "Selected Case IDs (optional, comma-separated)"
                    }
                  >
                    <Input
                      type="text"
                      placeholder={isVi ? "Tất cả case đủ điều kiện" : "All eligible cases"}
                      value={selectedCaseIdsText}
                      onChange={(e) => setSelectedCaseIdsText(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label={
                      isVi
                        ? "Evaluator Profile Refs (tùy chọn, dành cho P5)"
                        : "Evaluator Profile Refs (optional, P5 refs only)"
                    }
                  >
                    <Input
                      type="text"
                      placeholder="e.g. det_v1"
                      value={evaluatorProfileRefsText}
                      onChange={(e) => setEvaluatorProfileRefsText(e.target.value)}
                    />
                  </FormField>
                  <div className="col-span-full flex flex-wrap gap-4 pt-1">
                    <Checkbox
                      label={
                        isVi
                          ? "Xác nhận đã tự chuẩn bị Fixture thủ công (nếu case yêu cầu)"
                          : "Acknowledge manual fixture setup (if required)"
                      }
                      checked={manualFixtureAck}
                      onChange={(e) => setManualFixtureAck(e.target.checked)}
                    />
                    <Checkbox
                      label={
                        isVi
                          ? "Cho phép chạy khi chưa rõ đơn giá API (đã giới hạn số lượt gọi)"
                          : "Allow run when API unit cost is unknown (bounded by max requests)"
                      }
                      checked={unknownCostOptIn}
                      onChange={(e) => setUnknownCostOptIn(e.target.checked)}
                    />
                  </div>
                </div>
              </details>
            </div>
          ) : (
            <FormField
              label={
                isVi
                  ? "JSON cấu hình lần chạy (đồng bộ hai chiều không mất dữ liệu)"
                  : "Run Preflight JSON (lossless bidirectional)"
              }
            >
              <Textarea
                rows={12}
                className="font-mono text-xs"
                value={advancedJsonText}
                onChange={(e) => setAdvancedJsonText(e.target.value)}
              />
            </FormField>
          )}

          {preflightResult && (
            <div
              data-testid="preflight-summary"
              className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold">
                  {isVi
                    ? "Kết quả kiểm tra trước khi chạy (Không gọi mạng)"
                    : "Preflight Result (Zero-Network Verified)"}
                </span>
                <SemanticBadge
                  variant="soft"
                  tone={preflightResult.can_create ? "pass" : "fail"}
                >
                  {preflightResult.can_create
                    ? isVi
                      ? "Sẵn sàng chạy"
                      : "Ready to Start"
                    : isVi
                      ? "Đang bị chặn"
                      : "Blocked"}
                </SemanticBadge>
              </div>
              <div className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                {isVi ? "Số Case" : "Cases"}: {preflightResult.expanded_cases} ·{" "}
                {isVi ? "Số Lượt" : "Turns"}: {preflightResult.planned_turns} ·{" "}
                {isVi ? "Giới hạn request" : "Max Requests"}: {preflightResult.effective_max_requests}{" "}
                · {isVi ? "Chi phí" : "Cost"}:{" "}
                {preflightResult.cost_classification === "unknown"
                  ? isVi
                    ? `Chưa rõ đơn giá (giới hạn tối đa ${preflightResult.effective_max_requests} lượt gọi)`
                    : `Unknown unit price (capped at ${preflightResult.effective_max_requests} requests)`
                  : `${preflightResult.cost_classification} ($${preflightResult.estimated_cost_usd ?? "0"})`}
              </div>
              {preflightResult.blocking_issues.map((iss, idx) => (
                <div key={idx} className="text-[11px] text-[var(--ve-status-danger)]">
                  [{iss.code}] {iss.message}
                </div>
              ))}
              {preflightResult.warnings.map((w, idx) => {
                const isUnknownCost = w.code === "UNKNOWN_COST_NO_HARD_MONETARY_CAP";
                const dynamicCap =
                  preflightResult.effective_max_requests ??
                  Number(w.message.match(/(\d+)\s+requests?/i)?.[1] ?? 0);
                const primaryMsg = isUnknownCost
                  ? isVi
                    ? `Chưa xác định được chi phí từ chatbot. Lượt chạy này được giới hạn tối đa ${dynamicCap} yêu cầu.`
                    : `Chatbot monetary cost is unknown. This run is capped at ${dynamicCap} requests.`
                  : w.message;
                return (
                  <div
                    key={idx}
                    className="space-y-1 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2.5 py-1.5 text-[11px]"
                  >
                    <div
                      data-testid="preflight-warning-primary"
                      className="text-[var(--ve-warning-text)]"
                    >
                      {primaryMsg}
                    </div>
                    <details
                      data-testid="preflight-warning-technical"
                      className="text-[10px] text-[var(--ve-text-muted)]"
                    >
                      <summary className="cursor-pointer select-none">
                        {isVi ? "Chi tiết kỹ thuật" : "Technical diagnostic"}
                      </summary>
                      <div className="mt-1 font-mono">
                        [{w.code}] {w.message}
                      </div>
                    </details>
                  </div>
                );
              })}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              {isVi ? "Hủy" : "Cancel"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              data-testid="run-preflight-btn"
              disabled={preflightMutation.isPending || !datasetVersionId}
              onClick={() => preflightMutation.mutate()}
            >
              {isVi ? "1. Kiểm tra trước khi chạy" : "1. Run Preflight"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              data-testid="confirm-create-run-btn"
              disabled={createRunMutation.isPending || !preflightResult?.can_create}
              onClick={() => createRunMutation.mutate()}
            >
              {isVi ? "2. Tạo & Bắt đầu chạy" : "2. Create & Start Run"}
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Offline Response Import Modal (R22) */}
      <ModalDialog
        open={offlineOpen}
        onOpenChange={setOfflineOpen}
        title={
          isVi
            ? "Nhập phản hồi Offline (Không gọi chatbot)"
            : "Import Offline Responses (Zero Target Calls)"
        }
        className="max-w-2xl"
      >
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Tên lần chạy" : "Run Name"}>
              <Input value={offlineName} onChange={(e) => setOfflineName(e.target.value)} />
            </FormField>
            <FormField label={isVi ? "Phiên bản Dataset đã xuất bản" : "Published Dataset Version"}>
              <SelectMenu
                ariaLabel="Offline dataset version"
                placeholder={
                  isVi ? "Chọn phiên bản Dataset đã chốt..." : "Select published dataset version..."
                }
                value={offlineDatasetVersionId}
                onChange={setOfflineDatasetVersionId}
                options={datasetsQuery.data ?? []}
              />
            </FormField>
            <FormField label={isVi ? "Định dạng file" : "File Format"}>
              <SelectMenu
                ariaLabel="Offline file format"
                value={offlineFormat}
                onChange={(v) => setOfflineFormat(v as "json" | "jsonl" | "csv" | "xlsx")}
                options={[
                  { value: "json", label: "JSON" },
                  { value: "jsonl", label: "JSONL" },
                  { value: "csv", label: "CSV" },
                ]}
              />
            </FormField>
            <FormField label={isVi ? "Tên file nguồn" : "Source Filename"}>
              <Input value={offlineFilename} onChange={(e) => setOfflineFilename(e.target.value)} />
            </FormField>
            <FormField label={isVi ? "Cột Mã Case" : "Case Key Column"}>
              <Input value={offlineCaseCol} onChange={(e) => setOfflineCaseCol(e.target.value)} />
            </FormField>
            <FormField label={isVi ? "Cột Số thứ tự lượt" : "Turn Index Column"}>
              <Input value={offlineTurnCol} onChange={(e) => setOfflineTurnCol(e.target.value)} />
            </FormField>
            <FormField label={isVi ? "Cột Phản hồi thực tế" : "Response Column"}>
              <Input value={offlineRespCol} onChange={(e) => setOfflineRespCol(e.target.value)} />
            </FormField>
          </div>

          <FormField label={isVi ? "Dữ liệu phản hồi Offline" : "Offline Response Payload"}>
            <Textarea
              rows={6}
              className="font-mono text-xs"
              value={offlineRawText}
              onChange={(e) => setOfflineRawText(e.target.value)}
            />
          </FormField>

          {offlinePreview && (
            <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 font-mono text-[11px]">
              {isVi ? "Dòng khớp" : "Matched rows"}: {String(offlinePreview.matched_rows ?? 0)} ·{" "}
              {isVi ? "Lỗi chặn" : "Blocking issues"}:{" "}
              {String(offlinePreview.blocking_issue_count ?? 0)} ·{" "}
              {isVi ? "Không gọi chatbot: đúng" : "Zero target calls: true"}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setOfflineOpen(false)}>
              {isVi ? "Hủy" : "Cancel"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={offlinePreviewMutation.isPending || !offlineDatasetVersionId}
              onClick={() => offlinePreviewMutation.mutate()}
            >
              {isVi ? "Xem trước ánh xạ" : "Preview Mapping"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={offlineImportMutation.isPending || !offlinePreview?.can_import}
              onClick={() => offlineImportMutation.mutate()}
            >
              {isVi ? "Xác nhận nhập Offline" : "Confirm Offline Import"}
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Phase 4.2 Trace Connector & Versioned Extraction Profile Modal */}
      <TraceConfigModal
        open={traceConfigOpen}
        onOpenChange={setTraceConfigOpen}
        projectId={activeProjectId}
        locale={locale}
        onSaved={(connId, profId) => {
          if (connId) setTraceConnectorId(connId);
          if (profId) setTraceProfileId(profId);
        }}
      />

      {/* Phase 4.2 Offline JSON/JSONL Trace Import Modal */}
      {selectedRunId && (
        <OfflineTraceImportModal
          open={offlineTraceOpen}
          onOpenChange={setOfflineTraceOpen}
          runId={selectedRunId}
          locale={locale}
          onImported={() => {
            void queryClient.invalidateQueries({ queryKey: ["run-trace-summary", selectedRunId] });
            void queryClient.invalidateQueries({ queryKey: ["turn-trace", selectedRunId] });
            void queryClient.invalidateQueries({ queryKey: ["case-turns"] });
          }}
        />
      )}

      {/* Phase 5 Hybrid Evaluation Configuration & Trigger Modal */}
      {selectedRunId && activeProjectId && (
        <EvaluationConfigModal
          open={evalModalOpen}
          onOpenChange={setEvalModalOpen}
          projectId={activeProjectId}
          runId={selectedRunId}
          locale={locale}
          onEvaluated={() => {
            void queryClient.invalidateQueries({ queryKey: ["run-evaluations", selectedRunId] });
          }}
        />
      )}
    </div>
  );
}
