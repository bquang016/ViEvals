import type { CSSProperties } from "react";

/**
 * Lightweight, GPU-composited Nordic Christmas backdrop for LoginPage.
 * Pure inline SVG + CSS transform/opacity animations — zero JS timers or canvas loops.
 * Respects `prefers-reduced-motion: reduce`.
 */

const SOFT_SNOW = [
  { left: "2%", size: 5, duration: "8.2s", delay: "-1.2s", drift: "38px" },
  { left: "5%", size: 3.5, duration: "11.4s", delay: "-6.4s", drift: "24px" },
  { left: "8%", size: 6, duration: "7.6s", delay: "-3.1s", drift: "44px" },
  { left: "11%", size: 4, duration: "10.2s", delay: "-8.2s", drift: "28px" },
  { left: "14%", size: 5, duration: "8.8s", delay: "-2.5s", drift: "34px" },
  { left: "17%", size: 3, duration: "12.5s", delay: "-9.1s", drift: "20px" },
  { left: "20%", size: 6, duration: "7.4s", delay: "-4.7s", drift: "46px" },
  { left: "23%", size: 4.5, duration: "9.6s", delay: "-1.8s", drift: "30px" },
  { left: "26%", size: 3.5, duration: "11.8s", delay: "-7.3s", drift: "22px" },
  { left: "29%", size: 5, duration: "8.5s", delay: "-5.2s", drift: "36px" },
  { left: "32%", size: 4, duration: "10.8s", delay: "-3.9s", drift: "28px" },
  { left: "35%", size: 5.5, duration: "7.9s", delay: "-6.8s", drift: "40px" },
  { left: "38%", size: 3.5, duration: "12.1s", delay: "-0.7s", drift: "24px" },
  { left: "41%", size: 4.5, duration: "9.3s", delay: "-4.4s", drift: "32px" },
  { left: "44%", size: 5, duration: "8.4s", delay: "-7.9s", drift: "36px" },
  { left: "47%", size: 3.5, duration: "11.2s", delay: "-2.1s", drift: "26px" },
  { left: "50%", size: 5.5, duration: "7.8s", delay: "-5.6s", drift: "42px" },
  { left: "53%", size: 4, duration: "10.5s", delay: "-8.8s", drift: "28px" },
  { left: "56%", size: 5, duration: "8.7s", delay: "-1.5s", drift: "36px" },
  { left: "59%", size: 3, duration: "12.8s", delay: "-6.2s", drift: "22px" },
  { left: "62%", size: 6, duration: "7.3s", delay: "-3.6s", drift: "46px" },
  { left: "65%", size: 4, duration: "9.9s", delay: "-7.1s", drift: "30px" },
  { left: "68%", size: 5, duration: "8.6s", delay: "-2.8s", drift: "34px" },
  { left: "71%", size: 3.5, duration: "11.6s", delay: "-9.4s", drift: "24px" },
  { left: "74%", size: 5.5, duration: "7.7s", delay: "-4.2s", drift: "42px" },
  { left: "77%", size: 4, duration: "10.3s", delay: "-0.9s", drift: "28px" },
  { left: "80%", size: 5, duration: "8.9s", delay: "-5.8s", drift: "36px" },
  { left: "83%", size: 3.5, duration: "12.2s", delay: "-8.5s", drift: "22px" },
  { left: "86%", size: 6, duration: "7.5s", delay: "-2.3s", drift: "44px" },
  { left: "89%", size: 4.5, duration: "9.4s", delay: "-6.7s", drift: "32px" },
  { left: "92%", size: 5, duration: "8.3s", delay: "-3.4s", drift: "38px" },
  { left: "95%", size: 3.5, duration: "11.1s", delay: "-7.6s", drift: "26px" },
  { left: "98%", size: 4.5, duration: "9.1s", delay: "-1.9s", drift: "30px" },
  { left: "7%", size: 4.5, duration: "9.7s", delay: "-4.9s", drift: "32px" },
  { left: "24%", size: 5, duration: "8.1s", delay: "-6.1s", drift: "38px" },
  { left: "58%", size: 4.5, duration: "9.5s", delay: "-3.3s", drift: "32px" },
  { left: "76%", size: 5, duration: "8.2s", delay: "-7.4s", drift: "38px" },
  { left: "91%", size: 4, duration: "10.6s", delay: "-5.1s", drift: "28px" },
] as const;

