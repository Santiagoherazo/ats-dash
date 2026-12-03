import { Relay, RelayError, cleanUrl, mixedContentProblem } from './api.js?v=21';
import './paint.js?v=22';
import { createGauge } from './gauges.js?v=21';
import { icon } from './icons.js?v=21';
import { SCENE_SVG } from './scene.js?v=21';

/* ───────────── utilidades y ajustes ───────────── */
const $ = (s, r = document) => r.querySelector(s);
const store = {
  get(k, d) { try { const v = localStorage.getItem('atsdash.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('atsdash.' + k, JSON.stringify(v)); } catch { /* sin storage */ } },
  del(k) { try { localStorage.removeItem('atsdash.' + k); } catch { /* */ } },
};
const cfg = {
  url: store.get('url', window.ATS_RELAY_ORIGIN || ''), token: store.get('token', ''),
  units: store.get('units', 'mph'), rate: store.get('rate', 400),
  sound: store.get('sound', true), wake: store.get('wake', true), vib: store.get('vib', true),
  view: store.get('view', 'front'),
};

// ?relay=…&token=…  (sin modo de prueba: si no hay relay, la app muestra SIN CONEXIÓN)
(() => {
  const q = new URLSearchParams(location.search);
  let changed = false;
  if (q.has('relay')) { cfg.url = cleanUrl(q.get('relay')); store.set('url', cfg.url); changed = true; }
  if (q.has('token')) { cfg.token = q.get('token'); store.set('token', cfg.token); changed = true; }
  if (changed) history.replaceState(null, '', location.pathname);   // no dejar el token en la barra
})();

/* La cabina es la pantalla principal: volver a ella con la misma conexión. */
{
  const home = $('#b-home');
  if (home) {
    const q = new URLSearchParams();
    if (cfg.url) q.set('relay', cfg.url);
    if (cfg.token) q.set('token', cfg.token);
    home.href = '/' + (q.toString() ? '?' + q.toString() : '');
  }
}

const UNITS = {
  mph: { spd: (k) => k * 0.621371, spdU: 'MPH', dist: (k) => k * 0.621371, distU: 'mi', temp: (c) => c * 1.8 + 32, tempU: '°F', vol: (l) => l * 0.264172, volU: 'gal' },
  kmh: { spd: (k) => k, spdU: 'KM/H', dist: (k) => k, distU: 'km', temp: (c) => c, tempU: '°C', vol: (l) => l, volU: 'L' },
};
const U = () => UNITS[cfg.units] || UNITS.mph;
const fmt = (v, d = 0) => (Number.isFinite(v) ? v.toLocaleString('es', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');

/* ───────────── DOM: topbar ───────────── */
$('#b-full').innerHTML = icon('fullscreen');
$('#b-settings').innerHTML = icon('gear');

/* Botón de QR: sólo cuando la app la sirve el propio relay (no en Vercel). */
const phoneBtn = $('#b-phone');
if (window.ATS_RELAY_ORIGIN) {
  phoneBtn.hidden = false;
  phoneBtn.addEventListener('click', () => {
    const t = cfg.token ? '?token=' + encodeURIComponent(cfg.token) : '';
    window.open('/qr' + t, '_blank', 'noopener');
  });
}

/* ───────────── relojes ───────────── */
const G = {};
let gaugeKey = '';
function buildGauges(rpmMax) {
  const rpmTop = Math.ceil((rpmMax + 100) / 500) * 500;
  const key = cfg.units + rpmTop;
  if (key === gaugeKey) return;
  gaugeKey = key;
  Object.values(G).forEach((g) => g.destroy());
  const mph = cfg.units === 'mph';
  G.speed = createGauge($('#g-speed'), { id: 'sp', big: true, min: 0, max: mph ? 100 : 160, major: mph ? 10 : 20, minor: mph ? 5 : 10, title: 'VELOCIDAD', unit: U().spdU,
    start: -130, end: 130, zones: [] });
  G.rpm = createGauge($('#g-rpm'), { id: 'rp', big: true, min: 0, max: rpmTop, major: 500, minor: 100, label: (v) => v / 100, title: 'RPM', unit: '× 100',
    start: -130, end: 130, zones: [{ from: rpmMax * 0.92, to: rpmTop, color: '#e5301f' }] });
  const mini = $('#mini-row');
  mini.innerHTML = '';
  const defs = [
    ['fuel', 'COMB.', { min: 0, max: 1, major: 0.5, minor: 0.125, label: (v) => (v === 0 ? 'E' : v === 1 ? 'F' : '½'), zones: [{ from: 0, to: 0.15, color: '#e5301f' }] }],
    ['air', 'AIRE', { min: 0, max: 150, major: 50, minor: 10, zones: [{ from: 0, to: 60, color: '#e5301f' }] }],
    ['water', 'AGUA', mph ? { min: 100, max: 250, major: 50, minor: 10, zones: [{ from: 203, to: 250, color: '#e5301f' }] } : { min: 40, max: 120, major: 40, minor: 10, zones: [{ from: 95, to: 120, color: '#e5301f' }] }],
    ['oil', 'ACEITE', { min: 0, max: 100, major: 50, minor: 10, zones: [{ from: 0, to: 10, color: '#e5301f' }] }],
  ];
  for (const [id, title, o] of defs) {
    const el = document.createElement('div');
    el.className = 'mini';
    el.innerHTML = `<div class="g" id="mg-${id}"></div><div class="cap"><span class="k">${title}</span><span class="v" id="mv-${id}">--</span></div>`;
    mini.appendChild(el);
    G[id] = createGauge($('#mg-' + id), { id, start: -105, end: 105, ...o });
  }
  $('#lcd-unit').textContent = U().spdU;
}

/* ───────────── testigos del tablero ───────────── */
const TELLS = [
  { id: 'left', icon: 'left', c: 'green', t: 'Direccional izquierda', on: (s) => s.left || s.hazard, blink: true },
  { id: 'low', icon: 'low', c: 'green', t: 'Luces bajas', on: (s) => s.low && !s.high },
  { id: 'park', icon: 'park', c: 'green', t: 'Luces de posición', on: (s) => s.parking || s.low || s.high },
  { id: 'high', icon: 'high', c: 'blue', t: 'Luces altas', on: (s) => s.high },
  { id: 'hazard', icon: 'hazard', c: 'red', t: 'Emergencia', on: (s) => s.hazard, blink: true },
  { id: 'right', icon: 'right', c: 'green', t: 'Direccional derecha', on: (s) => s.right || s.hazard, blink: true },
  { id: 'pbrake', icon: 'pbrake', c: 'red', t: 'Freno de estacionamiento', on: (s) => s.parkBrake },
  { id: 'air', icon: 'air', c: 'red', t: 'Presión de aire baja', on: (s) => s.warn.air },
  { id: 'oil', icon: 'oil', c: 'red', t: 'Presión de aceite', on: (s) => s.warn.oil || (s.electric && !s.engine) },
  { id: 'water', icon: 'water', c: 'red', t: 'Temperatura del motor', on: (s) => s.warn.water },
  { id: 'batt', icon: 'battery', c: 'red', t: 'Batería', on: (s) => s.warn.battery || (s.electric && !s.engine) },
  { id: 'fuel', icon: 'fuel', c: 'amber', t: 'Combustible bajo', on: (s) => s.warn.fuel },
  { id: 'adblue', icon: 'adblue', c: 'amber', t: 'AdBlue bajo', on: (s) => s.warn.adblue },
  { id: 'mbrake', icon: 'engine', c: 'amber', t: 'Freno motor', on: (s) => s.motorBrake },
  { id: 'wipers', icon: 'wipers', c: 'green', t: 'Limpiaparabrisas', on: (s) => s.wipers },
  { id: 'beacon', icon: 'beacon', c: 'amber', t: 'Baliza', on: (s) => s.beacon },
  { id: 'cruise', icon: 'cruise', c: 'green', t: 'Control crucero', on: (s) => s.cruise },
  { id: 'diff', icon: 'diff', c: 'amber', t: 'Bloqueo de diferencial', on: (s) => s.diff },
  { id: 'lift', icon: 'lift', c: 'amber', t: 'Eje elevado', on: (s) => s.lift },
  { id: 'trailer', icon: 'trailer', c: 'green', t: 'Remolque acoplado', on: (s) => s.trailer },
  { id: 'rev', icon: 'reverse', c: 'white', t: 'Reversa', on: (s) => s.reverse },
];
const tellEl = {};
{
  const host = $('#tell');
  const head = document.createElement('div');
  head.className = 'tell-head';
  head.innerHTML = '<span>Testigos</span><span class="tell-tag">W900</span>';
  const row1 = document.createElement('div'); row1.className = 'tell-main';
  const row2 = document.createElement('div'); row2.className = 'tell-more';
  for (const t of TELLS) {
    const el = document.createElement('div');
    el.className = `tt ${t.c}${t.blink ? ' blink' : ''}`;
    el.title = t.t; el.setAttribute('aria-label', t.t);
    el.innerHTML = icon(t.icon);
    tellEl[t.id] = el;
    (['left', 'low', 'park', 'high', 'hazard', 'right'].includes(t.id) ? row1 : row2).appendChild(el);
  }
  host.append(head, row1, row2);
}

/* ───────────── mandos (interruptores) ───────────── */
const CONTROLS = [
  { id: 'lblinker', label: 'Izquierda', icon: 'left', kind: 'turn', c: 'green', key: 'left', blink: true, sec: 'Direccionales' },
  { id: 'flasher4way', label: 'Emergencia', icon: 'hazard', kind: 'hazard', c: 'red', key: 'hazard', blink: true },
  { id: 'rblinker', label: 'Derecha', icon: 'right', kind: 'turn', c: 'green', key: 'right', blink: true },
  { id: 'light', label: 'Luces', icon: 'low', kind: 'rocker', c: 'green', key: 'lights', sec: 'Luces' },
  { id: 'lightpark', label: 'Posición', icon: 'park', kind: 'rocker', c: 'amber', key: 'lights' },
  { id: 'hblight', label: 'Largas', icon: 'high', kind: 'rocker', c: 'blue', key: 'high' },
  { id: 'beacon', label: 'Baliza', icon: 'beacon', kind: 'rocker', c: 'amber', key: 'beacon' },
  { id: 'wipers', label: 'Limpias', icon: 'wipers', kind: 'rocker', c: 'green', key: 'wipers', sec: 'Motor y freno' },
  { id: 'engine', label: 'Motor', icon: 'power', kind: 'start', c: 'green', key: 'engine' },
  { id: 'parkingbrake', label: 'Freno mano', icon: 'pbrake', kind: 'knob', c: 'red', key: 'parkBrake' },
  { id: 'lwinopen', label: 'Izq. abre', icon: 'darrow', kind: 'rocker', c: 'green', hold: true, sec: 'Ventanas' },
  { id: 'lwinclose', label: 'Izq. cierra', icon: 'uarrow', kind: 'rocker', c: 'green', hold: true },
  { id: 'rwinopen', label: 'Der. abre', icon: 'darrow', kind: 'rocker', c: 'green', hold: true },
  { id: 'rwinclose', label: 'Der. cierra', icon: 'uarrow', kind: 'rocker', c: 'green', hold: true },
  { id: 'horn', label: 'Claxon', icon: 'horn', kind: 'horn', hold: true, sec: 'Claxon' },
  { id: 'airhorn', label: 'Aire', icon: 'airhorn', kind: 'horn', hold: true },
  { id: 'lighthorn', label: 'Luces+claxon', icon: 'lighthorn', kind: 'horn', hold: true },
  { id: 'attach', label: 'Acoplar remolque', icon: 'attach', kind: 'wide', sec: 'Remolque' },
];
const ctlEl = {};
{
  const host = $('#switches');
  let sec = '';
  let run = 0;
  const flush = () => {
    if (run % 2 === 1) {
      const d = document.createElement('div');
      d.className = 'blank';
      d.setAttribute('aria-hidden', 'true');
      host.appendChild(d);
    }
    run = 0;
  };
  for (const c of CONTROLS) {
    if (c.sec && c.sec !== sec) {
      flush();
      const h = document.createElement('div');
      h.className = 'bank-sec';
      h.textContent = c.sec;
      host.appendChild(h);
      sec = c.sec;
    }
    if (c.kind === 'wide') flush();
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `ctl k-${c.kind} ${c.c || ''}${c.blink ? ' blink' : ''}`;
    b.dataset.action = c.id;
    b.setAttribute('aria-label', c.label);
    b.innerHTML = `<span class="sw"><span class="cap">${icon(c.icon)}</span><span class="led"></span></span><span class="lbl">${c.label}</span>`;
    host.appendChild(b);
    ctlEl[c.id] = b;
    wireControl(b, c);
    if (c.kind !== 'wide') run++;
  }
  flush();
  // Último hueco de la rejilla: abre el panel con todos los mandos del juego.
  const more = document.createElement('button');
  more.type = 'button';
  more.id = 'b-ctl';
  more.className = 'ctl more';
  more.title = 'Todos los mandos del camión';
  more.innerHTML = `<span class="sw"><span class="cap">${icon('grid')}</span></span><span class="lbl">Todos</span>`;
  host.appendChild(more);
}

/* ───────────── todos los mandos ───────────── */
const ctlDlg = $('#dlg-ctl');
const ctlGrid = $('#ctl-grid');
const ctlGroups = $('#ctl-groups');
const ctlMsgEl = $('#ctl-msg');
let cat = null;            // catálogo del relay: grupos + acciones con tecla
let catGroup = 'lights';
const optAct = new Map();  // id de acción → {v, until}
const TOGGLE_ACT = new Set(['hblight', 'beacon', 'flasher4way', 'lblinker', 'rblinker',
  'wipers', 'engine', 'parkingbrake', 'cruiectrl', 'diflock', 'liftaxle']);
const actLabel = new Map(CONTROLS.map((c) => [c.id, c.label]));

function ctlMsg(text, bad = false) {
  ctlMsgEl.textContent = text;
  ctlMsgEl.classList.toggle('bad', bad);
}
function setOptAct(id, v) { optAct.set(id, { v, until: performance.now() + OPT_MS }); }
function actOn(s, id) {
  const o = optAct.get(id);
  if (o && o.until > performance.now()) return o.v;
  return !!(s && s.actions && s.actions[id]);
}
const KEY_LABELS = {
  Alt_L: 'ALT IZQ', Alt_R: 'ALT DER', Shift_L: 'MAYÚS IZQ', Shift_R: 'MAYÚS DER',
  Control_L: 'CTRL IZQ', Control_R: 'CTRL DER', super: 'SUPER',
  space: 'ESPACIO', Return: 'ENTER', Escape: 'ESC', Pause: 'PAUSA',
  Tab: 'TAB', BackSpace: 'BORRAR', Caps_Lock: 'BLOQ MAYÚS',
  Left: '←', Right: '→', Up: '↑', Down: '↓',
  bracketleft: '[', bracketright: ']', semicolon: ';', apostrophe: "'",
  comma: ',', period: '.', slash: '/', backslash: '\\', minus: '−', equal: '=',
  grave: '`', Delete: 'SUPR', Insert: 'INS', Home: 'INICIO', End: 'FIN',
  Prior: 'RE PÁG', Next: 'AV PÁG',
};
function keyLabel(k) {
  if (!k) return '';
  return k.split('+').map((p) => KEY_LABELS[p] || p.toUpperCase()).join(' + ');
}

function renderGroups() {
  ctlGroups.innerHTML = '';
  if (!cat) return;
  for (const g of cat.groups) {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.group = g.id;
    b.className = 'gchip' + (g.id === catGroup ? ' on' : '');
    b.innerHTML = `${icon(g.icon)}<span>${g.label}</span>`;
    b.addEventListener('click', () => { catGroup = g.id; renderGroups(); renderGrid(); });
    ctlGroups.appendChild(b);
  }
}

function renderGrid() {
  ctlGrid.innerHTML = '';
  if (!cat) return;
  const list = cat.actions.filter((a) => a.group === catGroup);
  for (const a of list) {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.action = a.id;
    b.className = `act k-${a.kind} ${a.color || 'green'}` + (a.hold ? ' hold' : '') + (a.ready ? '' : ' nokey');
    b.title = a.title + (a.key ? ` · ${keyLabel(a.key)}` : a.ready ? ' · por el relay' : ' · sin tecla');
    b.innerHTML = `<span class="led"></span><span class="cap">${icon(a.icon)}</span>`
      + `<span class="lbl">${a.label}</span><span class="key">${a.ready ? (a.key ? keyLabel(a.key) : 'relay') : 'sin tecla'}</span>`;
    if (a.hold) wireHold(b, a);
    else b.addEventListener('click', () => pressCtl(a));
    ctlGrid.appendChild(b);
  }
  if (last) paintCtl(view(last));
}

function wireHold(b, a) {
  let held = false;
  let timer = 0;
  const stop = () => { held = false; clearTimeout(timer); b.classList.remove('down'); };
  b.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    if (held) return;
    if (!a.ready) { ctlMsg(`${a.label}: sin tecla. Cierra ATS y usa «Asignar teclas».`, true); return; }
    held = true; b.classList.add('down'); buzz(18); audio();
    timer = setTimeout(stop, 6000);   // nunca dejar la tecla pegada
    (async () => { while (held) await sendAct(a); })();
  });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach((ev) => b.addEventListener(ev, stop));
  b.addEventListener('contextmenu', (e) => e.preventDefault());
}

let actQueue = Promise.resolve();

function sendAct(a) {
  // Un solo POST a la vez: el relay escribe teclas y dos mandos a la vez
  // podrían pisarse (por ejemplo, una ventana y el freno de mano).
  actQueue = actQueue.then(() => doSendAct(a)).catch(() => {});
  return actQueue;
}

async function doSendAct(a) {
  const s = view(last) || {};
  const extra = {};
  if (a.id === 'light') {
    const m = lightModeOf(s);
    const next = m === 'off' ? 'parking' : m === 'parking' ? 'low' : 'off';
    setOpt('lights', next);
    extra.mode = next;
  } else if (a.id === 'lightoff') setOpt('lights', 'off');
  else if (a.id === 'lightpark') setOpt('lights', 'parking');
  else if (a.id === 'lighton') setOpt('lights', 'low');
  else if (TOGGLE_ACT.has(a.id)) setOptAct(a.id, !actOn(s, a.id));
  try {
    const data = await src.press(a.id, extra);
    if (data.mode) setOpt('lights', data.mode);
    pokePoll();
    return data;
  } catch (e) {
    optAct.delete(a.id);
    ctlMsg(`${a.label}: ${e instanceof RelayError ? e.message : 'no se pudo enviar'}`, true);
    pokePoll();
  }
}

function pressCtl(a) {
  buzz(); audio();
  if (!a.ready) {
    ctlMsg(`${a.label}: sin tecla todavía. Cierra ATS y pulsa «Asignar teclas».`, true);
    return;
  }
  ctlMsg('');
  sendAct(a);
}

function paintCtl(s) {
  if (!cat || !ctlDlg.open || !s) return;
  for (const b of ctlGrid.querySelectorAll('.act')) {
    const a = cat.actions.find((x) => x.id === b.dataset.action);
    if (!a) continue;
    b.classList.toggle('on', actOn(s, a.id));
  }
}

async function openCtl(keepMsg = false) {
  if (keepMsg !== true) ctlMsg('');
  if (!src) { ctlDlg.showModal(); ctlMsg('Sin conexión: configura el relay en Ajustes.', true); return; }
  if (!ctlDlg.open) ctlDlg.showModal();
  if (!cat) ctlGrid.innerHTML = '<p class="foot">Leyendo los mandos del relay…</p>';
  try {
    // Se refresca al abrir: si se asignaron teclas desde otro dispositivo, la
    // rejilla no se queda con el catálogo viejo.
    cat = await src.actions();
    for (const a of cat.actions) actLabel.set(a.id, a.label);
    if (cat.ats_running) {
      ctlMsg('ATS está abierto: puedes usar los mandos ya asignados. Para asignar teclas nuevas, ciérralo primero.');
    }
  } catch (e) {
    if (!cat) { ctlMsg(`No se pudo leer el catálogo: ${e.message}`, true); return; }
    ctlMsg(`No se pudo actualizar: ${e.message}`, true);
  }
  renderGroups();
  renderGrid();
  $('#ctl-bind').disabled = !!cat.ats_running;
  if (last) paintCtl(view(last));
}

async function assignKeys() {
  if (!src) return;
  $('#ctl-bind').disabled = true;
  try {
    const plan = await src.bindPlan();
    if (plan.ats_running) {
      ctlMsg('Cierra American Truck Simulator antes de asignar teclas: el juego reescribe sus controles al salir.', true);
      return;
    }
    if (!plan.assigned.length) {
      const left = (plan.unbound || []).length;
      ctlMsg(left
        ? `No quedan teclas simples libres: ${left} mandos siguen sin tecla.`
        : 'Todos los mandos que se pueden asignar ya tienen tecla.');
      return;
    }
    const simple = plan.assigned.filter((a) => !a.combo);
    const combo = plan.assigned.filter((a) => a.combo);
    const detail = [
      simple.length ? `${simple.length} con teclas libres (${simple.slice(0, 4).map((a) => keyLabel(a.key)).join(', ')}…)` : '',
      combo.length ? `${combo.length} con Alt derecho + tecla` : '',
    ].filter(Boolean).join(' y ');
    const left = (plan.unbound || []).length;
    const ok = window.confirm(
      `Se van a escribir ${plan.assigned.length} teclas en controls_*.sii (${detail}).`
      + (left ? `\n\nQuedarán ${left} mandos sin tecla: no quedan teclas simples libres.` : '')
      + `\n\nSe guarda una copia del archivo antes de tocarlo. ¿Continuar?`);
    if (!ok) return;
    const res = await src.bind();
    ctlMsg(`Listo: ${res.changed} teclas asignadas. Copia guardada en ${res.backup || 'la carpeta del perfil'}.`);
    cat = null;
    await openCtl(true);
  } catch (e) {
    ctlMsg(e instanceof RelayError ? e.message : `No se pudo asignar: ${e.message}`, true);
  } finally {
    $('#ctl-bind').disabled = !!(cat && cat.ats_running);
  }
}

$('#b-ctl')?.addEventListener('click', openCtl);
$('#ctl-close').addEventListener('click', () => ctlDlg.close());
$('#ctl-refresh').addEventListener('click', async () => {
  if (!src) { ctlMsg('Sin conexión con el relay.', true); return; }
  ctlMsg('Actualizando…');
  try { cat = await src.actions(); } catch (e) { ctlMsg(e.message, true); return; }
  for (const a of cat.actions) actLabel.set(a.id, a.label);
  renderGroups(); renderGrid();
  $('#ctl-bind').disabled = !!cat.ats_running;
  ctlMsg(cat.ats_running
    ? 'ATS está abierto: cierra el juego para asignar teclas nuevas.'
    : 'Catálogo actualizado.');
});
$('#ctl-bind').addEventListener('click', assignKeys);
ctlDlg.addEventListener('click', (e) => { if (e.target === ctlDlg) ctlDlg.close(); });

/* ───────────── escena ───────────── */
$('#scene-host').innerHTML = SCENE_SVG;
const scene = $('#scene');
function setView(v) {
  cfg.view = v; store.set('view', v);
  scene.classList.toggle('view-front', v === 'front');
  scene.classList.toggle('view-rear', v === 'rear');
  document.querySelectorAll('#view-seg button').forEach((b) => b.classList.toggle('on', b.dataset.view === v));
}
document.querySelectorAll('#view-seg button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
setView(cfg.view);

/* ───────────── audio (tic-tac de direccionales) ───────────── */
let ac = null;
function audio() {
  try {
    if (!ac) ac = new (window.AudioContext || window.webkitAudioContext)();
    if (ac.state === 'suspended') ac.resume();
  } catch { ac = null; }
  return ac && ac.state === 'running' ? ac : null;
}
window.addEventListener('pointerdown', () => audio(), { once: true });
function tickSound(hi) {
  if (!cfg.sound) return;
  const a = audio(); if (!a) return;
  const t = a.currentTime;
  const o = a.createOscillator(), f = a.createBiquadFilter(), g = a.createGain();
  o.type = 'square'; o.frequency.setValueAtTime(hi ? 2600 : 1900, t);
  f.type = 'bandpass'; f.frequency.value = hi ? 2400 : 1700; f.Q.value = 3;
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.22, t + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.035);
  o.connect(f); f.connect(g); g.connect(a.destination); o.start(t); o.stop(t + 0.05);
}
/* ───────────── reloj de parpadeo (≈ 90 destellos/min) ───────────── */
let blinking = false, blinkOn = false, blinkTimer = 0;
function setBlinking(on) {
  if (on === blinking) return;
  blinking = on; clearInterval(blinkTimer);
  if (on) { blinkOn = true; paintBlink(); blinkTimer = setInterval(() => { blinkOn = !blinkOn; paintBlink(); }, 333); }
  else { blinkOn = false; paintBlink(false); }
}
const blinkHosts = [$('#scene'), $('#tell'), $('#switches')];
function paintBlink(sound = true) {
  // Limitamos el parpadeo a los 3 bloques que lo usan: evitar repintar toda la página.
  for (const el of blinkHosts) el?.classList.toggle('blink-on', blinkOn);
  if (blinking && sound) tickSound(blinkOn);
}

/* ───────────── estado, optimista y envío de teclas ───────────── */
let src = null;           // Relay (datos reales del juego)
let last = null;          // último estado real
const opt = new Map();    // key → {v, until}
const OPT_MS = 1800;

function setOpt(key, v) { opt.set(key, { v, until: performance.now() + OPT_MS }); }
function lightModeOf(s) {
  return s.high ? 'high' : s.low ? 'low' : s.parking ? 'parking' : 'off';
}
function view(s) {
  if (!s) return s;
  const e = { ...s };
  const now = performance.now();
  for (const [k, o] of opt) {
    if (o.until < now) { opt.delete(k); continue; }
    if (k === 'lights') {
      // Acepta tanto on/off (botón viejo) como un modo: off, parking, low.
      const mode = typeof o.v === 'string' ? o.v : (o.v ? 'low' : 'off');
      e.low = mode === 'low' || mode === 'high';
      e.parking = mode !== 'off';
      e.high = mode === 'high';
    } else e[k] = o.v;
  }
  return e;
}
function reconcile(s) {
  for (const [k, o] of opt) {
    const cur = k === 'lights' ? lightModeOf(s) : s[k];
    if (cur === o.v) opt.delete(k);
  }
  for (const [id, o] of optAct) {
    if (o.until < performance.now() || (s.actions && s.actions[id]) === o.v) optAct.delete(id);
  }
}

let queue = Promise.resolve();
function send(action, extra) {
  queue = queue.then(async () => {
    try { await src.press(action, extra); pokePoll(); }
    catch (e) {
      toast(e instanceof RelayError ? `${labelOf(action)}: ${e.message}` : `No se pudo enviar ${labelOf(action)}`, true);
      for (const k of optKeysFor(action)) opt.delete(k);
      pokePoll();
    }
  });
  return queue;
}
const labelOf = (a) => actLabel.get(a) || (CONTROLS.find((c) => c.id === a) || { label: a }).label;
const optKeysFor = (a) => ({ light: ['lights'], lightpark: ['lights'], hblight: ['high'], lblinker: ['left', 'right'], rblinker: ['left', 'right'], flasher4way: ['hazard'], beacon: ['beacon'], wipers: ['wipers'], parkingbrake: ['parkBrake'], engine: ['engine'] }[a] || []);

function toggle(action) {
  const s = view(last) || {};
  switch (action) {
    case 'light': {
      // ATS cicla apagado → posición → bajas → apagado con la misma tecla.
      const m = lightModeOf(s);
      const next = m === 'off' ? 'parking' : m === 'parking' ? 'low' : 'off';
      setOpt('lights', next);
      return send('light', { mode: next });
    }
    case 'hblight': setOpt('high', !s.high); return send('hblight');
    case 'lightpark': setOpt('lights', 'parking'); return send('lightpark');
    case 'lblinker': { const v = !s.left; setOpt('left', v); if (v) setOpt('right', false); return send('lblinker'); }
    case 'rblinker': { const v = !s.right; setOpt('right', v); if (v) setOpt('left', false); return send('rblinker'); }
    case 'flasher4way': setOpt('hazard', !s.hazard); return send('flasher4way');
    case 'beacon': setOpt('beacon', !s.beacon); return send('beacon');
    case 'wipers': setOpt('wipers', !s.wipers); return send('wipers');
    case 'parkingbrake': setOpt('parkBrake', !s.parkBrake); return send('parkingbrake');
    case 'engine': setOpt('engine', !s.engine); return send('engine');
    default: return send(action);
  }
}

function buzz(ms = 12) { if (cfg.vib && navigator.vibrate) { try { navigator.vibrate(ms); } catch { /* */ } } }

function wireControl(b, c) {
  if (c.hold) {
    let held = false;
    let guard = 0;
    const up = () => { if (!held) return; held = false; clearTimeout(guard); b.classList.remove('down'); };
    const loop = async () => {
      // El relay mantiene la tecla 350 ms por petición. El tope evita que un
      // pointerup perdido (cambio de app, llamada entrante) deje la tecla
      // pulsada para siempre.
      while (held) await send(c.id);
    };
    const down = (e) => {
      e.preventDefault();
      if (held) return;
      held = true; b.classList.add('down'); buzz(18); audio();
      guard = setTimeout(up, 6000);
      loop();
    };
    b.addEventListener('pointerdown', down);
    ['pointerup', 'pointercancel', 'pointerleave'].forEach((ev) => b.addEventListener(ev, up));
    b.addEventListener('contextmenu', (e) => e.preventDefault());
    return;
  }
  b.addEventListener('click', () => {
    buzz(); audio();
    if (c.id === 'attach') { b.classList.add('down'); setTimeout(() => b.classList.remove('down'), 250); }
    toggle(c.id);
    if (last) paint(view(last));
  });
}

/* ───────────── pintar estado ───────────── */
const setText = (sel, t) => { const e = typeof sel === 'string' ? $(sel) : sel; if (e && e.textContent !== t) e.textContent = t; };
let lastPlate = '';

function paint(s) {
  if (!s) return;
  const live = s.active;
  const dead = !s.electric;
  document.body.classList.toggle('no-game', !live);
  $('#cluster').classList.toggle('dead', dead || !live);

  buildGauges(s.rpmMax);
  const u = U();
  const speedAbs = Math.abs(u.spd(s.speedKmh));
  G.speed.set(speedAbs);
  G.rpm.set(s.engine ? s.rpm : 0);
  G.fuel.set(s.fuelCapL > 0 ? s.fuelL / s.fuelCapL : 0);
  G.air.set(s.airPsi);
  G.water.set(u.temp(s.waterTempC));
  G.oil.set(s.oilPsi);
  Object.values(G).forEach((g) => g.setDim(dead || !live));

  setText('#lcd-spd', String(Math.round(speedAbs)));
  setText('#lcd-gear', !s.engine ? '–' : s.gearDash > 0 ? String(s.gearDash) : s.gearDash < 0 ? 'R' + Math.abs(s.gearDash) : 'N');
  const lim = u.spd(s.limitKmh);
  $('#limit').hidden = !(lim > 1);
  if (lim > 1) { setText('#limit-v', String(Math.round(lim / 5) * 5)); $('#limit').classList.toggle('over', speedAbs > lim + 2); }

  const info = [];
  if (Number.isFinite(s.odoKm)) info.push(['ODO', `${fmt(u.dist(s.odoKm), 0)} ${u.distU}`]);
  if (Number.isFinite(s.rangeKm)) info.push(['AUTON.', `${fmt(u.dist(s.rangeKm), 0)} ${u.distU}`]);
  if (Number.isFinite(s.battV)) info.push(['BATERÍA', `${fmt(s.battV, 1)} V`]);
  if (Number.isFinite(s.oilTempC)) info.push(['ACEITE', `${fmt(u.temp(s.oilTempC), 0)}${u.tempU}`]);
  if (s.cruise && s.cruiseKmh > 1) info.push(['CRUCERO', `${fmt(u.spd(s.cruiseKmh), 0)}`]);
  const infoHtml = info.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join('');
  if ($('#lcd-info').dataset.h !== infoHtml) { $('#lcd-info').innerHTML = infoHtml; $('#lcd-info').dataset.h = infoHtml; }

  setText('#mv-fuel', s.fuelCapL > 0 ? `${fmt(u.vol(s.fuelL), 0)} ${u.volU}` : '--');
  setText('#mv-air', Number.isFinite(s.airPsi) ? `${fmt(s.airPsi, 0)} psi` : '--');
  setText('#mv-water', Number.isFinite(s.waterTempC) ? `${fmt(u.temp(s.waterTempC), 0)}${u.tempU}` : '--');
  setText('#mv-oil', Number.isFinite(s.oilPsi) ? `${fmt(s.oilPsi, 0)} psi` : '--');

  // reloj del juego
  if (Number.isFinite(s.gameMin)) {
    const m = Math.floor(s.gameMin), day = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'][Math.floor(m / 1440) % 7], hh = Math.floor((m % 1440) / 60), mm = m % 60;
    setText('#gclock', `${day} ${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`);
  } else setText('#gclock', '--:--');

  setText('#t-name', s.truck ? `${s.brand ? s.brand + ' ' : ''}${s.truck}` : 'ATS Dash');
  setText('#t-sub', s.plate || (live ? 'Tablero de cabina' : 'Esperando telemetría'));
  const job = s.cargo ? `${s.cargo}${s.src ? ' · ' + s.src + ' → ' + s.dst : ''}` : '';
  $('#job-chip').hidden = !job; setText('#job-chip', job);
  $('#trailer-chip').hidden = !(live && s.trailer);
  const plate = (s.plate || 'ATS').toUpperCase();
  if (plate !== lastPlate) { lastPlate = plate; setText('#plate-f', plate); setText('#plate-r', plate); }

  // testigos
  for (const t of TELLS) {
    const el = tellEl[t.id];
    el.classList.toggle('on', !dead && live && !!t.on(s));
  }

  // escena
  const lightsOk = !dead && live;
  const bl = lightsOk && (s.left || s.hazard), br = lightsOk && (s.right || s.hazard);
  const cls = {
    's-run': lightsOk && (s.parking || s.low || s.high),
    's-low': lightsOk && s.low, 's-high': lightsOk && s.high,
    's-beacon': lightsOk && s.beacon, 's-wipers': !dead && s.wipers,
    's-brake': lightsOk && s.brake, 's-rev': lightsOk && s.reverse,
    's-bl-l': bl, 's-bl-r': br,
  };
  for (const [k, v] of Object.entries(cls)) scene.classList.toggle(k, !!v);
  setBlinking(bl || br);

  // mandos
  const lightsOn = s.low || s.parking;
  const st = { lblinker: s.left, rblinker: s.right, flasher4way: s.hazard, light: lightsOn, lightpark: !!s.parking && !s.low, hblight: s.high, beacon: s.beacon, wipers: s.wipers, engine: s.engine, parkingbrake: s.parkBrake };
  for (const c of CONTROLS) {
    const el = ctlEl[c.id];
    if (c.id in st) el.classList.toggle('on', !!st[c.id]);
  }
  ctlEl.light.classList.toggle('half', lightsOn && !s.low);   // solo posición = LED ámbar
  ctlEl.engine.classList.toggle('on', !!s.engine);
  ctlEl.engine.classList.toggle('acc', !!s.electric && !s.engine);

  paintCtl(s);
}

/* ───────────── conexión y sondeo ───────────── */
let pollTimer = 0, failures = 0, polling = false, pokeAgain = false;
const connEl = $('#conn-label'), dotEl = $('#dot'), banner = $('#banner');

function setConn(kind, label, bannerHtml) {
  dotEl.className = 'dot ' + kind;
  connEl.textContent = label;
  connEl.className = 'chip ' + kind;
  banner.hidden = !bannerHtml;
  banner.className = 'banner ' + kind;
  if (bannerHtml) banner.innerHTML = bannerHtml;
}

async function tick() {
  if (polling) { pokeAgain = true; return; }
  polling = true; clearTimeout(pollTimer);
  const mySrc = src;
  try {
    const s = await mySrc.dash();
    if (mySrc !== src) return;
    failures = 0; last = s; reconcile(s);
    document.body.classList.remove('stale');
    if (s.error) setConn('warn', 'SIN TELEMETRÍA', `<b>El relay no puede leer la memoria compartida.</b> ${s.error}`);
    else if (!s.active) setConn('warn', 'SIN JUEGO', '<b>ATS no está enviando telemetría.</b> Abre el juego y carga una partida (con el plugin de telemetría activo).');
    else if (s.paused) setConn('paused', `PAUSA · ${mySrc.lastRtt} ms`, '<b>Juego en pausa.</b> ATS ignora las teclas hasta que reanudes la partida.');
    else setConn('live', `EN VIVO · ${mySrc.lastRtt} ms`, '');
    paint(view(s));
  } catch (e) {
    if (mySrc !== src) return;
    failures++;
    document.body.classList.add('stale');
    const msg = e instanceof RelayError ? e.message : String(e.message || e);
    let help = '';
    if (e.kind === 'auth') help = 'El token no coincide. Revísalo en <a href="#" data-open-settings>Ajustes</a>.';
    else if (mixedContentProblem(cfg.url)) help = 'Tu navegador bloquea HTTP desde una página HTTPS. Usa el túnel HTTPS (<code>iniciar_relay.sh</code>) y pega la URL <code>https://…</code> en <a href="#" data-open-settings>Ajustes</a>.';
    else help = 'Comprueba que el relay y el túnel sigan corriendo en la PC. <a href="#" data-open-settings>Ajustes</a>';
    setConn('off', 'SIN CONEXIÓN', `<b>${msg}.</b> ${help}`);
    if (last) paint(view(last));
  } finally {
    polling = false;
    const wait = pokeAgain ? 80 : failures ? Math.min(4000, 700 * failures) : Math.max(120, cfg.rate - (src.lastRtt || 0));
    pokeAgain = false;
    pollTimer = setTimeout(tick, wait);
  }
}
function pokePoll() { clearTimeout(pollTimer); pollTimer = setTimeout(tick, polling ? 0 : 110); if (polling) pokeAgain = true; }

function connect() {
  clearTimeout(pollTimer);
  failures = 0; last = null; opt.clear();
  src = new Relay({ url: cfg.url, token: cfg.token });
  setConn('off', 'Conectando…', '');
  tick();
}

document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-open-settings]');
  if (a) { e.preventDefault(); openSettings(); }
});

