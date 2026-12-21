import { create } from "zustand";
import type { Locale } from "../i18n/messages";

export type ThemeMode = "system" | "light" | "dark";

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
  theme: "system",
  csrfToken: null,
  setLocale: (locale) => set({ locale }),
  setTheme: (theme) => set({ theme }),
  setCsrfToken: (csrfToken) => set({ csrfToken }),
}));
