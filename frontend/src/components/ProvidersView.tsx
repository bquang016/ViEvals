import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { HeartPulse, Link2, MoreHorizontal, Pencil, Plus, RefreshCw } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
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
  const [lastDiscoveryBanner, setLastDiscoveryBanner] = useState<{
    providerId: string;
    providerName: string;
    totalModels: number;
    eligibleModels: number;
    syncedAt: string;
  } | null>(null);

  const formatDataClassification = (cls: string): string => {
    if (cls === "local_only") return t.providerDataClsLocal;
    if (cls === "internal_approved") return t.providerDataClsInternal;
    if (cls === "external_restricted") return t.providerDataClsExternal;
    return cls;
  };

  const formatModelVerification = useCallback(
    (v: string): string => {
      if (v === "inference_verified") return t.providerModelVerifiedLabel;
      if (v === "discovered") return t.providerModelDiscoveredLabel;
      return t.providerModelUnverifiedLabel;
    },
    [t],
  );

  const formatHealthStatus = useCallback(
    (status: string): string => {
      switch (status) {
        case "healthy":
          return t.providerHealthReadyLabel;
        case "not_checked":
          return t.providerHealthNotCheckedLabel;
        case "stale":
          return t.providerHealthStaleLabel;
        case "auth_failed":
          return t.providerHealthAuthFailedLabel;
        case "unreachable":
          return t.providerHealthUnreachableLabel;
        case "timeout":
          return t.providerHealthTimeoutLabel;
        case "policy_blocked":
          return t.providerHealthPolicyBlockedLabel;
        case "rate_limited":
          return t.providerHealthRateLimitedLabel;
        default:
          return status;
      }
    },
    [t],
  );

  const formatProviderActionError = (
    status: string,
    errorCode?: string | null,
    errorMessage?: string | null,
  ): string => {
    if (status === "policy_blocked") {
      if (errorCode === "LIVE_JUDGE_OPT_IN_REQUIRED") {
        return t.providerPolicyOptInRequired;
      }
      if (errorCode === "PROVIDER_ORIGIN_NOT_ALLOWED") {
        return t.providerPolicyOriginNotAllowed;
      }
      return t.providerPolicySsrfBlocked;
    }
    if (status === "auth_failed" || errorCode === "AUTH_FAILED") {
      return t.providerAuthFailed;
    }
    if (status === "timeout" || errorCode === "TIMEOUT") {
      return t.providerTimeout;
    }
    if (status === "unreachable" || errorCode === "UNREACHABLE") {
      return t.providerUnreachable;
    }
    if (status === "rate_limited" || errorCode === "RATE_LIMITED") {
      return t.providerRateLimited;
    }
    if (status === "unsupported" || status === "empty" || status === "malformed_response") {
      return t.providerUnsupportedOrEmpty;
    }
    if (status === "stale") {
      return t.providerCatalogStaleHint;
    }
    return errorMessage || errorCode || status;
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
    onSuccess: (res, providerId) => {
      if (res.status === "ok") {
        setErrorMsg(null);
        const totalModels = res.models?.length ?? 0;
        const eligibleCount = (res.models ?? []).filter((m) => m.judge_eligible).length;
        const provObj = (providersQuery.data ?? []).find((p) => p.id === providerId);
        const syncedAt = new Date().toLocaleTimeString(locale === "vi" ? "vi-VN" : "en-US", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        setLastDiscoveryBanner({
          providerId,
          providerName: provObj?.name ?? providerId,
          totalModels,
          eligibleModels: eligibleCount,
          syncedAt,
        });
        pushToast({
          tone: "success",
          title: t.providerDiscoverySuccess,
          description:
            locale === "vi"
              ? `${provObj?.name ?? "Provider"} · ${totalModels} model (${eligibleCount} dùng được cho Judge) · ${syncedAt}`
              : `${provObj?.name ?? "Provider"} · ${totalModels} models (${eligibleCount} judge-eligible) · ${syncedAt}`,
        });
      } else {
        setErrorMsg(formatProviderActionError(res.status, res.error_code, res.error_message));
      }
      void queryClient.invalidateQueries({ queryKey: ["provider-models", selectedProviderId] });
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(formatProviderActionError("error", norm.code, norm.message));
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
        pushToast({ tone: "success", title: updated.name, description: t.providerUpdatedToast });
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
        title: t.providerKeyRotatedToast,
        description: `${updated.name} (v${updated.key_version})`,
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
      setErrorMsg(formatProviderActionError("error", norm.code, norm.message));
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
        cell: (info) => <span className="font-mono text-[11px]">{info.getValue() ?? "—"}</span>,
      }),
      colHelper.accessor("selected_model_verification", {
        header: t.providerColModelStatus,
        cell: (info) => {
          if (!info.row.original.selected_model_id) {
            return <span className="text-[11px] text-[var(--ve-text-muted)]">—</span>;
          }
          const verification = info.getValue();
          return (
            <SemanticBadge
              variant="dot"
              tone={
                verification === "inference_verified"
                  ? "pass"
                  : verification === "discovered"
                    ? "running"
                    : "blocked"
              }
            >
              {formatModelVerification(verification)}
            </SemanticBadge>
          );
        },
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
                  : info.getValue() === "stale"
                    ? "blocked"
                    : "fail"
            }
          >
            {formatHealthStatus(info.getValue())}
          </SemanticBadge>
        ),
      }),
    ],
    [t, formatModelVerification, formatHealthStatus],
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
                      {formatDataClassification(selectedProvider.data_classification)}
                    </SemanticBadge>
                  </div>
                  <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                    {selectedProvider.provider_type} · {selectedProvider.base_url}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="refresh-models-btn"
                    disabled={!selectedProvider.is_enabled}
                    onClick={() => refreshModelsMutation.mutate(selectedProvider.id)}
                    loading={refreshModelsMutation.isPending}
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    {t.refreshModels}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!selectedProvider.is_enabled}
                    loading={healthCheckMutation.isPending}
                    onClick={() =>
                      healthCheckMutation.mutate({
                        providerId: selectedProvider.id,
                        mode: "model_list",
                        feeAck: false,
                      })
                    }
                  >
                    <HeartPulse className="h-3.5 w-3.5" aria-hidden="true" />
                    {t.healthCheck}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="edit-provider-inline-btn"
                    onClick={() => openEditProvider(selectedProvider)}
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                    {t.providerEditBtn}
                  </Button>
                  <DropdownMenu
                    triggerLabel={`${t.providerMoreActions} — ${selectedProvider.name}`}
                    trigger={
                      <span className="inline-flex items-center gap-1 text-xs text-[var(--ve-text-secondary)]">
                        <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                        <span>{t.providerMoreActions}</span>
                      </span>
                    }
                    items={[
                      {
                        id: "rotate-key",
                        label: t.providerRotateKeyAction,
                        disabled: selectedProvider.secret_source !== "encrypted_db",
                        onSelect: () => rotateKeyMutation.mutate(selectedProvider.id),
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
                {refreshModelsMutation.isPending && (
                  <div
                    data-testid="provider-discovery-loading"
                    className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs text-[var(--ve-text-secondary)]"
                  >
                    {t.providerDiscoveringHint}
                  </div>
                )}
                {!refreshModelsMutation.isPending &&
                  lastDiscoveryBanner &&
                  lastDiscoveryBanner.providerId === selectedProvider.id && (
                    <div
                      data-testid="provider-discovery-summary"
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs"
                    >
                      <span className="flex items-center gap-1.5">
                        <SemanticBadge tone="pass" variant="dot">
                          {t.providerDiscoverySummary}
                        </SemanticBadge>
                        <span className="text-[var(--ve-text-secondary)]">
                          {lastDiscoveryBanner.providerName} ·{" "}
                          <span className="font-mono tabular-nums">
                            {lastDiscoveryBanner.totalModels}
                          </span>{" "}
                          model ({lastDiscoveryBanner.eligibleModels} Judge)
                        </span>
                      </span>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                        {lastDiscoveryBanner.syncedAt}
                      </span>
                    </div>
                  )}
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
                          {formatHealthStatus(h.status)}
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
          <FormField label={t.providerProfileName} htmlFor="prov-name" required>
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
                <option value="none">{t.providerSecretNone}</option>
                <option value="encrypted_db">{t.providerSecretEncrypted}</option>
                <option value="env_ref">{t.providerSecretEnv}</option>
              </Select>
            </FormField>
          </div>
          <FormField label={t.baseUrl} htmlFor="prov-url">
            <Input
              id="prov-url"
              mono
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder={t.providerBaseUrlPlaceholder}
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
        title={t.providerEditTitle}
        description={t.providerEditDesc}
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
          <FormField label={t.providerProfileName} htmlFor="edit-prov-name" required>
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
                <option value="local_only">{t.providerDataClsLocal}</option>
                <option value="internal_approved">{t.providerDataClsInternal}</option>
                <option value="external_restricted">{t.providerDataClsExternal}</option>
              </Select>
            </FormField>
            <FormField label={t.providerCredentialsLabel} htmlFor="edit-prov-src">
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
                <option value="unchanged">{t.providerKeepExistingKey}</option>
                <option value="none">{t.providerRemoveKey}</option>
                <option value="encrypted_db">{t.providerReplaceEncryptedKey}</option>
                <option value="env_ref">{t.providerSwitchToEnvRef}</option>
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
        title={t.providerDisableTitle}
        description={selectedProvider ? t.providerDisableConfirm : undefined}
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
            {t.providerDisableAction}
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
