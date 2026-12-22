import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { GitCommitHorizontal, Plus, Wifi } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { DataTable, EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  FormField,
  Input,
  ModalDialog,
  Select,
  SemanticBadge,
  Textarea,
} from "./ui";

type TargetRow = components["schemas"]["TargetResponse"];
const colHelper = createColumnHelper<TargetRow>();

export function TargetsView() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId } = useAppStore();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [connResult, setConnResult] = useState<string | null>(null);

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
          <div className="mb-3 flex items-center gap-2 border-b border-[var(--ve-border-subtle)] pb-2 text-xs font-semibold">
            <GitCommitHorizontal className="h-4 w-4 text-[var(--ve-text-muted)]" />
            <span>{t.versionsTitle}</span>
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
    </div>
  );
}
