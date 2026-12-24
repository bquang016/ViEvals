import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ChevronRight,
  FileUp,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Square,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { useAppStore } from "../store/useAppStore";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  Textarea,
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

export function RunsView() {
  const queryClient = useQueryClient();
  const { activeProjectId, locale } = useAppStore();

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [modeFilter, setModeFilter] = useState<string>("");
  const [searchText, setSearchText] = useState<string>("");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [caseStatusFilter, setCaseStatusFilter] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);

  // Create Run Modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [createMode, setCreateMode] = useState<"nocode" | "json">("nocode");
  const [runName, setRunName] = useState("Mock Execution Run");
  const [datasetVersionId, setDatasetVersionId] = useState("");
  const [targetVersionId, setTargetVersionId] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [runMode, setRunMode] = useState<"mock" | "offline" | "live">("mock");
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
  const [unknownCostOptIn, setUnknownCostOptIn] = useState(false);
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
  const [streamMode, setStreamMode] = useState<"idle" | "sse" | "polling">("idle");
  const [liveEvents, setLiveEvents] = useState<RunEventItem[]>([]);
  const [seenSeqCount, setSeenSeqCount] = useState<number>(0);
  const [contiguousCursor, setContiguousCursor] = useState<number>(0);
  const seenEventSeqRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);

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
              label: `${ds.name} — v${v.version_number} (Published)`,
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
  useEffect(() => {
    if (!selectedRunId) {
      setStreamMode("idle");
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
        const url = `/api/v1/runs/${encodeURIComponent(selectedRunId)}/events?last_event_id=${lastSeqRef.current}`;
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
  }, [selectedRunId, activeRunStatus, activeProjectId, queryClient]);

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
      setSelectedRunId(data.id);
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

  return (
    <div className="space-y-4" data-testid="runs-workspace">
      <PageHeader
        title={locale === "vi" ? "Execution Runs" : "Execution Runs"}
        subtitle={
          locale === "vi"
            ? "Chạy kiểm thử theo snapshot bất biến (Mock/Offline — Judge tắt ở Phase 4.1, không hiển thị Pass Rate trước Phase 5)."
            : "Immutable snapshot execution engine (Mock/Offline only — Judge OFF in Phase 4.1; no evaluation pass-rate shown before Phase 5)."
        }
        actions={
          <div className="flex items-center gap-2">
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
              {locale === "vi" ? "Import Offline Responses" : "Import Offline Responses"}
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
              {locale === "vi" ? "Tạo Run mới" : "New Run"}
            </Button>
          </div>
        }
      />

      {actionError && <ErrorBanner message={actionError} />}

      {/* Filter Toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="w-56">
          <Input
            placeholder={locale === "vi" ? "Tìm theo tên run..." : "Search runs..."}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            aria-label="Search runs"
          />
        </div>
        <div className="w-44">
          <SelectMenu
            ariaLabel="Filter status"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: "", label: locale === "vi" ? "Mọi trạng thái" : "All statuses" },
              { value: "running", label: "Running" },
              { value: "paused", label: "Paused" },
              { value: "completed", label: "Completed" },
              { value: "completed_with_errors", label: "Completed w/ Errors" },
              { value: "cancelled", label: "Cancelled" },
            ]}
          />
        </div>
        <div className="w-36">
          <SelectMenu
            ariaLabel="Filter mode"
            value={modeFilter}
            onChange={setModeFilter}
            options={[
              { value: "", label: locale === "vi" ? "Mọi chế độ" : "All modes" },
              { value: "mock", label: "Mock" },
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

      {/* Runs Table */}
      <Card className="overflow-hidden p-0">
        {runsQuery.data && runsQuery.data.items.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="h-9 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                  <th className="px-3">Run</th>
                  <th className="px-3">Mode</th>
                  <th className="px-3">Status</th>
                  <th className="px-3">Progress (Turns)</th>
                  <th className="px-3">Errors / Blocked / Uncertain</th>
                  <th className="px-3">Snapshot</th>
                  <th className="px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {runsQuery.data.items.map((r: RunSummary) => {
                  const isSel = selectedRunId === r.id;
                  return (
                    <tr
                      key={r.id}
                      onClick={() => setSelectedRunId(r.id)}
                      data-testid={`run-row-${r.id}`}
                      className={`h-10 cursor-pointer border-b border-[var(--ve-border-subtle)] transition-colors ${
                        isSel
                          ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                          : "hover:bg-[var(--ve-bg-subtle)]"
                      }`}
                    >
                      <td className="px-3 font-medium">
                        <div>{r.name}</div>
                        <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                          {r.id.slice(0, 8)}
                          {r.parent_run_id ? ` ← rerun of ${r.parent_run_id.slice(0, 8)}` : ""}
                        </div>
                      </td>
                      <td className="px-3">
                        <SemanticBadge variant="outline" tone="neutral">
                          {r.run_mode}
                        </SemanticBadge>
                      </td>
                      <td className="px-3">
                        <SemanticBadge variant="soft" tone={statusTone(r.status)}>
                          {r.status}
                        </SemanticBadge>
                      </td>
                      <td className="px-3 font-mono tabular-nums">
                        {r.completed_turns}/{r.total_turns} ({r.total_cases} cases)
                      </td>
                      <td className="px-3 font-mono tabular-nums text-[var(--ve-text-muted)]">
                        {r.error_turns} err · {r.blocked_turns} blk · {r.uncertain_turns} unc
                      </td>
                      <td className="px-3 font-mono text-[11px] text-[var(--ve-text-muted)]">
                        {r.snapshot_hash.slice(0, 10)}
                      </td>
                      <td className="px-3 text-right">
                        <ChevronRight className="ml-auto h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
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
              title={locale === "vi" ? "Chưa có Execution Run nào" : "No execution runs yet"}
              description={
                locale === "vi"
                  ? "Tạo Run mock từ DatasetVersion đã publish hoặc import file offline response."
                  : "Create a mock run from a published DatasetVersion or import offline responses."
              }
            />
          </div>
        )}
      </Card>

      {/* Run Detail Workspace */}
      {runDetail && (
        <div className="space-y-4" data-testid="run-detail-panel">
          <Card className="space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-semibold">{runDetail.name}</h3>
                  <SemanticBadge variant="soft" tone={statusTone(runDetail.status)}>
                    {runDetail.status}
                  </SemanticBadge>
                  <SemanticBadge variant="outline" tone="neutral">
                    Judge OFF (P4.1)
                  </SemanticBadge>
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
                      ? "SSE Live"
                      : streamMode === "polling"
                        ? "Polling 2s"
                        : "Synced"}
                  </SemanticBadge>
                </div>
                <div className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                  Run {runDetail.id.slice(0, 8)} · Snapshot {runDetail.snapshot_hash.slice(0, 16)} ·
                  Events seq #{runDetail.last_event_seq}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {runDetail.status === "draft" && (
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() =>
                      lifecycleMutation.mutate({ runId: runDetail.id, action: "start" })
                    }
                  >
                    <Play className="mr-1 h-3 w-3" /> Start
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
                    <Pause className="mr-1 h-3 w-3" /> Pause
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
                    <Play className="mr-1 h-3 w-3" /> Resume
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
                    <Square className="mr-1 h-3 w-3" /> Cancel
                  </Button>
                )}
                {runDetail.run_mode !== "offline" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => rerunMutation.mutate({ runId: runDetail.id, scope: "all" })}
                  >
                    <RotateCcw className="mr-1 h-3 w-3" /> Rerun All (New Session)
                  </Button>
                )}
                {runDetail.run_mode !== "offline" && runDetail.error_turns > 0 && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => rerunMutation.mutate({ runId: runDetail.id, scope: "errors" })}
                  >
                    <RotateCcw className="mr-1 h-3 w-3" /> Rerun Errors
                  </Button>
                )}
              </div>
            </div>

            {/* Progress Bar */}
            <div className="space-y-1">
              <div className="flex justify-between text-[11px] text-[var(--ve-text-muted)]">
                <span>Execution Progress (No evaluation verdict in P4.1)</span>
                <span className="font-mono tabular-nums">{progressPct}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--ve-bg-muted)]">
                <div
                  className="h-full bg-[var(--ve-text-primary)] transition-all"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>

            {/* Budget & Execution Metrics */}
            <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-5">
              <div className="rounded-md border border-[var(--ve-border-default)] p-2">
                <div className="text-[10px] text-[var(--ve-text-muted)]">Completed Turns</div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {runDetail.completed_turns}/{runDetail.total_turns}
                </div>
              </div>
              <div className="rounded-md border border-[var(--ve-border-default)] p-2">
                <div className="text-[10px] text-[var(--ve-text-muted)]">
                  Err / Blk / Unc / Can
                </div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {runDetail.error_turns}/{runDetail.blocked_turns}/{runDetail.uncertain_turns}/
                  {runDetail.cancelled_turns}
                </div>
              </div>
              <div className="rounded-md border border-[var(--ve-border-default)] p-2">
                <div className="text-[10px] text-[var(--ve-text-muted)]">Cost Classification</div>
                <div className="font-mono text-sm font-semibold">
                  {runDetail.budget_ledger?.cost_classification ?? "synthetic_zero"}
                </div>
              </div>
              <div className="rounded-md border border-[var(--ve-border-default)] p-2">
                <div className="text-[10px] text-[var(--ve-text-muted)]">Concurrency Peak</div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {runDetail.budget_ledger?.active_concurrency ?? 0} /{" "}
                  {runDetail.budget_ledger?.max_concurrency ?? runDetail.concurrency_limit} (peak{" "}
                  {runDetail.budget_ledger?.peak_concurrency ?? 0})
                </div>
              </div>
              <div className="rounded-md border border-[var(--ve-border-default)] p-2">
                <div className="text-[10px] text-[var(--ve-text-muted)]">Requests Used</div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {runDetail.budget_ledger?.completed_requests ?? 0} /{" "}
                  {runDetail.budget_ledger?.max_requests ?? 0}
                </div>
              </div>
            </div>
          </Card>

          {/* Cases & Conversation Turns Split View */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card className="p-3 lg:col-span-5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h4 className="text-xs font-semibold">Case Executions</h4>
                <div className="w-36">
                  <SelectMenu
                    ariaLabel="Filter cases"
                    value={caseStatusFilter}
                    onChange={setCaseStatusFilter}
                    options={[
                      { value: "", label: "All statuses" },
                      { value: "completed", label: "Completed" },
                      { value: "running", label: "Running" },
                      { value: "error", label: "Error" },
                      { value: "blocked", label: "Blocked" },
                      { value: "uncertain", label: "Uncertain" },
                    ]}
                  />
                </div>
              </div>
              <div className="max-h-96 space-y-1 overflow-y-auto">
                {(casesQuery.data?.items ?? []).map((ce: CaseExec) => (
                  <button
                    key={ce.id}
                    type="button"
                    onClick={() => setSelectedCaseId(ce.id)}
                    className={`flex w-full items-center justify-between rounded-md border px-2.5 py-2 text-left text-xs transition-colors ${
                      selectedCaseId === ce.id
                        ? "border-[var(--ve-border-strong)] bg-[var(--ve-bg-muted)]"
                        : "border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]"
                    }`}
                  >
                    <div>
                      <div className="font-medium">
                        {ce.external_case_key} (r{ce.repeat_index})
                      </div>
                      <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                        {ce.session_id}
                      </div>
                    </div>
                    <SemanticBadge variant="soft" tone={statusTone(ce.status)}>
                      {ce.status}
                    </SemanticBadge>
                  </button>
                ))}
              </div>
            </Card>

            <Card className="p-3 lg:col-span-7">
              <h4 className="mb-2 text-xs font-semibold">
                Conversation Turns, Evidence & Attempt History
              </h4>
              {selectedCaseId && turnsQuery.data ? (
                <div className="max-h-96 space-y-2.5 overflow-y-auto">
                  {turnsQuery.data.map((trn: TurnExec) => (
                    <div
                      key={trn.id}
                      className="space-y-1.5 rounded-md border border-[var(--ve-border-default)] p-2.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold">Turn {trn.turn_index}</span>
                          <SemanticBadge variant="soft" tone={statusTone(trn.status)}>
                            {trn.status}
                          </SemanticBadge>
                          <SemanticBadge variant="outline" tone="neutral">
                            parse: {trn.parse_status}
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
                        <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                          attempts={trn.attempt_count} · epoch={trn.lease_epoch} · trace=
                          {trn.trace_status}
                        </span>
                      </div>

                      {trn.response_preview && (
                        <div className="rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px] whitespace-pre-wrap">
                          {trn.response_preview}
                        </div>
                      )}

                      {trn.external_verdict_raw && (
                        <div className="text-[11px] text-[var(--ve-text-muted)]">
                          External verdict: <span className="font-mono">{trn.external_verdict_raw}</span>{" "}
                          ({trn.external_verdict_provenance})
                        </div>
                      )}

                      {(trn.error_code || trn.blocked_reason) && (
                        <div className="flex items-start gap-1.5 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2 text-[11px]">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--ve-status-danger)]" />
                          <div>
                            <span className="font-mono font-semibold">{trn.error_code}</span>:{" "}
                            {trn.blocked_reason || trn.error_message}
                          </div>
                        </div>
                      )}

                      {trn.attempts.length > 0 && (
                        <div className="space-y-1 pt-1">
                          <div className="text-[10px] font-medium text-[var(--ve-text-muted)]">
                            Attempt History
                          </div>
                          {trn.attempts.map((a) => (
                            <div
                              key={a.id}
                              className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--ve-bg-subtle)] px-2 py-1 font-mono text-[10px]"
                            >
                              <span>
                                #{a.attempt_no} ({a.outcome}) · ep={a.lease_epoch} ·{" "}
                                {a.request_correlation_id}
                              </span>
                              <span>
                                {a.http_status != null ? `HTTP ${a.http_status}` : "no-http"} ·{" "}
                                {a.latency_ms != null ? `${a.latency_ms.toFixed(1)}ms` : "n/a"}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="py-8 text-center text-xs text-[var(--ve-text-muted)]">
                  Select a Case Execution on the left to inspect its turns, evidence, and attempts.
                </div>
              )}
            </Card>
          </div>

          {/* Durable Event Feed */}
          {liveEvents.length > 0 && (
            <Card className="p-3">
              <div
                data-testid="durable-event-feed"
                data-seen-seq-count={String(seenSeqCount)}
                data-contiguous-cursor={String(contiguousCursor)}
                data-stream-mode={streamMode}
              >
                <div className="mb-1.5 text-xs font-semibold">
                  Durable Run Event Stream (Deduplicated by run_event_seq)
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
            </Card>
          )}
        </div>
      )}

      {/* Create Run Modal (No-code Primary + Lossless Bidirectional JSON — GUX01..08) */}
      <ModalDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title={locale === "vi" ? "Tạo Execution Run mới" : "Create Execution Run"}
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
                No-code Form
              </Button>
              <Button
                size="sm"
                variant={createMode === "json" ? "primary" : "ghost"}
                onClick={createMode === "nocode" ? switchToJsonMode : undefined}
              >
                Advanced JSON
              </Button>
            </div>
            <SemanticBadge variant="outline" tone="neutral">
              Judge OFF · Mock/Offline Only
            </SemanticBadge>
          </div>

          {advancedJsonError && <ErrorBanner message={advancedJsonError} />}

          {createMode === "nocode" ? (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <FormField label="Run Name">
                <Input value={runName} onChange={(e) => setRunName(e.target.value)} />
              </FormField>
              <FormField label="Execution Mode">
                <SelectMenu
                  ariaLabel="Run mode"
                  value={runMode}
                  onChange={(v) => setRunMode(v as "mock" | "offline" | "live")}
                  options={[
                    { value: "mock", label: "Mock Target Execution ($0)" },
                    { value: "live", label: "Live Execution (Locked in P4.1)" },
                  ]}
                />
              </FormField>
              <FormField label="Published Dataset Version">
                <SelectMenu
                  ariaLabel="Published dataset version"
                  placeholder="Select published dataset version..."
                  value={datasetVersionId}
                  onChange={setDatasetVersionId}
                  options={datasetsQuery.data ?? []}
                />
              </FormField>
              <FormField label="Target Version">
                <SelectMenu
                  ariaLabel="Target version"
                  placeholder="Select target version..."
                  value={targetVersionId}
                  onChange={setTargetVersionId}
                  options={targetsQuery.data ?? []}
                />
              </FormField>
              <FormField label="Optional Suite Filter">
                <SelectMenu
                  ariaLabel="Suite filter"
                  placeholder="All non-archived cases"
                  value={suiteId}
                  onChange={setSuiteId}
                  options={[
                    { value: "", label: "All non-archived cases" },
                    ...(suitesQuery.data ?? []),
                  ]}
                />
              </FormField>
              <FormField label="Repeats (total <= 1000 cases)">
                <Input
                  type="number"
                  min={1}
                  max={50}
                  value={repeats}
                  onChange={(e) => setRepeats(e.target.value)}
                />
              </FormField>
              <FormField label="Concurrency Limit (1–20)">
                <Input
                  type="number"
                  min={1}
                  max={20}
                  value={concurrencyLimit}
                  onChange={(e) => setConcurrencyLimit(e.target.value)}
                />
              </FormField>
              <FormField label="Request Timeout (1–120s)">
                <Input
                  type="number"
                  min={1}
                  max={120}
                  value={requestTimeoutSec}
                  onChange={(e) => setRequestTimeoutSec(e.target.value)}
                />
              </FormField>
              <FormField label="Max Safe Retries (0–5)">
                <Input
                  type="number"
                  min={0}
                  max={5}
                  value={maxSafeRetries}
                  onChange={(e) => setMaxSafeRetries(e.target.value)}
                />
              </FormField>
              <FormField label="Max Requests Cap (optional)">
                <Input
                  type="number"
                  min={1}
                  placeholder="Auto"
                  value={maxRequests}
                  onChange={(e) => setMaxRequests(e.target.value)}
                />
              </FormField>
              <FormField label="Execution Budget Cap USD (optional)">
                <Input
                  type="text"
                  placeholder="e.g. 5.00"
                  value={executionBudgetCapUsd}
                  onChange={(e) => setExecutionBudgetCapUsd(e.target.value)}
                />
              </FormField>
              <FormField label="Total Budget Cap USD (optional)">
                <Input
                  type="text"
                  placeholder="e.g. 10.00"
                  value={totalBudgetCapUsd}
                  onChange={(e) => setTotalBudgetCapUsd(e.target.value)}
                />
              </FormField>
              <FormField label="Selected Case IDs (optional, comma-separated)">
                <Input
                  type="text"
                  placeholder="All eligible cases"
                  value={selectedCaseIdsText}
                  onChange={(e) => setSelectedCaseIdsText(e.target.value)}
                />
              </FormField>
              <FormField label="Evaluator Profile Refs (optional, P5 refs only)">
                <Input
                  type="text"
                  placeholder="e.g. det_v1"
                  value={evaluatorProfileRefsText}
                  onChange={(e) => setEvaluatorProfileRefsText(e.target.value)}
                />
              </FormField>
              <div className="col-span-full flex flex-wrap gap-4 pt-1">
                <Checkbox
                  label="Acknowledge manual fixture setup (if required)"
                  checked={manualFixtureAck}
                  onChange={(e) => setManualFixtureAck(e.target.checked)}
                />
                <Checkbox
                  label="Explicit opt-in for Unknown monetary cost (requires Max Requests)"
                  checked={unknownCostOptIn}
                  onChange={(e) => setUnknownCostOptIn(e.target.checked)}
                />
              </div>
            </div>
          ) : (
            <FormField label="Run Preflight JSON (lossless bidirectional)">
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
                  Preflight Result (Zero-Network Verified)
                </span>
                <SemanticBadge
                  variant="soft"
                  tone={preflightResult.can_create ? "pass" : "fail"}
                >
                  {preflightResult.can_create ? "Ready to Start" : "Blocked"}
                </SemanticBadge>
              </div>
              <div className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                Cases: {preflightResult.expanded_cases} · Turns: {preflightResult.planned_turns} ·
                Max Requests: {preflightResult.effective_max_requests} · Cost:{" "}
                {preflightResult.cost_classification === "unknown"
                  ? "Unknown (not $0)"
                  : `${preflightResult.cost_classification} ($${preflightResult.estimated_cost_usd ?? "0"})`}
              </div>
              {preflightResult.blocking_issues.map((iss, idx) => (
                <div key={idx} className="text-[11px] text-[var(--ve-status-danger)]">
                  [{iss.code}] {iss.message}
                </div>
              ))}
              {preflightResult.warnings.map((w, idx) => (
                <div key={idx} className="text-[11px] text-[var(--ve-status-warning)]">
                  [{w.code}] {w.message}
                </div>
              ))}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="secondary"
              size="sm"
              data-testid="run-preflight-btn"
              disabled={preflightMutation.isPending || !datasetVersionId}
              onClick={() => preflightMutation.mutate()}
            >
              1. Run Preflight
            </Button>
            <Button
              variant="primary"
              size="sm"
              data-testid="confirm-create-run-btn"
              disabled={createRunMutation.isPending || !preflightResult?.can_create}
              onClick={() => createRunMutation.mutate()}
            >
              2. Create & Start Run
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Offline Response Import Modal (R22) */}
      <ModalDialog
        open={offlineOpen}
        onOpenChange={setOfflineOpen}
        title="Import Offline Responses (Zero Target Calls)"
        className="max-w-2xl"
      >
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label="Run Name">
              <Input value={offlineName} onChange={(e) => setOfflineName(e.target.value)} />
            </FormField>
            <FormField label="Published Dataset Version">
              <SelectMenu
                ariaLabel="Offline dataset version"
                placeholder="Select published dataset version..."
                value={offlineDatasetVersionId}
                onChange={setOfflineDatasetVersionId}
                options={datasetsQuery.data ?? []}
              />
            </FormField>
            <FormField label="File Format">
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
            <FormField label="Source Filename">
              <Input value={offlineFilename} onChange={(e) => setOfflineFilename(e.target.value)} />
            </FormField>
            <FormField label="Case Key Column">
              <Input value={offlineCaseCol} onChange={(e) => setOfflineCaseCol(e.target.value)} />
            </FormField>
            <FormField label="Turn Index Column">
              <Input value={offlineTurnCol} onChange={(e) => setOfflineTurnCol(e.target.value)} />
            </FormField>
            <FormField label="Response Column">
              <Input value={offlineRespCol} onChange={(e) => setOfflineRespCol(e.target.value)} />
            </FormField>
          </div>

          <FormField label="Offline Response Payload">
            <Textarea
              rows={6}
              className="font-mono text-xs"
              value={offlineRawText}
              onChange={(e) => setOfflineRawText(e.target.value)}
            />
          </FormField>

          {offlinePreview && (
            <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 font-mono text-[11px]">
              Matched rows: {String(offlinePreview.matched_rows ?? 0)} · Blocking issues:{" "}
              {String(offlinePreview.blocking_issue_count ?? 0)} · Zero target calls: true
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setOfflineOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={offlinePreviewMutation.isPending || !offlineDatasetVersionId}
              onClick={() => offlinePreviewMutation.mutate()}
            >
              Preview Mapping
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={offlineImportMutation.isPending || !offlinePreview?.can_import}
              onClick={() => offlineImportMutation.mutate()}
            >
              Confirm Offline Import
            </Button>
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