/* ───────────── ajustes ───────────── */
const dlg = $('#dlg');
function openSettings() {
  $('#in-url').value = cfg.url; $('#in-token').value = cfg.token;
  $('#sel-rate').value = String(cfg.rate);
  $('#chk-sound').checked = cfg.sound; $('#chk-wake').checked = cfg.wake; $('#chk-vib').checked = cfg.vib;
  syncUnits(); checkMixed(); $('#test-out').textContent = '';
  if (!dlg.open) dlg.showModal();
}
function syncUnits() { document.querySelectorAll('#seg-units button').forEach((b) => b.classList.toggle('on', b.dataset.u === cfg.units)); }
function checkMixed() { $('#mixed-warn').hidden = !mixedContentProblem(cleanUrl($('#in-url').value)); }

/* ───────────── descubrimiento del relay (app de escritorio) ───────────── */
const desktop = window.atsDesktop;
if (desktop?.isDesktop) $('#discover-row').hidden = false;

function showDiscovered(found) {
  const sel = $('#sel-discovered');
  const out = $('#discover-out');
  sel.replaceChildren();
  if (!found.length) {
    sel.hidden = true;
    out.className = 'test-out bad';
    out.textContent = 'No encontré ningún relay. Revisa que esté en la misma WiFi/LAN y que telemetry_relay.py esté corriendo.';
    return [];
  }
  found.forEach((r) => {
    const o = document.createElement('option');
    o.value = r.url;
    o.textContent = `${r.name} · ${r.url}`;
    sel.appendChild(o);
  });
  sel.hidden = found.length < 2;
  $('#in-url').value = found[0].url;
  checkMixed();
  out.className = 'test-out ok';
  out.textContent = `✔ Relay encontrado: ${found[0].name} (${found[0].url})` +
    (found.length > 1 ? ` y ${found.length - 1} más. Elige uno arriba.` : '.') +
    ' Pulsa «Guardar y conectar».';
  return found;
}
async function discoverRelays(quiet = false) {
  if (!desktop?.discover) return [];
  const out = $('#discover-out');
  if (!quiet) { out.className = 'test-out'; out.textContent = 'Buscando relays en la red…'; }
  try {
    return showDiscovered(await desktop.discover());
  } catch (e) {
    out.className = 'test-out bad';
    out.textContent = 'No se pudo buscar en la red: ' + (e.message || e);
    return [];
  }
}
$('#b-discover').addEventListener('click', () => discoverRelays(false));
$('#sel-discovered').addEventListener('change', (e) => { $('#in-url').value = e.target.value; checkMixed(); });

