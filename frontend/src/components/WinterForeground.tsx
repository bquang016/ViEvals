/**
 * Small, print-style illustrations that sit in front of the winter landscape.
 * Local SVGs keep the foreground crisp at any display scale.
 */
export function WinterForeground() {
  return (
    <>
      <svg
        aria-hidden="true"
        className="winter-foreground winter-foreground-village"
        viewBox="0 0 360 254"
        fill="none"
      >
        <defs>
          <pattern id="village-ink" width="8" height="9" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="3" r=".5" fill="#344d55" opacity=".3" />
            <circle cx="6" cy="7" r=".35" fill="#344d55" opacity=".25" />
          </pattern>
        </defs>

        {/* Snow bank and a quiet little chalet tucked into the forest. */}
        <path d="M5 233c32-12 58-8 89-9 27-1 49-7 76-8 51-2 98 4 139 15 15 4 30 6 47 6v17H5z" fill="var(--winter-hill-front)" />
        <path d="M20 241c65-4 104-4 153-2 55 2 113 4 155-2" stroke="var(--winter-detail)" strokeWidth="1.2" strokeLinecap="round" />

        <g stroke="#31544f" strokeWidth="1.7" strokeLinejoin="round">
          <path d="M52 205v24" strokeWidth="7" strokeLinecap="round" />
          <path d="M52 23c-8 26-20 43-35 58l11 2c-9 17-19 28-32 39l22 1C7 144-2 157-12 165c35 14 94 14 129 0-16-12-28-26-40-42l22-1c-13-11-23-22-32-39l11-2C63 66 56 49 52 23z" fill="#40796f" />
          <path d="M52 23c-8 26-20 43-35 58l11 2c-9 17-19 28-32 39l22 1C7 144-2 157-12 165c20 8 43 10 64 9z" fill="#6b9a8e" stroke="none" />
          <path d="M30 77c9 4 20 8 31 8M12 121c22 8 43 11 66 7M0 166c30 7 63 7 91 0" stroke="var(--winter-snow-ink)" strokeWidth="6" strokeLinecap="round" />
        </g>

        {/* The main house is a warm red, like painted Scandinavian timber. */}
        <path d="M96 135h119v96H96z" fill="#b9675d" stroke="#6f4948" strokeWidth="1.6" />
        <path d="M96 135h119v96H96z" fill="url(#village-ink)" opacity=".42" />
        <path d="M215 135h35v96h-35z" fill="#8b4f4d" stroke="#6f4948" strokeWidth="1.6" />
        <path d="M96 160h119m-119 21h119m-119 21h119m0-42h35m-35 21h35m-35 21h35" stroke="#754845" strokeWidth="1" opacity=".6" />
        <path d="M190 76h18v51h-18z" fill="#916260" stroke="#6f4948" strokeWidth="1.6" />
        <path d="M187 76h23v6h-23z" fill="var(--winter-snow-ink)" stroke="#6f4948" strokeWidth="1" />

        <path d="m82 143 73-78 73 78z" fill="#365b62" stroke="#315058" strokeWidth="1.8" strokeLinejoin="round" />
        <path d="m155 65 34-7 76 78-37 7z" fill="#29474f" stroke="#315058" strokeWidth="1.8" strokeLinejoin="round" />
        <path d="M80 139 155 61l76 78c-8 4-14 2-18-4L156 78l-59 60c-5 5-12 6-17 1z" fill="var(--winter-snow-ink)" stroke="#9cb2b9" strokeWidth="1.2" strokeLinejoin="round" />
        <path d="m155 61 34-7 79 80-12 5-68-70-25 7z" fill="var(--winter-snow-shade)" stroke="#9cb2b9" strokeWidth="1.2" strokeLinejoin="round" />

        <path d="M147 228v-48a12 12 0 0 1 24 0v48z" fill="#365b62" stroke="#604d49" strokeWidth="1.4" />
        <circle cx="166" cy="201" r="1.6" fill="#e9c571" />
        <path d="M140 231h38" stroke="var(--winter-snow-ink)" strokeWidth="5" strokeLinecap="round" />

        {/* Amber windows: the only warm light in the village. */}
        <g stroke="#694945" strokeWidth="1.5" strokeLinejoin="round">
          <path d="M108 159h24v28h-24zm71 0h24v28h-24z" fill="#ebc777" />
          <path d="M120 159v28m-12-14h24m59-14v28m-12-14h24" />
          <path d="M109 159h22m49 0h22" stroke="var(--winter-snow-ink)" strokeWidth="3" strokeLinecap="round" />
          <path d="M150 109a8 8 0 0 1 16 0v19h-16z" fill="#f1d58f" />
          <path d="M158 101v27m-8-10h16" />
        </g>

        {/* A tiny green wreath and short string of lights beneath the eaves. */}
        <circle cx="159" cy="179" r="4.8" stroke="#7ba38b" strokeWidth="2.7" />
        <path d="m157 182 4 4m0-4-4 4" stroke="#e6a598" strokeWidth="1.1" strokeLinecap="round" />
        <path d="M102 147c38 8 73 8 111 0" stroke="#31544f" strokeWidth=".9" />
        <g fill="#eec576">
          {[110, 128, 148, 167, 187, 205].map((x, i) => (
            <circle key={x} cx={x} cy={i === 0 || i === 5 ? 151 : 154} r="1.9" />
          ))}
        </g>

        {/* A second little cabin peeks from behind the first. */}
        <path d="M246 167h66v65h-66z" fill="#658f97" stroke="#3f6570" strokeWidth="1.5" />
        <path d="m236 169 43-44 45 44z" fill="#395d65" stroke="#3f6570" strokeWidth="1.6" strokeLinejoin="round" />
        <path d="m236 166 42-44 47 45-8 3-38-37-35 37z" fill="var(--winter-snow-ink)" stroke="#9cb2b9" strokeWidth="1" strokeLinejoin="round" />
        <path d="M257 181h18v22h-18zm27 0h18v22h-18z" fill="#eac679" stroke="#3f6570" strokeWidth="1.3" />
        <path d="M266 181v22m-9-11h18m18-11v22m-9-11h18" stroke="#3f6570" strokeWidth="1.2" />
        <path d="M246 217h66M246 206h66" stroke="#426973" strokeWidth="1" opacity=".6" />

        {/* Low, snowy hedgerow and a trail of footprints. */}
        <path d="M88 232c6-6 12-5 18 0 34 5 57 4 84 1 25-2 39-1 61 0 23 5 51 3 75-1" stroke="var(--winter-snow-ink)" strokeWidth="7" strokeLinecap="round" />
        <path d="M178 241l4 1m9 3 5 1m9 3 4 1m10 1 5 1" stroke="var(--winter-detail)" strokeWidth="1.4" strokeLinecap="round" />
      </svg>

      <svg
        aria-hidden="true"
        className="winter-foreground winter-foreground-celebration"
        viewBox="0 0 360 254"
        fill="none"
      >
        <defs>
          <pattern id="parcels-ink" width="8" height="9" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="3" r=".5" fill="#29474f" opacity=".27" />
            <circle cx="6" cy="7" r=".35" fill="#29474f" opacity=".22" />
          </pattern>
        </defs>

        <path d="M4 237c37-7 64-19 105-21 37-2 62 10 102 11 52 1 89-9 145 6v21H4z" fill="var(--winter-hill-front)" />
        <path d="M25 242c60-2 110-6 164-3 65 4 117 5 150-1" stroke="var(--winter-detail)" strokeWidth="1.2" strokeLinecap="round" />

        {/* A decorated fir, with broad cut-paper branches and snowy edges. */}
        <path d="M226 194v42" stroke="#6b5146" strokeWidth="12" strokeLinecap="round" />
        <path d="M225 26C217 57 196 89 169 108c8 3 16 2 24-1-15 29-40 51-68 67 10 5 24 5 34 2-18 29-39 44-63 54 59 15 190 15 248 0-27-15-48-34-62-54 10 3 22 2 32-2-26-16-51-38-66-67 7 3 19 4 33 1-29-19-48-51-56-82Z" fill="#39776e" stroke="#315650" strokeWidth="1.6" strokeLinejoin="round" />
        <path d="M225 26C217 57 196 89 169 108c8 3 16 2 24-1-15 29-40 51-68 67 10 5 24 5 34 2-18 29-39 44-63 54 32 8 81 11 129 11Z" fill="#75a598" />
        <path d="M225 26C217 57 196 89 169 108c8 3 16 2 24-1-15 29-40 51-68 67 10 5 24 5 34 2-18 29-39 44-63 54 32 8 81 11 129 11Z" fill="url(#parcels-ink)" />
        <path d="M163 111c38 11 78 10 124-1m-155 67c48 14 111 13 172 0" stroke="#315650" strokeWidth="1.4" strokeLinecap="round" />
        <path d="M177 101c31 13 64 14 97 1M144 163c55 20 111 20 163 1" stroke="var(--winter-snow-ink)" strokeWidth="6" strokeLinecap="round" />
        <path d="M183 117c28 15 64 19 92 3m-119 80c43 16 88 15 139-3" stroke="#ddb66e" strokeWidth="1.6" strokeLinecap="round" />
        <g stroke="#315650" strokeWidth=".9">
          <circle cx="193" cy="126" r="5" fill="#d47e68" />
          <circle cx="217" cy="133" r="5.4" fill="#eac679" />
          <circle cx="251" cy="131" r="5" fill="#b5b8df" />
          <circle cx="274" cy="122" r="4" fill="#d47e68" />
          <circle cx="172" cy="205" r="5.5" fill="#eac679" />
          <circle cx="201" cy="211" r="5.5" fill="#d47e68" />
          <circle cx="235" cy="212" r="5.5" fill="#eac679" />
          <circle cx="269" cy="208" r="5.5" fill="#b5b8df" />
        </g>
        <g className="winter-tree-star">
          <path d="m225 5 5.4 15 16 .7-12.5 10 4.2 15.4-13.1-8.8-13.1 8.8 4.2-15.4-12.5-10 16-.7z" fill="#eec576" stroke="#a87f42" strokeWidth="1.2" strokeLinejoin="round" />
          <path d="m225 5 5.4 15 16 .7-21.4 6.8-5.4-7.5z" fill="#f7df98" />
        </g>

        {/* Vintage wooden sled carrying wrapped parcels. */}
        <path d="M17 227h114c13 0 21-6 22-14" stroke="#76574e" strokeWidth="3" strokeLinecap="round" />
        <path d="M26 237h115c12 0 24-7 25-16" stroke="#76574e" strokeWidth="3" strokeLinecap="round" />
        <path d="m32 215 1 20m22-22 3 22m72-20 3 19" stroke="#76574e" strokeWidth="2.7" strokeLinecap="round" />
        <path d="m25 215 104-2 19 9-109 2z" fill="#b88f6b" stroke="#76574e" strokeWidth="1.6" strokeLinejoin="round" />
        <path d="M43 168h49v48H43z" fill="#bd6c62" stroke="#634d50" strokeWidth="1.4" />
        <path d="m92 168 14-9v48l-14 9z" fill="#925651" stroke="#634d50" strokeWidth="1.4" />
        <path d="m43 168 14-9h49l-14 9z" fill="#da9182" stroke="#634d50" strokeWidth="1.4" />
        <path d="M62 168h11v48H62z" fill="#eee1b9" />
        <path d="m62 168 14-9h11l-14 9z" fill="#f7ebca" />
        <path d="M69 168c-18 0-25-15-15-15 6 0 13 6 15 15 3-9 9-15 16-13 8 2 4 12-16 13z" fill="#eee1b9" stroke="#634d50" strokeWidth="1.2" />
        <path d="M96 188h36v28H96z" fill="#b4b4db" stroke="#634d50" strokeWidth="1.3" />
        <path d="m132 188 10-6v28l-10 6z" fill="#8386b4" stroke="#634d50" strokeWidth="1.3" />
        <path d="m96 188 10-6h36l-10 6z" fill="#cecae6" stroke="#634d50" strokeWidth="1.3" />
        <path d="M110 188h8v28h-8z" fill="#e9bb64" />

        {/* Gold and green parcels placed at the base of the tree. */}
        <path d="M287 196h50v38h-50z" fill="#e3b867" stroke="#785e45" strokeWidth="1.4" />
        <path d="m337 196 15-8v38l-15 8z" fill="#ba934f" stroke="#785e45" strokeWidth="1.4" />
        <path d="m287 196 15-8h50l-15 8z" fill="#efce89" stroke="#785e45" strokeWidth="1.4" />
        <path d="M307 196h10v38h-10z" fill="#f5ead2" />
        <path d="M312 196c-18 0-24-12-15-14 6-1 12 6 15 14 4-9 10-16 17-13 8 3 0 13-17 13z" fill="#f5ead2" stroke="#785e45" strokeWidth="1.1" />
        <path d="M272 213h29v22h-29z" fill="#89a79c" stroke="#315650" strokeWidth="1.3" />
        <path d="m301 213 9-6v22l-9 6z" fill="#527d72" stroke="#315650" strokeWidth="1.3" />
        <path d="m272 213 9-6h29l-9 6z" fill="#a4c0b3" stroke="#315650" strokeWidth="1.3" />
        <path d="M284 213h6v22h-6z" fill="#f5ead2" />

        <path d="M26 241h48m168 1h35" stroke="var(--winter-detail)" strokeWidth="1.2" strokeLinecap="round" />
      </svg>
    </>
  );
}
