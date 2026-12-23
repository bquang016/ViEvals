import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  ChevronDown,
  Database,
  FolderKanban,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Server,
  Target,
  User,
  X,
} from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { apiClient, bootstrapCsrfToken, normalizeApiError } from "./api/client";
import { DatasetsView } from "./components/DatasetsView";
import { LoginPage } from "./components/LoginPage";
import { OverviewView } from "./components/OverviewView";
import { ProjectsView } from "./components/ProjectsView";
import { ProvidersView } from "./components/ProvidersView";
import { RunsView } from "./components/RunsView";
import { sceneBrandWordmark } from "./components/SceneToggle";
import { TargetsView } from "./components/TargetsView";
import { DropdownMenu, SelectMenu, Tooltip } from "./components/ui";
import { messages, type Locale } from "./i18n/messages";
import { useAppStore, type ThemeMode, type WorkspaceTabKind } from "./store/useAppStore";

// Strictly dev-only lazy import; dead-code eliminated in production builds (U04, UAC04).
const DevUiKitGallery = import.meta.env.DEV
  ? lazy(() =>
    import("./components/dev/UiKitGallery").then((m) => ({ default: m.UiKitGallery })),
  )
  : null;

export function App() {
  const queryClient = useQueryClient();
  const {
    locale,
    theme,
    scene,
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

  const isDevGalleryRoute =
    import.meta.env.DEV &&
    typeof window !== "undefined" &&
    window.location.pathname === "/dev/ui-kit";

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
    enabled: !isDevGalleryRoute,
    retry: false,
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/auth/me");
      if (error) return null;
      return data ?? null;
    },
  });

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    enabled: !isDevGalleryRoute && Boolean(meQuery.data),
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

  if (isDevGalleryRoute && DevUiKitGallery) {
    return (
      <Suspense fallback={<div className="p-6 text-xs">Loading UI Kit Gallery...</div>}>
        <DevUiKitGallery />
      </Suspense>
    );
  }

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
    <div className="flex min-h-screen bg-[var(--ve-bg-canvas)] text-[var(--ve-text-primary)]">
      {/* Collapsible Left Sidebar: 240px <-> 56px icon rail (DR-05) */}
      <aside
        data-testid="app-sidebar"
        data-collapsed={sidebarCollapsed ? "true" : "false"}
        className={`flex shrink-0 flex-col border-r border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] transition-[width] duration-150 ${sidebarCollapsed ? "w-14" : "w-60"
          }`}
      >
        <div
          className={`flex h-12 items-center border-b border-[var(--ve-border-default)] px-3 ${sidebarCollapsed ? "justify-center" : "justify-between"
            }`}
        >
          {!sidebarCollapsed && (
            <div className="flex items-center overflow-hidden">
              <img
                src={sceneBrandWordmark[scene]}
                alt={t.appName}
                className="h-7 w-auto max-w-[164px] shrink-0 object-contain"
              />
            </div>
          )}
          <Tooltip side="right" content={sidebarCollapsed ? t.expandSidebar : t.collapseSidebar}>
            <button
              type="button"
              data-testid="toggle-sidebar"
              aria-label={sidebarCollapsed ? t.expandSidebar : t.collapseSidebar}
              onClick={toggleSidebar}
              className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
          </Tooltip>
        </div>

        {!sidebarCollapsed && (
          <div className="border-b border-[var(--ve-border-default)] p-2.5">
            <span className="mb-1 block text-[10px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
              {t.navProject}
            </span>
            <SelectMenu
              ariaLabel={t.selectProject}
              placeholder={t.selectProject}
              value={activeProjectId ?? ""}
              onChange={(val) => setActiveProjectId(val || null)}
              className="w-full"
              options={[
                { value: "", label: t.selectProject },
                ...(projectsQuery.data ?? []).map((p) => ({ value: p.id, label: p.name })),
              ]}
            />
          </div>
        )}

        <nav className="flex-1 space-y-0.5 p-2 text-xs">
          {(
            [
              { kind: "overview", key: "navOverview", icon: LayoutDashboard },
              { kind: "projects", key: "navProjects", icon: FolderKanban },
              { kind: "targets", key: "navTargets", icon: Target },
              { kind: "datasets", key: "navDatasets", icon: Database },
              { kind: "runs", key: "navRuns", icon: Play },
              { kind: "providers", key: "navProviders", icon: Server },
            ] as const
          ).map(({ kind, key, icon: Icon }) => {
            const isActive = activeTab?.kind === kind;
            return (
              <button
                key={kind}
                type="button"
                data-testid={`nav-${kind}`}
                onClick={() => handleNav(kind, key)}
                className={`flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] transition-colors duration-150 ${isActive
                  ? "bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                  : "font-medium text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-muted)]/60 hover:text-[var(--ve-text-primary)]"
                  }`}
              >
                <Icon
                  strokeWidth={1.75}
                  className={`h-4 w-4 shrink-0 ${isActive ? "text-[var(--ve-text-primary)]" : "text-[var(--ve-text-muted)]"
                    }`}
                  aria-hidden="true"
                />
                {!sidebarCollapsed && <span>{t[key]}</span>}
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Main Content Area: IDE Tab Bar + Top Bar + Active View */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center justify-between border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-4">
          <div role="tablist" className="flex items-center gap-1 overflow-x-auto">
            {tabs.map((tab) => (
              <div
                key={tab.id}
                role="tab"
                aria-selected={tab.id === activeTab?.id}
                className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors duration-150 ${tab.id === activeTab?.id
                  ? "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)]"
                  : "border-transparent text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]"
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
                    className="rounded p-0.5 text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="relative flex items-center gap-2 text-xs">
            <SelectMenu
              size="sm"
              align="right"
              ariaLabel={t.language}
              value={locale}
              onChange={(val) => setLocale(val as Locale)}
              options={[
                { value: "vi", label: "VI" },
                { value: "en", label: "EN" },
              ]}
            />
            <SelectMenu
              size="sm"
              align="right"
              ariaLabel={t.theme}
              value={theme}
              onChange={(val) => setTheme(val as ThemeMode)}
              options={[
                { value: "system", label: t.themeSystem },
                { value: "light", label: t.themeLight },
              ]}
            />
            <button
              type="button"
              aria-label={t.notifications}
              onClick={() => setNotifOpen((v) => !v)}
              className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-muted)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)] focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent"
            >
              <Bell className="h-4 w-4" />
            </button>
            {notifOpen && (
              <div className="absolute top-10 right-0 z-30 w-64 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-3 text-xs shadow-md">
                <p className="font-semibold">{t.notifications}</p>
                <p className="mt-1.5 text-[var(--ve-text-muted)]">{t.noNotifications}</p>
              </div>
            )}
            <div className="border-l border-[var(--ve-border-default)] pl-2">
              <DropdownMenu
                triggerLabel={meQuery.data.username}
                trigger={
                  <span className="inline-flex items-center gap-1.5">
                    <User className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                    <span data-testid="signed-in-user">{meQuery.data.username}</span>
                    <ChevronDown className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                  </span>
                }
                items={[
                  {
                    id: "overview",
                    label: t.navOverview,
                    onSelect: () => handleNav("overview", "navOverview"),
                  },
                  {
                    id: "projects",
                    label: t.navProjects,
                    onSelect: () => handleNav("projects", "navProjects"),
                  },
                  {
                    id: "logout",
                    label: t.logoutButton,
                    danger: true,
                    onSelect: () => logoutMutation.mutate(),
                  },
                ]}
              />
            </div>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto bg-[var(--ve-bg-subtle)] p-5">
          {activeTab?.kind === "overview" && <OverviewView />}
          {activeTab?.kind === "projects" && <ProjectsView />}
          {activeTab?.kind === "targets" && <TargetsView />}
          {activeTab?.kind === "datasets" && <DatasetsView />}
          {activeTab?.kind === "runs" && <RunsView />}
          {activeTab?.kind === "providers" && <ProvidersView />}
        </main>
      </div>
    </div>
  );
}