/* ───────────── lector de QR (cámara o foto) ───────────── */
const scanDlg = $('#dlg-scan');
const scanFile = $('#scan-file');
const scanImg = $('#scan-img');
const scanMsg = $('#scan-msg');
let scanStream = null, scanRAF = 0;

/* Acepta la URL del relay (con ?token=) o un JSON {url, token}. */
function parseQrPayload(text) {
  const raw = String(text || '').trim();
  if (!raw) return null;
  try {
    const j = JSON.parse(raw);
    if (j && typeof j === 'object') {
      const url = cleanUrl(j.url || j.relay || '');
      if (url) return { url, token: String(j.token || j.key || '') };
    }
  } catch { /* no es JSON */ }
  try {
    const u = new URL(raw);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
    const token = u.searchParams.get('token') || '';
    u.searchParams.delete('token');
    const url = cleanUrl(u.origin + (u.pathname === '/' ? '' : u.pathname));
    return url ? { url, token } : null;
  } catch { return null; }
}

function useQr(got) {
  try { navigator.vibrate?.(60); } catch { /* sin vibración */ }
  /* Si estamos en HTTP y el QR es HTTPS, saltamos a la página segura: allí la
     cámara en vivo sí funciona (y el token viaja en la URL). */
  let target = null;
  try { target = new URL(got.url); } catch { /* URL rara */ }
  if (target && target.protocol === 'https:' && !window.isSecureContext) {
    stopScan();
    scanDlg.close();
    toast('✔ QR leído: abriendo el tablero seguro…');
    const token = got.token ? '?token=' + encodeURIComponent(got.token) : '';
    location.href = got.url.replace(/\/+$/, '') + '/' + token;
    return;
  }
  $('#in-url').value = got.url;
  if (got.token) $('#in-token').value = got.token;
  checkMixed();
  stopScan();
  scanDlg.close();
  if (mixedContentProblem(cleanUrl(got.url))) {
    toast('QR leído, pero esta página HTTPS no puede hablar con la IP local.', true);
    return;
  }
  toast('✔ QR leído: conectando con ' + got.url);
  $('#b-connect').click();
}

