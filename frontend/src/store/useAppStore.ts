import { create } from "zustand";
import type { Locale } from "../i18n/messages";

export type ThemeMode = "system" | "light";
export type WorkspaceScene = "default" | "christmas";

export type WorkspaceTabKind =
  | "overview"
  | "quick_test"
  | "projects"
  | "targets"
  | "datasets"
  | "runs"
  | "reviews"
  | "providers";

const VALID_TAB_KINDS = new Set<WorkspaceTabKind>([
  "overview",
  "quick_test",
  "projects",
  "targets",
  "datasets",
  "runs",
  "reviews",
  "providers",
]);

export interface WorkspaceTab {
  /** Canonical tab identity scoped to project/resource (WS01). */
  id: string;
  kind: WorkspaceTabKind;
  titleKey: string;
  /** Safe display label (e.g. Run name or Dataset name — never raw payload/secrets). */
  label?: string;
  projectId?: string;
  resourceId?: string;
  closable: boolean;
  pinned?: boolean;
  /** VS Code-style preview tab: single-click reuses it; double-click/pin promotes it. */
  isPreview?: boolean;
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
  isPreview?: boolean;
}

interface PersistedWorkspaceState {
  activeSection?: WorkspaceTabKind;
  tabs: PersistedWorkspaceTab[];
  activeTabId: string | null;
}

export const THEME_STORAGE_KEY = "vieval_theme_mode";
const SCENE_STORAGE_KEY = "vieval_login_scene";
const HOLIDAY_DISMISSED_KEY = "vieval_holiday_banner_dismissed";
const WORKSPACE_STORAGE_PREFIX = "vieval_workspace_tabs_v2";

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
    ...(tab.isPreview ? { isPreview: true } : {}),
  };
}

function persistWorkspaceForScope(
  userId: string | null,
  projectId: string | null,
  activeSection: WorkspaceTabKind,
  tabs: WorkspaceTab[],
  activeTabId: string | null,
): void {
  if (!userId || typeof window === "undefined" || typeof window.localStorage === "undefined") {
    return;
  }
  try {
    const payload: PersistedWorkspaceState = {
      activeSection,
      tabs: tabs.map(sanitizeTabForPersistence),
      activeTabId,
    };
    window.localStorage.setItem(workspaceStorageKey(userId, projectId), JSON.stringify(payload));
  } catch {
    // Ignore storage quota errors in local-first MVP
  }
}

function sortPinnedTabs(tabs: WorkspaceTab[]): WorkspaceTab[] {
  const pinned = tabs.filter((t) => t.pinned);
  const regular = tabs.filter((t) => !t.pinned);
  return [...pinned, ...regular];
}

function loadPersistedWorkspaceForScope(
  userId: string,
  projectId: string | null,
): { activeSection: WorkspaceTabKind; tabs: WorkspaceTab[]; activeTabId: string | null } {
  const fallback = {
    activeSection: "overview" as WorkspaceTabKind,
    tabs: [] as WorkspaceTab[],
    activeTabId: null as string | null,
  };
  if (typeof window === "undefined" || typeof window.localStorage === "undefined") {
    return fallback;
  }
  try {
    const raw = window.localStorage.getItem(workspaceStorageKey(userId, projectId));
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<PersistedWorkspaceState>;
    if (!parsed || !Array.isArray(parsed.tabs)) return fallback;

    const seen = new Set<string>();
    const restored: WorkspaceTab[] = [];

    for (const item of parsed.tabs) {
      if (!item || typeof item !== "object") continue;
      if (typeof item.id !== "string" || !item.id || seen.has(item.id)) continue;
      if (!VALID_TAB_KINDS.has(item.kind as WorkspaceTabKind)) continue;
      // Only restore object-scoped tabs; enforce strict project isolation (WS05)
      if (!item.resourceId) continue;
      if (item.projectId && item.projectId !== projectId) continue;
      seen.add(item.id);
      restored.push({
        id: item.id,
        kind: item.kind as WorkspaceTabKind,
        titleKey: typeof item.titleKey === "string" ? item.titleKey : "navRuns",
        label: typeof item.label === "string" ? item.label.slice(0, 80) : undefined,
        projectId: typeof item.projectId === "string" ? item.projectId : undefined,
        resourceId: item.resourceId,
        closable: item.closable !== false,
        pinned: Boolean(item.pinned),
        isPreview: Boolean(item.isPreview) && !item.pinned,
        dirty: false,
      });
    }

    const activeSection: WorkspaceTabKind = VALID_TAB_KINDS.has(
      parsed.activeSection as WorkspaceTabKind,
    )
      ? (parsed.activeSection as WorkspaceTabKind)
      : "overview";
    const activeValid =
      typeof parsed.activeTabId === "string" && restored.some((t) => t.id === parsed.activeTabId);

    return {
      activeSection,
      tabs: sortPinnedTabs(restored),
      activeTabId: activeValid ? (parsed.activeTabId as string) : null,
    };
  } catch {
    return fallback;
  }
}

