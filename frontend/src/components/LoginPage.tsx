import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { messages, type Locale } from "../i18n/messages";
import { useAppStore, type ThemeMode } from "../store/useAppStore";
import { ErrorBanner } from "./shared";
import { Button, FormField, Input, PasswordInput, Select, SemanticBadge } from "./ui";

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

  return (
    <main className="grid min-h-screen grid-cols-1 bg-[var(--ve-bg-canvas)] text-[var(--ve-text-primary)] lg:grid-cols-12">
      {/* Left column (~45%): Clean Productboard-inspired local sign-in */}
      <section className="flex flex-col justify-between border-r border-[var(--ve-border-default)] px-8 py-7 lg:col-span-5">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[var(--ve-brand-primary)] text-white">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold leading-none">{t.appName}</p>
              <p className="mt-0.5 text-[11px] text-[var(--ve-text-muted)]">{t.appSubtitle}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <Select
              controlSize="sm"
              aria-label={t.language}
              value={locale}
              onChange={(e) => setLocale(e.target.value as Locale)}
            >
              <option value="vi">VI</option>
              <option value="en">EN</option>
            </Select>
            <Select
              controlSize="sm"
              aria-label={t.theme}
              value={theme}
              onChange={(e) => setTheme(e.target.value as ThemeMode)}
            >
              <option value="system">{t.themeSystem}</option>
              <option value="light">{t.themeLight}</option>
            </Select>
          </div>
        </div>

        <div className="mx-auto my-auto w-full max-w-[380px] py-12">
          <h1 className="text-2xl font-semibold tracking-tight">{t.loginTitle}</h1>
          <p className="mt-1.5 text-sm text-[var(--ve-text-muted)]">{t.loginSubtitle}</p>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              onLogin(username, password);
            }}
            className="mt-6 space-y-4"
          >
            <ErrorBanner message={errorMsg ? `${t.errorPrefix}: ${errorMsg}` : null} />

            <FormField label={t.username} htmlFor="login-username" required>
              <Input
                id="login-username"
                name="username"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </FormField>

            <FormField label={t.password} htmlFor="login-password" required>
              <PasswordInput
                id="login-password"
                name="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </FormField>

            <Button type="submit" loading={isSubmitting} className="w-full">
              {isSubmitting ? t.loggingIn : t.loginButton}
            </Button>
          </form>
        </div>

        <p className="text-[11px] text-[var(--ve-text-muted)]">
          ViEvals • Local-First Evaluation Platform • AES-256-GCM + HttpOnly Session
        </p>
      </section>

      {/* Right column (~55%): Original ViEvals Local-First AI QA Showcase */}
      <section className="hidden flex-col justify-center bg-[var(--ve-bg-subtle)] px-12 py-10 lg:col-span-7 lg:flex">
        <div className="mx-auto max-w-xl space-y-6">
          <span className="inline-block rounded-full border border-[var(--ve-verdict-running-border)] bg-[var(--ve-verdict-running-bg)] px-3 py-1 font-mono text-[11px] font-medium text-[var(--ve-verdict-running-text)]">
            {t.showcaseTag}
          </span>
          <h2 className="text-3xl font-semibold leading-tight">{t.showcaseHeading}</h2>
          <p className="text-sm leading-relaxed text-[var(--ve-text-secondary)]">
            {t.showcaseBody}
          </p>

          <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-5 shadow-xs">
            <div className="flex items-center justify-between border-b border-[var(--ve-border-default)] pb-3">
              <div>
                <p className="text-xs font-semibold">
                  Evaluation Pipeline • Verdict Semantics (WCAG AA)
                </p>
                <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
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

            <div className="mt-4 grid grid-cols-3 gap-3 border-t border-[var(--ve-border-subtle)] pt-4 text-xs">
              <div>
                <p className="text-[var(--ve-text-muted)]">Adapters</p>
                <p className="mt-0.5 font-mono font-medium">REST · Langflow</p>
              </div>
              <div>
                <p className="text-[var(--ve-text-muted)]">Providers</p>
                <p className="mt-0.5 font-mono font-medium">5 First-Class</p>
              </div>
              <div>
                <p className="text-[var(--ve-text-muted)]">Security</p>
                <p className="mt-0.5 font-mono font-medium">AES-256-GCM</p>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