function qrFromPixels(data, w, h, both = false) {
  if (typeof window.jsQR !== 'function') return null;
  try {
    const code = window.jsQR(data, w, h, { inversionAttempts: both ? 'attemptBoth' : 'dontInvert' });
    return code && code.data ? code.data : null;
  } catch { return null; }
}

/* Decodifica como máximo ~12 veces por segundo, reutilizando el canvas y un
   tamaño reducido: así el celular no se calienta y el QR se detecta rápido. */
let scanCanvas = null, scanCtx = null, scanLast = 0, scanMiss = 0;
function scanTick(now = 0) {
  if (!scanStream) return;
  if (now - scanLast >= 80) {
    scanLast = now;
    const v = $('#scan-video');
    if (v.readyState >= 2 && v.videoWidth) {
      const scale = Math.min(1, 640 / Math.max(v.videoWidth, v.videoHeight));
      const w = Math.round(v.videoWidth * scale);
      const h = Math.round(v.videoHeight * scale);
      if (!scanCanvas) {
        scanCanvas = document.createElement('canvas');
        scanCtx = scanCanvas.getContext('2d', { willReadFrequently: true });
      }
      if (scanCanvas.width !== w || scanCanvas.height !== h) {
        scanCanvas.width = w; scanCanvas.height = h;
      }
      scanCtx.drawImage(v, 0, 0, w, h);
      const img = scanCtx.getImageData(0, 0, w, h);
      // Las pantallas brillantes a veces invierten los tonos: alterna el modo.
      const text = qrFromPixels(img.data, w, h, scanMiss > 0 && scanMiss % 4 === 0);
      if (text) {
        const got = parseQrPayload(text);
        if (got) { scanMiss = 0; useQr(got); return; }
        scanMiss = 0;
        scanMsg.className = 'test-out bad';
        scanMsg.textContent = 'Ese QR no parece de ATS Dash. Usa el que muestra el servidor.';
      } else {
        scanMiss += 1;
      }
    }
  }
  scanRAF = requestAnimationFrame(scanTick);
}

