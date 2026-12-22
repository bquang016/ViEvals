import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitCommitHorizontal, Plus, Wifi } from "lucide-react";
import { useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { Button, Card, ErrorBanner, ModalDialog, SemanticBadge } from "./ui";

export function TargetsView() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId } = useAppStore();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [connResult, setConnResult] = useState<string | null>(null);

  // Target form (No-code + JSON shared)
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

  if (!activeProjectId) {
    return (
      <Card className="p-6 text-center text-xs text-slate-500">
        {t.selectProject}
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">{t.navTargets}</h1>
        <Button size="sm" data-testid="open-create-target" onClick={() => setCreateOpen(true)}>
          <Plus className="h-3.5 w-3.5" />
          {t.createTarget}
        </Button>
      </div>

      <ErrorBanner message={errorMsg} />
      {connResult && (
        <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-900">
          {connResult}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="overflow-hidden lg:col-span-7">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-900/80">
              <tr className="h-9">
                <th className="px-3 font-medium">{t.targetName}</th>
                <th className="px-3 font-medium">{t.targetType}</th>
                <th className="px-3 font-medium">{t.adapterType}</th>
                <th className="px-3 font-medium">{t.environment}</th>
                <th className="px-3 font-medium">Ver</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {(targetsQuery.data ?? []).map((tgt) => (
                <tr
                  key={tgt.id}
                  onClick={() => setSelectedTargetId(tgt.id)}
                  className={`h-10 cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40 ${
                    selectedTargetId === tgt.id ? "bg-blue-50/60 dark:bg-blue-950/30" : ""
                  }`}
                >
                  <td className="px-3 font-medium">{tgt.name}</td>
                  <td className="px-3">{tgt.target_type}</td>
                  <td className="px-3 font-mono">{tgt.adapter_type}</td>
                  <td className="px-3">
                    <SemanticBadge tone={tgt.environment === "production" ? "blocked" : "neutral"}>
                      {tgt.environment}
                    </SemanticBadge>
                  </td>
                  <td className="px-3 font-mono tabular-nums">v{tgt.latest_version_number}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card className="p-4 lg:col-span-5">
          <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-2 text-xs font-semibold dark:border-slate-800">
            <GitCommitHorizontal className="h-4 w-4 text-slate-400" />
            <span>{t.versionsTitle}</span>
          </div>
          {!selectedTargetId ? (
            <p className="text-xs text-slate-500">Select a target to inspect immutable versions.</p>
          ) : (
            <div className="space-y-2.5">
              {(versionsQuery.data ?? []).map((v) => (
                <div
                  key={v.id}
                  className="rounded-md border border-slate-200 p-2.5 text-xs dark:border-slate-800"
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
                  <p className="mt-1 font-mono text-[10px] text-slate-500">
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
          className="space-y-3 text-xs"
        >
          <label className="block">
            <span className="font-medium">{t.targetName}</span>
            <input
              name="target_name"
              value={targetName}
              onChange={(e) => setTargetName(e.target.value)}
              required
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label className="block">
              <span className="font-medium">{t.targetType}</span>
              <select
                value={targetType}
                onChange={(e) =>
                  setTargetType(e.target.value as "chatbot" | "agent" | "rag" | "workflow")
                }
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="chatbot">chatbot</option>
                <option value="agent">agent</option>
                <option value="rag">rag</option>
                <option value="workflow">workflow</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium">{t.adapterType}</span>
              <select
                value={adapterType}
                onChange={(e) => setAdapterType(e.target.value as "rest" | "langflow")}
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="rest">rest</option>
                <option value="langflow">langflow</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium">{t.environment}</span>
              <select
                value={env}
                onChange={(e) => setEnv(e.target.value as "test" | "staging" | "production")}
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="test">test</option>
                <option value="staging">staging</option>
                <option value="production">production</option>
              </select>
            </label>
          </div>

          <Tabs.Root value={jsonMode} onValueChange={(v) => setJsonMode(v as "nocode" | "json")}>
            <Tabs.List className="flex gap-1 border-b border-slate-200 pb-1.5 dark:border-slate-800">
              <Tabs.Trigger
                value="nocode"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-slate-100 dark:data-[state=active]:bg-slate-800"
              >
                {t.noCodeForm}
              </Tabs.Trigger>
              <Tabs.Trigger
                value="json"
                className="rounded px-2.5 py-1 text-xs font-medium data-[state=active]:bg-slate-100 dark:data-[state=active]:bg-slate-800"
              >
                {t.advancedJson}
              </Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="nocode" className="mt-2.5 space-y-2.5">
              <label className="block">
                <span className="font-medium">
                  {adapterType === "langflow" ? "Langflow Base URL" : "Endpoint URL"}
                </span>
                <input
                  value={endpointUrl}
                  onChange={(e) => setEndpointUrl(e.target.value)}
                  required
                  className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                />
              </label>
              {adapterType === "langflow" && (
                <label className="block">
                  <span className="font-medium">Flow ID</span>
                  <input
                    value={flowId}
                    onChange={(e) => setFlowId(e.target.value)}
                    required
                    className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>
              )}
            </Tabs.Content>
            <Tabs.Content value="json" className="mt-2.5">
              <textarea
                rows={6}
                value={rawJson}
                onChange={(e) => setRawJson(e.target.value)}
                className="w-full rounded-md border border-slate-200 bg-slate-50 p-2 font-mono text-[11px] dark:border-slate-700 dark:bg-slate-950"
              />
            </Tabs.Content>
          </Tabs.Root>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" disabled={createTargetMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
