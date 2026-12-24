import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  ChevronDown,
  Database,
  FolderKanban,
  LayoutDashboard,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  PinOff,
  Play,
  Server,
  Target,
  User,
  X,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { apiClient, bootstrapCsrfToken, normalizeApiError } from "./api/client";
import { DatasetsView } from "./components/DatasetsView";
import { LoginPage } from "./components/LoginPage";
import { OverviewView } from "./components/OverviewView";
import { ProjectsView } from "./components/ProjectsView";
import { ProvidersView } from "./components/ProvidersView";
import { RunsView } from "./components/RunsView";
import { sceneBrandWordmark } from "./components/SceneToggle";
import { TargetsView } from "./components/TargetsView";
import { Button, DropdownMenu, ModalDialog, SelectMenu, Tooltip } from "./components/ui";
import { messages, type Locale } from "./i18n/messages";
import {
  buildCanonicalTabId,
  useAppStore,
  type ThemeMode,
  type WorkspaceTab,
  type WorkspaceTabKind,
} from "./store/useAppStore";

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
    setCurrentUserId,
    toggleSidebar,
    setActiveProjectId,
    openTab,
    closeTab,
    closeOtherTabs,
    closeAllTabs,
    togglePinTab,
    setActiveTab,
    resetWorkspace,
  } = useAppStore();
  const t = messages[locale];
  const isVi = locale === "vi";

  const [loginError, setLoginError] = useState<string | null>(null);
  const [notifOpen, setNotifOpen] = useState(false);
  const [pendingCloseAction, setPendingCloseAction] = useState<
    | { type: "single"; tabId: string; dirtyLabels: string[] }
    | { type: "others"; keepTabId: string; dirtyLabels: string[] }
    | { type: "all"; dirtyLabels: string[] }
    | null
  >(null);

  const mainScrollRef = useRef<HTMLElement | null>(null);
  const tabScrollPositionsRef = useRef<Map<string, number>>(new Map());
  const prevActiveTabIdRef = useRef<string>(activeTabId);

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
    setCurrentUserId(meQuery.data?.id ?? null);
  }, [meQuery.data?.id, setCurrentUserId]);

  // Preserve & restore per-tab scroll position on tab switch (WS03)
  useEffect(() => {
    const el = mainScrollRef.current;
    if (!el) return;
    const prevId = prevActiveTabIdRef.current;
    if (prevId && prevId !== activeTabId) {
      tabScrollPositionsRef.current.set(prevId, el.scrollTop);
    }
    const saved = tabScrollPositionsRef.current.get(activeTabId) ?? 0;
    el.scrollTop = saved;
    prevActiveTabIdRef.current = activeTabId;
  }, [activeTabId]);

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

  const tabDisplayLabel = (tab: WorkspaceTab): string =>
    tab.label ? tab.label : (t[tab.titleKey] ?? tab.titleKey);

  const handleNav = (kind: WorkspaceTabKind, titleKey: string) => {
    const id = buildCanonicalTabId(kind, activeProjectId);
    openTab({
      id,
      kind,
      titleKey,
      projectId:
        kind === "targets" || kind === "datasets" || kind === "runs"
          ? (activeProjectId ?? undefined)
          : undefined,
      closable: kind !== "overview",
    });
  };

  const requestCloseTab = (tabId: string) => {
    const target = tabs.find((tb) => tb.id === tabId);
    if (!target || !target.closable) return;
    if (target.dirty) {
      setPendingCloseAction({
        type: "single",
        tabId,
        dirtyLabels: [tabDisplayLabel(target)],
      });
      return;
    }
    tabScrollPositionsRef.current.delete(tabId);
    closeTab(tabId);
  };

  const requestCloseOtherTabs = (keepTabId: string) => {
    const toClose = tabs.filter((tb) => tb.closable && !tb.pinned && tb.id !== keepTabId);
    if (toClose.length === 0) return;
    const dirtyOnes = toClose.filter((tb) => tb.dirty);
    if (dirtyOnes.length > 0) {
      setPendingCloseAction({
        type: "others",
        keepTabId,
        dirtyLabels: dirtyOnes.map(tabDisplayLabel),
      });
      return;
    }
    for (const tb of toClose) tabScrollPositionsRef.current.delete(tb.id);
    closeOtherTabs(keepTabId);
  };

  const requestCloseAllTabs = () => {
    const toClose = tabs.filter((tb) => tb.closable && !tb.pinned);
    if (toClose.length === 0) return;
    const dirtyOnes = toClose.filter((tb) => tb.dirty);
    if (dirtyOnes.length > 0) {
      setPendingCloseAction({
        type: "all",
        dirtyLabels: dirtyOnes.map(tabDisplayLabel),
      });
      return;
    }
    for (const tb of toClose) tabScrollPositionsRef.current.delete(tb.id);
    closeAllTabs();
  };

  const confirmPendingClose = () => {
    if (!pendingCloseAction) return;
    if (pendingCloseAction.type === "single") {
      tabScrollPositionsRef.current.delete(pendingCloseAction.tabId);
      closeTab(pendingCloseAction.tabId);
    } else if (pendingCloseAction.type === "others") {
      closeOtherTabs(pendingCloseAction.keepTabId);
    } else {
      closeAllTabs();
    }
    setPendingCloseAction(null);
  };

  const handleTabKeyDown = (e: React.KeyboardEvent, idx: number, tab: WorkspaceTab) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      const next = tabs[(idx + 1) % tabs.length];
      if (next) setActiveTab(next.id);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      const prev = tabs[(idx - 1 + tabs.length) % tabs.length];
      if (prev) setActiveTab(prev.id);
    } else if (e.key === "Home") {
      e.preventDefault();
      if (tabs[0]) setActiveTab(tabs[0].id);
    } else if (e.key === "End") {
      e.preventDefault();
      const last = tabs[tabs.length - 1];
      if (last) setActiveTab(last.id);
    } else if (e.key === "Delete" && tab.closable) {
      e.preventDefault();
      requestCloseTab(tab.id);
    }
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

      {/* Main Content Area: Flat Linear/Postman IDE Tab Bar + Mounted Multi-Tab Workspace */}
      <div className="flex min-w-0 flex-1 flex-col bg-[var(--ve-bg-canvas)]">
        <header className="flex h-11 items-center justify-between gap-2 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3">
          <div className="flex min-w-0 flex-1 items-center gap-1">
            <div
              role="tablist"
              aria-label={isVi ? "Các tab đang mở" : "Open workspace tabs"}
              data-testid="workspace-tablist"
              className="flex min-w-0 items-center gap-0.5 overflow-x-auto"
            >
              {tabs.map((tab, idx) => {
                const isSelected = tab.id === activeTab?.id;
                const display = tabDisplayLabel(tab);
                return (
                  <div
                    key={tab.id}
                    role="tab"
                    tabIndex={isSelected ? 0 : -1}
                    aria-selected={isSelected}
                    data-testid={`workspace-tab-${tab.id}`}
                    data-pinned={tab.pinned ? "true" : "false"}
                    data-dirty={tab.dirty ? "true" : "false"}
                    onKeyDown={(e) => handleTabKeyDown(e, idx, tab)}
                    className={`group flex h-8 max-w-[230px] shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition-colors duration-150 ${
                      isSelected
                        ? "border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] text-[var(--ve-text-primary)]"
                        : "border-transparent text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)]/60 hover:text-[var(--ve-text-primary)]"
                    }`}
                  >
                    {tab.pinned && tab.id !== "overview" && (
                      <Pin
                        className="h-3 w-3 shrink-0 text-[var(--ve-brand-fg)]"
                        aria-hidden="true"
                      />
                    )}
                    <button
                      type="button"
                      onClick={() => setActiveTab(tab.id)}
                      className="cursor-pointer truncate text-left"
                      title={display}
                    >
                      {display}
                    </button>
                    {tab.dirty && (
                      <span
                        data-testid={`tab-dirty-dot-${tab.id}`}
                        title={isVi ? "Có thay đổi chưa lưu" : "Unsaved changes"}
                        className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--ve-status-warning)]"
                      />
                    )}
                    {tab.closable && (
                      <div className="flex shrink-0 items-center gap-0.5">
                        <button
                          type="button"
                          data-testid={`pin-tab-${tab.id}`}
                          aria-label={
                            tab.pinned
                              ? isVi
                                ? `Bỏ ghim tab ${display}`
                                : `Unpin tab ${display}`
                              : isVi
                                ? `Ghim tab ${display}`
                                : `Pin tab ${display}`
                          }
                          onClick={(e) => {
                            e.stopPropagation();
                            togglePinTab(tab.id);
                          }}
                          className="cursor-pointer rounded p-0.5 text-[var(--ve-text-muted)] opacity-60 hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)] hover:opacity-100"
                        >
                          {tab.pinned ? (
                            <PinOff className="h-3 w-3" />
                          ) : (
                            <Pin className="h-3 w-3" />
                          )}
                        </button>
                        <button
                          type="button"
                          data-testid={`close-tab-${tab.id}`}
                          aria-label={`${t.closeTab}: ${display}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            requestCloseTab(tab.id);
                          }}
                          className="cursor-pointer rounded p-0.5 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Tab Overflow & Bulk Actions Menu (WS04) */}
            <DropdownMenu
              align="left"
              triggerLabel={isVi ? "Quản lý tab" : "Tab actions & overflow"}
              trigger={
                <span
                  data-testid="tab-overflow-trigger"
                  className="inline-flex items-center gap-1 text-[var(--ve-text-muted)]"
                >
                  <MoreHorizontal className="h-3.5 w-3.5" />
                  <span className="font-mono text-[10px] tabular-nums">{tabs.length}</span>
                </span>
              }
              items={[
                ...tabs.map((tb) => ({
                  id: `jump-${tb.id}`,
                  label: `${tb.pinned && tb.id !== "overview" ? "📌 " : ""}${tabDisplayLabel(tb)}${tb.dirty ? " •" : ""}`,
                  onSelect: () => setActiveTab(tb.id),
                })),
                ...(activeTab?.closable
                  ? [
                      {
                        id: "toggle-pin-active",
                        label: activeTab.pinned
                          ? isVi
                            ? "Bỏ ghim tab đang mở"
                            : "Unpin active tab"
                          : isVi
                            ? "Ghim tab đang mở"
                            : "Pin active tab",
                        onSelect: () => togglePinTab(activeTab.id),
                      },
                    ]
                  : []),
                {
                  id: "close-others",
                  label: isVi ? "Đóng các tab khác" : "Close other tabs",
                  disabled: tabs.filter((tb) => tb.closable && !tb.pinned && tb.id !== activeTab?.id)
                    .length === 0,
                  onSelect: () => {
                    if (activeTab) requestCloseOtherTabs(activeTab.id);
                  },
                },
                {
                  id: "close-all",
                  label: isVi ? "Đóng tất cả tab chưa ghim" : "Close all unpinned tabs",
                  danger: true,
                  disabled: tabs.filter((tb) => tb.closable && !tb.pinned).length === 0,
                  onSelect: requestCloseAllTabs,
                },
              ]}
            />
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

        <main
          ref={mainScrollRef}
          className="flex-1 overflow-y-auto bg-[var(--ve-bg-canvas)] px-4 py-3"
        >
          {tabs.map((tab) => {
            const isActive = tab.id === activeTab?.id;
            return (
              <div
                key={tab.id}
                role="tabpanel"
                aria-hidden={!isActive}
                data-testid={`tabpanel-${tab.id}`}
                className={isActive ? "block min-w-0" : "hidden"}
              >
                {tab.kind === "overview" && <OverviewView />}
                {tab.kind === "projects" && <ProjectsView />}
                {tab.kind === "targets" && <TargetsView />}
                {tab.kind === "datasets" && <DatasetsView tabId={tab.id} />}
                {tab.kind === "runs" && (
                  <RunsView
                    tabId={tab.id}
                    isTabActive={isActive}
                    initialRunId={tab.resourceId}
                  />
                )}
                {tab.kind === "providers" && <ProvidersView />}
              </div>
            );
          })}
        </main>

        {/* Dirty Tab Unsaved Changes Confirmation Dialog (WS03 / WS04) */}
        <ModalDialog
          open={Boolean(pendingCloseAction)}
          onOpenChange={(open) => {
            if (!open) setPendingCloseAction(null);
          }}
          title={isVi ? "Tab đang có thay đổi chưa lưu" : "Unsaved changes in tab"}
          description={
            isVi
              ? `Đóng tab sau có thể làm mất dữ liệu đang nhập: ${pendingCloseAction?.dirtyLabels.join(", ") ?? ""}. Bạn có chắc muốn tiếp tục?`
              : `Closing the following tab(s) may discard unsaved form edits: ${pendingCloseAction?.dirtyLabels.join(", ") ?? ""}. Continue?`
          }
        >
          <div className="flex justify-end gap-2 pt-2" data-testid="dirty-tab-confirm-dialog">
            <Button
              size="sm"
              variant="secondary"
              data-testid="cancel-dirty-tab-close"
              onClick={() => setPendingCloseAction(null)}
            >
              {isVi ? "Quay lại" : "Cancel"}
            </Button>
            <Button
              size="sm"
              variant="danger"
              data-testid="confirm-dirty-tab-close"
              onClick={confirmPendingClose}
            >
              {isVi ? "Đóng và bỏ thay đổi" : "Close & Discard"}
            </Button>
          </div>
        </ModalDialog>
      </div>
    </div>
  );
}
