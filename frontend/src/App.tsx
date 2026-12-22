import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Server,
  ShieldCheck,
  Target,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { apiClient, bootstrapCsrfToken, normalizeApiError } from "./api/client";
import { LoginPage } from "./components/LoginPage";
import { OverviewView } from "./components/OverviewView";
import { ProjectsView } from "./components/ProjectsView";
import { ProvidersView } from "./components/ProvidersView";
import { TargetsView } from "./components/TargetsView";
import { Button } from "./components/ui";
import { messages, type Locale } from "./i18n/messages";
import { useAppStore, type ThemeMode, type WorkspaceTabKind } from "./store/useAppStore";

export function App() {
  const queryClient = useQueryClient();
  const {
    locale,
    theme,
    sidebarCollapsed,
    activeProjectId,
    tabs,
    activeTabId,
    setLocale,
    setTheme,
    setCsrfToken,
    toggleSidebar,
    setActiveProjectId,
    openTab,
    closeTab,
    setActiveTab,
    resetWorkspace,
  } = useAppStore();
  const t = messages[locale];

  const [loginError, setLoginError] = useState<string | null>(null);
  const [notifOpen, setNotifOpen] = useState(false);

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

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    enabled: Boolean(meQuery.data),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects");
      if (error || !data) return [];
      return data;
    },
  });

  useEffect(() => {
    const first = projectsQuery.data?.[0];
    if (!activeProjectId && first) {
      setActiveProjectId(first.id);
    }
  }, [projectsQuery.data, activeProjectId, setActiveProjectId]);

  const loginMutation = useMutation({
    mutationFn: async ({ username, password }: { username: string; password: string }) => {
      setLoginError(null);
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
      setLoginError(`${norm.code}: ${norm.message}`);
    },
  });

  const logoutMutation = useMutation({
    mutationFn: async () => {
      const { error } = await apiClient.POST("/api/v1/auth/logout");
      if (error) throw normalizeApiError(error);
      resetWorkspace();
    },
    onSuccess: () => {
      queryClient.clear();
      void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });

  if (!meQuery.data) {
    return (
      <LoginPage
        onLogin={(username, password) => loginMutation.mutate({ username, password })}
        isSubmitting={loginMutation.isPending}
        errorMsg={loginError}
      />
    );
  }

  const activeTab = tabs.find((tb) => tb.id === activeTabId) ?? tabs[0];

  const handleNav = (kind: WorkspaceTabKind, titleKey: string) => {
    openTab({
      id: kind,
      kind,
      titleKey,
      projectId: activeProjectId ?? undefined,
      closable: kind !== "overview",
    });
  };

  return (
    <div className="flex min-h-screen bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Collapsible Left Sidebar: 240px <-> 56px icon rail (DR-05) */}
      <aside
        data-testid="app-sidebar"
        data-collapsed={sidebarCollapsed ? "true" : "false"}
        className={`flex shrink-0 flex-col border-r border-slate-200 bg-slate-50 transition-[width] duration-150 dark:border-slate-800 dark:bg-slate-900/60 ${
          sidebarCollapsed ? "w-14" : "w-60"
        }`}
      >
        <div className="flex h-12 items-center justify-between border-b border-slate-200 px-3 dark:border-slate-800">
          <div className="flex items-center gap-2 overflow-hidden">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#2563EB] text-white">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </div>
            {!sidebarCollapsed && (
              <span className="truncate text-sm font-semibold">{t.appName}</span>
            )}
          </div>
          <button
            type="button"
            data-testid="toggle-sidebar"
            aria-label={sidebarCollapsed ? t.expandSidebar : t.collapseSidebar}
            onClick={toggleSidebar}
            className="rounded p-1 text-slate-500 hover:bg-slate-200/70 hover:text-slate-900 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>

        {/* Project Switcher */}
        {!sidebarCollapsed && (
          <div className="border-b border-slate-200 p-2.5 dark:border-slate-800">
            <label className="block text-[10px] font-semibold tracking-wider text-slate-400 uppercase">
              {t.navProject}
              <select
                aria-label={t.selectProject}
                value={activeProjectId ?? ""}
                onChange={(e) => setActiveProjectId(e.target.value || null)}
                className="mt-1 h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs font-medium text-slate-800 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              >
                <option value="">{t.selectProject}</option>
                {(projectsQuery.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}

        <nav className="flex-1 space-y-1 p-2 text-xs">
          <button
            type="button"
            data-testid="nav-overview"
            onClick={() => handleNav("overview", "navOverview")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 font-medium ${
              activeTab?.kind === "overview"
                ? "bg-white text-[#2563EB] shadow-2xs ring-1 ring-slate-200 dark:bg-slate-800 dark:text-blue-400 dark:ring-slate-700"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800/60"
            }`}
          >
            <LayoutDashboard className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>{t.navOverview}</span>}
          </button>

          <button
            type="button"
            data-testid="nav-projects"
            onClick={() => handleNav("projects", "navProjects")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 font-medium ${
              activeTab?.kind === "projects"
                ? "bg-white text-[#2563EB] shadow-2xs ring-1 ring-slate-200 dark:bg-slate-800 dark:text-blue-400 dark:ring-slate-700"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800/60"
            }`}
          >
            <FolderKanban className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>{t.navProjects}</span>}
          </button>

          <button
            type="button"
            data-testid="nav-targets"
            onClick={() => handleNav("targets", "navTargets")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 font-medium ${
              activeTab?.kind === "targets"
                ? "bg-white text-[#2563EB] shadow-2xs ring-1 ring-slate-200 dark:bg-slate-800 dark:text-blue-400 dark:ring-slate-700"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800/60"
            }`}
          >
            <Target className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>{t.navTargets}</span>}
          </button>

          <button
            type="button"
            data-testid="nav-providers"
            onClick={() => handleNav("providers", "navProviders")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 font-medium ${
              activeTab?.kind === "providers"
                ? "bg-white text-[#2563EB] shadow-2xs ring-1 ring-slate-200 dark:bg-slate-800 dark:text-blue-400 dark:ring-slate-700"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800/60"
            }`}
          >
            <Server className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>{t.navProviders}</span>}
          </button>
        </nav>
      </aside>

      {/* Main Content Area: IDE Tab Bar + Top Bar + Active View */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center justify-between border-b border-slate-200 bg-white px-4 dark:border-slate-800 dark:bg-slate-950">
          {/* IDE-style Workspace Tab Bar (UX03) */}
          <div role="tablist" className="flex items-center gap-1 overflow-x-auto">
            {tabs.map((tab) => (
              <div
                key={tab.id}
                role="tab"
                aria-selected={tab.id === activeTab?.id}
                className={`flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium ${
                  tab.id === activeTab?.id
                    ? "border-slate-200 bg-slate-100 text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                    : "border-transparent text-slate-500 hover:bg-slate-50 dark:text-slate-400 dark:hover:bg-slate-900"
                }`}
              >
                <button type="button" onClick={() => setActiveTab(tab.id)}>
                  {t[tab.titleKey] ?? tab.titleKey}
                </button>
                {tab.closable && (
                  <button
                    type="button"
                    aria-label={t.closeTab}
                    onClick={() => closeTab(tab.id)}
                    className="rounded p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            ))}
          </div>

          {/* Right Top Bar Controls: VI/EN, Light/System, Notifications, User */}
          <div className="relative flex items-center gap-2 text-xs">
            <select
              aria-label={t.language}
              value={locale}
              onChange={(e) => setLocale(e.target.value as Locale)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-900"
            >
              <option value="vi">VI</option>
              <option value="en">EN</option>
            </select>
            <select
              aria-label={t.theme}
              value={theme}
              onChange={(e) => setTheme(e.target.value as ThemeMode)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-900"
            >
              <option value="system">{t.themeSystem}</option>
              <option value="light">{t.themeLight}</option>
            </select>
            <button
              type="button"
              aria-label={t.notifications}
              onClick={() => setNotifOpen((v) => !v)}
              className="rounded-md border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-900"
            >
              <Bell className="h-4 w-4" />
            </button>
            {notifOpen && (
              <div className="absolute top-10 right-0 z-30 w-64 rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-md dark:border-slate-800 dark:bg-slate-900">
                <p className="font-semibold">{t.notifications}</p>
                <p className="mt-1.5 text-slate-500">{t.noNotifications}</p>
              </div>
            )}
            <span
              data-testid="signed-in-user"
              className="hidden border-l border-slate-200 pl-2 font-medium sm:inline dark:border-slate-800"
            >
              {meQuery.data.username}
            </span>
            <Button size="sm" variant="ghost" onClick={() => logoutMutation.mutate()}>
              <LogOut className="h-3.5 w-3.5" />
              {t.logoutButton}
            </Button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto bg-slate-50/50 p-5 dark:bg-slate-950">
          {activeTab?.kind === "overview" && <OverviewView />}
          {activeTab?.kind === "projects" && <ProjectsView />}
          {activeTab?.kind === "targets" && <TargetsView />}
          {activeTab?.kind === "providers" && <ProvidersView />}
        </main>
      </div>
    </div>
  );
}
