import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { GitCommitHorizontal, Pencil, Plus, Wifi } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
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
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [connResult, setConnResult] = useState<string | null>(null);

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
        pushToast({ tone: "success", title: updated.name, description: "Target updated." });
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
        title: `Created immutable v${createdVer.version_number}`,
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
      setConnResult(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/targets/{target_id}/versions/{version_id}/test-connection",
        { params: { path: { target_id: targetId, version_id: versionId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setConnResult(
        `${res.status.toUpperCase()} (${res.latency_ms}ms · ${res.provenance})${res.error_message ? ` — ${res.error_message}` : ""}`,
      );
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setConnResult(`ERROR: ${norm.code} — ${norm.message}`);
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
        header: "Ver",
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
          <Button size="sm" data-testid="open-create-target" onClick={() => setCreateOpen(true)}>
            <Plus className="h-3.5 w-3.5" />
            {t.createTarget}
          </Button>
        }
      />

      <ErrorBanner message={errorMsg} />
      {connResult && (
        <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 font-mono text-xs">
          {connResult}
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
                  <Pencil className="h-3 w-3" />
                  Edit
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="open-new-target-version"
                  onClick={openNewVersionModal}
                >
                  <Plus className="h-3 w-3" />
                  New Version
                </Button>
              </div>
            )}
          </div>
          {!selectedTargetId ? (
            <p className="text-xs text-[var(--ve-text-muted)]">
              Select a target to inspect immutable versions.
            </p>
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
                      onClick={() =>
                        testConnMutation.mutate({ targetId: selectedTargetId, versionId: v.id })
                      }
                    >
                      <Wifi className="h-3 w-3" />
                      {t.testConnection}
                    </Button>
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-[var(--ve-text-muted)]">
                    sha256: {v.config_hash.slice(0, 16)}…
                  </p>
                </div>
              ))}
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

      <ModalDialog open={editTargetOpen} onOpenChange={setEditTargetOpen} title="Edit Target">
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
          <FormField label="Description" htmlFor="edit-tgt-desc">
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
              label="Allow explicit production run permission"
              description="Disabled by default; Phase 2 does not execute production runs."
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
        title="New Immutable Target Version"
        description="Creates an append-only TargetVersion snapshot with a new SHA-256 config hash."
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
              Create Version
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
