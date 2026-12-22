import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { messages, type Locale } from "../i18n/messages";
import { useAppStore, type ThemeMode } from "../store/useAppStore";
import { Button, ErrorBanner, SemanticBadge } from "./ui";

interface LoginPageProps {
  onLogin: (username: string, password: string) => void;
  isSubmitting: boolean;
  errorMsg: string | null;
}

export function LoginPage({ onLogin, isSubmitting, errorMsg }: LoginPageProps) {
  const { locale, theme, setLocale, setTheme } = useAppStore();
  const t = messages[locale];

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  return (
    <main className="grid min-h-screen grid-cols-1 bg-white text-slate-900 lg:grid-cols-12 dark:bg-slate-950 dark:text-slate-100">
      {/* Left column (~45%): Clean Productboard-inspired local sign-in */}
      <section className="flex flex-col justify-between border-r border-slate-200 px-8 py-7 lg:col-span-5 dark:border-slate-800">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#2563EB] text-white">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold leading-none">{t.appName}</p>
              <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                {t.appSubtitle}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select
              aria-label={t.language}
              value={locale}
              onChange={(e) => setLocale(e.target.value as Locale)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2 text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              <option value="vi">VI</option>
              <option value="en">EN</option>
            </select>
            <select
              aria-label={t.theme}
              value={theme}
              onChange={(e) => setTheme(e.target.value as ThemeMode)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2 text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              <option value="system">{t.themeSystem}</option>
              <option value="light">{t.themeLight}</option>
            </select>
          </div>
        </div>

        <div className="mx-auto my-auto w-full max-w-[380px] py-12">
          <h1 className="text-2xl font-semibold tracking-tight">{t.loginTitle}</h1>
          <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">{t.loginSubtitle}</p>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              onLogin(username, password);
            }}
            className="mt-6 space-y-4"
          >
            <ErrorBanner message={errorMsg ? `${t.errorPrefix}: ${errorMsg}` : null} />

            <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
              <span>{t.username}</span>
              <input
                name="username"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="mt-1.5 block h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
            </label>

            <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
              <span>{t.password}</span>
              <div className="relative mt-1.5">
                <input
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  className="block h-9 w-full rounded-md border border-slate-200 bg-white pr-9 pl-3 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
                <button
                  type="button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </label>

            <Button type="submit" disabled={isSubmitting} className="w-full">
              {isSubmitting ? t.loggingIn : t.loginButton}
            </Button>
          </form>
        </div>

        <p className="text-[11px] text-slate-400 dark:text-slate-500">
          ViEvals • Local-First Evaluation Platform • AES-256-GCM + HttpOnly Session
        </p>
      </section>

      {/* Right column (~55%): Original ViEvals Local-First AI QA Showcase */}
      <section className="hidden flex-col justify-center bg-slate-50 px-12 py-10 lg:col-span-7 lg:flex dark:bg-slate-900/50">
        <div className="mx-auto max-w-xl space-y-6">
          <span className="inline-block rounded-full border border-blue-200 bg-blue-50 px-3 py-1 font-mono text-[11px] font-medium text-blue-700 dark:border-blue-800 dark:bg-blue-950/60 dark:text-blue-300">
            {t.showcaseTag}
          </span>
          <h2 className="text-3xl font-semibold leading-tight text-slate-900 dark:text-slate-100">
            {t.showcaseHeading}
          </h2>
          <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-400">
            {t.showcaseBody}
          </p>

          {/* Original ViEvals static evaluation architecture preview */}
          <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
              <div>
                <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                  Evaluation Pipeline • Verdict Semantics (WCAG AA)
                </p>
                <p className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                  REST / Langflow → Deterministic → Optional Judge (OFF default) → Blind QC
                </p>
              </div>
              <SemanticBadge tone="running">LOCAL</SemanticBadge>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              <SemanticBadge tone="pass">PASS</SemanticBadge>
              <SemanticBadge tone="fail">FAIL</SemanticBadge>
              <SemanticBadge tone="blocked">BLOCKED</SemanticBadge>
              <SemanticBadge tone="not_evaluated">NOT_EVALUATED</SemanticBadge>
              <SemanticBadge tone="uncertain">UNCERTAIN</SemanticBadge>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-3 border-t border-slate-100 pt-4 text-xs dark:border-slate-800">
              <div>
                <p className="text-slate-500 dark:text-slate-400">Adapters</p>
                <p className="mt-0.5 font-mono font-medium">REST · Langflow</p>
              </div>
              <div>
                <p className="text-slate-500 dark:text-slate-400">Providers</p>
                <p className="mt-0.5 font-mono font-medium">5 First-Class</p>
              </div>
              <div>
                <p className="text-slate-500 dark:text-slate-400">Security</p>
                <p className="mt-0.5 font-mono font-medium">AES-256-GCM</p>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