function stopScan() {
  cancelAnimationFrame(scanRAF); scanRAF = 0;
  if (scanStream) { scanStream.getTracks().forEach((t) => t.stop()); scanStream = null; }
  const v = $('#scan-video'); if (v) v.srcObject = null;
  scanCanvas = null; scanCtx = null; scanLast = 0; scanMiss = 0;
}

async function loadPhoto(file) {
  if (window.createImageBitmap) return createImageBitmap(file);
  return new Promise((ok, bad) => {
    const im = new Image();
    im.onload = () => ok(im);
    im.onerror = () => bad(new Error('no se pudo abrir la imagen'));
    im.src = URL.createObjectURL(file);
  });
}

async function scanPhoto(file) {
  scanMsg.className = 'test-out'; scanMsg.textContent = 'Leyendo la foto…';
  try {
    const bmp = await loadPhoto(file);
    const scale = Math.min(1, 1100 / Math.max(bmp.width, bmp.height));
    const c = document.createElement('canvas');
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(bmp, 0, 0, c.width, c.height);
    scanImg.src = c.toDataURL('image/jpeg', 0.85); scanImg.hidden = false;
    const img = ctx.getImageData(0, 0, c.width, c.height);
    const text = qrFromPixels(img.data, c.width, c.height);
    if (!text) {
      scanMsg.className = 'test-out bad';
      scanMsg.textContent = 'No encontré un QR en la foto. Acércate más y procura que se vea completo y sin reflejos.';
      return;
    }
    const got = parseQrPayload(text);
    if (!got) {
      scanMsg.className = 'test-out bad';
      scanMsg.textContent = 'Ese QR no parece de ATS Dash. Usa el que muestra el servidor.';
      return;
    }
    scanMsg.className = 'test-out ok';
    scanMsg.textContent = '✔ QR leído: ' + got.url;
    useQr(got);
  } catch (e) {
    scanMsg.className = 'test-out bad';
    scanMsg.textContent = 'No pude leer la foto: ' + (e.message || e);
  }
}

