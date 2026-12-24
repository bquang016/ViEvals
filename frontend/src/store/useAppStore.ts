import { create } from "zustand";
import type { Locale } from "../i18n/messages";

export type ThemeMode = "system" | "light";
export type WorkspaceScene = "default" | "christmas";

export type WorkspaceTabKind =
  | "overview"
  | "projects"
  | "targets"
  | "datasets"
  | "runs"
  | "providers";

const VALID_TAB_KINDS = new Set<WorkspaceTabKind>([
  "overview",
  "projects",
  "targets",
  "datasets",
  "runs",
  "providers",
]);

export interface WorkspaceTab {
  /** Canonical tab identity scoped to project/resource (WS01). */
  id: string;
  kind: WorkspaceTabKind;
  titleKey: string;
  /** Optional safe display label (e.g. Run name or Dataset name — never raw payload/secrets). */
  label?: string;
  projectId?: string;
  resourceId?: string;
  closable: boolean;
  pinned?: boolean;
  /** In-memory only dirty flag; NEVER persisted to browser storage (WS03/WS05). */
  dirty?: boolean;
}

interface PersistedWorkspaceTab {
  id: string;
  kind: WorkspaceTabKind;
  titleKey: string;
  label?: string;
  projectId?: string;
  resourceId?: string;
  closable: boolean;
  pinned?: boolean;
}

interface PersistedWorkspaceState {
  tabs: PersistedWorkspaceTab[];
  activeTabId: string;
}

export const THEME_STORAGE_KEY = "vieval_theme_mode";
const SCENE_STORAGE_KEY = "vieval_login_scene";
const HOLIDAY_DISMISSED_KEY = "vieval_holiday_banner_dismissed";
const WORKSPACE_STORAGE_PREFIX = "vieval_workspace_tabs_v1";

function workspaceStorageKey(userId: string, projectId: string | null): string {
  return `${WORKSPACE_STORAGE_PREFIX}:${userId}:${projectId || "_none"}`;
}

function loadInitialScene(): WorkspaceScene {
  if (typeof window === "undefined") return "christmas";
  return window.localStorage.getItem(SCENE_STORAGE_KEY) === "default" ? "default" : "christmas";
}

function loadHolidayDismissed(): boolean {
  return typeof window !== "undefined" && window.localStorage.getItem(HOLIDAY_DISMISSED_KEY) === "1";
}

export function normalizeThemeMode(raw: string | null | undefined): ThemeMode {
  if (raw === "light") return "light";
  // Legacy "dark" preference or unknown values migrate cleanly to "system" (ADD-UX02-V2).
  return "system";
}

function loadInitialTheme(): ThemeMode {
  if (typeof window === "undefined" || typeof window.localStorage === "undefined") {
    return "system";
  }
  const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
  const normalized = normalizeThemeMode(stored);
  if (stored && stored !== normalized) {
    window.localStorage.setItem(THEME_STORAGE_KEY, normalized);
  }
  return normalized;
}

export const DEFAULT_OVERVIEW_TAB: WorkspaceTab = {
  id: "overview",
  kind: "overview",
  titleKey: "navOverview",
  closable: false,
  pinned: true,
};

function sanitizeTabForPersistence(tab: WorkspaceTab): PersistedWorkspaceTab {
  return {
    id: tab.id,
    kind: tab.kind,
    titleKey: tab.titleKey,
    ...(tab.label ? { label: tab.label.slice(0, 80) } : {}),
    ...(tab.projectId ? { projectId: tab.projectId } : {}),
    ...(tab.resourceId ? { resourceId: tab.resourceId } : {}),
    closable: tab.closable,
    pinned: Boolean(tab.pinned),
  };
}

function persistWorkspaceForScope(
  userId: string | null,
  projectId: string | null,
  tabs: WorkspaceTab[],
  activeTabId: string,
): void {
  if (!userId || typeof window === "undefined" || typeof window.localStorage === "undefined") {
    return;
  }
  try {
    const payload: PersistedWorkspaceState = {
      tabs: tabs.map(sanitizeTabForPersistence),
      activeTabId,
    };
    window.localStorage.setItem(workspaceStorageKey(userId, projectId), JSON.stringify(payload));
  } catch {
    // Ignore storage quota errors in local-first MVP
  }
}

