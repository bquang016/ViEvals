import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { HeartPulse, Link2, MoreHorizontal, Plus, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { DataTable, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  DropdownMenu,
  FormField,
  Input,
  ModalDialog,
  PasswordInput,
  SearchableCombobox,
  Select,
  SemanticBadge,
  useToast,
} from "./ui";

type ProviderRow = components["schemas"]["ProviderProfileResponse"];
type ProviderType = components["schemas"]["ProviderProfileCreateRequest"]["provider_type"];
const colHelper = createColumnHelper<ProviderRow>();

export function ProvidersView() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId } = useAppStore();
  const { pushToast } = useToast();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [disableConfirmOpen, setDisableConfirmOpen] = useState(false);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [autoLinkProject, setAutoLinkProject] = useState(true);
  const [feeModalOpen, setFeeModalOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const formatProviderActionError = (
    status: string,
    errorCode?: string | null,
    errorMessage?: string | null,
  ): string => {
    if (status === "policy_blocked") {
      if (errorCode === "LIVE_JUDGE_OPT_IN_REQUIRED") {
        return `${errorCode}: ${t.providerPolicyOptInRequired}`;
      }
      if (errorCode === "PROVIDER_ORIGIN_NOT_ALLOWED") {
        return `${errorCode}: ${t.providerPolicyOriginNotAllowed}`;
      }
      return `${errorCode ?? "PROVIDER_POLICY_BLOCKED"}: ${t.providerPolicySsrfBlocked}`;
    }
    if (status === "auth_failed") {
      return `${errorCode ?? "AUTH_FAILED"}: ${t.providerAuthFailed}`;
    }
    if (status === "timeout") {
      return `${errorCode ?? "TIMEOUT"}: ${t.providerTimeout}`;
    }
    if (status === "unreachable") {
      return `${errorCode ?? "UNREACHABLE"}: ${t.providerUnreachable}`;
    }
    if (status === "rate_limited") {
      return `${errorCode ?? "RATE_LIMITED"}: ${t.providerRateLimited}`;
    }
    if (status === "unsupported" || status === "empty" || status === "malformed_response") {
      return `${errorCode ?? status.toUpperCase()}: ${t.providerUnsupportedOrEmpty}`;
    }
    if (status === "stale") {
      return `${errorCode ?? "CATALOG_STALE"}: ${t.providerCatalogStaleHint}`;
    }
    return `${errorCode ?? status}: ${errorMessage ?? ""}`.trim();
  };

  const [editName, setEditName] = useState("");
  const [editBaseUrl, setEditBaseUrl] = useState("");
  const [editDataCls, setEditDataCls] = useState<
    "local_only" | "internal_approved" | "external_restricted"
  >("local_only");
  const [editSecretSource, setEditSecretSource] = useState<
    "unchanged" | "none" | "encrypted_db" | "env_ref"
  >("unchanged");
  const [editApiKey, setEditApiKey] = useState("");
  const [editEnvVar, setEditEnvVar] = useState("");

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

  const projectAllowlistQuery = useQuery({
    queryKey: ["project-allowlist", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/provider-allowlist",
        { params: { path: { project_id: activeProjectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const linkToProjectMutation = useMutation({
    mutationFn: async ({
      providerProfileId,
      modelId,
    }: {
      providerProfileId: string;
      modelId?: string | null;
    }) => {
      if (!activeProjectId) return;
      const { error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/provider-allowlist",
        {
          params: { path: { project_id: activeProjectId } },
          body: {
            provider_profile_id: providerProfileId,
            allowed_model_ids: modelId ? [modelId] : null,
          },
        },
      );
      if (error) throw normalizeApiError(error);
    },
    onSuccess: () => {
      pushToast({ tone: "success", title: t.providerInlineAllowlistDone });
      void queryClient.invalidateQueries({ queryKey: ["project-allowlist", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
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
      if (created.is_enabled && created.secret_source !== "none") {
        refreshModelsMutation.mutate(created.id);
      }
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
    onSuccess: (res) => {
      if (res.status === "ok") {
        setErrorMsg(null);
        const eligibleCount = (res.models ?? []).filter((m) => m.judge_eligible).length;
        pushToast({
          tone: "success",
          title: t.providerDiscoverySuccess,
          description: `${res.models?.length ?? 0} model(s) · ${eligibleCount} judge_eligible`,
        });
      } else {
        setErrorMsg(formatProviderActionError(res.status, res.error_code, res.error_message));
      }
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
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
      if (
        autoLinkProject &&
        activeProjectId &&
        !(projectAllowlistQuery.data ?? []).some((a) => a.provider_profile_id === updated.id)
      ) {
        linkToProjectMutation.mutate({
          providerProfileId: updated.id,
          modelId: updated.selected_model_id,
        });
      }
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const openEditProvider = (prov: ProviderRow) => {
    setEditName(prov.name);
    setEditBaseUrl(prov.base_url);
    setEditDataCls(
      (prov.data_classification as "local_only" | "internal_approved" | "external_restricted") ||
        "local_only",
    );
    setEditSecretSource("unchanged");
    setEditApiKey("");
    setEditEnvVar("");
    setEditOpen(true);
    setErrorMsg(null);
  };

  const updateProviderMutation = useMutation({
    mutationFn: async (body: components["schemas"]["ProviderProfileUpdateRequest"]) => {
      if (!selectedProviderId) return null;
      setErrorMsg(null);
      const { data, error } = await apiClient.PATCH("/api/v1/providers/{provider_id}", {
        params: { path: { provider_id: selectedProviderId } },
        body,
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (updated) => {
      setEditOpen(false);
      setDisableConfirmOpen(false);
      setEditApiKey("");
      setEditEnvVar("");
      if (updated) {
        pushToast({ tone: "success", title: updated.name, description: "Provider updated." });
      }
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
      void queryClient.invalidateQueries({ queryKey: ["provider-models", selectedProviderId] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const rotateKeyMutation = useMutation({
    mutationFn: async (providerId: string) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/providers/{provider_id}/rotate-key", {
        params: { path: { provider_id: providerId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (updated) => {
      pushToast({
        tone: "success",
        title: "Key encryption rotated",
        description: `${updated.name} (key v${updated.key_version})`,
      });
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
    onSuccess: (res) => {
      setFeeModalOpen(false);
      if (res.status === "healthy") {
        setErrorMsg(null);
        pushToast({
          tone: "success",
          title: t.providerHealthHealthy,
          description: `${res.mode} · ${res.latency_ms}ms`,
        });
      } else {
        setErrorMsg(formatProviderActionError(res.status, res.error_code, res.error_message));
      }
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
  const isLinkedToActiveProject = Boolean(
    selectedProvider &&
      activeProjectId &&
      (projectAllowlistQuery.data ?? []).some((a) => a.provider_profile_id === selectedProvider.id),
  );

  const columns = useMemo(
    () => [
      colHelper.accessor("name", {
        header: t.providerColName,
        cell: (info) => (
          <div>
            <div className="font-medium">{info.getValue()}</div>
            {info.row.original.masked_key_preview && (
              <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                {info.row.original.masked_key_preview}
              </div>
            )}
          </div>
        ),
      }),
      colHelper.accessor("provider_type", {
        header: t.providerColType,
        cell: (info) => <span className="font-mono">{info.getValue()}</span>,
      }),
      colHelper.accessor("selected_model_id", {
        header: t.providerColModel,
        cell: (info) => (
          <div className="font-mono text-[11px]">
            {info.getValue() ?? "—"}
            {info.getValue() && (
              <div className="mt-0.5">
                <SemanticBadge
                  tone={
                    info.row.original.selected_model_verification === "inference_verified"
                      ? "pass"
                      : info.row.original.selected_model_verification === "discovered"
                        ? "running"
                        : "blocked"
                  }
                >
                  {info.row.original.selected_model_verification}
                </SemanticBadge>
              </div>
            )}
          </div>
        ),
      }),
      colHelper.accessor("last_health_status", {
        header: t.providerColHealth,
        cell: (info) => (
          <SemanticBadge
            variant="dot"
            tone={
              info.getValue() === "healthy"
                ? "pass"
                : info.getValue() === "not_checked"
                  ? "not_evaluated"
                  : "fail"
            }
          >
            {info.getValue()}
          </SemanticBadge>
        ),
      }),
    ],
    [t],
  );

  const modelOptions = useMemo(
    () =>
      (catalogQuery.data?.models ?? []).map((m) => ({
        value: m.model_id,
        label: m.display_name,
        sublabel: m.model_id,
        disabled: !m.judge_eligible || Boolean(catalogQuery.data?.is_stale),
      })),
    [catalogQuery.data],
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.navProviders}
        subtitle={t.judgeDefaultOffNote}
        actions={
          <Button size="sm" data-testid="open-create-provider" onClick={() => setCreateOpen(true)}>
            <Plus className="h-3.5 w-3.5" />
            {t.createProvider}
          </Button>
        }
      />

      <ErrorBanner message={errorMsg} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <DataTable
            data={providersQuery.data ?? []}
            columns={columns}
            loading={providersQuery.isLoading}
            selectedRowId={selectedProviderId}
            getRowId={(r) => r.id}
            onRowClick={(r) => {
              setErrorMsg(null);
              setSelectedProviderId(r.id);
            }}
          />
        </div>

        <Card className="space-y-4 p-4 lg:col-span-6">
          {!selectedProvider ? (
            <p className="text-xs text-[var(--ve-text-muted)]">{t.providerSelectPrompt}</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-sm font-semibold">{selectedProvider.name}</h2>
                    {!selectedProvider.is_enabled && (
                      <SemanticBadge tone="blocked">{t.providerDisabledBadge}</SemanticBadge>
                    )}
                    <SemanticBadge tone="neutral" variant="outline">
                      {selectedProvider.data_classification}
                    </SemanticBadge>
                  </div>
                  <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                    {selectedProvider.provider_type} · {selectedProvider.base_url}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="refresh-models-btn"
                    disabled={!selectedProvider.is_enabled}
                    onClick={() => refreshModelsMutation.mutate(selectedProvider.id)}
                    loading={refreshModelsMutation.isPending}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {t.refreshModels}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!selectedProvider.is_enabled}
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
                  <DropdownMenu
                    triggerLabel={`More actions for ${selectedProvider.name}`}
                    trigger={<MoreHorizontal className="h-4 w-4 text-[var(--ve-text-secondary)]" aria-hidden="true" />}
                    items={[
                      {
                        id: "edit-provider",
                        label: t.providerEditProfileAction,
                        onSelect: () => openEditProvider(selectedProvider),
                      },
                      {
                        id: "rotate-key",
                        label: t.providerRotateKeyAction,
                        disabled: selectedProvider.secret_source !== "encrypted_db",
                        onSelect: () => rotateKeyMutation.mutate(selectedProvider.id),
                      },
                      {
                        id: "refresh",
                        label: t.refreshModels,
                        disabled: !selectedProvider.is_enabled,
                        onSelect: () => refreshModelsMutation.mutate(selectedProvider.id),
                      },
                      {
                        id: "health",
                        label: `${t.healthCheck} (Model List)`,
                        disabled: !selectedProvider.is_enabled,
                        onSelect: () =>
                          healthCheckMutation.mutate({
                            providerId: selectedProvider.id,
                            mode: "model_list",
                            feeAck: false,
                          }),
                      },
                      {
                        id: "probe",
                        label: t.providerMinimalProbeAction,
                        disabled: !selectedProvider.is_enabled,
                        onSelect: () => setFeeModalOpen(true),
                      },
                      {
                        id: "toggle-enable",
                        label: selectedProvider.is_enabled
                          ? t.providerDisableAction
                          : t.providerEnableAction,
                        danger: selectedProvider.is_enabled,
                        onSelect: () => {
                          if (selectedProvider.is_enabled) {
                            setDisableConfirmOpen(true);
                          } else {
                            updateProviderMutation.mutate({ is_enabled: true });
                          }
                        },
                      },
                    ]}
                  />
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium">
                    {t.providerCatalogTitle}{" "}
                    {catalogQuery.data?.provenance && (
                      <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                        ({t.mockCatalogNote}: {catalogQuery.data.provenance})
                      </span>
                    )}
                  </span>
                  {catalogQuery.data?.is_stale && (
                    <SemanticBadge tone="blocked">{t.providerCatalogStaleBadge}</SemanticBadge>
                  )}
                </div>
                {catalogQuery.data?.is_stale && (
                  <p className="text-[11px] text-[var(--ve-text-muted)]">
                    {t.providerCatalogStaleHint}
                  </p>
                )}

                <SearchableCombobox
                  ariaLabel="Provider discovered models"
                  options={modelOptions}
                  value={selectedProvider.selected_model_id ?? null}
                  placeholder={t.searchModelPlaceholder}
                  emptyMessage={t.noModelsDiscovered}
                  selectActionLabel={t.selectModelButton}
                  onSelect={(modelId) =>
                    selectModelMutation.mutate({
                      providerId: selectedProvider.id,
                      modelId,
                    })
                  }
                />

                {activeProjectId && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-2 text-xs">
                    <Checkbox
                      checked={autoLinkProject}
                      onChange={(e) => setAutoLinkProject(e.target.checked)}
                      label={t.providerAutoAllowlistLabel}
                    />
                    {isLinkedToActiveProject ? (
                      <SemanticBadge tone="pass" variant="soft">
                        {t.providerInlineAllowlistLinked}
                      </SemanticBadge>
                    ) : (
                      <Button
                        size="sm"
                        variant="secondary"
                        data-testid="inline-allowlist-btn"
                        disabled={!selectedProvider.is_enabled}
                        loading={linkToProjectMutation.isPending}
                        onClick={() =>
                          linkToProjectMutation.mutate({
                            providerProfileId: selectedProvider.id,
                            modelId: selectedProvider.selected_model_id,
                          })
                        }
                      >
                        <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                        {t.providerInlineAllowlistBtn}
                      </Button>
                    )}
                  </div>
                )}
              </div>

              <div className="border-t border-[var(--ve-border-subtle)] pt-3">
                <p className="mb-2 text-xs font-medium">{t.providerHealthHistoryTitle}</p>
                {(healthHistoryQuery.data ?? []).length === 0 ? (
                  <p className="text-xs text-[var(--ve-text-muted)]">{t.providerNotCheckedYet}</p>
                ) : (
                  <div className="space-y-1.5">
                    {(healthHistoryQuery.data ?? []).slice(0, 4).map((h) => (
                      <div
                        key={h.id}
                        className="flex items-center justify-between rounded border border-[var(--ve-border-subtle)] px-2.5 py-1.5 text-[11px]"
                      >
                        <span className="font-mono">
                          {h.mode} · {h.verification_level} · {h.latency_ms}ms ({h.provenance})
                          {h.error_code ? ` · ${h.error_code}` : ""}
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

      <ModalDialog open={createOpen} onOpenChange={setCreateOpen} title={t.createProvider}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label="Profile Name" htmlFor="prov-name" required>
            <Input
              id="prov-name"
              name="provider_name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.providerType} htmlFor="prov-type">
              <Select
                id="prov-type"
                name="provider_type"
                className="w-full"
                value={providerType}
                onChange={(e) => setProviderType(e.target.value as ProviderType)}
              >
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="gemini">Google Gemini</option>
                <option value="deepseek">DeepSeek</option>
                <option value="openai_compatible">OpenAI-Compatible</option>
              </Select>
            </FormField>
            <FormField label={t.secretSource} htmlFor="prov-src">
              <Select
                id="prov-src"
                className="w-full"
                value={secretSource}
                onChange={(e) =>
                  setSecretSource(e.target.value as "none" | "encrypted_db" | "env_ref")
                }
              >
                <option value="none">No Key (Local / Judge OFF)</option>
                <option value="encrypted_db">Encrypted DB (AES-256-GCM)</option>
                <option value="env_ref">Env Ref (Allowlist)</option>
              </Select>
            </FormField>
          </div>
          <FormField label={t.baseUrl} htmlFor="prov-url">
            <Input
              id="prov-url"
              mono
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="Optional override (required for openai_compatible)"
            />
          </FormField>
          {secretSource === "encrypted_db" && (
            <FormField label={t.apiKeyLabel} htmlFor="prov-key" required>
              <PasswordInput
                id="prov-key"
                autoComplete="off"
                mono
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                required
              />
            </FormField>
          )}
          {secretSource === "env_ref" && (
            <FormField label={t.envVarLabel} htmlFor="prov-env" required>
              <Input
                id="prov-env"
                mono
                value={envVarName}
                onChange={(e) => setEnvVarName(e.target.value)}
                required
              />
            </FormField>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={createMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        title="Edit Provider Profile"
        description="Changing endpoint or credentials invalidates the cached model catalog."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const payload: components["schemas"]["ProviderProfileUpdateRequest"] = {
              name: editName,
              base_url: editBaseUrl,
              data_classification: editDataCls,
            };
            if (editSecretSource !== "unchanged") {
              payload.secret_source = editSecretSource;
              if (editSecretSource === "encrypted_db") {
                payload.plaintext_api_key = editApiKey;
              } else if (editSecretSource === "env_ref") {
                payload.env_var_name = editEnvVar;
              }
            }
            updateProviderMutation.mutate(payload);
          }}
          className="space-y-3"
        >
          <FormField label="Profile Name" htmlFor="edit-prov-name" required>
            <Input
              id="edit-prov-name"
              name="edit_provider_name"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              required
            />
          </FormField>
          <FormField label={t.baseUrl} htmlFor="edit-prov-url">
            <Input
              id="edit-prov-url"
              mono
              value={editBaseUrl}
              onChange={(e) => setEditBaseUrl(e.target.value)}
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.dataClassification} htmlFor="edit-prov-cls">
              <Select
                id="edit-prov-cls"
                className="w-full"
                value={editDataCls}
                onChange={(e) =>
                  setEditDataCls(
                    e.target.value as "local_only" | "internal_approved" | "external_restricted",
                  )
                }
              >
                <option value="local_only">local_only</option>
                <option value="internal_approved">internal_approved</option>
                <option value="external_restricted">external_restricted</option>
              </Select>
            </FormField>
            <FormField label="Credentials" htmlFor="edit-prov-src">
              <Select
                id="edit-prov-src"
                className="w-full"
                value={editSecretSource}
                onChange={(e) =>
                  setEditSecretSource(
                    e.target.value as "unchanged" | "none" | "encrypted_db" | "env_ref",
                  )
                }
              >
                <option value="unchanged">Keep existing</option>
                <option value="none">Remove key (none)</option>
                <option value="encrypted_db">Replace Encrypted DB key</option>
                <option value="env_ref">Switch to Env Ref</option>
              </Select>
            </FormField>
          </div>
          {editSecretSource === "encrypted_db" && (
            <FormField label={t.apiKeyLabel} htmlFor="edit-prov-key" required>
              <PasswordInput
                id="edit-prov-key"
                autoComplete="off"
                mono
                value={editApiKey}
                onChange={(e) => setEditApiKey(e.target.value)}
                required
              />
            </FormField>
          )}
          {editSecretSource === "env_ref" && (
            <FormField label={t.envVarLabel} htmlFor="edit-prov-env" required>
              <Input
                id="edit-prov-env"
                mono
                value={editEnvVar}
                onChange={(e) => setEditEnvVar(e.target.value)}
                required
              />
            </FormField>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setEditOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={updateProviderMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={disableConfirmOpen}
        onOpenChange={setDisableConfirmOpen}
        title="Disable Provider Profile"
        description={
          selectedProvider
            ? `Disable "${selectedProvider.name}"? Its cached model catalog will be invalidated and health checks will be blocked until re-enabled.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" size="sm" onClick={() => setDisableConfirmOpen(false)}>
            {t.cancel}
          </Button>
          <Button
            variant="danger"
            size="sm"
            loading={updateProviderMutation.isPending}
            onClick={() => updateProviderMutation.mutate({ is_enabled: false })}
          >
            Disable Provider
          </Button>
        </div>
      </ModalDialog>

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