export function buildCanonicalTabId(
  kind: WorkspaceTabKind,
  projectId?: string | null,
  resourceId?: string | null,
): string {
  if (!resourceId) {
    return kind;
  }
  const scope = projectId ? `p:${projectId}:` : "";
  return `${scope}${kind}:${resourceId}`;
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
  /** Current primary sidebar section (Overview, Projects, Targets, Datasets, Runs, Providers). */
  activeSection: WorkspaceTabKind;
  /** Open object-level tabs only (specific Run, Dataset, Case). */
  tabs: WorkspaceTab[];
  /** Active object tab ID, or null when viewing the sidebar section directly. */
  activeTabId: string | null;
  setLocale: (locale: Locale) => void;
  setTheme: (theme: ThemeMode) => void;
  setScene: (scene: WorkspaceScene) => void;
  dismissHolidayBanner: () => void;
  setCsrfToken: (token: string | null) => void;
  setCurrentUserId: (userId: string | null) => void;
  toggleSidebar: () => void;
  setActiveProjectId: (projectId: string | null) => void;
  setActiveSection: (section: WorkspaceTabKind) => void;
  openTab: (tab: WorkspaceTab) => void;
  promoteTab: (tabId: string) => void;
  closeTab: (tabId: string) => void;
  closeOtherTabs: (keepTabId: string) => void;
  closeAllTabs: () => void;
  togglePinTab: (tabId: string) => void;
  setTabDirty: (tabId: string, dirty: boolean) => void;
  setActiveTab: (tabId: string | null) => void;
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
  activeSection: "overview",
  tabs: [],
  activeTabId: null,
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
          activeSection: "overview",
          tabs: [],
          activeTabId: null,
        };
      }
      const restored = loadPersistedWorkspaceForScope(userId, s.activeProjectId);
      return {
        currentUserId: userId,
        activeSection: restored.activeSection,
        tabs: restored.tabs,
        activeTabId: restored.activeTabId,
      };
    }),
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  setActiveProjectId: (nextProjectId) =>
    set((s) => {
      if (s.activeProjectId === nextProjectId) return s;
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        s.tabs,
        s.activeTabId,
      );
      if (s.currentUserId) {
        const restored = loadPersistedWorkspaceForScope(s.currentUserId, nextProjectId);
        return {
          activeProjectId: nextProjectId,
          activeSection: restored.activeSection,
          tabs: restored.tabs,
          activeTabId: restored.activeTabId,
        };
      }
      const kept = s.tabs.filter((t) => !t.projectId || t.projectId === nextProjectId);
      const nextTabs = sortPinnedTabs(kept);
      const activeStillPresent =
        s.activeTabId != null && nextTabs.some((t) => t.id === s.activeTabId);
      return {
        activeProjectId: nextProjectId,
        tabs: nextTabs,
        activeTabId: activeStillPresent ? s.activeTabId : null,
      };
    }),
  setActiveSection: (section) =>
    set((s) => {
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, section, s.tabs, null);
      return {
        activeSection: section,
        activeTabId: null,
      };
    }),
  openTab: (tab) =>
    set((s) => {
      // Section-level navigation without resourceId navigates the sidebar section directly
      if (!tab.resourceId) {
        persistWorkspaceForScope(s.currentUserId, s.activeProjectId, tab.kind, s.tabs, null);
        return {
          activeSection: tab.kind,
          activeTabId: null,
        };
      }

      const existing = s.tabs.find((t) => t.id === tab.id);
      let nextTabs: WorkspaceTab[];
      if (existing) {
        // Focus existing tab; if opened non-preview (e.g. double-click), promote it
        nextTabs = s.tabs.map((t) =>
          t.id === tab.id
            ? {
                ...t,
                label: tab.label ?? t.label,
                isPreview: tab.isPreview === false ? false : t.isPreview,
              }
            : t,
        );
      } else if (tab.isPreview) {
        // VS Code preview tab: replace existing unpinned, non-dirty preview tab instead of accumulating
        const previewIdx = s.tabs.findIndex((t) => t.isPreview && !t.pinned && !t.dirty);
        const newTab: WorkspaceTab = { ...tab, isPreview: true, dirty: false };
        if (previewIdx >= 0) {
          nextTabs = [...s.tabs];
          nextTabs[previewIdx] = newTab;
        } else {
          nextTabs = [...s.tabs, newTab];
        }
      } else {
        nextTabs = [...s.tabs, { ...tab, isPreview: false, dirty: false }];
      }

      const sorted = sortPinnedTabs(nextTabs);
      persistWorkspaceForScope(s.currentUserId, s.activeProjectId, s.activeSection, sorted, tab.id);
      return {
        tabs: sorted,
        activeTabId: tab.id,
      };
    }),
  promoteTab: (tabId) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || !target.isPreview) return s;
      const nextTabs = s.tabs.map((t) => (t.id === tabId ? { ...t, isPreview: false } : t));
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        nextTabs,
        s.activeTabId,
      );
      return { tabs: nextTabs };
    }),
  closeTab: (tabId) =>
    set((s) => {
      const idx = s.tabs.findIndex((t) => t.id === tabId);
      if (idx < 0) return s;
      const target = s.tabs[idx];
      if (!target.closable) return s;
      const nextTabs = s.tabs.filter((t) => t.id !== tabId);
      let nextActive: string | null = s.activeTabId;
      if (s.activeTabId === tabId) {
        const fallbackTab = nextTabs[Math.max(0, idx - 1)] ?? nextTabs[0] ?? null;
        nextActive = fallbackTab ? fallbackTab.id : null;
      }
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        nextTabs,
        nextActive,
      );
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  closeOtherTabs: (keepTabId) =>
    set((s) => {
      const nextTabs = sortPinnedTabs(
        s.tabs.filter((t) => !t.closable || t.pinned || t.id === keepTabId),
      );
      const nextActive = nextTabs.some((t) => t.id === keepTabId) ? keepTabId : null;
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        nextTabs,
        nextActive,
      );
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  closeAllTabs: () =>
    set((s) => {
      const nextTabs = sortPinnedTabs(s.tabs.filter((t) => !t.closable || t.pinned));
      const nextActive =
        s.activeTabId && nextTabs.some((t) => t.id === s.activeTabId)
          ? s.activeTabId
          : (nextTabs[nextTabs.length - 1]?.id ?? null);
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        nextTabs,
        nextActive,
      );
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  togglePinTab: (tabId) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || !target.closable) return s;
      const nextPinned = !target.pinned;
      const nextTabs = sortPinnedTabs(
        s.tabs.map((t) =>
          t.id === tabId
            ? { ...t, pinned: nextPinned, isPreview: nextPinned ? false : t.isPreview }
            : t,
        ),
      );
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        nextTabs,
        s.activeTabId,
      );
      return { tabs: nextTabs };
    }),
  setTabDirty: (tabId, dirty) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || Boolean(target.dirty) === dirty) return s;
      return {
        tabs: s.tabs.map((t) =>
          t.id === tabId ? { ...t, dirty, ...(dirty ? { isPreview: false } : {}) } : t,
        ),
      };
    }),
  setActiveTab: (activeTabId) =>
    set((s) => {
      if (activeTabId !== null && !s.tabs.some((t) => t.id === activeTabId)) return s;
      persistWorkspaceForScope(
        s.currentUserId,
        s.activeProjectId,
        s.activeSection,
        s.tabs,
        activeTabId,
      );
      return { activeTabId };
    }),
  resetWorkspace: () =>
    set({
      csrfToken: null,
      currentUserId: null,
      activeProjectId: null,
      activeSection: "overview",
      tabs: [],
      activeTabId: null,
    }),
}));
