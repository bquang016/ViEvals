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

export interface WorkspaceTab {
  id: string;
  kind: WorkspaceTabKind;
  titleKey: string;
  projectId?: string;
  closable: boolean;
}

export const THEME_STORAGE_KEY = "vieval_theme_mode";
const SCENE_STORAGE_KEY = "vieval_login_scene";
const HOLIDAY_DISMISSED_KEY = "vieval_holiday_banner_dismissed";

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

const DEFAULT_OVERVIEW_TAB: WorkspaceTab = {
  id: "overview",
  kind: "overview",
  titleKey: "navOverview",
  closable: false,
};

interface AppState {
  locale: Locale;
  theme: ThemeMode;
  scene: WorkspaceScene;
  holidayBannerDismissed: boolean;
  csrfToken: string | null;
  sidebarCollapsed: boolean;
  activeProjectId: string | null;
  tabs: WorkspaceTab[];
  activeTabId: string;
  setLocale: (locale: Locale) => void;
  setTheme: (theme: ThemeMode) => void;
  setScene: (scene: WorkspaceScene) => void;
  dismissHolidayBanner: () => void;
  setCsrfToken: (token: string | null) => void;
  toggleSidebar: () => void;
  setActiveProjectId: (projectId: string | null) => void;
  openTab: (tab: WorkspaceTab) => void;
  closeTab: (tabId: string) => void;
  setActiveTab: (tabId: string) => void;
  resetWorkspace: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  locale: "vi",
  theme: loadInitialTheme(),
  scene: loadInitialScene(),
  holidayBannerDismissed: loadHolidayDismissed(),
  csrfToken: null,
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
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  setActiveProjectId: (activeProjectId) => set({ activeProjectId }),
  openTab: (tab) =>
    set((s) => {
      const exists = s.tabs.some((t) => t.id === tab.id);
      return {
        tabs: exists ? s.tabs : [...s.tabs, tab],
        activeTabId: tab.id,
      };
    }),
  closeTab: (tabId) =>
    set((s) => {
      const target = s.tabs.find((t) => t.id === tabId);
      if (!target || !target.closable) return s;
      const nextTabs = s.tabs.filter((t) => t.id !== tabId);
      const nextActive =
        s.activeTabId === tabId
          ? (nextTabs[nextTabs.length - 1]?.id ?? DEFAULT_OVERVIEW_TAB.id)
          : s.activeTabId;
      return { tabs: nextTabs, activeTabId: nextActive };
    }),
  setActiveTab: (activeTabId) => set({ activeTabId }),
  resetWorkspace: () =>
    set({
      csrfToken: null,
      activeProjectId: null,
      tabs: [DEFAULT_OVERVIEW_TAB],
      activeTabId: DEFAULT_OVERVIEW_TAB.id,
    }),
}));