const CRYSTAL_FLAKES = [
  { left: "4%", size: 15, duration: "9.2s", delay: "-1.5s", opacity: 0.65 },
  { left: "12%", size: 12, duration: "12.0s", delay: "-5.4s", opacity: 0.5 },
  { left: "21%", size: 16, duration: "8.8s", delay: "-3.2s", opacity: 0.62 },
  { left: "30%", size: 11, duration: "11.4s", delay: "-7.8s", opacity: 0.44 },
  { left: "39%", size: 13, duration: "10.6s", delay: "-2.1s", opacity: 0.36 },
  { left: "49%", size: 11, duration: "12.6s", delay: "-6.5s", opacity: 0.32 },
  { left: "59%", size: 13, duration: "10.8s", delay: "-4.3s", opacity: 0.38 },
  { left: "68%", size: 12, duration: "11.8s", delay: "-8.9s", opacity: 0.48 },
  { left: "76%", size: 17, duration: "8.6s", delay: "-2.7s", opacity: 0.64 },
  { left: "84%", size: 14, duration: "10.2s", delay: "-6.1s", opacity: 0.58 },
  { left: "91%", size: 15, duration: "9.4s", delay: "-3.9s", opacity: 0.62 },
  { left: "96%", size: 11, duration: "12.4s", delay: "-8.1s", opacity: 0.46 },
] as const;

const STARS = [
  { left: "9%", top: "14%", size: 11, delay: "0s" },
  { left: "18%", top: "24%", size: 8, delay: "-1.2s" },
  { left: "27%", top: "13%", size: 10, delay: "-2.4s" },
  { left: "36%", top: "19%", size: 7, delay: "-0.7s" },
  { left: "61%", top: "12%", size: 8, delay: "-1.9s" },
  { left: "70%", top: "18%", size: 11, delay: "-0.8s" },
  { left: "80%", top: "26%", size: 8, delay: "-2.2s" },
  { left: "88%", top: "13%", size: 12, delay: "-3.1s" },
  { left: "94%", top: "21%", size: 9, delay: "-1.5s" },
] as const;

function CrystalFlakeSvg({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <g
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M12 2v20M2 12h20M4.93 4.93l14.14 14.14M19.07 4.93 4.93 19.07" />
        <path d="M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5M4.5 9.5 7 12l-2.5 2.5M19.5 9.5 17 12l2.5 2.5" />
      </g>
    </svg>
  );
}

