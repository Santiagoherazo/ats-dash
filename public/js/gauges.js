// Relojes analógicos en SVG con aguja suavizada (un solo bucle rAF compartido).
const NS = 'http://www.w3.org/2000/svg';
const gauges = new Set();
let last = 0, running = false;

const rad = (deg) => (deg * Math.PI) / 180;
const pt = (cx, cy, r, a) => [cx + r * Math.sin(rad(a)), cy - r * Math.cos(rad(a))];
function arc(cx, cy, r, a0, a1) {
  const [x0, y0] = pt(cx, cy, r, a0), [x1, y1] = pt(cx, cy, r, a1);
  return `M${x0.toFixed(2)} ${y0.toFixed(2)}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

/**
 * opts: { min, max, start, end, major, minor, label(v)->string, zones:[{from,to,color}],
 *         title, unit, big (bool), face }
 */
export function createGauge(host, opts) {
  const o = { start: -135, end: 135, minor: 0, big: false, zones: [], ...opts };
  const cx = 100, cy = 100;
  const toA = (v) => o.start + ((v - o.min) / (o.max - o.min)) * (o.end - o.start);
  let svg = `<svg viewBox="0 0 200 200" class="gauge ${o.big ? 'big' : 'mini'}" role="img" aria-label="${o.title || ''}">
  <defs>
    <radialGradient id="face-${o.id}" cx="50%" cy="42%" r="62%"><stop offset="0" stop-color="#1b1f26"/><stop offset=".75" stop-color="#0b0d11"/><stop offset="1" stop-color="#050608"/></radialGradient>
    <linearGradient id="chrome-${o.id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f4f6f9"/><stop offset=".25" stop-color="#8a95a2"/><stop offset=".5" stop-color="#2b3138"/><stop offset=".75" stop-color="#b9c1ca"/><stop offset="1" stop-color="#59616b"/></linearGradient>
    <linearGradient id="glass-${o.id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".5" stop-color="#fff" stop-opacity=".02"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  </defs>
  <circle cx="100" cy="100" r="99" fill="url(#chrome-${o.id})"/>
  <circle cx="100" cy="100" r="93" fill="#0a0b0d"/>
  <circle cx="100" cy="100" r="90" fill="url(#face-${o.id})"/>`;

  // zonas de color
  for (const z of o.zones) {
    svg += `<path d="${arc(cx, cy, 84, toA(z.from), toA(z.to))}" stroke="${z.color}" stroke-width="4" fill="none" opacity=".9"/>`;
  }
  // marcas
  const ticks = [];
  if (o.minor) for (let v = o.min; v <= o.max + 1e-9; v += o.minor) ticks.push([v, false]);
  for (let v = o.min; v <= o.max + 1e-9; v += o.major) ticks.push([v, true]);
  svg += '<g class="ticks">';
  for (const [v, isMajor] of ticks) {
    const a = toA(v);
    const [x0, y0] = pt(cx, cy, 79, a), [x1, y1] = pt(cx, cy, isMajor ? 68 : 73, a);
    svg += `<line x1="${x0.toFixed(2)}" y1="${y0.toFixed(2)}" x2="${x1.toFixed(2)}" y2="${y1.toFixed(2)}" stroke="#e9edf2" stroke-width="${isMajor ? 2.2 : 1}" stroke-linecap="round" opacity="${isMajor ? 1 : .65}"/>`;
  }
  svg += '</g><g class="nums" fill="#e9edf2" font-family="\'Barlow Condensed\',\'Arial Narrow\',system-ui,sans-serif" font-weight="600" text-anchor="middle">';
  const fs = o.big ? 14 : 12;
  for (let v = o.min; v <= o.max + 1e-9; v += o.major) {
    const [x, y] = pt(cx, cy, o.big ? 55 : 56, toA(v));
    const t = o.label ? o.label(v) : String(v);
    svg += `<text x="${x.toFixed(2)}" y="${(y + fs * 0.35).toFixed(2)}" font-size="${fs}">${t}</text>`;
  }
  svg += '</g>';
  // textos de la esfera
  if (o.title) svg += `<text x="100" y="${o.big ? 128 : 134}" text-anchor="middle" font-size="${o.big ? 11 : 10.5}" letter-spacing="1.5" fill="#9fb0c2" font-family="system-ui,sans-serif" font-weight="600">${o.title}</text>`;
  if (o.unit) svg += `<text class="g-unit" x="100" y="${o.big ? 141 : 148}" text-anchor="middle" font-size="9" letter-spacing="1" fill="#6f8296" font-family="system-ui,sans-serif">${o.unit}</text>`;
  if (o.iconSvg) svg += `<g transform="translate(88 ${o.big ? 150 : 150}) scale(1)" color="#9fb0c2">${o.iconSvg}</g>`;
  // aguja
  svg += `<g class="needle" transform="rotate(${o.start} 100 100)">
    <polygon points="98.2,100 101.8,100 100.9,${o.big ? 22 : 26} 99.1,${o.big ? 22 : 26}" fill="#ff6a2a" opacity=".9"/>
    <polygon points="97.8,104 102.2,104 100.8,${o.big ? 22 : 26} 99.2,${o.big ? 22 : 26}" fill="#ff7b3a"/>
    <polygon points="97.8,104 102.2,104 101.5,116 98.5,116" fill="#b8431a"/>
  </g>
  <circle cx="100" cy="100" r="9" fill="url(#chrome-${o.id})"/><circle cx="100" cy="100" r="5" fill="#0c0e11"/>
  <path d="M18 78A86 86 0 0 1 182 78Q100 60 18 78z" fill="url(#glass-${o.id})"/>
  <circle class="dim" cx="100" cy="100" r="90" fill="#000" opacity="0"/>
  </svg>`;
  host.innerHTML = svg;
  const needle = host.querySelector('.needle');
  const dim = host.querySelector('.dim');
  const g = { cur: o.min, target: o.min, o, needle, dim, host,
    set(v) { g.target = Math.max(o.min, Math.min(o.max, Number.isFinite(v) ? v : o.min)); },
    setDim(on) { dim.setAttribute('opacity', on ? '.55' : '0'); },
    destroy() { gauges.delete(g); host.innerHTML = ''; },
    angle() { return o.start + ((g.cur - o.min) / (o.max - o.min)) * (o.end - o.start); } };
  gauges.add(g);
  g.draw = () => needle.setAttribute('transform', `rotate(${g.angle().toFixed(2)} 100 100)`);
  g.draw();
  start();
  return g;
}

function frame(t) {
  const dt = Math.min(0.1, (t - last) / 1000 || 0.016);
  last = t;
  const k = 1 - Math.exp(-dt * 7);
  for (const g of gauges) {
    const d = g.target - g.cur;
    if (Math.abs(d) > (g.o.max - g.o.min) * 0.0004) { g.cur += d * k; g.draw(); }
  }
  requestAnimationFrame(frame);
}
function start() { if (!running) { running = true; requestAnimationFrame(frame); } }
