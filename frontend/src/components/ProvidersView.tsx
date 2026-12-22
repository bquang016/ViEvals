import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HeartPulse, Plus, RefreshCw, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { Button, Card, ErrorBanner, ModalDialog, SemanticBadge } from "./ui";

type ProviderType = components["schemas"]["ProviderProfileCreateRequest"]["provider_type"];

export function ProvidersView() {
  const queryClient = useQueryClient();
  const { locale } = useAppStore();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [feeModalOpen, setFeeModalOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create provider state (API key stays in React state only, never localStorage)
  const [name, setName] = useState("");
  const [providerType, setProviderType] = useState<ProviderType>("deepseek");
  const [baseUrl, setBaseUrl] = useState("");
  const [secretSource, setSecretSource] = useState<"none" | "encrypted_db" | "env_ref">("none");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [envVarName, setEnvVarName] = useState("");

  const providersQuery = useQuery({
    queryKey: ["providers"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/providers");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const catalogQuery = useQuery({
    queryKey: ["provider-models", selectedProviderId],
    enabled: Boolean(selectedProviderId),
    queryFn: async () => {
      if (!selectedProviderId) return null;
      const { data, error } = await apiClient.GET("/api/v1/providers/{provider_id}/models", {
        params: { path: { provider_id: selectedProviderId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const healthHistoryQuery = useQuery({
    queryKey: ["provider-health", selectedProviderId],
    enabled: Boolean(selectedProviderId),
    queryFn: async () => {
      if (!selectedProviderId) return [];
      const { data, error } = await apiClient.GET(
        "/api/v1/providers/{provider_id}/health-checks",
        { params: { path: { provider_id: selectedProviderId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/providers", {
        body: {
          name,
          provider_type: providerType,
          base_url: baseUrl,
          secret_source: secretSource,
          plaintext_api_key: secretSource === "encrypted_db" ? apiKeyInput : null,
          env_var_name: secretSource === "env_ref" ? envVarName : null,
          data_classification: "local_only",
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateOpen(false);
      setName("");
      setBaseUrl("");
      setApiKeyInput("");
      setEnvVarName("");
      setSelectedProviderId(created.id);
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const refreshModelsMutation = useMutation({
    mutationFn: async (providerId: string) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/providers/{provider_id}/models/refresh",
        { params: { path: { provider_id: providerId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["provider-models", selectedProviderId] });
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const selectModelMutation = useMutation({
    mutationFn: async ({ providerId, modelId }: { providerId: string; modelId: string }) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/providers/{provider_id}/select-model",
        {
          params: { path: { provider_id: providerId } },
          body: { model_id: modelId },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const healthCheckMutation = useMutation({
    mutationFn: async ({
      providerId,
      mode,
      feeAck,
    }: {
      providerId: string;
      mode: "model_list" | "minimal_probe";
      feeAck: boolean;
    }) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/providers/{provider_id}/health-check",
        {
          params: { path: { provider_id: providerId } },
          body: { mode, fee_warning_acknowledged: feeAck },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      setFeeModalOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
      void queryClient.invalidateQueries({ queryKey: ["provider-health", selectedProviderId] });
      void queryClient.invalidateQueries({ queryKey: ["provider-models", selectedProviderId] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const selectedProvider = (providersQuery.data ?? []).find((p) => p.id === selectedProviderId);

  const filteredModels = useMemo(() => {
    const all = catalogQuery.data?.models ?? [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (m) => m.model_id.toLowerCase().includes(q) || m.display_name.toLowerCase().includes(q),
    );
  }, [catalogQuery.data, searchQuery]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">{t.navProviders}</h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">{t.judgeDefaultOffNote}</p>
        </div>
        <Button size="sm" data-testid="open-create-provider" onClick={() => setCreateOpen(true)}>
          <Plus className="h-3.5 w-3.5" />
          {t.createProvider}
        </Button>
      </div>

      <ErrorBanner message={errorMsg} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Shared Provider Profiles Table */}
        <Card className="overflow-hidden lg:col-span-6">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-900/80">
              <tr className="h-9">
                <th className="px-3 font-medium">Name</th>
                <th className="px-3 font-medium">Type</th>
                <th className="px-3 font-medium">Model</th>
                <th className="px-3 font-medium">Health</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {(providersQuery.data ?? []).map((p) => (
                <tr
                  key={p.id}
                  onClick={() => setSelectedProviderId(p.id)}
                  className={`h-10 cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40 ${
                    selectedProviderId === p.id ? "bg-blue-50/60 dark:bg-blue-950/30" : ""
                  }`}
                >
                  <td className="px-3 font-medium">
                    <div>{p.name}</div>
                    {p.masked_key_preview && (
                      <div className="font-mono text-[10px] text-slate-400">
                        {p.masked_key_preview}
                      </div>
                    )}
                  </td>
                  <td className="px-3 font-mono">{p.provider_type}</td>
                  <td className="px-3 font-mono text-[11px]">
                    {p.selected_model_id ?? "—"}
                    {p.selected_model_id && (
                      <div className="mt-0.5">
                        <SemanticBadge
                          tone={
                            p.selected_model_verification === "inference_verified"
                              ? "pass"
                              : p.selected_model_verification === "discovered"
                                ? "running"
                                : "blocked"
                          }
                        >
                          {p.selected_model_verification}
                        </SemanticBadge>
                      </div>
                    )}
                  </td>
                  <td className="px-3">
                    <SemanticBadge
                      tone={
                        p.last_health_status === "healthy"
                          ? "pass"
                          : p.last_health_status === "not_checked"
                            ? "not_evaluated"
                            : "fail"
                      }
                    >
                      {p.last_health_status}
                    </SemanticBadge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        {/* Searchable Dynamic Model Selector & Health Check Panel (P2.12) */}
        <Card className="space-y-4 p-4 lg:col-span-6">
          {!selectedProvider ? (
            <p className="text-xs text-slate-500">
              Select a provider profile to refresh discovered models or run health checks.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
                <div>
                  <h2 className="text-sm font-semibold">{selectedProvider.name}</h2>
                  <p className="font-mono text-[11px] text-slate-500">
                    {selectedProvider.provider_type} · {selectedProvider.base_url}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="refresh-models-btn"
                    onClick={() => refreshModelsMutation.mutate(selectedProvider.id)}
                    disabled={refreshModelsMutation.isPending}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {t.refreshModels}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      healthCheckMutation.mutate({
                        providerId: selectedProvider.id,
                        mode: "model_list",
                        feeAck: false,
                      })
                    }
                  >
                    <HeartPulse className="h-3.5 w-3.5" />
                    {t.healthCheck}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setFeeModalOpen(true)}>
                    Probe
                  </Button>
                </div>
              </div>

              {/* Searchable Dynamic Model Selector (NO manual free-text ID entry) */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium">
                    Dynamic Model Catalog{" "}
                    {catalogQuery.data?.provenance && (
                      <span className="font-mono text-[10px] text-slate-500">
                        ({t.mockCatalogNote}: {catalogQuery.data.provenance})
                      </span>
                    )}
                  </span>
                  {catalogQuery.data?.is_stale && (
                    <SemanticBadge tone="blocked">Stale — Refresh Required</SemanticBadge>
                  )}
                </div>

                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                  <input
                    type="search"
                    placeholder={t.searchModelPlaceholder}
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 bg-white pr-3 pl-8 text-xs dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>

                {filteredModels.length === 0 ? (
                  <p className="rounded-md border border-dashed border-slate-200 p-3 text-xs text-slate-500 dark:border-slate-800">
                    {t.noModelsDiscovered}
                  </p>
                ) : (
                  <div className="max-h-48 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                    {filteredModels.map((m) => (
                      <div
                        key={m.model_id}
                        className="flex items-center justify-between px-2.5 py-2 text-xs"
                      >
                        <div>
                          <div className="font-medium">{m.display_name}</div>
                          <div className="font-mono text-[10px] text-slate-500">{m.model_id}</div>
                        </div>
                        <Button
                          size="sm"
                          variant={
                            selectedProvider.selected_model_id === m.model_id
                              ? "primary"
                              : "secondary"
                          }
                          disabled={!m.judge_eligible || Boolean(catalogQuery.data?.is_stale)}
                          onClick={() =>
                            selectModelMutation.mutate({
                              providerId: selectedProvider.id,
                              modelId: m.model_id,
                            })
                          }
                        >
                          {selectedProvider.selected_model_id === m.model_id
                            ? "Selected"
                            : t.selectModelButton}
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Health Check History */}
              <div className="border-t border-slate-100 pt-3 dark:border-slate-800">
                <p className="mb-2 text-xs font-medium">Health Check History</p>
                {(healthHistoryQuery.data ?? []).length === 0 ? (
                  <p className="text-xs text-slate-500">Not checked yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {(healthHistoryQuery.data ?? []).slice(0, 4).map((h) => (
                      <div
                        key={h.id}
                        className="flex items-center justify-between rounded border border-slate-100 px-2.5 py-1.5 text-[11px] dark:border-slate-800"
                      >
                        <span className="font-mono">
                          {h.mode} · {h.verification_level} · {h.latency_ms}ms ({h.provenance})
                        </span>
                        <SemanticBadge tone={h.status === "healthy" ? "pass" : "fail"}>
                          {h.status}
                        </SemanticBadge>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </Card>
      </div>

      {/* Create Provider Dialog */}
      <ModalDialog open={createOpen} onOpenChange={setCreateOpen} title={t.createProvider}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          <label className="block">
            <span className="font-medium">Profile Name</span>
            <input
              name="provider_name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="font-medium">{t.providerType}</span>
              <select
                name="provider_type"
                value={providerType}
                onChange={(e) => setProviderType(e.target.value as ProviderType)}
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="gemini">Google Gemini</option>
                <option value="deepseek">DeepSeek</option>
                <option value="openai_compatible">OpenAI-Compatible</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium">{t.secretSource}</span>
              <select
                value={secretSource}
                onChange={(e) =>
                  setSecretSource(e.target.value as "none" | "encrypted_db" | "env_ref")
                }
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="none">No Key (Local / Judge OFF)</option>
                <option value="encrypted_db">Encrypted DB (AES-256-GCM)</option>
                <option value="env_ref">Env Ref (Allowlist)</option>
              </select>
            </label>
          </div>
          <label className="block">
            <span className="font-medium">{t.baseUrl}</span>
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="Optional override (required for openai_compatible)"
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          {secretSource === "encrypted_db" && (
            <label className="block">
              <span className="font-medium">{t.apiKeyLabel}</span>
              <input
                type="password"
                autoComplete="off"
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                required
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
          )}
          {secretSource === "env_ref" && (
            <label className="block">
              <span className="font-medium">{t.envVarLabel}</span>
              <input
                value={envVarName}
                onChange={(e) => setEnvVarName(e.target.value)}
                required
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" disabled={createMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Fee Warning Modal for minimal_probe */}
      <ModalDialog
        open={feeModalOpen}
        onOpenChange={setFeeModalOpen}
        title={t.feeWarningTitle}
        description={t.feeWarningBody}
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" size="sm" onClick={() => setFeeModalOpen(false)}>
            {t.cancel}
          </Button>
          <Button
            size="sm"
            onClick={() =>
              selectedProvider &&
              healthCheckMutation.mutate({
                providerId: selectedProvider.id,
                mode: "minimal_probe",
                feeAck: true,
              })
            }
          >
            {t.confirmAck}
          </Button>
        </div>
      </ModalDialog>
    </div>
  );
}
