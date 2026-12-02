// Cliente del relay de ATS + normalización de /api/dash y /api/status.
export class RelayError extends Error {
  constructor(kind, message, status) { super(message); this.kind = kind; this.status = status; }
}

const isLocal = (h) => ['localhost', '127.0.0.1', '[::1]'].includes(h);

export function mixedContentProblem(url) {
  try {
    const u = new URL(url);
    return location.protocol === 'https:' && u.protocol === 'http:' && !isLocal(u.hostname);
  } catch { return false; }
}

export function cleanUrl(raw) {
  let s = String(raw || '').trim().replace(/\/+$/, '');
  if (!s) return '';
  if (!/^https?:\/\//i.test(s)) s = (/^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(s) ? 'http://' : 'https://') + s;
  return s.replace(/\/(api\/.*)?$/, '');
}

export class Relay {
  constructor({ url, token }) {
    this.base = cleanUrl(url);
    this.token = token || '';
    this.mode = 'dash';       // 'dash' (/api/dash) o 'status' (relay antiguo)
    this.lastRtt = 0;
  }
  _url(path) {
    return this.base + path + (this.token ? '?token=' + encodeURIComponent(this.token) : '');
  }
  async _fetch(path, init = {}, timeout = 3500) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeout);
    const t0 = performance.now();
    let res;
    try {
      res = await fetch(this._url(path), { ...init, signal: ctl.signal, cache: 'no-store' });
    } catch (e) {
      throw new RelayError('network', e.name === 'AbortError' ? 'Tiempo agotado' : 'No se pudo conectar');
    } finally { clearTimeout(timer); }
    this.lastRtt = Math.round(performance.now() - t0);
    if (res.status === 401) throw new RelayError('auth', 'Token incorrecto', 401);
    let data = null;
    try { data = await res.json(); } catch { /* no JSON */ }
    if (data === null) throw new RelayError('http', `Respuesta inválida (${res.status})`, res.status);
    return { res, data };
  }
  async dash() {
    if (this.mode === 'dash') {
      const { res, data } = await this._fetch('/api/dash');
      if (res.status !== 404) {
        if (!res.ok) throw new RelayError('http', data.error || `Error ${res.status}`, res.status);
        return normalize(data);
      }
      this.mode = 'status';   // relay sin /api/dash → degradar
    }
    const { res, data } = await this._fetch('/api/status');
    if (!res.ok) throw new RelayError('http', data.error || `Error ${res.status}`, res.status);
    return normalize(data);
  }
  async press(action, extra = {}) {
    const light = action.startsWith('light') || action === 'blinkoff';
    const hold = action === 'horn' || action === 'airhorn' || action === 'lighthorn';
    const { res, data } = await this._fetch('/api/press', {
      method: 'POST',
      // text/plain evita el preflight CORS (el relay hace json.loads igualmente)
      headers: { 'Content-Type': 'text/plain' },
      body: JSON.stringify({ action, ...extra }),
    }, hold ? 5000 : light ? 15000 : 8000);
    if (!res.ok || !data.ok) throw new RelayError('http', data.error || `No se pudo enviar «${action}»`, res.status);
    return data;
  }
  async actions() {
    const { res, data } = await this._fetch('/api/actions', {}, 8000);
    if (!res.ok) throw new RelayError('http', data.error || `Error ${res.status}`, res.status);
    return data;
  }
  async bindPlan() {
    const { res, data } = await this._fetch('/api/bind', {}, 8000);
    if (!res.ok) throw new RelayError('http', data.error || `Error ${res.status}`, res.status);
    return data;
  }
  async bind() {
    const { res, data } = await this._fetch('/api/bind', {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain' },
      body: JSON.stringify({ confirm: true }),
    }, 15000);
    if (!res.ok || !data.ok) throw new RelayError('http', data.error || 'No se pudieron asignar las teclas', res.status);
    return data;
  }
}

const n = (v, d = 0) => (typeof v === 'number' && Number.isFinite(v) ? v : d);
const b = (v) => v === true;

export function normalize(r) {
  const w = r.warn || {};
  return {
    rich: r.air_psi !== undefined,
    active: b(r.active),
    paused: b(r.paused),
    error: r.error || '',
    speedKmh: n(r.speed_kmh, n(r.speed)),
    limitKmh: n(r.speed_limit_kmh),
    cruiseKmh: n(r.cruise_kmh),
    rpm: n(r.rpm),
    rpmMax: n(r.rpm_max, 2500) || 2500,
    gear: n(r.gear),
    gearDash: n(r.gear_dashboard, n(r.gear)),
    fuelL: n(r.fuel_l, NaN),
    fuelCapL: n(r.fuel_capacity_l, NaN),
    rangeKm: n(r.fuel_range_km, NaN),
    adblueL: n(r.adblue_l, NaN),
    adblueCapL: n(r.adblue_capacity_l, 0),
    airPsi: n(r.air_psi, NaN),
    oilPsi: n(r.oil_psi, NaN),
    oilTempC: n(r.oil_temp_c, NaN),
    waterTempC: n(r.water_temp_c, NaN),
    battV: n(r.battery_v, NaN),
    odoKm: n(r.odometer_km, NaN),
    routeKm: n(r.route_distance_km, NaN),
    gameMin: n(r.game_time_min, NaN),
    electric: r.electric !== false,
    engine: b(r.engine),
    wipers: b(r.wipers),
    parkBrake: b(r.park_brake),
    motorBrake: b(r.motor_brake) || n(r.retarder) > 0,
    cruise: b(r.cruise),
    diff: b(r.diff_lock),
    lift: b(r.lift_axle),
    left: b(r.left_active),
    right: b(r.right_active),
    parking: b(r.parking_lights),
    low: b(r.low_beam),
    high: b(r.high_beam),
    beacon: b(r.beacon),
    brake: b(r.brake),
    reverse: b(r.reverse),
    hazard: b(r.hazard),
    warn: { air: b(w.air) || b(w.air_emergency), fuel: b(w.fuel), adblue: b(w.adblue), oil: b(w.oil), water: b(w.water), battery: b(w.battery) },
    trailer: b(r.trailer_attached),
    truck: r.truck || '', brand: r.brand || '', plate: r.plate || '',
    cargo: r.cargo || '', src: r.city_src || '', dst: r.city_dst || '',
    onJob: b(r.on_job),
    actions: r.actions || {},
  };
}
