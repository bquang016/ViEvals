import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Database,
  FolderKanban,
  LayoutDashboard,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  PinOff,
  Play,
  Search,
  Server,
  Sparkles,
  Target,
  User,
  X,
} from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiClient, bootstrapCsrfToken, normalizeApiError } from "./api/client";
import { DatasetsView } from "./components/DatasetsView";
import { LoginPage } from "./components/LoginPage";
import { OverviewView } from "./components/OverviewView";
import { ProjectsView } from "./components/ProjectsView";
import { ProvidersView } from "./components/ProvidersView";
import { QuickTestWizard } from "./components/QuickTestWizard";
import { ReviewsView } from "./components/ReviewsView";
import { RunsView } from "./components/RunsView";
import { sceneBrandWordmark } from "./components/SceneToggle";
import { TargetsView } from "./components/TargetsView";
import { Button, DropdownMenu, Input, ModalDialog, SelectMenu, Tooltip, UiIcon } from "./components/ui";
import { messages, type Locale } from "./i18n/messages";
import {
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

const SECTION_TITLE_KEYS: Record<WorkspaceTabKind, string> = {
  overview: "navOverview",
  quick_test: "navQuickTest",
  projects: "navProjects",
  targets: "navTargets",
  datasets: "navDatasets",
  runs: "navRuns",
  reviews: "navReviews",
  providers: "navProviders",
};

export function App() {
  const queryClient = useQueryClient();
  const {
    locale,
    theme,
    scene,
    sidebarCollapsed,
    activeProjectId,
    activeSection,
    tabs,
    activeTabId,
    setLocale,
    setTheme,
    setCsrfToken,
    setCurrentUserId,
    toggleSidebar,
    setActiveProjectId,
    setActiveSection,
    promoteTab,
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
  const [tabMenuOpen, setTabMenuOpen] = useState(false);
  const [tabSearch, setTabSearch] = useState("");
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);
  const [visitedByProject, setVisitedByProject] = useState<{
    projectId: string | null;
    sections: WorkspaceTabKind[];
  }>({ projectId: activeProjectId, sections: [activeSection] });

  useEffect(() => {
    setVisitedByProject((prev) => {
      if (prev.projectId !== activeProjectId) {
        return { projectId: activeProjectId, sections: [activeSection] };
      }
      if (prev.sections.includes(activeSection)) return prev;
      return { ...prev, sections: [...prev.sections, activeSection] };
    });
  }, [activeProjectId, activeSection]);

  const [pendingCloseAction, setPendingCloseAction] = useState<
    | { type: "single"; tabId: string; dirtyLabels: string[] }
    | { type: "others"; keepTabId: string; dirtyLabels: string[] }
    | { type: "all"; dirtyLabels: string[] }
    | null
  >(null);

  const mainScrollRef = useRef<HTMLElement | null>(null);
  const tabScrollContainerRef = useRef<HTMLDivElement | null>(null);
  const tabMenuRef = useRef<HTMLDivElement | null>(null);
  const tabElementsRef = useRef<Map<string, HTMLDivElement>>(new Map());
  const scrollPositionsRef = useRef<Map<string, number>>(new Map());
  const activeViewKey = activeTabId ? `tab:${activeTabId}` : `sec:${activeSection}`;
  const prevViewKeyRef = useRef<string>(activeViewKey);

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

  // Preserve & restore per-view scroll position on switch (WS03)
  useEffect(() => {
    const el = mainScrollRef.current;
    if (!el) return;
    const prevKey = prevViewKeyRef.current;
    if (prevKey && prevKey !== activeViewKey) {
      scrollPositionsRef.current.set(prevKey, el.scrollTop);
    }
    el.scrollTop = scrollPositionsRef.current.get(activeViewKey) ?? 0;
    prevViewKeyRef.current = activeViewKey;
  }, [activeViewKey]);

  // Update horizontal tab overflow arrows
  const updateTabScrollState = useCallback(() => {
    const el = tabScrollContainerRef.current;
    if (!el) {
      setCanScrollLeft(false);
      setCanScrollRight(false);
      return;
    }
    setCanScrollLeft(el.scrollLeft > 2);
    setCanScrollRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  }, []);

  useEffect(() => {
    updateTabScrollState();
    const el = tabScrollContainerRef.current;
    if (!el) return undefined;
    el.addEventListener("scroll", updateTabScrollState, { passive: true });
    window.addEventListener("resize", updateTabScrollState);
    return () => {
      el.removeEventListener("scroll", updateTabScrollState);
      window.removeEventListener("resize", updateTabScrollState);
    };
  }, [tabs.length, sidebarCollapsed, updateTabScrollState]);

  // Auto-scroll active tab cleanly into view so it is NEVER clipped
  useEffect(() => {
    if (!activeTabId) return;
    const tabEl = tabElementsRef.current.get(activeTabId);
    if (tabEl && typeof tabEl.scrollIntoView === "function") {
      tabEl.scrollIntoView({ behavior: "smooth", inline: "nearest", block: "nearest" });
    }
    const timer = setTimeout(updateTabScrollState, 180);
    return () => clearTimeout(timer);
  }, [activeTabId, tabs.length, updateTabScrollState]);

  // Close tab switcher popover on outside click or Escape
  useEffect(() => {
    if (!tabMenuOpen) return undefined;
    const onDown = (e: MouseEvent) => {
      if (tabMenuRef.current && !tabMenuRef.current.contains(e.target as Node)) {
        setTabMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setTabMenuOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [tabMenuOpen]);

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

  const activeTab = useMemo(
    () => (activeTabId ? (tabs.find((tb) => tb.id === activeTabId) ?? null) : null),
    [tabs, activeTabId],
  );

  const tabDisplayLabel = useCallback(
    (tab: WorkspaceTab): string => (tab.label ? tab.label : (t[tab.titleKey] ?? tab.titleKey)),
    [t],
  );

  const filteredMenuTabs = useMemo(() => {
    const q = tabSearch.trim().toLowerCase();
    if (!q) return tabs;
    return tabs.filter((tb) => tabDisplayLabel(tb).toLowerCase().includes(q));
  }, [tabs, tabSearch, tabDisplayLabel]);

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
    scrollPositionsRef.current.delete(`tab:${tabId}`);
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
    for (const tb of toClose) scrollPositionsRef.current.delete(`tab:${tb.id}`);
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
    for (const tb of toClose) scrollPositionsRef.current.delete(`tab:${tb.id}`);
    closeAllTabs();
  };

  const confirmPendingClose = () => {
    if (!pendingCloseAction) return;
    if (pendingCloseAction.type === "single") {
      scrollPositionsRef.current.delete(`tab:${pendingCloseAction.tabId}`);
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

  const scrollTabsBy = (delta: number) => {
    tabScrollContainerRef.current?.scrollBy({ left: delta, behavior: "smooth" });
  };

  const activeProject =
    (projectsQuery.data ?? []).find((p) => p.id === activeProjectId) ?? null;
  const currentSectionLabel = t[SECTION_TITLE_KEYS[activeSection]] ?? activeSection;
  const closableUnpinnedCount = tabs.filter((tb) => tb.closable && !tb.pinned).length;
  const closableOtherUnpinnedCount = activeTab
    ? tabs.filter((tb) => tb.closable && !tb.pinned && tb.id !== activeTab.id).length
    : 0;
  const isQuickTestActive = activeTab
    ? activeTab.kind === "quick_test"
    : activeSection === "quick_test";

  const renderNavItem = ({
    kind,
    titleKey,
    icon: Icon,
  }: {
    kind: WorkspaceTabKind;
    titleKey: string;
    icon: typeof LayoutDashboard;
  }) => {
    const isActive = activeTab ? activeTab.kind === kind : activeSection === kind;
    const label = t[titleKey] ?? titleKey;
    const btn = (
      <button
        key={kind}
        type="button"
        data-testid={`nav-${kind}`}
        aria-label={sidebarCollapsed ? label : undefined}
        aria-current={isActive ? "page" : undefined}
        onClick={() => setActiveSection(kind)}
        className={`group relative flex h-8 cursor-pointer items-center rounded-md text-[13px] transition-colors duration-150 ${
          sidebarCollapsed ? "w-8 justify-center px-0" : "w-full gap-2.5 px-2.5"
        } ${
          isActive
            ? "bg-[var(--ve-bg-muted)] font-medium text-[var(--ve-text-primary)]"
            : "font-normal text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-muted)]/60 hover:text-[var(--ve-text-primary)]"
        }`}
      >
        {isActive && !sidebarCollapsed && (
          <span
            aria-hidden="true"
            className="absolute top-1.5 bottom-1.5 left-0 w-[2.5px] rounded-r-full bg-[var(--ve-text-primary)]"
          />
        )}
        <UiIcon
          icon={Icon}
          size="md"
          className={
            isActive
              ? "text-[var(--ve-text-primary)]"
              : "text-[var(--ve-text-muted)] transition-colors group-hover:text-[var(--ve-text-primary)]"
          }
        />
        {!sidebarCollapsed && <span className="truncate">{label}</span>}
      </button>
    );

    if (sidebarCollapsed) {
      return (
        <Tooltip key={kind} side="right" content={label} className="flex w-full justify-center">
          {btn}
        </Tooltip>
      );
    }
    return btn;
  };

  const isSectionMounted = (kind: WorkspaceTabKind) =>
    activeSection === kind ||
    (visitedByProject.projectId === activeProjectId && visitedByProject.sections.includes(kind));

  const projectOptions = (projectsQuery.data ?? []).map((p) => ({
    value: p.id,
    label: p.name,
    dotTone: (p.id === activeProjectId ? "pass" : "neutral") as "pass" | "neutral",
  }));

  return (
    <div className="flex min-h-screen bg-[var(--ve-bg-canvas)] text-[var(--ve-text-primary)]">
      {/* Collapsible Left Sidebar: 248px <-> 60px icon rail (Neon / Browserbase / Vercel pattern) */}
      <aside
        data-testid="app-sidebar"
        data-collapsed={sidebarCollapsed ? "true" : "false"}
        className={`sticky top-0 flex h-screen shrink-0 flex-col border-r border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] transition-[width] duration-150 ${
          sidebarCollapsed ? "w-[60px]" : "w-[248px]"
        }`}
      >
        {/* Top Brand Row */}
        <div
          className={`flex h-12 shrink-0 items-center px-3 ${
            sidebarCollapsed ? "justify-center" : "justify-between"
          }`}
        >
          {!sidebarCollapsed ? (
            <div className="flex min-w-0 items-center overflow-hidden">
              <img
                src={sceneBrandWordmark[scene]}
                alt={t.appName}
                className="h-7 w-auto max-w-[168px] shrink-0 object-contain"
              />
            </div>
          ) : (
            <Tooltip side="right" content={t.appName} className="flex justify-center">
              <button
                type="button"
                aria-label={t.navOverview}
                onClick={() => setActiveSection("overview")}
                className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-xs font-semibold text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-muted)]"
              >
                VE
              </button>
            </Tooltip>
          )}
        </div>

        {/* Primary Quick Action CTA */}
        <div className={`shrink-0 px-2.5 pb-2 ${sidebarCollapsed ? "flex justify-center" : ""}`}>
          {sidebarCollapsed ? (
            <Tooltip side="right" content={t.navQuickTest} className="flex justify-center">
              <Button
                size="sm"
                variant={isQuickTestActive ? "primary" : "secondary"}
                data-testid="nav-quick_test"
                aria-label={t.navQuickTest}
                onClick={() => setActiveSection("quick_test")}
                className="h-8 w-8 px-0"
              >
                <UiIcon icon={Sparkles} size="sm" />
              </Button>
            </Tooltip>
          ) : (
            <Button
              size="sm"
              variant={isQuickTestActive ? "primary" : "secondary"}
              data-testid="nav-quick_test"
              onClick={() => setActiveSection("quick_test")}
              className="w-full justify-start"
            >
              <UiIcon icon={Sparkles} size="sm" />
              <span className="truncate">{t.navQuickTest}</span>
            </Button>
          )}
        </div>

        {/* Project Switcher (kept outside scrolling nav to avoid scroll-triggered popover jitter) */}
        <div className="shrink-0 border-y border-[var(--ve-border-subtle)] px-2.5 py-2">
          {!sidebarCollapsed ? (
            <div className="space-y-1">
              <div className="px-1 text-[11px] font-medium text-[var(--ve-text-muted)]">
                {t.navProject}
              </div>
              <SelectMenu
                ariaLabel={t.selectProject}
                placeholder={t.selectProject}
                value={activeProjectId ?? ""}
                onChange={(val) => {
                  if (val && val !== activeProjectId) {
                    setActiveProjectId(val);
                  }
                }}
                className="w-full"
                options={
                  projectOptions.length > 0
                    ? projectOptions
                    : [{ value: "", label: t.noProjects, disabled: true }]
                }
              />
            </div>
          ) : (
            <div className="flex justify-center">
              <Tooltip
                side="right"
                content={
                  activeProject
                    ? `${t.navProject}: ${activeProject.name}`
                    : t.selectProject
                }
                className="flex justify-center"
              >
                <button
                  type="button"
                  aria-label={t.selectProject}
                  onClick={toggleSidebar}
                  className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[11px] font-semibold text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-muted)]"
                >
                  {(activeProject?.name ?? "P").slice(0, 1).toUpperCase()}
                </button>
              </Tooltip>
            </div>
          )}
        </div>

        {/* Grouped Navigation */}
        <nav
          aria-label={t.navGlobal}
          className={`min-h-0 flex-1 space-y-3 px-2.5 py-2.5 ${
            sidebarCollapsed ? "overflow-visible" : "overflow-y-auto"
          }`}
        >
          {/* Group 1: Workspace */}
          <div className={`flex flex-col gap-0.5 ${sidebarCollapsed ? "items-center" : ""}`}>
            {!sidebarCollapsed && (
              <div className="px-2.5 pb-1 text-[11px] font-medium text-[var(--ve-text-muted)]">
                {t.navGlobal}
              </div>
            )}
            {renderNavItem({ kind: "overview", titleKey: "navOverview", icon: LayoutDashboard })}
            {renderNavItem({ kind: "projects", titleKey: "navProjects", icon: FolderKanban })}
          </div>

          {/* Group 2: Active Project */}
          <div
            className={`flex flex-col gap-0.5 border-t border-[var(--ve-border-subtle)] pt-3 ${
              sidebarCollapsed ? "items-center" : ""
            }`}
          >
            {!sidebarCollapsed && (
              <div className="px-2.5 pb-1 text-[11px] font-medium text-[var(--ve-text-muted)]">
                {t.navProject}
              </div>
            )}
            {renderNavItem({ kind: "targets", titleKey: "navTargets", icon: Target })}
            {renderNavItem({ kind: "datasets", titleKey: "navDatasets", icon: Database })}
            {renderNavItem({ kind: "runs", titleKey: "navRuns", icon: Play })}
            {renderNavItem({ kind: "reviews", titleKey: "navReviews", icon: ClipboardCheck })}
          </div>

          {/* Group 3: System / Shared Configuration */}
          <div
            className={`flex flex-col gap-0.5 border-t border-[var(--ve-border-subtle)] pt-3 ${
              sidebarCollapsed ? "items-center" : ""
            }`}
          >
            {!sidebarCollapsed && (
              <div className="px-2.5 pb-1 text-[11px] font-medium text-[var(--ve-text-muted)]">
                {t.navSystem}
              </div>
            )}
            {renderNavItem({ kind: "providers", titleKey: "navProviders", icon: Server })}
          </div>
        </nav>

        {/* Grounded Footer Collapse Toggle (Neon pattern) */}
        <div
          className={`shrink-0 border-t border-[var(--ve-border-default)] p-2 ${
            sidebarCollapsed ? "flex justify-center" : ""
          }`}
        >
          <Tooltip
            side="right"
            content={sidebarCollapsed ? t.expandSidebar : t.collapseSidebar}
            className={sidebarCollapsed ? "flex justify-center" : "flex w-full"}
          >
            <button
              type="button"
              data-testid="toggle-sidebar"
              aria-label={sidebarCollapsed ? t.expandSidebar : t.collapseSidebar}
              onClick={toggleSidebar}
              className={`flex h-8 cursor-pointer items-center rounded-md text-xs font-medium text-[var(--ve-text-muted)] transition-colors hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)] ${
                sidebarCollapsed ? "w-8 justify-center px-0" : "w-full gap-2.5 px-2.5"
              }`}
            >
              <UiIcon
                icon={sidebarCollapsed ? PanelLeftOpen : PanelLeftClose}
                size="md"
              />
              {!sidebarCollapsed && <span className="truncate">{t.collapseSidebar}</span>}
            </button>
          </Tooltip>
        </div>
      </aside>

      {/* Main Content Area: Object-Only Top Tab Bar + Mounted Workspace */}
      <div className="flex min-w-0 flex-1 flex-col bg-[var(--ve-bg-canvas)]">
        <header className="flex h-12 items-center justify-between gap-2 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3">
          {/* Left: Current Section Anchor + Object-Only Scrollable Tab Strip (no ugly scrollbar) */}
          <div className="flex min-w-0 flex-1 items-center gap-1">
            <button
              type="button"
              data-testid="active-section-anchor"
              onClick={() => setActiveTab(null)}
              className={`flex h-7 shrink-0 cursor-pointer items-center rounded-md px-2 text-xs transition-colors ${
                !activeTab
                  ? "bg-[var(--ve-bg-canvas)] font-semibold text-[var(--ve-text-primary)] ring-1 ring-[var(--ve-border-default)]"
                  : "font-medium text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)]/60 hover:text-[var(--ve-text-primary)]"
              }`}
            >
              {currentSectionLabel}
            </button>

            {tabs.length > 0 && (
              <>
                <div className="mx-1 h-4 w-px shrink-0 bg-[var(--ve-border-default)]" />

                {canScrollLeft && (
                  <button
                    type="button"
                    aria-label={isVi ? "Cuộn tab sang trái" : "Scroll tabs left"}
                    onClick={() => scrollTabsBy(-180)}
                    className="flex h-7 w-6 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </button>
                )}

                <div
                  ref={tabScrollContainerRef}
                  role="tablist"
                  aria-label={isVi ? "Các tab đối tượng đang mở" : "Open object tabs"}
                  data-testid="workspace-tablist"
                  onWheel={(e) => {
                    if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
                      e.currentTarget.scrollLeft += e.deltaY;
                    }
                  }}
                  className="flex min-w-0 items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
                >
                  {tabs.map((tab, idx) => {
                    const isSelected = tab.id === activeTab?.id;
                    const display = tabDisplayLabel(tab);
                    const showActions = isSelected ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100";
                    return (
                      <div
                        key={tab.id}
                        ref={(node) => {
                          if (node) tabElementsRef.current.set(tab.id, node);
                          else tabElementsRef.current.delete(tab.id);
                        }}
                        role="tab"
                        tabIndex={isSelected ? 0 : -1}
                        aria-selected={isSelected}
                        data-testid={`workspace-tab-${tab.id}`}
                        data-pinned={tab.pinned ? "true" : "false"}
                        data-preview={tab.isPreview ? "true" : "false"}
                        data-dirty={tab.dirty ? "true" : "false"}
                        onKeyDown={(e) => handleTabKeyDown(e, idx, tab)}
                        className={`group flex h-8 max-w-[220px] shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition-colors duration-150 ${
                          isSelected
                            ? "border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] text-[var(--ve-text-primary)]"
                            : "border-transparent text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)]/60 hover:text-[var(--ve-text-primary)]"
                        }`}
                      >
                        {tab.pinned && (
                          <Pin
                            className="h-3 w-3 shrink-0 text-[var(--ve-brand-fg)]"
                            aria-hidden="true"
                          />
                        )}
                        <button
                          type="button"
                          onClick={() => setActiveTab(tab.id)}
                          onDoubleClick={() => promoteTab(tab.id)}
                          className={`cursor-pointer truncate text-left ${tab.isPreview ? "italic" : ""}`}
                          title={
                            tab.isPreview
                              ? isVi
                                ? `${display} (Tab xem tạm — bấm đúp hoặc ghim để giữ lại)`
                                : `${display} (Preview tab — double-click or pin to keep)`
                              : display
                          }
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
                          <div className={`flex shrink-0 items-center gap-0.5 transition-opacity ${showActions}`}>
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
                              className="cursor-pointer rounded p-0.5 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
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

                {canScrollRight && (
                  <button
                    type="button"
                    aria-label={isVi ? "Cuộn tab sang phải" : "Scroll tabs right"}
                    onClick={() => scrollTabsBy(180)}
                    className="flex h-7 w-6 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                )}

                {/* Structured Tab Switcher & Actions Popover (active checkmark, search, divider) */}
                <div ref={tabMenuRef} className="relative shrink-0">
                  <button
                    type="button"
                    data-testid="tab-overflow-trigger"
                    aria-expanded={tabMenuOpen}
                    aria-label={isVi ? "Danh sách & thao tác tab" : "Open tabs & actions"}
                    onClick={() => {
                      setTabSearch("");
                      setTabMenuOpen((v) => !v);
                    }}
                    className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-2 text-xs text-[var(--ve-text-muted)] hover:border-[var(--ve-border-strong)] hover:text-[var(--ve-text-primary)]"
                  >
                    <MoreHorizontal className="h-3.5 w-3.5" />
                    <span className="font-mono text-[11px] tabular-nums">{tabs.length}</span>
                  </button>

                  {tabMenuOpen && (
                    <div
                      data-testid="tab-overflow-popover"
                      className="absolute top-9 right-0 z-40 w-64 rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-1.5 text-xs shadow-[var(--ve-shadow-md)]"
                    >
                      {tabs.length >= 4 && (
                        <div className="relative mb-1.5 px-1 pt-0.5">
                          <Search className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
                          <Input
                            value={tabSearch}
                            onChange={(e) => setTabSearch(e.target.value)}
                            placeholder={isVi ? "Tìm tab đang mở..." : "Search open tabs..."}
                            className="h-7 pl-7 text-xs"
                            aria-label={isVi ? "Tìm tab đang mở" : "Search open tabs"}
                          />
                        </div>
                      )}

                      <div className="max-h-52 space-y-0.5 overflow-y-auto">
                        {filteredMenuTabs.map((tb) => {
                          const isCurrent = tb.id === activeTab?.id;
                          return (
                            <button
                              key={tb.id}
                              type="button"
                              data-testid={`tab-menu-item-${tb.id}`}
                              onClick={() => {
                                setActiveTab(tb.id);
                                setTabMenuOpen(false);
                              }}
                              className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left transition-colors ${
                                isCurrent
                                  ? "bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                                  : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                <span className="w-3.5 shrink-0">
                                  {isCurrent && (
                                    <Check
                                      className="h-3.5 w-3.5 text-[var(--ve-text-primary)]"
                                      aria-hidden="true"
                                    />
                                  )}
                                </span>
                                {tb.pinned && (
                                  <Pin className="h-3 w-3 shrink-0 text-[var(--ve-brand-fg)]" />
                                )}
                                <span className={`truncate ${tb.isPreview ? "italic" : ""}`}>
                                  {tabDisplayLabel(tb)}
                                </span>
                              </span>
                              {tb.dirty && (
                                <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--ve-status-warning)]" />
                              )}
                            </button>
                          );
                        })}
                        {filteredMenuTabs.length === 0 && (
                          <div className="px-2 py-2 text-center text-[11px] text-[var(--ve-text-muted)]">
                            {isVi ? "Không tìm thấy tab phù hợp" : "No matching tabs"}
                          </div>
                        )}
                      </div>

                      {/* Clear Divider separating tab list from actions */}
                      <div
                        data-testid="tab-menu-divider"
                        className="my-1.5 border-t border-[var(--ve-border-default)]"
                      />

                      <div className="space-y-0.5">
                        {activeTab?.closable && (
                          <button
                            type="button"
                            onClick={() => {
                              togglePinTab(activeTab.id);
                              setTabMenuOpen(false);
                            }}
                            className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]"
                          >
                            {activeTab.pinned ? (
                              <PinOff className="h-3.5 w-3.5" />
                            ) : (
                              <Pin className="h-3.5 w-3.5" />
                            )}
                            <span>
                              {activeTab.pinned
                                ? isVi
                                  ? "Bỏ ghim tab đang mở"
                                  : "Unpin active tab"
                                : isVi
                                  ? "Ghim tab đang mở"
                                  : "Pin active tab"}
                            </span>
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={closableOtherUnpinnedCount === 0}
                          onClick={() => {
                            if (activeTab) requestCloseOtherTabs(activeTab.id);
                            setTabMenuOpen(false);
                          }}
                          className="flex w-full cursor-pointer items-center rounded-lg px-2 py-1.5 text-left text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)] disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          {isVi ? "Đóng các tab khác" : "Close other tabs"}
                        </button>
                        <button
                          type="button"
                          disabled={closableUnpinnedCount === 0}
                          onClick={() => {
                            requestCloseAllTabs();
                            setTabMenuOpen(false);
                          }}
                          className="flex w-full cursor-pointer items-center rounded-lg px-2 py-1.5 text-left text-[var(--ve-danger-text)] hover:bg-[var(--ve-danger-bg)] disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          {isVi ? "Đóng tất cả tab chưa ghim" : "Close all unpinned tabs"}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </>
            )}
          </div>

          <div className="relative flex shrink-0 items-center gap-2 text-xs">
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
                    <ChevronDown
                      className="h-3.5 w-3.5 text-[var(--ve-text-muted)]"
                      aria-hidden="true"
                    />
                  </span>
                }
                items={[
                  {
                    id: "overview",
                    label: t.navOverview,
                    onSelect: () => setActiveSection("overview"),
                  },
                  {
                    id: "projects",
                    label: t.navProjects,
                    onSelect: () => setActiveSection("projects"),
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
          {/* Primary Sidebar Section Views (mounted on visit per project to avoid multi-view remount freeze) */}
          {isSectionMounted("overview") && (
            <div
              data-testid="section-panel-overview"
              className={!activeTab && activeSection === "overview" ? "block min-w-0" : "hidden"}
            >
              <OverviewView />
            </div>
          )}
          {isSectionMounted("quick_test") && (
            <div
              key={`sec-quick-test-${activeProjectId ?? "none"}`}
              data-testid="section-panel-quick_test"
              className={!activeTab && activeSection === "quick_test" ? "block min-w-0" : "hidden"}
            >
              <QuickTestWizard />
            </div>
          )}
          {isSectionMounted("projects") && (
            <div
              data-testid="section-panel-projects"
              className={!activeTab && activeSection === "projects" ? "block min-w-0" : "hidden"}
            >
              <ProjectsView />
            </div>
          )}
          {isSectionMounted("targets") && (
            <div
              data-testid="section-panel-targets"
              className={!activeTab && activeSection === "targets" ? "block min-w-0" : "hidden"}
            >
              <TargetsView />
            </div>
          )}
          {isSectionMounted("datasets") && (
            <div
              key={`sec-datasets-${activeProjectId ?? "none"}`}
              data-testid="section-panel-datasets"
              className={!activeTab && activeSection === "datasets" ? "block min-w-0" : "hidden"}
            >
              <DatasetsView />
            </div>
          )}
          {isSectionMounted("runs") && (
            <div
              key={`sec-runs-${activeProjectId ?? "none"}`}
              data-testid="section-panel-runs"
              className={!activeTab && activeSection === "runs" ? "block min-w-0" : "hidden"}
            >
              <RunsView tabId="__section_runs__" isTabActive={!activeTab && activeSection === "runs"} />
            </div>
          )}
          {isSectionMounted("reviews") && (
            <div
              key={`sec-reviews-${activeProjectId ?? "none"}`}
              data-testid="section-panel-reviews"
              className={!activeTab && activeSection === "reviews" ? "block min-w-0" : "hidden"}
            >
              <ReviewsView />
            </div>
          )}
          {isSectionMounted("providers") && (
            <div
              data-testid="section-panel-providers"
              className={!activeTab && activeSection === "providers" ? "block min-w-0" : "hidden"}
            >
              <ProvidersView />
            </div>
          )}

          {/* Open Object Tabs (Specific Runs, etc.) */}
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
                {tab.kind === "runs" && (
                  <RunsView
                    tabId={tab.id}
                    isTabActive={isActive}
                    initialRunId={tab.resourceId}
                  />
                )}
                {tab.kind === "datasets" && <DatasetsView tabId={tab.id} />}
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
