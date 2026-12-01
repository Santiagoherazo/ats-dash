// Escena SVG: camión visto de frente y de atrás. Cada lámpara reacciona por CSS
// a las clases que pone applyScene() en el <svg> (s-low, s-high, s-bl-l, …).

const NS = 'http://www.w3.org/2000/svg';

const frontLamp = (cx, side) => `
  <g class="lamp-${side}">
    <rect x="${cx - 27}" y="214" width="54" height="42" rx="12" fill="url(#gChromeV)"/>
    <rect x="${cx - 23}" y="218" width="46" height="34" rx="9" fill="#0a0f16"/>
    <ellipse cx="${cx}" cy="235" rx="19" ry="13" fill="url(#gReflector)"/>
    <ellipse class="lens-low" cx="${cx}" cy="237" rx="19" ry="13" fill="url(#gLensLow)"/>
    <ellipse class="lens-high" cx="${cx}" cy="229" rx="14" ry="7.500" fill="url(#gLensHigh)"/>
    <path d="M${cx - 20} 222 q20 -8 40 0" stroke="#fff" stroke-opacity=".18" fill="none" stroke-width="2"/>
  </g>
  <rect x="${cx - 24}" y="204" width="48" height="6" rx="3" fill="#4a3d26"/>
  <rect class="park-lit" x="${cx - 24}" y="204" width="48" height="6" rx="3" fill="#ffe2a0"/>
  <rect x="${cx - 25}" y="263" width="50" height="15" rx="6" fill="#3d2a08" stroke="#14100a" stroke-width="1.500"/>
  <rect class="turn-lit turn-${side}-lit" x="${cx - 25}" y="263" width="50" height="15" rx="6" fill="#ffb21c"/>
  <circle class="bloom-turn turn-${side}-lit" cx="${cx}" cy="270" r="48" fill="url(#gAmber)"/>
  <circle class="bloom-low" cx="${cx}" cy="237" r="74" fill="url(#gWarm)"/>
  <circle class="bloom-high" cx="${cx}" cy="233" r="104" fill="url(#gCool)"/>`;

const rearCluster = (cx, side) => `
  <rect x="${cx - 14}" y="214" width="28" height="86" rx="10" fill="#101216" stroke="#2a2f36" stroke-width="1.500"/>
  <circle cx="${cx}" cy="231" r="9" fill="#4a2f06"/>
  <circle class="r-turn turn-${side}-lit" cx="${cx}" cy="231" r="9" fill="#ffb21c"/>
  <circle cx="${cx}" cy="257" r="9" fill="#4a0d0d"/>
  <circle class="r-tail" cx="${cx}" cy="257" r="9" fill="#ff3b30"/>
  <circle class="r-brake" cx="${cx}" cy="257" r="9" fill="#ff5a4a"/>
  <circle cx="${cx}" cy="283" r="9" fill="#2a2d33"/>
  <circle class="r-rev" cx="${cx}" cy="283" r="9" fill="#ffffff"/>
  <circle class="bloom-turn turn-${side}-lit" cx="${cx}" cy="231" r="46" fill="url(#gAmber)"/>
  <circle class="bloom-tail" cx="${cx}" cy="257" r="40" fill="url(#gRed)"/>
  <circle class="bloom-brake" cx="${cx}" cy="257" r="66" fill="url(#gRed)"/>
  <circle class="bloom-rev" cx="${cx}" cy="283" r="52" fill="url(#gWhite)"/>`;

const grille = (() => {
  let bars = '';
  for (let i = 0; i < 9; i++) bars += `<rect x="${245 + i * 13}" y="196" width="7" height="112" rx="2" fill="url(#gChromeH)"/>`;
  return bars;
})();

let ribs = '';
for (let x = 144; x < 480; x += 24) ribs += `<line x1="${x}" y1="32" x2="${x}" y2="322" stroke="#000" stroke-opacity=".18" stroke-width="2"/><line x1="${x + 2}" y1="32" x2="${x + 2}" y2="322" stroke="#fff" stroke-opacity=".10" stroke-width="1"/>`;