export function WinterBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* Soft drifting aurora / winter light blooms */}
      <div className="winter-aurora winter-aurora-1" />
      <div className="winter-aurora winter-aurora-2" />

      {/* Warm winter moon in upper-right sky */}
      <div className="winter-moon" />

      {/* Distant Santa sleigh & reindeer silhouette gliding softly near the moon */}
      <svg
        className="winter-sleigh hidden sm:block"
        width="230"
        height="72"
        viewBox="0 0 230 72"
        fill="none"
      >
        {/* Subtle sparkling stardust trail behind sleigh */}
        <g className="winter-lights" fill="#fff3cc">
          <circle cx="14" cy="48" r="1.4" opacity="0.65" />
          <circle cx="28" cy="45" r="1.8" opacity="0.8" />
          <circle cx="44" cy="47" r="1.3" opacity="0.7" />
          <circle cx="22" cy="52" r="1.1" opacity="0.55" />
        </g>

        <g fill="var(--winter-sleigh)">
          {/* Sleigh runner & body */}
          <path d="M46 54c10 2 34 2 45-2 3-1 5-4 4-6-2 2-5 3-8 3H51c-3 0-6-2-7-5-1 4 0 9 2 10Z" />
          <path d="M52 48h34c4 0 7-4 8-9l-7 2c-2 3-5 4-9 4H63c-4 0-7-4-8-9l-6 1c0 6 1 11 3 11Z" />
          {/* Gift sack & Santa silhouette */}
          <circle cx="62" cy="36" r="5.5" />
          <path d="M68 42c0-5 3-9 7-9s6 3 6 9H68Z" />
          <circle cx="75" cy="30" r="3.5" />
          <path d="M72 28c1-3 5-5 8-3l-2 3h-6Z" />

          {/* Reins connecting sleigh to reindeer */}
          <path
            d="M84 37 Q108 42 134 33 Q158 29 182 26"
            stroke="var(--winter-sleigh)"
            strokeWidth="1"
            strokeOpacity="0.65"
            fill="none"
          />

          {/* Reindeer 1 (back) */}
          <g transform="translate(124, 24)">
            <ellipse cx="14" cy="11" rx="9" ry="4.2" transform="rotate(-10 14 11)" />
            <path d="M20 9 25 2l3 1-3 7z" />
            <ellipse cx="27" cy="2" rx="3.2" ry="1.8" transform="rotate(-8 27 2)" />
            <path d="M25 0 23-4m2 3 3-3m-1 2 2-2" stroke="var(--winter-sleigh)" strokeWidth="1" strokeLinecap="round" />
            <path d="M9 14 4 21m5-7 3 8m8-9 4 7m-2-7 6 4" stroke="var(--winter-sleigh)" strokeWidth="1.5" strokeLinecap="round" />
          </g>

          {/* Reindeer 2 (lead — Rudolph) */}
          <g transform="translate(172, 16)">
            <ellipse cx="14" cy="11" rx="9.5" ry="4.3" transform="rotate(-12 14 11)" />
            <path d="M20 9 26 2l3 1-3 7z" />
            <ellipse cx="28" cy="2" rx="3.3" ry="1.8" transform="rotate(-8 28 2)" />
            <path d="M26 0 24-4m2 3 3-3m-1 2 2-2" stroke="var(--winter-sleigh)" strokeWidth="1" strokeLinecap="round" />
            <path d="M9 14 4 21m5-7 3 8m8-9 4 7m-2-7 6 4" stroke="var(--winter-sleigh)" strokeWidth="1.5" strokeLinecap="round" />
            {/* Tiny warm Rudolph nose */}
            <circle cx="31.5" cy="1.8" r="1.4" fill="#ef4444" />
          </g>
        </g>
      </svg>

      {/* Subtle twinkling 4-point Nordic stars */}
      {STARS.map((star, idx) => (
        <svg
          key={idx}
          width={star.size}
          height={star.size}
          viewBox="0 0 16 16"
          fill="none"
          className="winter-star"
          style={{
            left: star.left,
            top: star.top,
            animationDelay: star.delay,
          }}
        >
          <path
            d="M8 1v14M1 8h14"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      ))}

      {/* Minimalist hanging Scandinavian ornaments tucked below header on wide viewports */}
      <svg
        className="winter-ornaments winter-ornaments-left hidden md:block"
        width="180"
        height="180"
        viewBox="0 0 180 180"
        fill="none"
      >
        {/* Thread 1: Gold bauble */}
        <g className="winter-sway-slow" style={{ transformOrigin: "38px 0px" }}>
          <line x1="38" y1="0" x2="38" y2="88" stroke="var(--winter-thread)" strokeWidth="1.2" />
          <rect x="34" y="86" width="8" height="4" rx="1" fill="#c99a3e" />
          <circle cx="38" cy="102" r="12" fill="url(#orn-gold)" stroke="var(--winter-orn-stroke)" strokeWidth="1" />
          <circle cx="34" cy="98" r="2.5" fill="#fff7dc" opacity="0.85" />
        </g>

        {/* Thread 2: Crisp star pendant */}
        <g className="winter-sway-mid" style={{ transformOrigin: "86px 0px" }}>
          <line x1="86" y1="0" x2="86" y2="54" stroke="var(--winter-thread)" strokeWidth="1.1" />
          <path
            d="m86 53 3.4 7.6 8.1 1-6 5.5 1.6 8-7.1-4.1-7.1 4.1 1.6-8-6-5.5 8.1-1z"
            fill="#e8b84b"
            stroke="var(--winter-orn-stroke)"
            strokeWidth="0.9"
            strokeLinejoin="round"
          />
        </g>

        {/* Thread 3: Muted crimson bauble */}
        <g className="winter-sway-fast" style={{ transformOrigin: "130px 0px" }}>
          <line x1="130" y1="0" x2="130" y2="114" stroke="var(--winter-thread)" strokeWidth="1.1" />
          <rect x="126.5" y="112" width="7" height="3.5" rx="1" fill="#c99a3e" />
          <circle cx="130" cy="125" r="9.5" fill="url(#orn-red)" stroke="var(--winter-orn-stroke)" strokeWidth="1" />
          <circle cx="127" cy="122" r="2" fill="#ffe4e0" opacity="0.8" />
        </g>

        <defs>
          <radialGradient id="orn-gold" cx="35%" cy="30%" r="70%">
            <stop offset="0%" stopColor="#f9dc84" />
            <stop offset="100%" stopColor="#d49b35" />
          </radialGradient>
          <radialGradient id="orn-red" cx="35%" cy="30%" r="70%">
            <stop offset="0%" stopColor="#e58677" />
            <stop offset="100%" stopColor="#b84a45" />
          </radialGradient>
        </defs>
      </svg>

      <svg
        className="winter-ornaments winter-ornaments-right hidden md:block"
        width="180"
        height="180"
        viewBox="0 0 180 180"
        fill="none"
      >
        {/* Thread 1: Pine-teal ornament */}
        <g className="winter-sway-mid" style={{ transformOrigin: "44px 0px" }}>
          <line x1="44" y1="0" x2="44" y2="106" stroke="var(--winter-thread)" strokeWidth="1.1" />
          <rect x="40.5" y="104" width="7" height="3.5" rx="1" fill="#c99a3e" />
          <circle cx="44" cy="117" r="9.5" fill="url(#orn-pine)" stroke="var(--winter-orn-stroke)" strokeWidth="1" />
          <circle cx="41" cy="114" r="2" fill="#d9f5ee" opacity="0.8" />
        </g>

        {/* Thread 2: Delicate gold diamond */}
        <g className="winter-sway-slow" style={{ transformOrigin: "92px 0px" }}>
          <line x1="92" y1="0" x2="92" y2="58" stroke="var(--winter-thread)" strokeWidth="1.1" />
          <path
            d="M92 58 100 70 92 82 84 70Z"
            fill="url(#orn-gold-r)"
            stroke="var(--winter-orn-stroke)"
            strokeWidth="0.9"
            strokeLinejoin="round"
          />
        </g>

        {/* Thread 3: Soft crimson bauble */}
        <g className="winter-sway-fast" style={{ transformOrigin: "136px 0px" }}>
          <line x1="136" y1="0" x2="136" y2="84" stroke="var(--winter-thread)" strokeWidth="1.2" />
          <rect x="132" y="82" width="8" height="4" rx="1" fill="#c99a3e" />
          <circle cx="136" cy="98" r="11.5" fill="url(#orn-red-r)" stroke="var(--winter-orn-stroke)" strokeWidth="1" />
          <circle cx="132" cy="94" r="2.4" fill="#ffe4e0" opacity="0.85" />
        </g>

        <defs>
          <radialGradient id="orn-pine" cx="35%" cy="30%" r="70%">
            <stop offset="0%" stopColor="#6eb4a4" />
            <stop offset="100%" stopColor="#2e685f" />
          </radialGradient>
          <radialGradient id="orn-gold-r" cx="35%" cy="30%" r="70%">
            <stop offset="0%" stopColor="#f9dc84" />
            <stop offset="100%" stopColor="#d49b35" />
          </radialGradient>
          <radialGradient id="orn-red-r" cx="35%" cy="30%" r="70%">
            <stop offset="0%" stopColor="#e58677" />
            <stop offset="100%" stopColor="#b84a45" />
          </radialGradient>
        </defs>
      </svg>

      {/* Panoramic layered Nordic mountain peaks, dense pine forest & snowdrifts */}
      <svg
        className="winter-horizon"
        viewBox="0 0 1440 380"
        preserveAspectRatio="xMidYMax slice"
        fill="none"
      >
        {/* Far alpine snow peaks framing left & right */}
        <path
          d="M0 280 L145 145 L285 248 L410 180 L555 275 L720 290 L885 270 L1035 178 L1170 245 L1315 135 L1440 240 V380 H0 Z"
          fill="var(--winter-peak)"
        />

        {/* Distant misty ridge */}
        <path
          d="M0 285 Q190 210 420 262 T890 268 T1260 220 T1440 255 V380 H0 Z"
          fill="var(--winter-hill-far)"
        />

        {/* Dense distant pine forest (left + mid-left + mid-right + right) */}
        <g fill="var(--winter-pine-far)">
          <path d="M56 150 26 218h13l-26 52h35v36h16v-36h35l-26-52h13z" />
          <path d="M126 122 92 198h15l-29 56h39v36h18v-36h39l-29-56h15z" />
          <path d="M198 164 172 224h11l-22 44h31v28h14v-28h31l-22-44h11z" />
          <path d="M270 192 250 238h9l-18 34h24v22h11v-22h24l-18-34h9z" />
          <path d="M342 214 326 252h7l-14 26h19v18h9v-18h19l-14-26h7z" />
          <path d="M412 228 399 260h6l-11 22h15v14h7v-14h15l-11-22h6z" />

          <path d="M1032 226 1019 258h6l-11 22h15v14h7v-14h15l-11-22h6z" />
          <path d="M1102 210 1086 248h7l-14 28h19v18h9v-18h19l-14-28h7z" />
          <path d="M1174 188 1154 234h9l-18 36h24v22h11v-22h24l-18-36h9z" />
          <path d="M1248 160 1222 220h11l-22 46h31v28h14v-28h31l-22-46h11z" />
          <path d="M1324 120 1290 196h15l-29 56h39v36h18v-36h39l-29-56h15z" />
          <path d="M1396 152 1366 220h13l-26 52h35v36h16v-36h35l-26-52h13z" />
        </g>

        {/* Midground snow hill */}
        <path
          d="M0 308 Q260 250 550 302 T1080 296 T1440 274 V380 H0 Z"
          fill="var(--winter-hill-mid)"
        />

        {/* Foreground sculpted pine trees (richer density framing left & right) */}
        <g fill="var(--winter-pine-near)">
          <path d="M42 162 2 248h18l-34 64h46v42h20v-42h46l-34-64h18z" />
          <path d="M128 198 96 266h14l-26 50h36v32h16v-32h36l-26-50h14z" />
          <path d="M214 226 188 282h11l-21 40h29v24h13v-24h29l-21-40h11z" />
          <path d="M294 252 274 294h8l-15 30h22v18h10v-18h22l-15-30h8z" />

          <path d="M1146 252 1126 294h8l-15 30h22v18h10v-18h22l-15-30h8z" />
          <path d="M1226 224 1200 280h11l-21 40h29v24h13v-24h29l-21-40h11z" />
          <path d="M1312 196 1280 264h14l-26 50h36v32h16v-32h36l-26-50h14z" />
          <path d="M1398 158 1358 244h18l-34 64h46v44h20v-44h46l-34-64h18z" />
        </g>

        {/* Warm festive holiday tree lights on foreground pines */}
        <g className="winter-lights">
          <circle cx="36" cy="222" r="2.8" fill="#f8d474" />
          <circle cx="54" cy="254" r="2.6" fill="#e58677" />
          <circle cx="28" cy="284" r="2.6" fill="#fff3cc" />
          <circle cx="122" cy="252" r="2.4" fill="#f8d474" />
          <circle cx="138" cy="280" r="2.3" fill="#e58677" />
          <circle cx="208" cy="276" r="2.2" fill="#fff3cc" />
          <circle cx="222" cy="298" r="2.1" fill="#f8d474" />

          <circle cx="1220" cy="274" r="2.2" fill="#fff3cc" />
          <circle cx="1234" cy="296" r="2.1" fill="#f8d474" />
          <circle cx="1306" cy="250" r="2.4" fill="#f8d474" />
          <circle cx="1322" cy="278" r="2.3" fill="#e58677" />
          <circle cx="1392" cy="218" r="2.8" fill="#f8d474" />
          <circle cx="1410" cy="250" r="2.6" fill="#e58677" />
          <circle cx="1384" cy="282" r="2.6" fill="#fff3cc" />
        </g>

        {/* Foreground soft snowdrift */}
        <path
          d="M0 338 Q320 300 720 338 T1440 326 V380 H0 Z"
          fill="var(--winter-hill-front)"
        />
      </svg>

      {/* Layer A: Brisk, denser frosted snowfall with gentle diagonal wind drift */}
      {SOFT_SNOW.map((flake, idx) => (
        <span
          key={`soft-${idx}`}
          className="login-snowflake"
          style={
            {
              left: flake.left,
              width: `${flake.size}px`,
              height: `${flake.size}px`,
              animationDuration: flake.duration,
              animationDelay: flake.delay,
              "--snow-drift": flake.drift,
            } as CSSProperties
          }
        />
      ))}

      {/* Layer B: Crisp geometric crystal snowflakes */}
      {CRYSTAL_FLAKES.map((flake, idx) => (
        <span
          key={`crystal-${idx}`}
          className="login-crystal-flake"
          style={{
            left: flake.left,
            opacity: flake.opacity,
            animationDuration: flake.duration,
            animationDelay: flake.delay,
          }}
        >
          <CrystalFlakeSvg size={flake.size} />
        </span>
      ))}
    </div>
  );
}