if (!desktop?.isDesktop && typeof window.jsQR === 'function') $('#scan-row').hidden = false;

$('#b-scan').addEventListener('click', async () => {
  scanImg.hidden = true; $('#scan-live').hidden = true; $('#scan-shot').hidden = false;
  scanMsg.className = 'test-out'; scanMsg.textContent = 'Apunta la cámara al QR que muestra el servidor en el PC.';
  if (!scanDlg.open) scanDlg.showModal();
  /* La cámara en vivo exige HTTPS o localhost; por HTTP sólo queda la foto. */
  if (!(window.isSecureContext && navigator.mediaDevices?.getUserMedia)) {
    scanMsg.className = 'test-out bad';
    scanMsg.textContent = location.protocol === 'https:' || location.hostname === 'localhost'
      ? 'Este navegador no permite la cámara aquí. Usa «Tomar foto del QR».'
      : 'La cámara en vivo necesita la conexión segura (HTTPS). Abre el QR del servidor e instala el certificado; mientras tanto puedes usar «Tomar foto del QR».';
    return;
  }
  try {
    stopScan();
    scanStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    });
    $('#scan-video').srcObject = scanStream;
    $('#scan-live').hidden = false; $('#scan-shot').hidden = true;
    await $('#scan-video').play().catch(() => {});
    scanMsg.className = 'test-out';
    scanMsg.textContent = 'Buscando el QR… apunta la cámara al que muestra el servidor en el PC.';
    scanTick();
  } catch (e) {
    scanMsg.className = 'test-out bad';
    scanMsg.textContent = e?.name === 'NotAllowedError'
      ? 'Permiso de cámara denegado. Actívalo en el navegador o usa «Tomar foto del QR».'
      : 'No pude abrir la cámara. Usa «Tomar foto del QR».';
  }
});
$('#scan-shot').addEventListener('click', () => scanFile.click());
scanFile.addEventListener('change', () => {
  const f = scanFile.files && scanFile.files[0];
  scanFile.value = '';
  if (f) scanPhoto(f);
});
$('#scan-close').addEventListener('click', () => scanDlg.close());
scanDlg.addEventListener('close', stopScan);
scanDlg.addEventListener('click', (e) => { if (e.target === scanDlg) scanDlg.close(); });


