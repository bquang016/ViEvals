import { create } from "zustand";
import type { Locale } from "../i18n/messages";

export type ThemeMode = "system" | "light";

export const THEME_STORAGE_KEY = "vieval_theme_mode";

export function normalizeThemeMode(raw: string | null | undefined): ThemeMode {
  if (raw === "light") return "light";
  // Legacy "dark" preference or unknown values migrate cleanly to "system" (F07 Revised v2).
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

interface AppState {
  locale: Locale;
  theme: ThemeMode;
  csrfToken: string | null;
  setLocale: (locale: Locale) => void;
  setTheme: (theme: ThemeMode) => void;
  setCsrfToken: (token: string | null) => void;
}

export const useAppStore = create<AppState>((set) => ({
  locale: "vi",
  theme: loadInitialTheme(),
  csrfToken: null,
  setLocale: (locale) => set({ locale }),
  setTheme: (theme) => {
    const normalized = normalizeThemeMode(theme);
    if (typeof window !== "undefined" && typeof window.localStorage !== "undefined") {
      window.localStorage.setItem(THEME_STORAGE_KEY, normalized);
    }
    set({ theme: normalized });
  },
  setCsrfToken: (csrfToken) => set({ csrfToken }),
}));
