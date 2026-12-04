// Editor de pintura del W900. Usa el mismo relay que el tablero.
import { cleanUrl } from './api.js?v=21';

const $ = (s, r = document) => r.querySelector(s);
const read = (k, d) => {
  try { const v = localStorage.getItem('atsdash.' + k); return v === null ? d : JSON.parse(v); }
  catch { return d; }
};
// Enlace directo con relay y token: guarda la conexión antes de que la cabina limpie la URL.
(() => {
  const q = new URLSearchParams(location.search);
  const url = q.get('relay');
  const token = q.get('token');
  if (!url && !token) return;
  try {
    if (url) localStorage.setItem('atsdash.url', JSON.stringify(cleanUrl(url)));
    if (token) localStorage.setItem('atsdash.token', JSON.stringify(token));
  } catch { /* sin storage */ }
})();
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
let previewSource = null;
let previewSeq = 0;
const sel = $('#paint-sel');
const mode = $('#paint-mode');
const colorsBox = $('#paint-colors');
const previewCanvas = document.createElement('canvas');
previewCanvas.width = previewCanvas.height = 512;
const previewCtx = previewCanvas.getContext('2d', { willReadFrequently: true });
const FULL_COLORS = { base: [0, 0, 0], r: [1, 0, 0], g: [0, 1, 0], b: [0, 0, 1] };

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
syncMode();

function currentColors() {
  if (mode.value === 'foto') return FULL_COLORS;
  return {
    base: hexToRgb($('#paint-c-base').value),
    r: hexToRgb($('#paint-c-r').value),
    g: hexToRgb($('#paint-c-g').value),
    b: hexToRgb($('#paint-c-b').value),
  };
}
// El juego compone la máscara: cada canal elige un color y el negro es la base.
function compose(source) {
  if (!source) return;
  previewCtx.clearRect(0, 0, 512, 512);
  previewCtx.drawImage(source, 0, 0, 512, 512);
  const img = previewCtx.getImageData(0, 0, 512, 512);
  const d = img.data;
  const c = currentColors();
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i] / 255, g = d[i + 1] / 255, b = d[i + 2] / 255;
    const w = Math.max(r, g, b);
    d[i] = Math.min(255, 255 * (c.base[0] * (1 - w) + c.r[0] * r + c.g[0] * g + c.b[0] * b));
    d[i + 1] = Math.min(255, 255 * (c.base[1] * (1 - w) + c.r[1] * r + c.g[1] * g + c.b[1] * b));
    d[i + 2] = Math.min(255, 255 * (c.base[2] * (1 - w) + c.r[2] * r + c.g[2] * g + c.b[2] * b));
  }
  previewCtx.putImageData(img, 0, 0);
  $('#paint-img').src = previewCanvas.toDataURL('image/png');
}
async function loadPreview(src) {
  const seq = ++previewSeq;
  try {
    // Se pide como blob: el canvas queda limpio aunque el relay sea otro origen.
    const r = await fetch(src, { cache: 'no-store' });
    if (!r.ok) throw new Error('no se pudo leer la vista previa');
    const blob = await r.blob();
    if (seq !== previewSeq) return;
    const img = new Image();
    const obj = URL.createObjectURL(blob);
    img.onload = () => {
      URL.revokeObjectURL(obj);
      if (seq !== previewSeq) return;
      previewSource = img;
      compose(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(obj);
      if (seq === previewSeq) msg('No se pudo leer la vista previa.', true);
    };
    img.src = obj;
  } catch (e) {
    if (seq === previewSeq) msg('Error: ' + e.message, true);
  }
}
function show() {
  const p = current(); if (!p) return;
  ['base', 'r', 'g', 'b'].forEach(k => {
    $('#paint-c-' + k).value = rgbToHex(p.colors[k] || [0, 0, 0]);
  });
  mode.value = p.mode === 'foto' ? 'foto' : 'colores';
  syncMode();
  loadPreview(url('/api/paint/preview', { slug: p.slug, t: Date.now() }));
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
    $('#paint-apply').disabled = paints.length === 0;
    $('#paint-reset').disabled = paints.length === 0;
    $('#paint-del').disabled = paints.length <= 1;
    show();
    if (j.ats_running) msg('ATS está abierto: reinícialo después de aplicar para ver el cambio.');
  } catch (e) {
    paints = [];
    sel.replaceChildren(new Option('Conecta el relay para ver las pinturas', ''));
    $('#paint-apply').disabled = true;
    $('#paint-reset').disabled = true;
    $('#paint-del').disabled = true;
    msg('No se pudo cargar: ' + e.message, true);
  }
}
sel.onchange = show;
mode.onchange = () => { syncMode(); if (previewSource) compose(previewSource); };
['base', 'r', 'g', 'b'].forEach((k) => {
  $('#paint-c-' + k).oninput = () => { if (previewSource) compose(previewSource); };
});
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
    const img = new Image();
    img.onload = () => { previewSource = img; compose(img); };
    img.onerror = () => msg('No se pudo leer la vista previa.', true);
    img.src = previewUrl;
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
$('#paint-create').onclick = async () => {
  const name = $('#paint-new-name').value.trim();
  if (!name) { msg('Ponle un nombre a la pintura nueva.', true); return; }
  msg('Creando pintura…');
  try {
    const data = await payload(true);
    delete data.slug;
    data.name = name;
    const j = await post('/api/paint/create', data);
    if (!j.ok) throw new Error(j.error || 'no se pudo crear');
    $('#paint-new-name').value = '';
    $('#paint-file').value = '';
    await load();
    sel.value = j.paint.slug;
    show();
    msg(j.ats_running
      ? 'Pintura creada. Cierra ATS y vuelve a abrirlo para verla en la tienda.'
      : 'Pintura creada. Abre ATS para verla en la tienda.');
  } catch (e) { msg('Error: ' + e.message, true); }
};
$('#paint-del').onclick = async () => {
  const p = current(); if (!p) return;
  if (!confirm('¿Eliminar «' + p.name + '» del mod? Se guarda una copia del ZIP anterior.')) return;
  msg('Eliminando…');
  try {
    const j = await post('/api/paint/delete', { slug: p.slug });
    if (!j.ok) throw new Error(j.error || 'no se pudo eliminar');
    await load();
    msg(j.ats_running
      ? 'Pintura eliminada. Cierra ATS y vuelve a abrirlo para que desaparezca.'
      : 'Pintura eliminada. Abre ATS para comprobarlo.');
  } catch (e) { msg('Error: ' + e.message, true); }
};