$('#b-settings').addEventListener('click', openSettings);
$('#in-url').addEventListener('input', checkMixed);
$('#b-eye').addEventListener('click', () => { const i = $('#in-token'); i.type = i.type === 'password' ? 'text' : 'password'; });
document.querySelectorAll('#seg-units button').forEach((b) => b.addEventListener('click', () => { cfg.units = b.dataset.u; store.set('units', cfg.units); syncUnits(); gaugeKey = ''; if (last) paint(view(last)); }));
$('#lcd-speed').addEventListener('click', () => { cfg.units = cfg.units === 'mph' ? 'kmh' : 'mph'; store.set('units', cfg.units); gaugeKey = ''; if (last) paint(view(last)); });
$('#sel-rate').addEventListener('change', (e) => { cfg.rate = +e.target.value; store.set('rate', cfg.rate); });
$('#chk-sound').addEventListener('change', (e) => { cfg.sound = e.target.checked; store.set('sound', cfg.sound); audio(); });
$('#chk-vib').addEventListener('change', (e) => { cfg.vib = e.target.checked; store.set('vib', cfg.vib); });
$('#chk-wake').addEventListener('change', (e) => { cfg.wake = e.target.checked; store.set('wake', cfg.wake); wakeLock(); });
$('#b-test').addEventListener('click', async () => {
  const out = $('#test-out'), url = cleanUrl($('#in-url').value);
  if (!url) { out.textContent = 'Escribe la URL del relay.'; out.className = 'test-out bad'; return; }
  out.className = 'test-out'; out.textContent = 'Probando…';
  const r = new Relay({ url, token: $('#in-token').value });
  try {
    const s = await r.dash();
    out.className = 'test-out ok';
    out.textContent = `✔ Relay responde (${r.lastRtt} ms, ${r.mode === 'dash' ? '/api/dash' : '/api/status – relay antiguo, sin manómetros'}). ` +
      (s.active ? (s.paused ? 'ATS en pausa: reanuda la partida.' : `ATS en vivo · ${s.truck || 'camión'}`) : 'ATS aún no envía telemetría.');
  } catch (e) {
    out.className = 'test-out bad';
    out.textContent = '✖ ' + (e.message || 'Error') + (mixedContentProblem(url) ? ' — HTTP bloqueado desde HTTPS: usa el túnel.' : '');
  }
});
$('#b-connect').addEventListener('click', () => {
  cfg.url = cleanUrl($('#in-url').value); cfg.token = $('#in-token').value;
  store.set('url', cfg.url); store.set('token', cfg.token);
  dlg.close(); connect();
});
$('#b-forget').addEventListener('click', () => { cfg.url = ''; cfg.token = ''; store.del('url'); store.del('token'); $('#in-url').value = ''; $('#in-token').value = ''; dlg.close(); connect(); });
dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });

