import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Database, Play, Scale, Target } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, apiFetch, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  Select,
  SemanticBadge,
  Textarea,
  useToast,
} from "./ui";

type EvalModeChoice = "deterministic" | "ai" | "hybrid";

export function QuickTestWizard() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId, setActiveSection, openTab } = useAppStore();
  const { pushToast } = useToast();
  const t = messages[locale];
  const isVi = locale === "vi";

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [selectedTargetId, setSelectedTargetId] = useState("");
  const [selectedTargetVersionId, setSelectedTargetVersionId] = useState("");
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [selectedDatasetVersionId, setSelectedDatasetVersionId] = useState("");

  const [evalMode, setEvalMode] = useState<EvalModeChoice>("deterministic");
  const [rubricText, setRubricText] = useState(
    isVi
      ? "Đánh giá phản hồi dựa trên hành vi kỳ vọng (expected_behavior): chính xác, đúng nghiệp vụ, không bịa thông tin và giữ giọng điệu lịch sự."
      : "Evaluate response against expected_behavior: accurate, follows business rules, no hallucination, and polite tone.",
  );
  const [judgeRuntimeMode, setJudgeRuntimeMode] = useState<"mock" | "live">("mock");
  const [selectedProviderId, setSelectedProviderId] = useState("");
  const [maxJudgeRequests, setMaxJudgeRequests] = useState(3);
  const [judgeFeeAck, setJudgeFeeAck] = useState(false);

  const [runName, setRunName] = useState("");
  const [runMode, setRunMode] = useState<"mock" | "live">("mock");
  const [maxRunRequests, setMaxRunRequests] = useState(5);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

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

  const targetVersionsQuery = useQuery({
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

  const datasetsQuery = useQuery({
    queryKey: ["datasets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: activeProjectId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const datasetVersionsQuery = useQuery({
    queryKey: ["dataset-versions", selectedDatasetId],
    enabled: Boolean(selectedDatasetId),
    queryFn: async () => {
      if (!selectedDatasetId) return [];
      const { data, error } = await apiClient.GET("/api/v1/datasets/{dataset_id}/versions", {
        params: { path: { dataset_id: selectedDatasetId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const providersQuery = useQuery({
    queryKey: ["providers"],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/providers");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const allowlistQuery = useQuery({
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

  const publishedDatasetVersions = useMemo(
    () => (datasetVersionsQuery.data ?? []).filter((v) => v.is_immutable),
    [datasetVersionsQuery.data],
  );

  const effectiveTargetVersionId =
    selectedTargetVersionId || targetVersionsQuery.data?.[0]?.id || "";
  const effectiveDatasetVersionId =
    selectedDatasetVersionId || publishedDatasetVersions[0]?.id || "";

  const eligibleProviders = useMemo(
    () =>
      (providersQuery.data ?? []).filter(
        (p) => p.is_enabled && Boolean(p.selected_model_id) && !p.catalog_is_stale,
      ),
    [providersQuery.data],
  );

  const selectedProvider = eligibleProviders.find((p) => p.id === selectedProviderId);

  const createAndRunMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId) throw new Error(isVi ? "Hãy chọn dự án trước." : "Select a project first.");
      if (!effectiveTargetVersionId || !effectiveDatasetVersionId) {
        throw new Error(
          isVi
            ? "Hãy chọn đầy đủ phiên bản chatbot và bộ test đã Publish."
            : "Select both a target version and a published dataset version.",
        );
      }
      setErrorMsg(null);

      // Auto-link provider to project allowlist if user picked AI/Hybrid mode with an unlinked provider (R03)
      if (
        (evalMode === "ai" || evalMode === "hybrid") &&
        selectedProvider &&
        !(allowlistQuery.data ?? []).some((a) => a.provider_profile_id === selectedProvider.id)
      ) {
        const { error: allowErr } = await apiClient.POST(
          "/api/v1/projects/{project_id}/provider-allowlist",
          {
            params: { path: { project_id: activeProjectId } },
            body: {
              provider_profile_id: selectedProvider.id,
              allowed_model_ids: selectedProvider.selected_model_id
                ? [selectedProvider.selected_model_id]
                : null,
            },
          },
        );
        if (allowErr) throw normalizeApiError(allowErr);
      }

      const finalName =
        runName.trim() ||
        `${isVi ? "Kiểm thử nhanh" : "Quick test"} · ${new Date().toLocaleTimeString(locale)}`;

      const createdRun = await apiFetch<{ id: string; name: string }>(
        `/api/v1/projects/${activeProjectId}/runs`,
        {
          method: "POST",
          body: JSON.stringify({
            name: finalName,
            dataset_version_id: effectiveDatasetVersionId,
            target_version_id: effectiveTargetVersionId,
            run_mode: runMode,
            ...(runMode === "live"
              ? {
                  live_execution_ack: true,
                  max_requests: Math.max(1, maxRunRequests),
                }
              : {}),
          }),
        },
      );
      return createdRun;
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
      pushToast({
        tone: "success",
        title: isVi ? "Đã khởi chạy kiểm thử" : "Test run started",
        description: created.name,
      });
      openTab({
        id: `run:${created.id}`,
        kind: "runs",
        titleKey: "navRuns",
        label: created.name,
        projectId: activeProjectId ?? undefined,
        resourceId: created.id,
        closable: true,
      });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  if (!activeProjectId) {
    return (
      <div className="space-y-4">
        <PageHeader title={t.quickTestTitle} subtitle={t.quickTestSubtitle} />
        <EmptyState
          title={isVi ? "Chưa chọn dự án" : "No project selected"}
          description={
            isVi
              ? "Hãy chọn hoặc tạo một dự án ở thanh bên trái để bắt đầu kiểm thử nhanh."
              : "Select or create a project in the left sidebar to start a quick test."
          }
          action={
            <Button size="sm" onClick={() => setActiveSection("projects")}>
              {t.navProjects}
            </Button>
          }
        />
      </div>
    );
  }

  const stepsMeta = [
    { id: 1 as const, label: isVi ? "1. Chọn chatbot" : "1. Select chatbot", icon: Target },
    { id: 2 as const, label: isVi ? "2. Bộ dữ liệu" : "2. Dataset", icon: Database },
    { id: 3 as const, label: isVi ? "3. Cách chấm điểm" : "3. Evaluation", icon: Scale },
    { id: 4 as const, label: isVi ? "4. Rà soát và chạy" : "4. Review and run", icon: Play },
  ];

  return (
    <div className="space-y-4" data-testid="quick-test-wizard">
      <PageHeader title={t.quickTestTitle} subtitle={t.quickTestSubtitle} />

      <ErrorBanner message={errorMsg} />

      {/* Stepper bar */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {stepsMeta.map(({ id, label, icon: Icon }) => {
          const active = step === id;
          const completed = step > id;
          return (
            <button
              key={id}
              type="button"
              data-testid={`wizard-step-${id}`}
              onClick={() => setStep(id)}
              className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                active
                  ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                  : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)]"
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">{label}</span>
              {completed && (
                <CheckCircle2
                  className="ml-auto h-3.5 w-3.5 shrink-0 text-[var(--ve-success-text)]"
                  aria-hidden="true"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Step 1: Select Chatbot / Target */}
      {step === 1 && (
        <Card className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {isVi ? "Bước 1: Chọn chatbot (Target) cần kiểm thử" : "Step 1: Select target chatbot"}
            </h2>
            <Button size="sm" variant="secondary" onClick={() => setActiveSection("targets")}>
              {isVi ? "Quản lý Targets" : "Manage targets"}
            </Button>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Chatbot / Target" : "Chatbot / Target"} htmlFor="wiz-target">
              <Select
                id="wiz-target"
                className="w-full"
                value={selectedTargetId}
                onChange={(e) => {
                  setSelectedTargetId(e.target.value);
                  setSelectedTargetVersionId("");
                }}
              >
                <option value="">
                  {isVi ? "-- Chọn Target đã cấu hình --" : "-- Select configured target --"}
                </option>
                {(targetsQuery.data ?? []).map((tgt) => (
                  <option key={tgt.id} value={tgt.id}>
                    {tgt.name} ({tgt.adapter_type} · {tgt.environment})
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField label={isVi ? "Phiên bản Target" : "Target version"} htmlFor="wiz-target-ver">
              <Select
                id="wiz-target-ver"
                className="w-full"
                value={effectiveTargetVersionId}
                onChange={(e) => setSelectedTargetVersionId(e.target.value)}
                disabled={!selectedTargetId}
              >
                {(targetVersionsQuery.data ?? []).map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version_number}
                  </option>
                ))}
              </Select>
            </FormField>
          </div>
          <div className="flex justify-end">
            <Button size="sm" disabled={!effectiveTargetVersionId} onClick={() => setStep(2)}>
              {isVi ? "Tiếp theo: Chọn bộ dữ liệu" : "Next: Select dataset"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 2: Select Dataset */}
      {step === 2 && (
        <Card className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {isVi
                ? "Bước 2: Chọn bộ dữ liệu kiểm thử (đã Publish)"
                : "Step 2: Select published dataset"}
            </h2>
            <Button size="sm" variant="secondary" onClick={() => setActiveSection("datasets")}>
              {isVi ? "Tải lên Excel / Quản lý Dataset" : "Upload Excel / Manage datasets"}
            </Button>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Bộ dữ liệu (Dataset)" : "Dataset"} htmlFor="wiz-ds">
              <Select
                id="wiz-ds"
                className="w-full"
                value={selectedDatasetId}
                onChange={(e) => {
                  setSelectedDatasetId(e.target.value);
                  setSelectedDatasetVersionId("");
                }}
              >
                <option value="">
                  {isVi ? "-- Chọn Dataset --" : "-- Select dataset --"}
                </option>
                {(datasetsQuery.data ?? []).map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              label={isVi ? "Phiên bản đã Publish" : "Published version"}
              htmlFor="wiz-ds-ver"
            >
              <Select
                id="wiz-ds-ver"
                className="w-full"
                value={effectiveDatasetVersionId}
                onChange={(e) => setSelectedDatasetVersionId(e.target.value)}
                disabled={!selectedDatasetId}
              >
                {publishedDatasetVersions.length === 0 ? (
                  <option value="">
                    {isVi
                      ? "Chưa có bản Publish (hãy Publish trong mục Datasets)"
                      : "No published version yet"}
                  </option>
                ) : (
                  publishedDatasetVersions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.case_count} cases)
                    </option>
                  ))
                )}
              </Select>
            </FormField>
          </div>
          <div className="flex justify-between">
            <Button size="sm" variant="secondary" onClick={() => setStep(1)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button size="sm" disabled={!effectiveDatasetVersionId} onClick={() => setStep(3)}>
              {isVi ? "Tiếp theo: Cách chấm điểm" : "Next: Evaluation"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 3: No-code Evaluation Mode (R08) */}
      {step === 3 && (
        <Card className="space-y-4 p-4">
          <h2 className="text-sm font-semibold">
            {isVi ? "Bước 3: Chọn cách chấm điểm tự động" : "Step 3: Choose evaluation mode"}
          </h2>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {(
              [
                {
                  id: "deterministic",
                  title: t.evalModeDeterministic,
                  desc: isVi
                    ? "Chấm theo quy tắc tất định ($0, tắt AI Judge)."
                    : "Deterministic rules only ($0, AI judge off).",
                },
                {
                  id: "ai",
                  title: t.evalModeAi,
                  desc: isVi
                    ? "Dùng LLM Judge so sánh phản hồi với expected_behavior."
                    : "Use LLM judge against expected_behavior.",
                },
                {
                  id: "hybrid",
                  title: t.evalModeHybrid,
                  desc: isVi
                    ? "Chạy quy tắc bắt buộc trước, kết hợp AI chấm ngữ nghĩa."
                    : "Run mandatory rules first, combined with semantic AI judge.",
                },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                data-testid={`wizard-eval-${opt.id}`}
                onClick={() => setEvalMode(opt.id)}
                className={`cursor-pointer rounded-lg border p-3 text-left transition-colors ${
                  evalMode === opt.id
                    ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]"
                    : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:bg-[var(--ve-bg-subtle)]"
                }`}
              >
                <div className="text-xs font-semibold text-[var(--ve-text-primary)]">
                  {opt.title}
                </div>
                <p className="mt-1 text-[11px] text-[var(--ve-text-muted)]">{opt.desc}</p>
              </button>
            ))}
          </div>

          {(evalMode === "ai" || evalMode === "hybrid") && (
            <div className="space-y-3 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-3">
              <FormField
                label={isVi ? "Tiêu chí chấm bằng ngôn ngữ tự nhiên (Rubric)" : "Natural-language rubric"}
                htmlFor="wiz-rubric"
              >
                <Textarea
                  id="wiz-rubric"
                  rows={2}
                  value={rubricText}
                  onChange={(e) => setRubricText(e.target.value)}
                />
              </FormField>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <FormField
                  label={isVi ? "Provider & Model chấm điểm" : "Judge provider & model"}
                  htmlFor="wiz-prov"
                >
                  <Select
                    id="wiz-prov"
                    className="w-full"
                    value={selectedProviderId}
                    onChange={(e) => setSelectedProviderId(e.target.value)}
                  >
                    <option value="">
                      {isVi ? "-- Chọn provider đã khám phá model --" : "-- Select discovered provider --"}
                    </option>
                    {eligibleProviders.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} · {p.selected_model_id}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField label={isVi ? "Chế độ chạy Judge" : "Judge runtime mode"} htmlFor="wiz-jmode">
                  <Select
                    id="wiz-jmode"
                    className="w-full"
                    value={judgeRuntimeMode}
                    onChange={(e) => setJudgeRuntimeMode(e.target.value as "mock" | "live")}
                  >
                    <option value="mock">
                      {isVi ? "Mock Offline (0 live calls — $0)" : "Mock offline (0 live calls — $0)"}
                    </option>
                    <option value="live">
                      {isVi
                        ? "Live LLM Judge (opt-in, có giới hạn chi phí)"
                        : "Live LLM judge (opt-in, bounded budget)"}
                    </option>
                  </Select>
                </FormField>
              </div>
              {judgeRuntimeMode === "live" && (
                <div className="space-y-2">
                  <FormField
                    label={isVi ? "Giới hạn số lượt gọi Live Judge" : "Max live judge requests"}
                    htmlFor="wiz-jmax"
                  >
                    <Input
                      id="wiz-jmax"
                      type="number"
                      mono
                      min={1}
                      max={100}
                      value={maxJudgeRequests}
                      onChange={(e) => setMaxJudgeRequests(Number(e.target.value))}
                    />
                  </FormField>
                  <Checkbox
                    checked={judgeFeeAck}
                    onChange={(e) => setJudgeFeeAck(e.target.checked)}
                    label={
                      isVi
                        ? "Tôi hiểu Live LLM Judge có thể phát sinh chi phí và đồng ý giới hạn lượt gọi ở trên."
                        : "I understand Live LLM Judge may incur provider costs and accept the request cap."
                    }
                  />
                </div>
              )}
            </div>
          )}

          <div className="flex justify-between">
            <Button size="sm" variant="secondary" onClick={() => setStep(2)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button size="sm" onClick={() => setStep(4)}>
              {isVi ? "Tiếp theo: Rà soát và chạy" : "Next: Review and run"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 4: Review & Run */}
      {step === 4 && (
        <Card className="space-y-4 p-4">
          <h2 className="text-sm font-semibold">
            {isVi ? "Bước 4: Rà soát cấu hình và bắt đầu chạy" : "Step 4: Review and start run"}
          </h2>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Tên lần chạy" : "Run name"} htmlFor="wiz-run-name">
              <Input
                id="wiz-run-name"
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
                placeholder={isVi ? "Ví dụ: FoodGo UAT smoke 3 ca" : "e.g. FoodGo UAT smoke 3 cases"}
              />
            </FormField>
            <FormField label={isVi ? "Chế độ chạy Target" : "Target execution mode"} htmlFor="wiz-rmode">
              <Select
                id="wiz-rmode"
                className="w-full"
                value={runMode}
                onChange={(e) => setRunMode(e.target.value as "mock" | "live")}
              >
                <option value="mock">
                  {isVi ? "Mock / Offline mặc định ($0)" : "Mock / Offline default ($0)"}
                </option>
                <option value="live">
                  {isVi
                    ? "Live Target (giới hạn số lượt gọi)"
                    : "Live target (bounded request cap)"}
                </option>
              </Select>
            </FormField>
          </div>
          {runMode === "live" && (
            <FormField
              label={isVi ? "Giới hạn số lượt gọi tối đa (Max Requests)" : "Max requests cap"}
              htmlFor="wiz-max-req"
            >
              <Input
                id="wiz-max-req"
                type="number"
                mono
                min={1}
                max={200}
                value={maxRunRequests}
                onChange={(e) => setMaxRunRequests(Number(e.target.value))}
              />
            </FormField>
          )}
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs">
            <SemanticBadge tone={runMode === "mock" ? "pass" : "uncertain"} variant="soft">
              {runMode === "mock" ? "Mock ($0)" : `Live (cap ${maxRunRequests})`}
            </SemanticBadge>
            <SemanticBadge tone="neutral" variant="outline">
              {evalMode === "deterministic"
                ? t.evalModeDeterministic
                : evalMode === "ai"
                  ? t.evalModeAi
                  : t.evalModeHybrid}
            </SemanticBadge>
            {selectedProvider && (
              <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                Judge: {selectedProvider.name} ({selectedProvider.selected_model_id})
              </span>
            )}
          </div>
          <div className="flex justify-between">
            <Button size="sm" variant="secondary" onClick={() => setStep(3)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button
              size="sm"
              variant="accent"
              data-testid="wizard-start-run-btn"
              loading={createAndRunMutation.isPending}
              disabled={!effectiveTargetVersionId || !effectiveDatasetVersionId}
              onClick={() => createAndRunMutation.mutate()}
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {isVi ? "Tạo và bắt đầu kiểm thử" : "Create and start test"}
            </Button>
          </div>
        </Card>
      )}
    </div>
  );
}
