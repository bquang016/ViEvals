import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, FolderKanban, Play, Server, Target, X } from "lucide-react";
import { useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { SceneToggle, sceneBrandIcon, sceneIllustrations } from "./SceneToggle";
import { ErrorBanner, LoadingSkeleton, PageHeader } from "./shared";
import { Button, Card, SemanticBadge } from "./ui";

export function OverviewView() {
  const queryClient = useQueryClient();
  const { locale, scene, holidayBannerDismissed, dismissHolidayBanner } = useAppStore();
  const isChristmas = scene === "christmas";
  const t = messages[locale];
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeJob, setActiveJob] = useState<{ projectId: string; jobId: string } | null>(null);
  const overviewQuery = useQuery({
    queryKey: ["overview"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/overview");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const jobQuery = useQuery({
    queryKey: ["mock-job", activeJob?.projectId, activeJob?.jobId],
    enabled: Boolean(activeJob),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "completed" || status === "error" || status === "uncertain" ? false : 500;
    },
    queryFn: async () => {
      if (!activeJob) return null;
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/mock-jobs/{job_id}",
        {
          params: { path: { project_id: activeJob.projectId, job_id: activeJob.jobId } },
        },
      );
      if (error) throw normalizeApiError(error);
      return data ?? null;
    },
  });

  const smokeJobMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data: projects, error: listErr } = await apiClient.GET("/api/v1/projects");
      if (listErr) throw normalizeApiError(listErr);
      let projectId = projects?.[0]?.id;
      if (!projectId) {
        const { data: created, error: createErr } = await apiClient.POST("/api/v1/projects", {
          body: {
            name: "Phase 2 Smoke Project",
            slug: `smoke-${Date.now()}`,
            description: "",
            data_classification: "internal",
            retention_days: 90,
          },
        });
        if (createErr || !created) throw normalizeApiError(createErr);
        projectId = created.id;
      }
      const { data: job, error: jobErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/mock-jobs",
        {
          params: { path: { project_id: projectId } },
          body: {
            queue_name: "execution_jobs",
            payload: { message: "phase2-smoke-ping" },
            has_business_side_effects: false,
          },
        },
      );
      if (jobErr || !job) throw normalizeApiError(jobErr);
      setActiveJob({ projectId, jobId: job.id });
      return job;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const data = overviewQuery.data;

  return (
    <div className="mx-auto max-w-[1440px] space-y-5">
      <PageHeader
        title={t.navOverview}
        subtitle={t.judgeDefaultOffNote}
        actions={
          <>
            <SceneToggle />
            <Button
              size="sm"
              variant="secondary"
              data-testid="run-smoke-job"
              onClick={() => smokeJobMutation.mutate()}
              loading={smokeJobMutation.isPending}
            >
              <Play className="h-3.5 w-3.5" />
              {t.runSmokeJob}
            </Button>
          </>
        }
      />

      <ErrorBanner message={errorMsg} />

      {(!isChristmas || !holidayBannerDismissed) && (
        <section className="scene-surface overview-scene" data-scene={scene}>
          <div className="overview-scene-copy">
            <div className="flex items-center gap-2.5">
              <img
                src={sceneBrandIcon[scene]}
                alt=""
                className="h-8 w-8 shrink-0 object-contain"
              />
              <h2>{isChristmas ? t.holidayOverviewHeading : t.defaultOverviewHeading}</h2>
            </div>
            <p>{isChristmas ? t.holidayOverviewBody : t.defaultOverviewBody}</p>
          </div>
          <div className="overview-scene-art" key={scene}>
            <img src={sceneIllustrations[scene]} alt="" width="720" height="480" />
          </div>
          {isChristmas && (
            <button
              type="button"
              onClick={dismissHolidayBanner}
              aria-label={t.dismissHolidayBanner}
              className="overview-scene-dismiss"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </section>
      )}

      {jobQuery.data && (
        <div
          data-testid="mock-job-status"
          className="flex items-center justify-between rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs"
        >
          <span>
            {t.jobStatus}: <strong className="font-mono">{jobQuery.data.status}</strong> (id:{" "}
            <span className="font-mono">{jobQuery.data.id}</span>)
          </span>
          <SemanticBadge tone={jobQuery.data.status === "completed" ? "pass" : "running"}>
            {jobQuery.data.status.toUpperCase()}
          </SemanticBadge>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--ve-text-muted)]">
            <span>{t.overviewProjects}</span>
            <FolderKanban className="h-4 w-4" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
            {data ? data.active_project_count : "—"}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--ve-text-muted)]">
            <span>{t.overviewTargets}</span>
            <Target className="h-4 w-4" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
            {data ? data.target_count : "—"}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--ve-text-muted)]">
            <span>{t.overviewProviders}</span>
            <Server className="h-4 w-4" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
            {data ? `${data.enabled_provider_count}/${data.provider_count}` : "—"}
          </p>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-3 flex items-center gap-2 border-b border-[var(--ve-border-subtle)] pb-2 text-xs font-semibold">
            <Activity className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
            <span>{t.overviewRecentAudit}</span>
          </div>
          {overviewQuery.isLoading ? (
            <LoadingSkeleton rows={3} />
          ) : !data || (data.recent_audit_logs ?? []).length === 0 ? (
            <p className="text-xs text-[var(--ve-text-muted)]">{t.noNotifications}</p>
          ) : (
            <div className="divide-y divide-[var(--ve-border-subtle)]">
              {(data.recent_audit_logs ?? []).slice(0, 8).map((log) => (
                <div key={log.id} className="flex items-center justify-between py-2 text-xs">
                  <div className="min-w-0">
                    <span className="font-medium">{log.entity_type}</span>{" "}
                    <span className="text-[var(--ve-text-muted)]">· {log.action}</span>
                  </div>
                  <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                    {log.correlation_id}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-4">
          <div className="mb-3 flex items-center gap-2 border-b border-[var(--ve-border-subtle)] pb-2 text-xs font-semibold">
            <Play className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
            <span>{t.overviewRecentJobs}</span>
          </div>
          {overviewQuery.isLoading ? (
            <LoadingSkeleton rows={3} />
          ) : !data || (data.recent_mock_jobs ?? []).length === 0 ? (
            <p className="text-xs text-[var(--ve-text-muted)]">{t.noNotifications}</p>
          ) : (
            <div className="divide-y divide-[var(--ve-border-subtle)]">
              {(data.recent_mock_jobs ?? []).slice(0, 8).map((job) => (
                <div key={job.id} className="flex items-center justify-between py-2 text-xs">
                  <span className="font-mono text-[11px] text-[var(--ve-text-secondary)]">
                    {job.queue_name} · {job.id.slice(0, 8)}
                  </span>
                  <SemanticBadge
                    tone={
                      job.status === "completed"
                        ? "pass"
                        : job.status === "uncertain"
                          ? "uncertain"
                          : job.status === "error"
                            ? "fail"
                            : "running"
                    }
                  >
                    {job.status}
                  </SemanticBadge>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