/* ───────────── pantalla completa, wake lock, toast ───────────── */
$('#b-full').addEventListener('click', () => {
  if (document.fullscreenElement) document.exitFullscreen?.();
  else document.documentElement.requestFullscreen?.().catch(() => toast('Tu navegador no permite pantalla completa. Instala la app (Añadir a pantalla de inicio).'));
});
let lock = null;
async function wakeLock() {
  try {
    if (cfg.wake && 'wakeLock' in navigator && document.visibilityState === 'visible') { if (!lock) { lock = await navigator.wakeLock.request('screen'); lock.addEventListener('release', () => { lock = null; }); } }
    else if (lock) { await lock.release(); lock = null; }
  } catch { lock = null; }
}
document.addEventListener('visibilitychange', () => { wakeLock(); if (document.visibilityState === 'visible') pokePoll(); });
window.addEventListener('pointerdown', wakeLock, { once: true });

let toastTimer = 0;
function toast(msg, bad = false) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast show' + (bad ? ' bad' : '');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = 'toast'; }, 2800);
}

/* ───────────── arranque ───────────── */
buildGauges(2500);
connect();
if (desktop?.isDesktop && !cfg.url) {
  setTimeout(async () => {
    const found = await discoverRelays(true);
    if (!found.length) { openSettings(); return; }
    cfg.url = found[0].url; store.set('url', cfg.url);
    if (!cfg.token) { openSettings(); return; }
    connect();
  }, 500);
} else if (!cfg.url && !store.get('seen', false)) {
  store.set('seen', true);
  setTimeout(openSettings, 600);
}
