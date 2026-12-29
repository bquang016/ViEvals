import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { Activity, GitCommitHorizontal, Pencil, Plus, Wifi } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, apiFetch, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { TraceConfigModal, type TraceConnectorItem } from "./runs/TraceEvidencePanels";
import { DataTable, EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  ModalDialog,
  Select,
  SemanticBadge,
  Textarea,
  useToast,
} from "./ui";

type TargetRow = components["schemas"]["TargetResponse"];
const colHelper = createColumnHelper<TargetRow>();

export function TargetsView() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId } = useAppStore();
  const { pushToast } = useToast();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [editTargetOpen, setEditTargetOpen] = useState(false);
  const [newVersionOpen, setNewVersionOpen] = useState(false);
  const [traceConfigOpen, setTraceConfigOpen] = useState(false);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [testingVersionId, setTestingVersionId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [connFeedback, setConnFeedback] = useState<{
    ok: boolean;
    title: string;
    detail: string;
    meta?: string;
  } | null>(null);

  const formatTargetConnFeedback = (
    statusRaw: string,
    errorCode?: string | null,
    errorMessage?: string | null,
    latencyMs?: number | null,
    provenance?: string | null,
  ) => {
    const status = statusRaw.toLowerCase();
    const code = (errorCode ?? "").toUpperCase();
    const isOk = status === "ok" || status === "healthy" || status === "reachable" || status === "connected";
    const metaParts: string[] = [];
    if (typeof latencyMs === "number") metaParts.push(`${Math.round(latencyMs)}ms`);
    if (provenance) metaParts.push(provenance);
    const meta = metaParts.join(" · ");

    if (isOk) {
      return {
        ok: true,
        title: t.targetConnSuccessTitle,
        detail: t.targetConnOkDetail,
        meta,
      };
    }
    let detail = errorMessage || t.targetConnUnreachable;
    if (status === "auth_failed" || code === "AUTH_FAILED") {
      detail = t.targetConnAuthFailed;
    } else if (status === "timeout" || code === "TIMEOUT") {
      detail = t.targetConnTimeout;
    } else if (status === "policy_blocked" || code.includes("POLICY") || code.includes("SSRF")) {
      detail = t.targetConnPolicyBlocked;
    } else if (
      code === "NETWORK_OR_UNKNOWN_ERROR" ||
      status === "invalid_url" ||
      (errorMessage && /invalid url|unsupported protocol|name or service not known|getaddrinfo/i.test(errorMessage))
    ) {
      detail = t.targetConnInvalidUrl;
    } else if (status === "unreachable" || code === "UNREACHABLE") {
      detail = t.targetConnUnreachable;
    }
    return {
      ok: false,
      title: t.targetConnFailTitle,
      detail,
      meta: meta || (errorCode ? errorCode : undefined),
    };
  };

  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editEnv, setEditEnv] = useState<"test" | "staging" | "production">("test");
  const [editAllowProd, setEditAllowProd] = useState(false);

  const [verMode, setVerMode] = useState<"nocode" | "json">("nocode");
  const [verUrl, setVerUrl] = useState("http://127.0.0.1:8199/v1/chat");
  const [verFlowId, setVerFlowId] = useState("foodgo-flow-01");
  const [verJson, setVerJson] = useState("");

  const [targetName, setTargetName] = useState("");
  const [targetType, setTargetType] = useState<"chatbot" | "agent" | "rag" | "workflow">("chatbot");
  const [adapterType, setAdapterType] = useState<"rest" | "langflow">("rest");
  const [env, setEnv] = useState<"test" | "staging" | "production">("test");
  const [endpointUrl, setEndpointUrl] = useState("http://127.0.0.1:8199/v1/chat");
  const [flowId, setFlowId] = useState("foodgo-flow-01");
  const [jsonMode, setJsonMode] = useState<"nocode" | "json">("nocode");
  const [rawJson, setRawJson] = useState(
    JSON.stringify(
      {
        endpoint_url: "http://127.0.0.1:8199/v1/chat",
        http_method: "POST",
        auth_type: "none",
        response_text_path: "answer",
      },
      null,
      2,
    ),
  );

  const traceConnectorsQuery = useQuery<TraceConnectorItem[]>({
    queryKey: ["trace-connectors", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: () =>
      apiFetch<TraceConnectorItem[]>(`/api/v1/projects/${activeProjectId}/trace-connectors`),
  });

  const targetsQuery = useQuery({
    queryKey: ["targets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/targets", {
        params: { path: { project_id: activeProjectId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const versionsQuery = useQuery({
    queryKey: ["target-versions", selectedTargetId],
    enabled: Boolean(selectedTargetId),
    queryFn: async () => {
      if (!selectedTargetId) return [];
      const { data, error } = await apiClient.GET("/api/v1/targets/{target_id}/versions", {
        params: { path: { target_id: selectedTargetId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const buildConfig = (): Record<string, unknown> => {
    if (jsonMode === "json") {
      return JSON.parse(rawJson) as Record<string, unknown>;
    }
    if (adapterType === "langflow") {
      return {
        base_url: endpointUrl,
        flow_id: flowId,
        auth_type: "none",
        input_type: "chat",
        output_type: "chat",
      };
    }
    return {
      endpoint_url: endpointUrl,
      http_method: "POST",
      auth_type: "none",
      response_text_path: "answer",
    };
  };

  const createTargetMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId) throw new Error("Select a project first.");
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/targets", {
        params: { path: { project_id: activeProjectId } },
        body: {
          name: targetName,
          description: "",
          target_type: targetType,
          adapter_type: adapterType,
          environment: env,
          allow_production_run: false,
          initial_config: buildConfig(),
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateOpen(false);
      setTargetName("");
      setSelectedTargetId(created.id);
      pushToast({ tone: "success", title: created.name, description: t.targetCreatedToast });
      void queryClient.invalidateQueries({ queryKey: ["targets", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const selectedTarget = (targetsQuery.data ?? []).find((item) => item.id === selectedTargetId);

  const openEditTarget = (tgt: TargetRow) => {
    setEditName(tgt.name);
    setEditDescription(tgt.description ?? "");
    setEditEnv((tgt.environment as "test" | "staging" | "production") || "test");
    setEditAllowProd(Boolean(tgt.allow_production_run));
    setEditTargetOpen(true);
    setErrorMsg(null);
  };

  const openNewVersionModal = () => {
    const latest = (versionsQuery.data ?? [])[0];
    const cfg = (latest?.config ?? {}) as Record<string, unknown>;
    if (selectedTarget?.adapter_type === "langflow") {
      setVerUrl(String(cfg.base_url ?? "http://127.0.0.1:7860"));
      setVerFlowId(String(cfg.flow_id ?? "foodgo-flow-01"));
    } else {
      setVerUrl(String(cfg.endpoint_url ?? "http://127.0.0.1:8199/v1/chat"));
    }
    setVerJson(JSON.stringify(cfg, null, 2));
    setVerMode("nocode");
    setNewVersionOpen(true);
    setErrorMsg(null);
  };

  const updateTargetMutation = useMutation({
    mutationFn: async () => {
      if (!selectedTargetId) return null;
      setErrorMsg(null);
      const { data, error } = await apiClient.PATCH("/api/v1/targets/{target_id}", {
        params: { path: { target_id: selectedTargetId } },
        body: {
          name: editName,
          description: editDescription,
          environment: editEnv,
          allow_production_run: editEnv === "production" ? editAllowProd : false,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (updated) => {
      setEditTargetOpen(false);
      if (updated) {
        pushToast({ tone: "success", title: updated.name, description: t.targetUpdatedToast });
      }
      void queryClient.invalidateQueries({ queryKey: ["targets", activeProjectId] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const createVersionMutation = useMutation({
    mutationFn: async () => {
      if (!selectedTarget) throw new Error("Select a target first.");
      setErrorMsg(null);
      let cfgPayload: Record<string, unknown>;
      if (verMode === "json") {
        cfgPayload = JSON.parse(verJson) as Record<string, unknown>;
      } else if (selectedTarget.adapter_type === "langflow") {
        cfgPayload = {
          base_url: verUrl,
          flow_id: verFlowId,
          auth_type: "none",
          input_type: "chat",
          output_type: "chat",
        };
      } else {
        cfgPayload = {
          endpoint_url: verUrl,
          http_method: "POST",
          auth_type: "none",
          response_text_path: "answer",
        };
      }
      const { data, error } = await apiClient.POST("/api/v1/targets/{target_id}/versions", {
        params: { path: { target_id: selectedTarget.id } },
        body: { config: cfgPayload },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (createdVer) => {
      setNewVersionOpen(false);
      pushToast({
        tone: "success",
        title: `${t.targetVersionCreatedToast} v${createdVer.version_number}`,
      });
      void queryClient.invalidateQueries({ queryKey: ["target-versions", selectedTargetId] });
      void queryClient.invalidateQueries({ queryKey: ["targets", activeProjectId] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const testConnMutation = useMutation({
    mutationFn: async ({ targetId, versionId }: { targetId: string; versionId: string }) => {
      setConnFeedback(null);
      setTestingVersionId(versionId);
      const { data, error } = await apiClient.POST(
        "/api/v1/targets/{target_id}/versions/{version_id}/test-connection",
        { params: { path: { target_id: targetId, version_id: versionId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setTestingVersionId(null);
      const fb = formatTargetConnFeedback(
        res.status,
        null,
        res.error_message,
        res.latency_ms,
        res.provenance,
      );
      setConnFeedback(fb);
      pushToast({
        tone: fb.ok ? "success" : "error",
        title: fb.title,
        description: fb.meta ? `${fb.detail} (${fb.meta})` : fb.detail,
      });
    },
    onError: (err: unknown) => {
      setTestingVersionId(null);
      const norm = normalizeApiError(err);
      const fb = formatTargetConnFeedback("error", norm.code, norm.message);
      setConnFeedback(fb);
      pushToast({
        tone: "error",
        title: fb.title,
        description: fb.detail,
      });
    },
  });

  const columns = useMemo(
    () => [
      colHelper.accessor("name", {
        header: t.targetName,
        cell: (info) => <span className="font-medium">{info.getValue()}</span>,
      }),
      colHelper.accessor("target_type", { header: t.targetType }),
      colHelper.accessor("adapter_type", {
        header: t.adapterType,
        cell: (info) => <span className="font-mono">{info.getValue()}</span>,
      }),
      colHelper.accessor("environment", {
        header: t.environment,
        cell: (info) => (
          <SemanticBadge
            tone={info.getValue() === "production" ? "blocked" : "neutral"}
            variant="outline"
          >
            {info.getValue()}
          </SemanticBadge>
        ),
      }),
      colHelper.accessor("latest_version_number", {
        header: t.targetColVersion,
        cell: (info) => <span className="font-mono tabular-nums">v{info.getValue()}</span>,
      }),
    ],
    [t],
  );

  if (!activeProjectId) {
    return <EmptyState title={t.selectProject} />;
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.navTargets}
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              data-testid="open-target-trace-config"
              onClick={() => setTraceConfigOpen(true)}
            >
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              {t.targetTraceConfigBtn}
            </Button>
            <Button size="sm" data-testid="open-create-target" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              {t.createTarget}
            </Button>
          </div>
        }
      />

      <ErrorBanner message={errorMsg} />
      <div data-testid="targets-trace-status-banner">
        <Card className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {traceConnectorsQuery.isLoading ? (
              <SemanticBadge tone="neutral" variant="dot">
                {locale === "vi" ? "Đang tải trạng thái Trace..." : "Loading trace status..."}
              </SemanticBadge>
            ) : traceConnectorsQuery.isError ? (
              <SemanticBadge tone="fail" variant="dot">
                {locale === "vi" ? "Lỗi tải cấu hình Trace" : "Trace config load error"}
              </SemanticBadge>
            ) : (traceConnectorsQuery.data?.length ?? 0) > 0 ? (
              <SemanticBadge tone="pass" variant="dot">
                {locale === "vi"
                  ? `Đã cấu hình Trace (${traceConnectorsQuery.data?.length ?? 0} kết nối)`
                  : `Trace configured (${traceConnectorsQuery.data?.length ?? 0} connectors)`}
              </SemanticBadge>
            ) : (
              <SemanticBadge tone="neutral" variant="dot">
                {locale === "vi" ? "Chưa cấu hình Trace" : "Trace not configured"}
              </SemanticBadge>
            )}
            <span className="text-[var(--ve-text-secondary)]">
              {traceConnectorsQuery.isLoading
                ? locale === "vi"
                  ? "Đang kiểm tra danh sách kết nối Trace của dự án hiện tại."
                  : "Checking trace connectors for the current project."
                : traceConnectorsQuery.isError
                  ? locale === "vi"
                    ? "Không thể tải danh sách kết nối Trace. Nhấn Cấu hình Trace để kiểm tra lại."
                    : "Could not load trace connectors. Open Configure trace to retry."
                  : (traceConnectorsQuery.data?.length ?? 0) > 0
                    ? locale === "vi"
                      ? "Đã khai báo kết nối Trace trong dự án (cần collector thực tế hoạt động để thu thập bằng chứng live)."
                      : "Trace connectors are registered (an active external collector is still required for live trace evidence)."
                    : locale === "vi"
                      ? "Chưa có nguồn Trace (Langfuse/OTel) cho dự án này. Bạn vẫn chạy kiểm thử bình thường; cấu hình Trace khi cần chấm tool_trace."
                      : "No trace source (Langfuse/OTel) configured yet. Configure trace when evaluating tool_trace criteria."}
            </span>
          </div>
          <Button
            size="sm"
            variant="secondary"
            data-testid="targets-trace-banner-cta"
            disabled={traceConnectorsQuery.isLoading}
            onClick={() => setTraceConfigOpen(true)}
          >
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            {t.targetTraceConfigBtn}
          </Button>
        </Card>
      </div>
      {connFeedback && (
        <div
          data-testid="target-conn-feedback"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs"
        >
          <div className="flex flex-wrap items-center gap-2">
            <SemanticBadge tone={connFeedback.ok ? "pass" : "fail"} variant="soft">
              {connFeedback.title}
            </SemanticBadge>
            <span className="text-[var(--ve-text-primary)]">{connFeedback.detail}</span>
          </div>
          {connFeedback.meta && (
            <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {connFeedback.meta}
            </span>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <DataTable
            data={targetsQuery.data ?? []}
            columns={columns}
            loading={targetsQuery.isLoading}
            selectedRowId={selectedTargetId}
            getRowId={(r) => r.id}
            onRowClick={(r) => setSelectedTargetId(r.id)}
          />
        </div>

        <Card className="p-4 lg:col-span-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-2 text-xs font-semibold">
            <div className="flex items-center gap-2">
              <GitCommitHorizontal className="h-4 w-4 text-[var(--ve-text-muted)]" />
              <span>{t.versionsTitle}</span>
            </div>
            {selectedTarget && (
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="open-edit-target"
                  onClick={() => openEditTarget(selectedTarget)}
                >
                  <Pencil className="h-3 w-3" aria-hidden="true" />
                  {t.targetEditAction}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="open-new-target-version"
                  onClick={openNewVersionModal}
                >
                  <Plus className="h-3 w-3" aria-hidden="true" />
                  {t.targetNewVersionAction}
                </Button>
              </div>
            )}
          </div>
          {!selectedTargetId ? (
            <p className="text-xs text-[var(--ve-text-muted)]">{t.targetSelectPrompt}</p>
          ) : (
            <div className="space-y-2.5">
              {(versionsQuery.data ?? []).map((v) => (
                <div
                  key={v.id}
                  data-testid={`target-version-v${v.version_number}`}
                  className="rounded-md border border-[var(--ve-border-default)] p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold">v{v.version_number}</span>
                    <Button
                      size="sm"
                      variant="secondary"
                      data-testid={`test-conn-v${v.version_number}`}
                      loading={testingVersionId === v.id}
                      onClick={() =>
                        testConnMutation.mutate({ targetId: selectedTargetId, versionId: v.id })
                      }
                    >
                      <Wifi className="h-3 w-3" aria-hidden="true" />
                      {testingVersionId === v.id ? t.targetConnTesting : t.testConnection}
                    </Button>
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-[var(--ve-text-muted)]">
                    sha256: {v.config_hash.slice(0, 16)}…
                  </p>
                </div>
              ))}
              <div className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-2 text-[11px] text-[var(--ve-text-secondary)]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{t.targetTraceHint}</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setTraceConfigOpen(true)}
                  >
                    <Activity className="h-3 w-3" aria-hidden="true" />
                    {t.targetTraceConfigBtn}
                  </Button>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>

      <ModalDialog open={createOpen} onOpenChange={setCreateOpen} title={t.createTarget}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createTargetMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label={t.targetName} htmlFor="tgt-name" required>
            <Input
              id="tgt-name"
              name="target_name"
              value={targetName}
              onChange={(e) => setTargetName(e.target.value)}
              required
            />
          </FormField>
          <div className="grid grid-cols-3 gap-2">
            <FormField label={t.targetType} htmlFor="tgt-type">
              <Select
                id="tgt-type"
                className="w-full"
                value={targetType}
                onChange={(e) =>
                  setTargetType(e.target.value as "chatbot" | "agent" | "rag" | "workflow")
                }
              >
                <option value="chatbot">chatbot</option>
                <option value="agent">agent</option>
                <option value="rag">rag</option>
                <option value="workflow">workflow</option>
              </Select>
            </FormField>
            <FormField label={t.adapterType} htmlFor="tgt-adapter">
              <Select
                id="tgt-adapter"
                className="w-full"
                value={adapterType}
                onChange={(e) => setAdapterType(e.target.value as "rest" | "langflow")}
              >
                <option value="rest">rest</option>
                <option value="langflow">langflow</option>
              </Select>
            </FormField>
            <FormField label={t.environment} htmlFor="tgt-env">
              <Select
                id="tgt-env"
                className="w-full"
                value={env}
                onChange={(e) => setEnv(e.target.value as "test" | "staging" | "production")}
              >
                <option value="test">test</option>
                <option value="staging">staging</option>
                <option value="production">production</option>
              </Select>
            </FormField>
          </div>

          <Tabs.Root value={jsonMode} onValueChange={(v) => setJsonMode(v as "nocode" | "json")}>
            <Tabs.List className="flex gap-1 border-b border-[var(--ve-border-default)] pb-1.5">
              <Tabs.Trigger
                value="nocode"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-[var(--ve-bg-muted)]"
              >
                {t.noCodeForm}
              </Tabs.Trigger>
              <Tabs.Trigger
                value="json"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-[var(--ve-bg-muted)]"
              >
                {t.advancedJson}
              </Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="nocode" className="mt-2.5 space-y-2.5">
              <FormField
                label={adapterType === "langflow" ? "Langflow Base URL" : "Endpoint URL"}
                htmlFor="tgt-url"
                required
              >
                <Input
                  id="tgt-url"
                  mono
                  value={endpointUrl}
                  onChange={(e) => setEndpointUrl(e.target.value)}
                  required
                />
              </FormField>
              {adapterType === "langflow" && (
                <FormField label="Flow ID" htmlFor="tgt-flow" required>
                  <Input
                    id="tgt-flow"
                    mono
                    value={flowId}
                    onChange={(e) => setFlowId(e.target.value)}
                    required
                  />
                </FormField>
              )}
            </Tabs.Content>
            <Tabs.Content value="json" className="mt-2.5">
              <Textarea
                rows={6}
                mono
                value={rawJson}
                onChange={(e) => setRawJson(e.target.value)}
              />
            </Tabs.Content>
          </Tabs.Root>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={createTargetMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={editTargetOpen} onOpenChange={setEditTargetOpen} title={t.targetEditModalTitle}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateTargetMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label={t.targetName} htmlFor="edit-tgt-name" required>
            <Input
              id="edit-tgt-name"
              name="edit_target_name"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              required
            />
          </FormField>
          <FormField label={t.targetDescriptionLabel} htmlFor="edit-tgt-desc">
            <Textarea
              id="edit-tgt-desc"
              rows={2}
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
            />
          </FormField>
          <FormField label={t.environment} htmlFor="edit-tgt-env">
            <Select
              id="edit-tgt-env"
              className="w-full"
              value={editEnv}
              onChange={(e) => setEditEnv(e.target.value as "test" | "staging" | "production")}
            >
              <option value="test">test</option>
              <option value="staging">staging</option>
              <option value="production">production</option>
            </Select>
          </FormField>
          {editEnv === "production" && (
            <Checkbox
              label={t.targetAllowProdLabel}
              description={t.targetAllowProdDesc}
              checked={editAllowProd}
              onChange={(e) => setEditAllowProd(e.target.checked)}
            />
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setEditTargetOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={updateTargetMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={newVersionOpen}
        onOpenChange={setNewVersionOpen}
        title={t.targetNewVersionModalTitle}
        description={t.targetNewVersionModalDesc}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createVersionMutation.mutate();
          }}
          className="space-y-3"
        >
          <Tabs.Root value={verMode} onValueChange={(v) => setVerMode(v as "nocode" | "json")}>
            <Tabs.List className="flex gap-1 border-b border-[var(--ve-border-default)] pb-1.5">
              <Tabs.Trigger
                value="nocode"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-[var(--ve-bg-muted)]"
              >
                {t.noCodeForm}
              </Tabs.Trigger>
              <Tabs.Trigger
                value="json"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-[var(--ve-bg-muted)]"
              >
                {t.advancedJson}
              </Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="nocode" className="mt-2.5 space-y-2.5">
              <FormField
                label={
                  selectedTarget?.adapter_type === "langflow"
                    ? "Langflow Base URL"
                    : "Endpoint URL"
                }
                htmlFor="ver-tgt-url"
                required
              >
                <Input
                  id="ver-tgt-url"
                  name="version_endpoint_url"
                  mono
                  value={verUrl}
                  onChange={(e) => setVerUrl(e.target.value)}
                  required
                />
              </FormField>
              {selectedTarget?.adapter_type === "langflow" && (
                <FormField label="Flow ID" htmlFor="ver-tgt-flow" required>
                  <Input
                    id="ver-tgt-flow"
                    mono
                    value={verFlowId}
                    onChange={(e) => setVerFlowId(e.target.value)}
                    required
                  />
                </FormField>
              )}
            </Tabs.Content>
            <Tabs.Content value="json" className="mt-2.5">
              <Textarea
                rows={6}
                mono
                value={verJson}
                onChange={(e) => setVerJson(e.target.value)}
              />
            </Tabs.Content>
          </Tabs.Root>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setNewVersionOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={createVersionMutation.isPending}>
              {t.createVersion}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <TraceConfigModal
        open={traceConfigOpen}
        onOpenChange={setTraceConfigOpen}
        projectId={activeProjectId}
        locale={locale}
        onSaved={() => {
          void queryClient.invalidateQueries({ queryKey: ["trace-connectors", activeProjectId] });
        }}
      />
    </div>
  );
}
