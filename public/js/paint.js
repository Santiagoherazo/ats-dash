// Editor de pintura del W900. Usa el mismo relay que el tablero.
// Se añade solo: no depende del estado interno de app.js.
import { cleanUrl } from './api.js';

const $ = (s, r = document) => r.querySelector(s);
const read = (k, d) => {
  try { const v = localStorage.getItem('atsdash.' + k); return v === null ? d : JSON.parse(v); }
  catch { return d; }
};
function relayBase() { return cleanUrl(read('url', window.ATS_RELAY_ORIGIN || '')); }
function relayToken() { return read('token', ''); }
function relayHeaders() {
  const token = relayToken();
  return token ? { 'X-ATS-Token': token } : {};
}

function url(path, params = {}) {
  const token = relayToken();
  const q = new URLSearchParams();
  if (token) q.set('token', token);
  Object.keys(params).forEach(k => q.set(k, params[k]));
  const s = q.toString();
  return relayBase() + path + (s ? '?' + s : '');
}
async function jsonFetch(path, init) {
  if (!relayBase()) throw new Error('configura el relay en Ajustes primero');
  const r = await fetch(url(path), { ...init, cache: 'no-store',
    headers: { ...relayHeaders(), ...(init?.headers || {}) } });
  if (r.status === 401) throw new Error('token incorrecto');
  return r;
}
function msg(text, bad = false) {
  const el = $('#paint-msg');
  el.textContent = text;
  el.className = 'test-out' + (bad ? ' bad' : text ? ' ok' : '');
}
function hexToRgb(h) { return [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255); }
function rgbToHex(c) {
  return '#' + c.map(v => Math.max(0, Math.min(255, Math.round(v * 255)))
    .toString(16).padStart(2, '0')).join('');
}

const dlg = $('#dlg-paint');
$('#b-paint').onclick = () => { dlg.showModal(); load(); };
$('#paint-close').onclick = () => dlg.close();

let paints = [];
let previewUrl = null;
const sel = $('#paint-sel');
const mode = $('#paint-mode');
const colorsBox = $('#paint-colors');

function current() { return paints.find(p => p.slug === sel.value); }
function opts() {
  return {
    mode: mode.value,
    fit: $('#paint-fit').value,
    zoom: Number($('#paint-zoom').value),
    ox: Number($('#paint-ox').value),
    oy: Number($('#paint-oy').value),
  };
}
function syncMode() { colorsBox.hidden = mode.value === 'foto'; }
function show() {
  const p = current(); if (!p) return;
  ['base', 'r', 'g', 'b'].forEach(k => {
    $('#paint-c-' + k).value = rgbToHex(p.colors[k] || [0, 0, 0]);
  });
  mode.value = p.mode === 'foto' ? 'foto' : 'colores';
  syncMode();
  $('#paint-img').src = url('/api/paint/preview', { slug: p.slug, t: Date.now() });
}
async function load() {
  msg('');
  try {
    const r = await jsonFetch('/api/paint');
    if (!r.ok) throw new Error('relay no disponible (' + r.status + ')');
    const j = await r.json();
    paints = j.paints || [];
    const keep = sel.value;
    sel.replaceChildren();
    paints.forEach(p => {
      const o = document.createElement('option');
      o.value = p.slug; o.textContent = p.name;
      sel.appendChild(o);
    });
    if (keep && paints.some(p => p.slug === keep)) sel.value = keep;
    show();
    if (j.ats_running) msg('ATS está abierto: reinícialo después de aplicar para ver el cambio.');
  } catch (e) { msg('No se pudo cargar: ' + e.message, true); }
}
sel.onchange = show;
mode.onchange = syncMode;
[['paint-zoom', 'paint-zoom-v'], ['paint-ox', 'paint-ox-v'], ['paint-oy', 'paint-oy-v']]
  .forEach(([id, label]) => {
    const el = $('#' + id);
    el.oninput = () => { $('#' + label).textContent = Number(el.value).toFixed(2); };
  });

function fileToDataURL(file) {
  return new Promise((resolve, reject) => {
    const u = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, 2048 / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * scale);
      c.height = Math.round(img.height * scale);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(u);
      resolve(c.toDataURL('image/png'));
    };
    img.onerror = () => { URL.revokeObjectURL(u); reject(new Error('imagen no válida')); };
    img.src = u;
  });
}
async function payload(withImage) {
  const out = {
    slug: sel.value, ...opts(),
    colors: {
      base: $('#paint-c-base').value,
      r: $('#paint-c-r').value,
      g: $('#paint-c-g').value,
      b: $('#paint-c-b').value,
    },
  };
  if (withImage) {
    const f = $('#paint-file').files[0];
    if (f) out.image = await fileToDataURL(f);
  }
  return out;
}
async function post(path, data) {
  const r = await jsonFetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  const type = r.headers.get('content-type') || '';
  if (!r.ok) {
    const j = type.includes('json') ? await r.json() : {};
    throw new Error(j.error || 'error ' + r.status);
  }
  return type.includes('json') ? r.json() : r.blob();
}

$('#paint-view').onclick = async () => {
  msg('Generando diseño…');
  try {
    const data = await payload(true);
    if (!data.image) throw new Error('elige una imagen primero');
    const blob = await post('/api/paint/preview_img', data);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    $('#paint-img').src = previewUrl;
    msg('Vista previa lista. Pulsa «Aplicar» para guardarla en el mod.');
  } catch (e) { msg('Error: ' + e.message, true); }
};
$('#paint-apply').onclick = async () => {
  msg('Aplicando…');
  try {
    const j = await post('/api/paint', await payload(true));
    if (!j.ok) throw new Error(j.error || 'no se pudo aplicar');
    msg(j.ats_running
      ? 'Guardado. Cierra ATS y vuelve a abrirlo para verlo.'
      : 'Guardado. Abre ATS para verlo.');
    $('#paint-file').value = '';
    await load();
  } catch (e) { msg('Error: ' + e.message, true); }
};
$('#paint-reset').onclick = async () => {
  const p = current(); if (!p) return;
  if (!confirm('¿Restaurar la pintura original de ' + p.name + '?')) return;
  msg('Restaurando…');
  try {
    const j = await post('/api/paint/reset', { slug: p.slug });
    if (!j.ok) throw new Error(j.error || 'no se pudo restaurar');
    msg(j.ats_running
      ? 'Restaurado. Cierra ATS y vuelve a abrirlo para verlo.'
      : 'Restaurado. Abre ATS para verlo.');
    await load();
  } catch (e) { msg('Error: ' + e.message, true); }
};