function loadPersistedWorkspaceForScope(
  userId: string,
  projectId: string | null,
): { tabs: WorkspaceTab[]; activeTabId: string } {
  const fallback = { tabs: [DEFAULT_OVERVIEW_TAB], activeTabId: DEFAULT_OVERVIEW_TAB.id };
  if (typeof window === "undefined" || typeof window.localStorage === "undefined") {
    return fallback;
  }
  try {
    const raw = window.localStorage.getItem(workspaceStorageKey(userId, projectId));
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<PersistedWorkspaceState>;
    if (!parsed || !Array.isArray(parsed.tabs)) return fallback;

    const seen = new Set<string>([DEFAULT_OVERVIEW_TAB.id]);
    const restored: WorkspaceTab[] = [DEFAULT_OVERVIEW_TAB];

    for (const item of parsed.tabs) {
      if (!item || typeof item !== "object") continue;
      if (typeof item.id !== "string" || !item.id || seen.has(item.id)) continue;
      if (!VALID_TAB_KINDS.has(item.kind as WorkspaceTabKind)) continue;
      // Enforce strict project isolation on restored tabs (WS05)
      if (item.projectId && item.projectId !== projectId) continue;
      seen.add(item.id);
      restored.push({
        id: item.id,
        kind: item.kind as WorkspaceTabKind,
        titleKey: typeof item.titleKey === "string" ? item.titleKey : "navOverview",
        label: typeof item.label === "string" ? item.label.slice(0, 80) : undefined,
        projectId: typeof item.projectId === "string" ? item.projectId : undefined,
        resourceId: typeof item.resourceId === "string" ? item.resourceId : undefined,
        closable: item.id !== DEFAULT_OVERVIEW_TAB.id && item.closable !== false,
        pinned: Boolean(item.pinned),
        dirty: false,
      });
    }

    const activeValid =
      typeof parsed.activeTabId === "string" && restored.some((t) => t.id === parsed.activeTabId);
    return {
      tabs: sortPinnedTabs(restored),
      activeTabId: activeValid ? (parsed.activeTabId as string) : DEFAULT_OVERVIEW_TAB.id,
    };
  } catch {
    return fallback;
  }
}

function sortPinnedTabs(tabs: WorkspaceTab[]): WorkspaceTab[] {
  const overview = tabs.filter((t) => t.id === DEFAULT_OVERVIEW_TAB.id);
  const pinned = tabs.filter((t) => t.id !== DEFAULT_OVERVIEW_TAB.id && t.pinned);
  const regular = tabs.filter((t) => t.id !== DEFAULT_OVERVIEW_TAB.id && !t.pinned);
  return [...(overview.length > 0 ? overview : [DEFAULT_OVERVIEW_TAB]), ...pinned, ...regular];
}

export function buildCanonicalTabId(
  kind: WorkspaceTabKind,
  projectId?: string | null,
  resourceId?: string | null,
): string {
  if (kind === "overview" || kind === "projects" || kind === "providers") {
    return kind;
  }
  const scope = projectId ? `p:${projectId}:` : "";
  if (resourceId) {
    return `${scope}${kind}:${resourceId}`;
  }
  return `${scope}${kind}`;
}

