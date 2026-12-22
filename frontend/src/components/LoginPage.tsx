import { useState } from "react";
import { messages, type Locale } from "../i18n/messages";
import { useAppStore, type ThemeMode } from "../store/useAppStore";
import { SceneToggle, sceneBrandIcon } from "./SceneToggle";
import { WinterBackdrop } from "./WinterBackdrop";
import { ErrorBanner } from "./shared";
import { Button, FormField, Input, PasswordInput, Select } from "./ui";

interface LoginPageProps {
  onLogin: (username: string, password: string) => void;
  isSubmitting: boolean;
  errorMsg: string | null;
}

export function LoginPage({ onLogin, isSubmitting, errorMsg }: LoginPageProps) {
  const { locale, theme, scene, setLocale, setTheme } = useAppStore();
  const t = messages[locale];
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const isChristmas = scene === "christmas";
  const brandIcon = sceneBrandIcon[scene];

  return (
    <main
      className="login-stage relative flex min-h-screen flex-col overflow-hidden text-[var(--ve-text-primary)] transition-colors duration-300"
      data-scene={scene}
    >
      {/* Refined Nordic winter backdrop in Christmas mode */}
      {isChristmas && <WinterBackdrop />}

      {/* Top brand header bar (Stripe / Supabase pattern) */}
      <header
        className={`relative z-20 border-b backdrop-blur-md transition-colors duration-300 ${
          isChristmas
            ? "border-sky-200/75 bg-white/75 dark:border-sky-300/15 dark:bg-[#091624]/80"
            : "border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]/85"
        }`}
      >
        {/* Festive top hairline on header in Christmas mode */}
        {isChristmas && (
          <div
            aria-hidden="true"
            className="h-[2px] w-full bg-gradient-to-r from-[#d45c52]/75 via-[#39776e]/85 to-[#e8b84b]/80"
          />
        )}

        <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-2 sm:px-8">
          <div className="flex items-center gap-2.5">
            <img src={brandIcon} alt="" className="h-8 w-8 shrink-0 object-contain" />
            <div className="flex items-baseline gap-2">
              <span className="text-base font-semibold tracking-tight">{t.appName}</span>
              <span className="hidden text-xs text-[var(--ve-text-muted)] sm:inline">
                {t.appSubtitle}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <SceneToggle />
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

        {/* Evergreen pine-garland scallops & warm holiday bulbs along bottom border of header */}
        {isChristmas && (
          <svg
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 -bottom-[15px] h-[16px] w-full overflow-visible"
            viewBox="0 0 1200 16"
            preserveAspectRatio="none"
            fill="none"
          >
            {/* Soft pine-green garland bough */}
            <path
              d="M0 1 Q75 13 150 1 T300 1 T450 1 T600 1 T750 1 T900 1 T1050 1 T1200 1"
              stroke="#39776e"
              strokeOpacity="0.45"
              strokeWidth="3.2"
              strokeLinecap="round"
            />
            {/* Thin metallic fairy-light wire */}
            <path
              d="M0 1 Q75 12 150 1 T300 1 T450 1 T600 1 T750 1 T900 1 T1050 1 T1200 1"
              stroke="var(--winter-thread)"
              strokeWidth="1"
            />
            {/* Warm glowing holiday bulbs */}
            <g className="winter-header-lights">
              <circle cx="75" cy="7.5" r="2.6" fill="#e8b84b" />
              <circle cx="225" cy="7.5" r="2.6" fill="#d45c52" />
              <circle cx="375" cy="7.5" r="2.6" fill="#fff3cc" />
              <circle cx="525" cy="7.5" r="2.6" fill="#e8b84b" />
              <circle cx="675" cy="7.5" r="2.6" fill="#d45c52" />
              <circle cx="825" cy="7.5" r="2.6" fill="#fff3cc" />
              <circle cx="975" cy="7.5" r="2.6" fill="#e8b84b" />
              <circle cx="1125" cy="7.5" r="2.6" fill="#d45c52" />
            </g>
          </svg>
        )}
      </header>

      {/* Single centered elevated card */}
      <div className="relative z-10 flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-6">
        {/* Quiet ambient halo behind card (Mercor pattern) */}
        <div
          aria-hidden="true"
          className={`pointer-events-none absolute h-72 w-72 rounded-full blur-3xl transition-colors duration-300 ${
            isChristmas
              ? "bg-emerald-500/12 dark:bg-emerald-400/14"
              : "bg-blue-500/8 dark:bg-blue-400/10"
          }`}
        />

        <div className="relative w-full max-w-[420px]">
          {/* Soft sculpted snow cap resting along the top border of the card in Christmas mode */}
          {isChristmas && (
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-2 -top-[10px] z-20 h-[20px] w-[calc(100%-16px)] drop-shadow-[0_2px_4px_rgba(37,79,112,0.16)]"
              viewBox="0 0 404 20"
              preserveAspectRatio="none"
              fill="none"
            >
              <path
                d="M6 12 C28 1, 66 2, 92 10 C112 16, 134 15, 152 8 C176 0, 218 0, 246 9 C268 16, 294 15, 314 8 C338 1, 376 2, 398 12 C402 14, 401 18, 394 18 C374 17, 356 11, 336 14 C316 17, 298 19, 278 15 C256 11, 232 18, 206 14 C180 10, 158 18, 132 14 C106 10, 82 18, 56 14 C36 11, 22 17, 10 17 C3 17, 2 14, 6 12 Z"
                fill="var(--winter-snow-cap)"
              />
            </svg>
          )}

          <section
            className={`relative w-full overflow-hidden rounded-2xl border transition-all duration-300 ${
              isChristmas
                ? "border-sky-200/90 bg-[var(--ve-bg-elevated)]/92 shadow-[0_20px_54px_-12px_rgba(25,58,84,0.22),0_0_0_3px_rgba(255,255,255,0.55)] backdrop-blur-md dark:border-sky-200/25 dark:bg-[#0f1c2b]/88 dark:shadow-[0_24px_64px_-12px_rgba(0,0,0,0.68),0_0_0_3px_rgba(186,230,253,0.12)]"
                : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] shadow-[0_16px_48px_-12px_rgba(15,23,42,0.12)] dark:shadow-[0_20px_56px_-12px_rgba(0,0,0,0.55)]"
            }`}
          >
          {/* Top precision / festive accent hairline */}
          <div
            aria-hidden="true"
            className={`h-[3px] w-full ${
              isChristmas
                ? "bg-gradient-to-r from-[#d45c52] via-[#2f7d6e] to-[#e8b84b]"
                : "bg-gradient-to-r from-zinc-900 via-blue-600/80 to-emerald-500/75 dark:from-zinc-200 dark:via-blue-400/80 dark:to-emerald-400/75"
            }`}
          />

          {/* Subtle corner winter filigree accents inside card (Christmas mode only) */}
          {isChristmas && (
            <>
              {/* Top-left delicate holly & pine sprig */}
              <svg
                aria-hidden="true"
                className="pointer-events-none absolute left-3.5 top-3.5 h-11 w-11 opacity-85"
                viewBox="0 0 48 48"
                fill="none"
              >
                <path
                  d="M6 12c6-4 13-3 17 2-5 4-12 4-17-2Z"
                  fill="#39776e"
                  fillOpacity="0.85"
                />
                <path
                  d="M11 6c4 6 3 13-2 17-4-5-4-12 2-17Z"
                  fill="#4f9488"
                  fillOpacity="0.8"
                />
                <circle cx="14.5" cy="14.5" r="2.6" fill="#d45c52" />
                <circle cx="19" cy="12" r="2" fill="#e06d62" />
                <circle cx="12.5" cy="19" r="2" fill="#c44d44" />
                <circle cx="13.8" cy="13.8" r="0.7" fill="#ffe6e2" />
              </svg>

              {/* Top-right translucent geometric crystal snowflake watermark */}
              <svg
                aria-hidden="true"
                className="pointer-events-none absolute -right-3 -top-2 h-24 w-24 text-sky-600/[0.09] dark:text-sky-200/[0.11]"
                viewBox="0 0 64 64"
                fill="none"
              >
                <g stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M32 6v52M6 32h52M13.6 13.6l36.8 36.8M50.4 13.6 13.6 50.4" />
                  <path d="M26 12 32 18l6-6M26 52l6-6 6 6M12 26l6 6-6 6M52 26l-6 6 6 6" />
                </g>
              </svg>
            </>
          )}

          <div className="relative z-10 p-7 sm:p-8">
            <div className="flex flex-col items-center text-center">
              <div
                className={`flex items-center justify-center rounded-2xl transition-all duration-300 ${
                  isChristmas
                    ? "h-16 w-16 bg-gradient-to-b from-sky-100/70 to-emerald-50/45 shadow-sm ring-1 ring-sky-200/75 dark:from-sky-400/15 dark:to-emerald-400/10 dark:ring-sky-300/20"
                    : "h-12 w-12"
                }`}
              >
                <img
                  src={brandIcon}
                  alt={t.appName}
                  className="h-12 w-12 object-contain"
                />
              </div>
              <h1 className="mt-4 text-xl font-semibold tracking-tight">{t.loginTitle}</h1>
              <p className="mt-1.5 text-xs leading-relaxed text-[var(--ve-text-secondary)]">
                {t.loginSubtitle}
              </p>
            </div>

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

              <Button
                type="submit"
                loading={isSubmitting}
                className={`mt-1 w-full ${
                  isChristmas
                    ? "border-[#2a5c55] bg-[#2a5c55] text-white hover:bg-[#234d47] dark:border-[#39776e] dark:bg-[#39776e] dark:text-white dark:hover:bg-[#2f655d]"
                    : ""
                }`}
              >
                {isSubmitting ? t.loggingIn : t.loginButton}
              </Button>
            </form>
          </div>

          {/* Subtle frosted snow-curve accent along bottom inner edge of card */}
          {isChristmas && (
            <svg
              aria-hidden="true"
              className="pointer-events-none block h-4 w-full"
              viewBox="0 0 420 18"
              preserveAspectRatio="none"
              fill="none"
            >
              <path
                d="M0 10 Q105 2 210 10 T420 8 V18 H0 Z"
                fill="var(--winter-hill-mid)"
                fillOpacity="0.55"
              />
            </svg>
          )}
          </section>
        </div>

        <footer className="mt-6 text-center text-[11px] text-[var(--ve-text-muted)]">
          {t.appName} — {t.appSubtitle}
        </footer>
      </div>
    </main>
  );
}
