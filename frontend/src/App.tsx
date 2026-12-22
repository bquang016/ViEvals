import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient, bootstrapCsrfToken, normalizeApiError } from "./api/client";
import { messages, type Locale } from "./i18n/messages";
import { useAppStore, type ThemeMode } from "./store/useAppStore";

export function App() {
  const queryClient = useQueryClient();
  const { locale, theme, setLocale, setTheme, setCsrfToken } = useAppStore();
  const t = messages[locale];

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeJob, setActiveJob] = useState<{ projectId: string; jobId: string } | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    root.lang = locale;

    const mql =
      typeof window !== "undefined" && typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-color-scheme: dark)")
        : null;

    const applyTheme = () => {
      const resolvedDark = theme === "system" && Boolean(mql?.matches);
      root.dataset.theme = resolvedDark ? "dark" : "light";
    };

    applyTheme();

    if (theme !== "system" || !mql) {
      return undefined;
    }
    const listener = () => applyTheme();
    if (typeof mql.addEventListener === "function") {
      mql.addEventListener("change", listener);
      return () => mql.removeEventListener("change", listener);
    }
    return undefined;
  }, [theme, locale]);

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    retry: false,
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/auth/me");
      if (error) return null;
      return data ?? null;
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

  const loginMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      await bootstrapCsrfToken();
      const { data, error } = await apiClient.POST("/api/v1/auth/login", {
        body: { username, password },
      });
      if (error || !data) throw normalizeApiError(error);
      if (data.csrf_token) setCsrfToken(data.csrf_token);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const logoutMutation = useMutation({
    mutationFn: async () => {
      const { error } = await apiClient.POST("/api/v1/auth/logout");
      if (error) throw normalizeApiError(error);
      setCsrfToken(null);
      setActiveJob(null);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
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
          body: { name: "Phase 1 Smoke Project", slug: `smoke-${Date.now()}` },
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
            payload: { message: "phase1-smoke-ping" },
            has_business_side_effects: false,
          },
        },
      );
      if (jobErr || !job) throw normalizeApiError(jobErr);
      setActiveJob({ projectId, jobId: job.id });
      return job;
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  return (
    <main className="min-h-screen bg-slate-50 p-6 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <div className="mx-auto max-w-2xl space-y-6 rounded border border-slate-300 bg-white p-6 shadow-sm dark:border-slate-700 dark:bg-slate-900">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4 dark:border-slate-800">
          <h1 className="text-xl font-semibold">{t.appTitle}</h1>
          <div className="flex items-center gap-3 text-sm">
            <label className="flex items-center gap-1">
              <span>{t.language}:</span>
              <select
                aria-label={t.language}
                value={locale}
                onChange={(e) => setLocale(e.target.value as Locale)}
                className="rounded border border-slate-300 px-2 py-1 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="vi">VI</option>
                <option value="en">EN</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              <span>{t.theme}:</span>
              <select
                aria-label={t.theme}
                value={theme}
                onChange={(e) => setTheme(e.target.value as ThemeMode)}
                className="rounded border border-slate-300 px-2 py-1 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="system">{t.themeSystem}</option>
                <option value="light">{t.themeLight}</option>
              </select>
            </label>
          </div>
        </header>

        <p className="rounded bg-amber-50 p-3 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          {t.dr05Notice}
        </p>

        {errorMsg && (
          <div role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">
            {t.errorPrefix}: {errorMsg}
          </div>
        )}

        {meQuery.data ? (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <p data-testid="signed-in-user">
                {t.signedInAs}: <strong>{meQuery.data.username}</strong>
              </p>
              <button
                type="button"
                onClick={() => logoutMutation.mutate()}
                className="rounded border border-slate-300 px-3 py-1 text-sm"
              >
                {t.logoutButton}
              </button>
            </div>
            <button
              type="button"
              data-testid="run-smoke-job"
              onClick={() => smokeJobMutation.mutate()}
              className="rounded bg-slate-900 px-4 py-2 text-sm text-white dark:bg-slate-100 dark:text-slate-900"
            >
              {t.runSmokeJob}
            </button>
            {jobQuery.data && (
              <div data-testid="mock-job-status" className="rounded border p-3 text-sm">
                {t.jobStatus}: <strong>{jobQuery.data.status}</strong> (id: {jobQuery.data.id})
              </div>
            )}
          </section>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              loginMutation.mutate();
            }}
            className="space-y-3"
          >
            <h2 className="text-lg font-medium">{t.loginTitle}</h2>
            <label className="block text-sm">
              <span>{t.username}</span>
              <input
                name="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
              />
            </label>
            <label className="block text-sm">
              <span>{t.password}</span>
              <input
                name="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
              />
            </label>
            <button
              type="submit"
              className="rounded bg-slate-900 px-4 py-2 text-sm text-white dark:bg-slate-100 dark:text-slate-900"
            >
              {t.loginButton}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