interface AppState {
  locale: Locale;
  theme: ThemeMode;
  scene: WorkspaceScene;
  holidayBannerDismissed: boolean;
  csrfToken: string | null;
  currentUserId: string | null;
  sidebarCollapsed: boolean;
  activeProjectId: string | null;
  tabs: WorkspaceTab[];
  activeTabId: string;
  setLocale: (locale: Locale) => void;
  setTheme: (theme: ThemeMode) => void;
  setScene: (scene: WorkspaceScene) => void;
  dismissHolidayBanner: () => void;
  setCsrfToken: (token: string | null) => void;
  setCurrentUserId: (userId: string | null) => void;
  toggleSidebar: () => void;
  setActiveProjectId: (projectId: string | null) => void;
  openTab: (tab: WorkspaceTab) => void;
  closeTab: (tabId: string) => void;
  closeOtherTabs: (keepTabId: string) => void;
  closeAllTabs: () => void;
  togglePinTab: (tabId: string) => void;
  setTabDirty: (tabId: string, dirty: boolean) => void;
  setActiveTab: (tabId: string) => void;
  resetWorkspace: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  locale: "vi",
  theme: loadInitialTheme(),
  scene: loadInitialScene(),
  holidayBannerDismissed: loadHolidayDismissed(),
  csrfToken: null,
  currentUserId: null,
  sidebarCollapsed: false,
  activeProjectId: null,
  tabs: [DEFAULT_OVERVIEW_TAB],
  activeTabId: DEFAULT_OVERVIEW_TAB.id,
  setLocale: (locale) => set({ locale }),
  setTheme: (theme) => {
    const normalized = normalizeThemeMode(theme);
    if (typeof window !== "undefined" && typeof window.localStorage !== "undefined") {
      window.localStorage.setItem(THEME_STORAGE_KEY, normalized);
    }
    set({ theme: normalized });
  },
  setScene: (scene) => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(SCENE_STORAGE_KEY, scene);
      if (scene === "christmas") window.localStorage.removeItem(HOLIDAY_DISMISSED_KEY);
    }
    set({ scene, ...(scene === "christmas" ? { holidayBannerDismissed: false } : {}) });
  },
  dismissHolidayBanner: () => {
    if (typeof window !== "undefined") window.localStorage.setItem(HOLIDAY_DISMISSED_KEY, "1");
    set({ holidayBannerDismissed: true });
  },
  setCsrfToken: (csrfToken) => set({ csrfToken }),
  setCurrentUserId: (userId) =>
    set((s) => {
      if (s.currentUserId === userId) return s;
      if (!userId) {
        return {
          currentUserId: null,
          tabs: [DEFAULT_OVERVIEW_TAB],
          activeTabId: DEFAULT_OVERVIEW_TAB.id,
        };
      }
      const restored = loadPersistedWorkspaceForScope(userId, s.activeProjectId);
      return {
        currentUserId: userId,
        tabs: restored.tabs,
        activeTabId: restored.activeTabId,
      };
    }),
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  setActiveProjectId: (nextProjectId) =>
    set((s) => {
      if (s.activeProjectId === nextProjectId) return s;
      // Save current project's tabs before switching, then restore target project's tabs (WS03/WS05)
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, s.tabs, s.activeTabId);
      if (s.currentUserId) {
        const restored = loadPersistedWorkspaceForScope(s.currentUserId, nextProjectId);
        return {
          activeProjectId: nextProjectId,
          tabs: restored.tabs,
          activeTabId: restored.activeTabId,
        };
      }
      // Without authenticated userId (e.g. unit test), filter out tabs belonging to another project
      const kept = s.tabs.filter((t) => !t.projectId || t.projectId === nextProjectId);
      const nextTabs = sortPinnedTabs(kept.length > 0 ? kept : [DEFAULT_OVERVIEW_TAB]);
      const activeStillPresent = nextTabs.some((t) => t.id === s.activeTabId);
      return {
        activeProjectId: nextProjectId,
        tabs: nextTabs,
        activeTabId: activeStillPresent ? s.activeTabId : DEFAULT_OVERVIEW_TAB.id,
      };
    }),
  openTab: (tab) =>
    set((s) => {
      const existing = s.tabs.find((t) => t.id === tab.id);
      const nextTabs = existing
        ? s.tabs.map((t) =>
            t.id === tab.id ? { ...t, label: tab.label ?? t.label } : t,
          )
        : sortPinnedTabs([...s.tabs, { ...tab, dirty: false }]);
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, nextTabs, tab.id);
      return {
        tabs: nextTabs,
        activeTabId: tab.id,
      };
    }),
  closeTab: (tabId) =>
    set((s) => {
      const idx = s.tabs.findIndex((t) => t.id === tabId);
      if (idx < 0) return s;
      const target = s.tabs[idx];
      if (!target.closable) return s;
      const nextTabs = s.tabs.filter((t) => t.id !== tabId);
      // Deterministic active tab fallback: previous neighbor, else next neighbor, else overview (WS04)
      let nextActive = s.activeTabId;
      if (s.activeTabId === tabId) {
        const fallbackTab = nextTabs[Math.max(0, idx - 1)] ?? nextTabs[0] ?? DEFAULT_OVERVIEW_TAB;
        nextActive = fallbackTab.id;
      }
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, nextTabs, nextActive);
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  closeOtherTabs: (keepTabId) =>
    set((s) => {
      const nextTabs = sortPinnedTabs(
        s.tabs.filter((t) => !t.closable || t.pinned || t.id === keepTabId),
      );
      const nextActive = nextTabs.some((t) => t.id === keepTabId)
        ? keepTabId
        : DEFAULT_OVERVIEW_TAB.id;
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, nextTabs, nextActive);
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  closeAllTabs: () =>
    set((s) => {
      const nextTabs = sortPinnedTabs(s.tabs.filter((t) => !t.closable || t.pinned));
      const nextActive = nextTabs.some((t) => t.id === s.activeTabId)
        ? s.activeTabId
        : (nextTabs[nextTabs.length - 1]?.id ?? DEFAULT_OVERVIEW_TAB.id);
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, nextTabs, nextActive);
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  togglePinTab: (tabId) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || !target.closable) return s;
      const nextTabs = sortPinnedTabs(
        s.tabs.map((t) => (t.id === tabId ? { ...t, pinned: !t.pinned } : t)),
      );
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, nextTabs, s.activeTabId);
      return { tabs: nextTabs };
    }),
  setTabDirty: (tabId, dirty) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || Boolean(target.dirty) === dirty) return s;
      return {
        tabs: s.tabs.map((t) => (t.id === tabId ? { ...t, dirty } : t)),
      };
    }),
  setActiveTab: (activeTabId) =>
    set((s) => {
      if (!s.tabs.some((t) => t.id === activeTabId)) return s;
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, s.tabs, activeTabId);
      return { activeTabId };
    }),
  resetWorkspace: () =>
    set({
      csrfToken: null,
      currentUserId: null,
      activeProjectId: null,
      tabs: [DEFAULT_OVERVIEW_TAB],
      activeTabId: DEFAULT_OVERVIEW_TAB.id,
    }),
}));