export const SCENE_SVG = `
<svg id="scene" class="scene-svg view-front" viewBox="0 0 600 430" xmlns="${NS}" role="img" aria-label="Camión">
<defs>
  <linearGradient id="gSky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#050913"/><stop offset=".6" stop-color="#101a2c"/><stop offset="1" stop-color="#1d2b44"/></linearGradient>
  <linearGradient id="gRoad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#23272e"/><stop offset="1" stop-color="#0b0c0f"/></linearGradient>
  <linearGradient id="gPaint" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#14284a"/><stop offset=".3" stop-color="#2c5086"/><stop offset=".5" stop-color="#3f6fb0"/><stop offset=".7" stop-color="#2c5086"/><stop offset="1" stop-color="#14284a"/></linearGradient>
  <linearGradient id="gPaintV" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a69a8"/><stop offset=".5" stop-color="#27497c"/><stop offset="1" stop-color="#16294a"/></linearGradient>
  <linearGradient id="gChromeV" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6f8fb"/><stop offset=".3" stop-color="#8f9aa7"/><stop offset=".55" stop-color="#2d343c"/><stop offset=".8" stop-color="#b8c0c9"/><stop offset="1" stop-color="#5d6670"/></linearGradient>
  <linearGradient id="gChromeH" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#58616b"/><stop offset=".35" stop-color="#f4f6f9"/><stop offset=".65" stop-color="#9aa5b1"/><stop offset="1" stop-color="#3b424a"/></linearGradient>
  <linearGradient id="gGlass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0c1726"/><stop offset=".55" stop-color="#16263c"/><stop offset="1" stop-color="#0a1320"/></linearGradient>
  <linearGradient id="gGlare" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".0"/><stop offset=".5" stop-color="#fff" stop-opacity=".12"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <linearGradient id="gAlu" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#4b525c"/><stop offset=".25" stop-color="#8b94a0"/><stop offset=".5" stop-color="#9aa3af"/><stop offset=".75" stop-color="#868f9b"/><stop offset="1" stop-color="#454c56"/></linearGradient>
  <radialGradient id="gReflector" cx="50%" cy="45%" r="60%"><stop offset="0" stop-color="#3a4558"/><stop offset="1" stop-color="#0d121a"/></radialGradient>
  <radialGradient id="gLensLow" cx="50%" cy="50%" r="55%"><stop offset="0" stop-color="#ffffff"/><stop offset=".6" stop-color="#fff1c9"/><stop offset="1" stop-color="#ffd98a"/></radialGradient>
  <radialGradient id="gLensHigh" cx="50%" cy="50%" r="55%"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#bfe0ff"/></radialGradient>
  <radialGradient id="gWarm"><stop offset="0" stop-color="#fff3cf" stop-opacity=".95"/><stop offset=".35" stop-color="#ffe19a" stop-opacity=".45"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
  <radialGradient id="gCool"><stop offset="0" stop-color="#f2f8ff" stop-opacity="1"/><stop offset=".3" stop-color="#cfe6ff" stop-opacity=".55"/><stop offset="1" stop-color="#9ccaff" stop-opacity="0"/></radialGradient>
  <radialGradient id="gAmber"><stop offset="0" stop-color="#ffcf5a" stop-opacity=".95"/><stop offset=".4" stop-color="#ff9d0a" stop-opacity=".4"/><stop offset="1" stop-color="#ff8a00" stop-opacity="0"/></radialGradient>
  <radialGradient id="gRed"><stop offset="0" stop-color="#ff5a4a" stop-opacity=".95"/><stop offset=".4" stop-color="#ff2a1a" stop-opacity=".4"/><stop offset="1" stop-color="#ff1a00" stop-opacity="0"/></radialGradient>
  <radialGradient id="gWhite"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".4" stop-color="#f1f5ff" stop-opacity=".4"/><stop offset="1" stop-color="#dfe8ff" stop-opacity="0"/></radialGradient>
  <radialGradient id="gPoolWarm" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#fff0c4" stop-opacity=".9"/><stop offset=".55" stop-color="#ffdc94" stop-opacity=".35"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
  <radialGradient id="gPoolCool" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#f4f9ff" stop-opacity=".95"/><stop offset=".55" stop-color="#c8e2ff" stop-opacity=".45"/><stop offset="1" stop-color="#a7d0ff" stop-opacity="0"/></radialGradient>
  <linearGradient id="gRay" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff6dc" stop-opacity=".5"/><stop offset="1" stop-color="#fff6dc" stop-opacity=".05"/></linearGradient>
  <linearGradient id="gRayHi" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#eaf4ff" stop-opacity=".7"/><stop offset="1" stop-color="#eaf4ff" stop-opacity=".08"/></linearGradient>
  <linearGradient id="gBeam" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffc24a" stop-opacity="0"/><stop offset="1" stop-color="#ffd27a" stop-opacity=".95"/></linearGradient>
  <clipPath id="cpGround"><rect x="0" y="262" width="600" height="168"/></clipPath>
</defs>

<!-- fondo -->
<rect width="600" height="430" fill="url(#gSky)"/>
<g fill="#fff" opacity=".55"><circle cx="60" cy="30" r="1.200"/><circle cx="140" cy="62" r="1"/><circle cx="520" cy="40" r="1.300"/><circle cx="470" cy="84" r="1"/><circle cx="360" cy="18" r="1"/><circle cx="230" cy="26" r="1.100"/><circle cx="570" cy="110" r="1"/><circle cx="30" cy="120" r="1"/></g>
<path d="M0 238 Q70 210 150 232 T300 226 T450 230 T600 218 V270 H0Z" fill="#0b1220"/>
<rect y="262" width="600" height="168" fill="url(#gRoad)"/>
<g stroke="#e8e0b0" stroke-opacity=".28" stroke-width="3" stroke-dasharray="26 22"><line x1="300" y1="262" x2="300" y2="430"/></g>
<g stroke="#fff" stroke-opacity=".16" stroke-width="3"><line x1="40" y1="262" x2="-60" y2="430"/><line x1="560" y1="262" x2="660" y2="430"/></g>

<!-- ======================= VISTA FRONTAL ======================= -->
<g id="v-front">
  <!-- haces sobre la calzada (detrás del camión) -->
  <g clip-path="url(#cpGround)">
    <g class="beam-low-pool">
      <ellipse cx="190" cy="408" rx="150" ry="26" fill="url(#gPoolWarm)"/>
      <ellipse cx="410" cy="408" rx="150" ry="26" fill="url(#gPoolWarm)"/>
      <polygon points="172,262 30,430 330,430" fill="url(#gRay)" opacity=".45"/>
      <polygon points="428,262 270,430 570,430" fill="url(#gRay)" opacity=".45"/>
    </g>
    <g class="beam-high-pool">
      <ellipse cx="300" cy="410" rx="330" ry="38" fill="url(#gPoolCool)"/>
      <polygon points="176,262 -80,430 420,430" fill="url(#gRayHi)" opacity=".5"/>
      <polygon points="424,262 180,430 680,430" fill="url(#gRayHi)" opacity=".5"/>
    </g>
    <g class="beam-turn-pool"><ellipse cx="190" cy="404" rx="120" ry="16" fill="url(#gAmber)" class="turn-l-lit"/><ellipse cx="410" cy="404" rx="120" ry="16" fill="url(#gAmber)" class="turn-r-lit"/></g>
  </g>
  <ellipse cx="300" cy="388" rx="215" ry="12" fill="#000" opacity=".55"/>

  <g transform="translate(0,14)">
    <!-- neumáticos -->
    <rect x="110" y="262" width="46" height="114" rx="10" fill="#0c0d0f"/><rect x="444" y="262" width="46" height="114" rx="10" fill="#0c0d0f"/>
    <g stroke="#1b1d21" stroke-width="2"><path d="M118 280h30M118 300h30M118 320h30M118 340h30M118 360h30M452 280h30M452 300h30M452 320h30M452 340h30M452 360h30"/></g>
    <!-- cabina -->
    <rect x="166" y="24" width="268" height="132" rx="16" fill="url(#gPaint)"/>
    <rect x="166" y="24" width="268" height="10" rx="5" fill="#fff" opacity=".12"/>
    <!-- parabrisas -->
    <path d="M184 60 H416 L408 138 H192 Z" fill="url(#gGlass)" stroke="#0a0e14" stroke-width="3"/>
    <path d="M200 62 L250 62 L214 138 L192 138 Z" fill="url(#gGlare)"/>
    <path d="M300 60 V138" stroke="#0a0e14" stroke-width="3"/>
    <rect class="dash-glow" x="192" y="116" width="216" height="22" fill="#0e2a1c" opacity="0"/>
    <!-- visera con luces de gálibo -->
    <path d="M172 40 H428 L424 62 H176 Z" fill="#0b0e13" stroke="#1d232c" stroke-width="2"/>
    <g id="markers">
      ${[210, 255, 300, 345, 390].map((x) => `<circle cx="${x}" cy="51" r="5" fill="#4a3608"/><circle class="marker-lit" cx="${x}" cy="51" r="5" fill="#ffc03a"/><circle class="marker-lit bloom-m" cx="${x}" cy="51" r="20" fill="url(#gAmber)"/>`).join('')}
    </g>
    <!-- limpiaparabrisas -->
    <g class="wiper" style="transform-origin:236px 134px"><line x1="236" y1="134" x2="316" y2="130" stroke="#1b1f26" stroke-width="3.500" stroke-linecap="round"/><line x1="262" y1="132.500" x2="316" y2="130" stroke="#06080b" stroke-width="5.500" stroke-linecap="round"/></g>
    <g class="wiper" style="transform-origin:342px 134px"><line x1="342" y1="134" x2="400" y2="131" stroke="#1b1f26" stroke-width="3.500" stroke-linecap="round"/><line x1="360" y1="133" x2="400" y2="131" stroke="#06080b" stroke-width="5.500" stroke-linecap="round"/></g>
    <!-- espejos -->
    <g><line x1="168" y1="92" x2="142" y2="92" stroke="#aab4c0" stroke-width="4"/><rect x="116" y="64" width="28" height="74" rx="8" fill="#0a0c10" stroke="url(#gChromeV)" stroke-width="3"/><rect x="120" y="70" width="8" height="62" rx="4" fill="#fff" opacity=".12"/></g>
    <g><line x1="432" y1="92" x2="458" y2="92" stroke="#aab4c0" stroke-width="4"/><rect x="456" y="64" width="28" height="74" rx="8" fill="#0a0c10" stroke="url(#gChromeV)" stroke-width="3"/><rect x="472" y="70" width="8" height="62" rx="4" fill="#fff" opacity=".12"/></g>
    <!-- capó -->
    <path d="M224 150 H376 L384 200 V330 H216 V200 Z" fill="url(#gPaint)"/>
    <path d="M224 150 H376 L378 162 H222 Z" fill="#fff" opacity=".13"/>
    <!-- parrilla -->
    <rect x="236" y="186" width="128" height="128" rx="8" fill="url(#gChromeV)"/>
    <rect x="241" y="191" width="118" height="118" rx="5" fill="#07080a"/>
    ${grille}
    <circle cx="300" cy="172" r="10" fill="url(#gChromeV)" stroke="#1b1f26" stroke-width="1.500"/><circle cx="300" cy="172" r="4" fill="#c1121f"/>
    <!-- guardabarros -->
    <path d="M140 326 V246 Q140 204 182 198 L226 198 V326 Z" fill="url(#gPaintV)"/>
    <path d="M460 326 V246 Q460 204 418 198 L374 198 V326 Z" fill="url(#gPaintV)"/>
    <path d="M140 246 Q140 204 182 198 L226 198" fill="none" stroke="#fff" stroke-opacity=".18" stroke-width="2"/>
    <path d="M460 246 Q460 204 418 198 L374 198" fill="none" stroke="#fff" stroke-opacity=".18" stroke-width="2"/>
    ${frontLamp(182, 'l')}
    ${frontLamp(418, 'r')}
    <!-- parachoques -->
    <path d="M120 322 H480 L472 354 Q300 364 128 354 Z" fill="url(#gChromeV)"/>
    <path d="M128 332 H472" stroke="#fff" stroke-opacity=".5" stroke-width="1.500"/>
    <rect x="266" y="326" width="68" height="24" rx="3" fill="#e9edf2" stroke="#1a1d22" stroke-width="1.500"/>
    <text id="plate-f" x="300" y="343" text-anchor="middle" font-size="13" font-weight="800" fill="#1b2a4a" font-family="'Barlow Condensed',Arial Narrow,system-ui,sans-serif" letter-spacing="1">ATS</text>
    <!-- baliza -->
    <g id="beacon">
      <rect x="284" y="21" width="32" height="6" rx="2" fill="#0b0d10"/>
      <path d="M286 22 a14 14 0 0 1 28 0 z" fill="#5a3a08" stroke="#1b1308" stroke-width="1.500"/>
      <g class="beacon-lit">
        <circle class="beacon-bloom" cx="300" cy="14" r="90" fill="url(#gAmber)"/>
        <path class="beacon-dome" d="M286 22 a14 14 0 0 1 28 0 z" fill="#ffc43a"/>
      </g>
    </g>
    <!-- brillos de lámparas (por encima) -->
  </g>
</g>

<!-- ======================= VISTA TRASERA ======================= -->
<g id="v-rear">
  <g clip-path="url(#cpGround)">
    <g class="rear-pool-tail"><ellipse cx="300" cy="410" rx="250" ry="22" fill="url(#gRed)"/></g>
    <g class="rear-pool-brake"><ellipse cx="300" cy="412" rx="300" ry="34" fill="url(#gRed)"/></g>
    <g class="rear-pool-rev"><ellipse cx="300" cy="410" rx="170" ry="30" fill="url(#gPoolCool)"/></g>
    <g class="beam-turn-pool"><ellipse cx="170" cy="404" rx="110" ry="16" fill="url(#gAmber)" class="turn-l-lit"/><ellipse cx="430" cy="404" rx="110" ry="16" fill="url(#gAmber)" class="turn-r-lit"/></g>
  </g>
  <ellipse cx="300" cy="392" rx="190" ry="11" fill="#000" opacity=".55"/>
  <g transform="translate(0,14)">
    <!-- neumáticos gemelos -->
    <rect x="132" y="296" width="20" height="92" rx="6" fill="#0c0d0f"/><rect x="154" y="296" width="20" height="92" rx="6" fill="#0c0d0f"/>
    <rect x="426" y="296" width="20" height="92" rx="6" fill="#0c0d0f"/><rect x="448" y="296" width="20" height="92" rx="6" fill="#0c0d0f"/>
    <!-- caja -->
    <rect x="118" y="14" width="364" height="318" rx="6" fill="url(#gAlu)"/>
    <g>${ribs}</g>
    <rect x="118" y="14" width="364" height="14" rx="4" fill="#2b3139"/>
    <line x1="300" y1="30" x2="300" y2="326" stroke="#000" stroke-opacity=".55" stroke-width="3"/>
    <g fill="url(#gChromeH)"><rect x="236" y="48" width="7" height="250" rx="3"/><rect x="357" y="48" width="7" height="250" rx="3"/><rect x="284" y="150" width="9" height="40" rx="3"/><rect x="307" y="150" width="9" height="40" rx="3"/></g>
    <!-- luces de gálibo traseras -->
    ${[134, 270, 300, 330, 466].map((x) => `<circle cx="${x}" cy="21" r="5" fill="#4a0d0d"/><circle class="r-marker" cx="${x}" cy="21" r="5" fill="#ff3b30"/><circle class="r-marker bloom-m" cx="${x}" cy="21" r="18" fill="url(#gRed)"/>`).join('')}
    <!-- parachoques ICC -->
    <rect x="124" y="334" width="352" height="14" rx="3" fill="url(#gChromeV)"/>
    <rect x="150" y="326" width="10" height="12" fill="#1b1f26"/><rect x="440" y="326" width="10" height="12" fill="#1b1f26"/>
    <!-- faldones -->
    <rect x="176" y="304" width="30" height="48" rx="3" fill="#0b0c0e"/><rect x="394" y="304" width="30" height="48" rx="3" fill="#0b0c0e"/>
    ${rearCluster(150, 'l')}
    ${rearCluster(450, 'r')}
    <rect x="266" y="308" width="68" height="24" rx="3" fill="#e9edf2" stroke="#1a1d22" stroke-width="1.500"/>
    <text id="plate-r" x="300" y="325" text-anchor="middle" font-size="13" font-weight="800" fill="#1b2a4a" font-family="'Barlow Condensed',Arial Narrow,system-ui,sans-serif" letter-spacing="1">ATS</text>
  </g>
</g>
</svg>`;
