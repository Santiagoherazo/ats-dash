#!/usr/bin/env python3
"""Relay HTTP para ATS: expone telemetría y botones a la LAN (PC y celular).

El plugin escribe la memoria compartida de ATS (/dev/shm/SCSTelemetry en Linux,
Local\\SCSTelemetry en Windows); el teléfono no puede leerla. Este servicio la
convierte en JSON, sirve la app web y convierte cada botón en la tecla real que
ATS tiene configurada en controls_linux.sii / controls_windows.sii.

Uso:
    python3 telemetry_relay.py --port 8765
    python3 telemetry_relay.py --token MI_CLAVE      # recomendado en WiFi compartido
    ats-dash-server.exe --open-browser               # Windows empaquetado

Endpoints:
    GET  /api/status     -> estado compacto + estado de cada acción
    GET  /api/dash       -> estado completo para el tablero web
    GET  /api/telemetry  -> los 3546 campos crudos del struct
    GET  /api/schema     -> nombre/offset/tipo/unidad de cada campo
    GET  /api/actions    -> botones, tecla y campo de estado
    GET  /api/info       -> nombre, puerto y capacidades del relay
    UDP  :49321          -> descubrimiento automático en la LAN
    POST /api/press      {"action":"lblinker"} -> envía la tecla a ATS
    GET  /               -> app web (o panel móvil básico si falta)

Pintura (token incluido):
    GET  /api/paint      -> pinturas, colores y modo de cada una
    GET  /api/paint/preview?slug=... -> PNG de la máscara actual
    POST /api/paint/preview_img -> PNG del resultado sin modificar nada
    POST /api/paint      -> aplica imagen (modo «foto» = colores reales) o colores
    POST /api/paint/reset -> restaura la máscara y colores originales
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import ats_control_center as cc
import paint_api
import platform_compat as pc
import telemetry_export as tx

FIELDS = tx.build_fields()
MAX_BODY = 25 * 1024 * 1024


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def full_telemetry() -> dict:
    """Lee los 3546 campos del struct tal cual los expone telemetry_export."""
    return tx.read_fields(FIELDS)


def action_defs() -> list[dict]:
    keys = cc.parse_controls()
    values = full_telemetry()
    result = []
    for action in tx.ACTIONS:
        state = action["state"]
        result.append({
            "id": action["id"],
            "label": action["label"],
            "key": keys.get(action["id"]),
            "state": state,
            "on": bool(values.get(state)) if state else None,
        })
    return result


def lights_values() -> dict:
    values = full_telemetry()
    return {
        name: bool(values.get(name))
        for name in ("truck_b.lightsParking", "truck_b.lightsBeamLow",
                     "truck_b.lightsBeamHigh")
    }


def set_headlights(on: bool) -> bool:
    """ATS cicla L: apagado -> estacionamiento -> bajas -> apagado.

    Lo convertimos en un botón real de encendido/apagado, con hasta 4 pulsos.
    """
    keys = cc.parse_controls()
    for _ in range(4):
        lights = lights_values()
        if not on and lights["truck_b.lightsBeamHigh"]:
            cc.press("hblight", keys)
            time.sleep(0.3)
            continue
        if lights["truck_b.lightsBeamLow"] == on:
            return True
        if not cc.press("light", keys):
            return False
        time.sleep(0.3)
    return lights_values()["truck_b.lightsBeamLow"] == on


def compact_status() -> dict:
    telemetry = cc.Telemetry()
    try:
        state = telemetry.read()
    finally:
        telemetry.close()

    values = full_telemetry()
    result = dict(state)  # mantiene active/time/speed/rpm/electric/... del panel actual
    result["ts"] = utcnow()
    result["paused"] = values.get("paused")
    result["speed_kmh"] = state.get("speed")
    result["gear"] = values.get("truck_i.gear")
    result["gear_dashboard"] = values.get("truck_i.gearDashboard")
    result["fuel_l"] = values.get("truck_f.fuel")
    result["odometer_km"] = values.get("truck_f.truckOdometer")
    result["truck"] = values.get("config_s.truckName", "")
    result["cargo"] = values.get("config_s.cargo", "")
    result["city_src"] = values.get("config_s.citySrc", "")
    result["city_dst"] = values.get("config_s.cityDst", "")
    result["job_income_cents"] = values.get("config_ull.jobIncome")
    result["on_job"] = values.get("special_b.onJob")
    result["route_distance_km"] = values.get("truck_f.routeDistance")
    result["actions"] = {
        item["id"]: item["on"] for item in action_defs()
    }
    return result


def dash_status() -> dict:
    """Estado completo para el tablero web (una sola lectura de memoria).

    Es un superconjunto de /api/status: mismos campos planos + instrumentos,
    testigos de advertencia, remolque y reloj del juego.
    """
    v = full_telemetry()
    if "error" in v:
        return {"active": False, "error": v["error"], "ts": utcnow(),
                "actions": {}}
    g = v.get
    speed_ms = g("truck_f.speed") or 0.0
    state = {
        "active": bool(g("sdkActive")),
        "paused": bool(g("paused")),
        "ts": utcnow(),
        "speed_kmh": round(speed_ms * 3.6, 1),
        "speed_limit_kmh": round((g("truck_f.speedLimit") or 0.0) * 3.6, 1),
        "cruise_kmh": round((g("truck_f.cruiseControlSpeed") or 0.0) * 3.6, 1),
        "rpm": round(g("truck_f.engineRpm") or 0),
        "rpm_max": g("config_f.engineRpmMax"),
        "gear": g("truck_i.gear"),
        "gear_dashboard": g("truck_i.gearDashboard"),
        "throttle": g("truck_f.userThrottle"),
        "brake_pedal": g("truck_f.userBrake"),
        "clutch": g("truck_f.userClutch"),
        "steer": g("truck_f.userSteer"),
        "fuel_l": g("truck_f.fuel"),
        "fuel_capacity_l": g("config_f.fuelCapacity"),
        "fuel_range_km": g("truck_f.fuelRange"),
        "adblue_l": g("truck_f.adblue"),
        "adblue_capacity_l": g("config_f.adblueCapacity"),
        "air_psi": g("truck_f.airPressure"),
        "oil_psi": g("truck_f.oilPressure"),
        "oil_temp_c": g("truck_f.oilTemperature"),
        "water_temp_c": g("truck_f.waterTemperature"),
        "battery_v": g("truck_f.batteryVoltage"),
        "brake_temp_c": g("truck_f.brakeTemperature"),
        "odometer_km": g("truck_f.truckOdometer"),
        "route_distance_km": g("truck_f.routeDistance"),
        "route_time_s": g("truck_f.routeTime"),
        "dashboard_backlight": g("truck_f.lightsDashboard"),
        "wear": {
            "engine": g("truck_f.wearEngine"),
            "transmission": g("truck_f.wearTransmission"),
            "cabin": g("truck_f.wearCabin"),
            "chassis": g("truck_f.wearChassis"),
            "wheels": g("truck_f.wearWheels"),
        },
        "game_time_min": g("common_ui.time_abs"),
        "electric": g("truck_b.electricEnabled"),
        "engine": g("truck_b.engineEnabled"),
        "wipers": g("truck_b.wipers"),
        "park_brake": g("truck_b.parkBrake"),
        "motor_brake": g("truck_b.motorBrake"),
        "retarder": g("truck_ui.retarderBrake"),
        "cruise": g("truck_b.cruiseControl"),
        "diff_lock": g("truck_b.differentialLock"),
        "lift_axle": g("truck_b.liftAxleIndicator"),
        "left_active": g("truck_b.blinkerLeftActive"),
        "right_active": g("truck_b.blinkerRightActive"),
        "left_on": g("truck_b.blinkerLeftOn"),
        "right_on": g("truck_b.blinkerRightOn"),
        "parking_lights": g("truck_b.lightsParking"),
        "low_beam": g("truck_b.lightsBeamLow"),
        "high_beam": g("truck_b.lightsBeamHigh"),
        "beacon": g("truck_b.lightsBeacon"),
        "brake": g("truck_b.lightsBrake"),
        "reverse": g("truck_b.lightsReverse"),
        "hazard": g("truck_b.lightsHazard"),
        "aux_front": g("truck_ui.lightsAuxFront"),
        "aux_roof": g("truck_ui.lightsAuxRoof"),
        "warn": {
            "air": g("truck_b.airPressureWarning"),
            "air_emergency": g("truck_b.airPressureEmergency"),
            "fuel": g("truck_b.fuelWarning"),
            "adblue": g("truck_b.adblueWarning"),
            "oil": g("truck_b.oilPressureWarning"),
            "water": g("truck_b.waterTemperatureWarning"),
            "battery": g("truck_b.batteryVoltageWarning"),
        },
        "trailer_attached": any(
            bool(g(f"trailer[{i}].com_b.attached")) for i in range(10)),
        "truck": g("config_s.truckName", ""),
        "brand": g("config_s.truckBrand", ""),
        "plate": (g("config_s.truckLicensePlate", "") or "").strip(),
        "cargo": g("config_s.cargo", ""),
        "city_src": g("config_s.citySrc", ""),
        "city_dst": g("config_s.cityDst", ""),
        "job_income_cents": g("config_ull.jobIncome"),
        "on_job": g("special_b.onJob"),
    }
    # Mismos ON/OFF que /api/status["actions"], calculados de la misma lectura.
    state["actions"] = {
        a["id"]: (bool(v.get(a["state"])) if a["state"] else None)
        for a in tx.ACTIONS
    }
    return state


def find_web_dir(explicit: str | None = None) -> Path | None:
    """Localiza la app web para servirla desde el propio relay."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("ATS_DASH_WEB")
    if env:
        candidates.append(Path(env))
    here = Path(__file__).resolve().parent
    candidates.extend([
        pc.resource_path("web"),
        here / "web",
        here.parent / "public",
    ])
    for candidate in candidates:
        try:
            if (candidate / "index.html").is_file():
                return candidate.resolve()
        except OSError:
            continue
    return None


def qr_svg(data: str, size: int = 360) -> str | None:
    """QR como SVG inline, sin PIL, para mostrarlo grande en el navegador."""
    try:
        import qrcode
    except ImportError:
        return None
    try:
        qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(data)
        qr.make(fit=True)
    except (ValueError, OSError):
        return None
    matrix = qr.get_matrix()
    n = len(matrix)
    parts = [
        f"M{x},{y}h1v1h-1z"
        for y, row in enumerate(matrix)
        for x, dark in enumerate(row)
        if dark
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" '
        f'width="{size}" height="{size}" shape-rendering="crispEdges" '
        f'role="img" aria-label="QR para abrir el tablero en el celular">'
        f'<rect width="{n}" height="{n}" fill="#ffffff"/>'
        f'<path d="{"".join(parts)}" fill="#000000"/></svg>'
    )


def qr_page(url: str, local_url: str = "") -> str:
    """Página con el QR grande y los pasos para el celular."""
    svg = qr_svg(url)
    if svg is None:
        return (
            "<!doctype html><meta charset='utf-8'>"
            "<body style='background:#0b0f14;color:#e8eef4;font-family:system-ui;padding:40px'>"
            "<p>No se pudo generar el QR (falta el módulo <code>qrcode</code>).</p>"
            f"<p>Abre esta dirección en el celular:</p><p><code>{escape(url)}</code></p>"
            "</body>"
        )
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ATS Dash · Conectar celular</title>
<style>
:root{{color-scheme:dark}}
*{{box-sizing:border-box}}
body{{margin:0;min-height:100dvh;display:grid;place-items:center;
     background:radial-gradient(900px 500px at 50% -10%,#14202c 0,#07090c 60%);
     color:#e8eef4;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px}}
main{{display:flex;flex-direction:column;align-items:center;gap:16px;max-width:560px}}
h1{{font-size:22px;margin:0;letter-spacing:.02em}}
p{{margin:0;color:#9aa8b5;font-size:15px;text-align:center;line-height:1.45}}
.card{{background:#fff;padding:16px;border-radius:20px;
      box-shadow:0 18px 60px rgba(0,0,0,.55);line-height:0}}
code{{background:#101820;border:1px solid #223040;border-radius:10px;padding:8px 12px;
      font-size:13px;color:#bcd3e6;word-break:break-all;display:inline-block;max-width:100%}}
.paso{{display:flex;gap:10px;align-items:flex-start;font-size:14px;color:#c6d2de}}
.num{{background:#1b2733;border:1px solid #2a3b4d;color:#8fd0ff;border-radius:999px;
      width:22px;height:22px;display:grid;place-items:center;font-size:12px;flex:none}}
.abrir{{margin-top:6px;color:#8fd0ff;font-size:14px;text-decoration:none;
       border:1px solid #2a3b4d;border-radius:12px;padding:10px 16px;background:#101820}}
.abrir:hover{{background:#16222e}}
</style>
</head>
<body>
<main>
  <h1>📱 Abrir el tablero en el celular</h1>
  <div class="card">{svg}</div>
  <div class="paso"><span class="num">1</span><span>Abre la cámara del celular y apunta al QR.</span></div>
  <div class="paso"><span class="num">2</span><span>Toca el aviso: se abre la app con la clave ya puesta.</span></div>
  <div class="paso"><span class="num">3</span><span>Añádela a la pantalla de inicio para usarla como app.</span></div>
  <p>El celular debe estar en la misma WiFi que este PC.</p>
  <code>{escape(url)}</code>
  <a class="abrir" href="{escape(local_url or "/")}">Abrir el tablero en este PC →</a>
</main>
</body>
</html>"""


MIME_EXTRA = {
    ".webmanifest": "application/manifest+json",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}


def static_response(root: Path, url_path: str) -> tuple[bytes, str] | None:
    """Devuelve (contenido, content-type) de un archivo de la app web."""
    rel = "index.html" if url_path in ("", "/", "/index.html") else url_path.lstrip("/")
    try:
        target = (root / rel).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return None
        data = target.read_bytes()
    except (OSError, ValueError):
        return None
    if target.name == "index.html":
        marker = b"</head>"
        inject = b"<script>window.ATS_RELAY_ORIGIN=location.origin;</script></head>"
        if marker in data:
            data = data.replace(marker, inject, 1)
    ctype = MIME_EXTRA.get(target.suffix.lower())
    if ctype is None:
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return data, ctype


HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>ATS · Control</title>
<style>
:root{color-scheme:dark;font-family:system-ui,-apple-system,sans-serif}
body{margin:0;background:#101418;color:#e8eef4;padding:14px}
h1{font-size:18px;margin:0 0 4px}
.small{color:#9aa8b5;font-size:12px}
#status{background:#182029;border:1px solid #263442;border-radius:12px;padding:12px;margin:12px 0}
#status b{font-size:24px}
.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
button{background:#1d2a36;color:#e8eef4;border:1px solid #324759;border-radius:12px;
       padding:16px 8px;font-size:15px;min-height:64px;touch-action:manipulation}
button.on{background:#1e5c3d;border-color:#39a06b}
button:active{transform:scale(.97)}
.err{color:#ff8a8a}
details{background:#182029;border:1px solid #263442;border-radius:12px;padding:12px;margin:12px 0}
summary{cursor:pointer;font-weight:600;font-size:15px}
.paint{display:grid;gap:10px;margin-top:12px}
.paint img{width:100%;max-height:220px;object-fit:contain;background:#0b0f13;border-radius:8px}
.paint label{font-size:12px;color:#b9c6d2;display:grid;gap:5px}
.paint select,.paint input[type=file]{width:100%;background:#101418;color:#e8eef4;border:1px solid #324759;border-radius:8px;padding:10px;font-size:14px}
.colors{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.colors label{text-align:center;font-size:11px}
.colors input[type=color]{width:100%;height:40px;padding:2px;background:#101418;border:1px solid #324759;border-radius:8px}
.paint .row{display:flex;gap:8px}
.paint .row button{flex:1;min-height:48px;font-size:14px}
.paint input[type=range]{width:100%}
.paint .hidden{display:none}
.paint .seg{display:flex;gap:6px}
.paint .seg button{flex:1;min-height:40px;padding:8px 4px;font-size:12px}
</style>
</head>
<body>
<h1>ATS · Control</h1>
<div class="small" id="conn">Conectando…</div>
<div id="status"><b>--</b> km/h · <span id="rpm">--</span> rpm<br>
<span class="small" id="detail"></span></div>
<div class="grid" id="grid"></div>
<details id="paintBox">
<summary>🎨 Pintura personalizada</summary>
<div class="paint">
  <label>Pintura<select id="paintSel"></select></label>
  <img id="paintPreview" alt="Máscara actual">
  <label>Modo
    <select id="paintMode">
      <option value="foto">Foto real (todos los colores)</option>
      <option value="colores">3 canales + colores</option>
    </select>
  </label>
  <label>Imagen nueva (cualquier foto/PNG)<input type="file" id="paintFile" accept="image/*"></label>
  <div class="colors" id="paintColors">
    <label>Base<input type="color" id="colBase"></label>
    <label>Canal R<input type="color" id="colR"></label>
    <label>Canal G<input type="color" id="colG"></label>
    <label>Canal B<input type="color" id="colB"></label>
  </div>
  <details><summary>Ajustar la imagen</summary>
    <label>Encaje<select id="paintFit"><option value="cubrir">Cubrir (recorta)</option><option value="contener">Contener (bordes negros)</option></select></label>
    <label>Zoom <span id="zoomVal">1.00</span><input type="range" id="paintZoom" min="0.5" max="3" step="0.05" value="1"></label>
    <label>Desplazar X <span id="oxVal">0.00</span><input type="range" id="paintOx" min="-0.5" max="0.5" step="0.01" value="0"></label>
    <label>Desplazar Y <span id="oyVal">0.00</span><input type="range" id="paintOy" min="-0.5" max="0.5" step="0.01" value="0"></label>
  </details>
  <div class="row">
    <button id="paintPreviewBtn">Ver diseño</button>
    <button id="paintApply">Aplicar pintura</button>
  </div>
  <div class="row">
    <button id="paintReset">Restaurar</button>
  </div>
  <div class="small" id="paintMsg">Sube cualquier imagen: en modo foto se pinta con sus colores reales. Cierra ATS y vuelve a abrirlo para verlo.</div>
</div>
</details>
<script>
const token = new URLSearchParams(location.search).get('token') || '';
const q = token ? '?token=' + encodeURIComponent(token) : '';
const headers = token ? {'X-ATS-Token': token} : {};
const labels = {
 light:'Luces',hblight:'Alta',lblinker:'Izq.',rblinker:'Der.',flasher4way:'Emergencia',
 beacon:'Baliza',wipers:'Limpias',parkingbrake:'Freno mano',engine:'Motor',
 attach:'Acoplar',horn:'Claxon',airhorn:'Aire',lighthorn:'Luces+claxon'
};
const order = Object.keys(labels);
const grid = document.getElementById('grid');
order.forEach(id => {
  const b = document.createElement('button');
  b.id = 'b-' + id; b.textContent = labels[id];
  b.onclick = async () => {
    b.disabled = true;
    try {
      const payload = {action:id};
      if (id === 'light') payload.on = !b.classList.contains('on');
      const r = await fetch('/api/press' + q, {method:'POST', headers:{...headers,'Content-Type':'application/json'},
        body:JSON.stringify(payload)});
      const j = await r.json();
      if (!j.ok) alert('No se pudo enviar: ' + id);
    } catch(e) { alert('Sin conexión con la PC'); }
    b.disabled = false;
  };
  grid.appendChild(b);
});

function apiUrl(path, params) {
  const u = new URLSearchParams();
  if (token) u.set('token', token);
  if (params) Object.keys(params).forEach(k => u.set(k, params[k]));
  const s = u.toString();
  return path + (s ? '?' + s : '');
}
const paintSel = document.getElementById('paintSel');
const paintMode = document.getElementById('paintMode');
const paintMsg = document.getElementById('paintMsg');
const paintColors = document.getElementById('paintColors');
let paints = [];
let previewUrl = null;
function hexToRgb(h){ return [1,3,5].map(i => parseInt(h.slice(i,i+2),16)/255); }
function rgbToHex(c){ return '#' + c.map(v => Math.max(0,Math.min(255,Math.round(v*255))).toString(16).padStart(2,'0')).join(''); }
function currentPaint(){ return paints.find(p => p.slug === paintSel.value); }
function setPaintMsg(text, err){ paintMsg.textContent = text; paintMsg.className = 'small' + (err ? ' err' : ''); }
function paintOpts(){
  return {
    mode: paintMode.value,
    fit: document.getElementById('paintFit').value,
    zoom: Number(document.getElementById('paintZoom').value),
    ox: Number(document.getElementById('paintOx').value),
    oy: Number(document.getElementById('paintOy').value),
  };
}
function syncMode(){ paintColors.classList.toggle('hidden', paintMode.value === 'foto'); }
function showPaint(){
  const p = currentPaint(); if (!p) return;
  document.getElementById('colBase').value = rgbToHex(p.colors.base);
  document.getElementById('colR').value = rgbToHex(p.colors.r);
  document.getElementById('colG').value = rgbToHex(p.colors.g);
  document.getElementById('colB').value = rgbToHex(p.colors.b);
  paintMode.value = p.mode === 'foto' ? 'foto' : 'colores';
  syncMode();
  document.getElementById('paintPreview').src =
    apiUrl('/api/paint/preview', {slug:p.slug, t:Date.now()});
}
async function loadPaints(){
  try {
    const r = await fetch(apiUrl('/api/paint'), {headers});
    const j = await r.json();
    paints = j.paints || [];
    const keep = paintSel.value;
    paintSel.replaceChildren();
    paints.forEach(p => {
      const o = document.createElement('option');
      o.value = p.slug; o.textContent = p.name;
      paintSel.appendChild(o);
    });
    if (keep && paints.some(p => p.slug === keep)) paintSel.value = keep;
    showPaint();
  } catch(e) { setPaintMsg('No se pudo cargar la pintura: ' + e.message, true); }
}
paintSel.onchange = showPaint;
paintMode.onchange = syncMode;
[['paintZoom','zoomVal'],['paintOx','oxVal'],['paintOy','oyVal']].forEach(([id,label]) => {
  const el = document.getElementById(id);
  el.oninput = () => { document.getElementById(label).textContent = Number(el.value).toFixed(2); };
});
function fileToDataURL(file){
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, 2048 / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * scale);
      c.height = Math.round(img.height * scale);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      resolve(c.toDataURL('image/png'));
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('imagen no válida')); };
    img.src = url;
  });
}
async function paintPayload(withImage){
  const payload = {slug:paintSel.value, ...paintOpts(), colors:{
    base:document.getElementById('colBase').value,
    r:document.getElementById('colR').value,
    g:document.getElementById('colG').value,
    b:document.getElementById('colB').value
  }};
  if (withImage) {
    const file = document.getElementById('paintFile').files[0];
    if (file) payload.image = await fileToDataURL(file);
  }
  return payload;
}
document.getElementById('paintPreviewBtn').onclick = async () => {
  const btn = document.getElementById('paintPreviewBtn');
  btn.disabled = true;
  setPaintMsg('Generando diseño…');
  try {
    const payload = await paintPayload(true);
    if (!payload.image) throw new Error('elige una imagen primero');
    const r = await fetch(apiUrl('/api/paint/preview_img'), {
      method:'POST',
      headers:{...headers, 'Content-Type':'application/json'},
      body:JSON.stringify(payload)
    });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw new Error(j.error || 'no se pudo previsualizar');
    }
    const blob = await r.blob();
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    document.getElementById('paintPreview').src = previewUrl;
    setPaintMsg('Vista previa lista. Pulsa «Aplicar pintura» para guardarla en el mod.');
  } catch(e) { setPaintMsg('Error: ' + e.message, true); }
  btn.disabled = false;
};
document.getElementById('paintApply').onclick = async () => {
  const btn = document.getElementById('paintApply');
  btn.disabled = true;
  setPaintMsg('Aplicando…');
  try {
    const payload = await paintPayload(true);
    const r = await fetch(apiUrl('/api/paint'), {
      method:'POST',
      headers:{...headers, 'Content-Type':'application/json'},
      body:JSON.stringify(payload)
    });
    const j = await r.json();
    if (!j.ok) throw new Error(j.error || 'no se pudo aplicar');
    setPaintMsg(j.ats_running
      ? 'Guardado. Cierra ATS y vuelve a abrirlo para verlo.'
      : 'Guardado. Abre ATS para verlo.');
    document.getElementById('paintFile').value = '';
    await loadPaints();
  } catch(e) { setPaintMsg('Error: ' + e.message, true); }
  btn.disabled = false;
};
document.getElementById('paintReset').onclick = async () => {
  const p = currentPaint(); if (!p) return;
  if (!confirm('¿Restaurar la pintura original de ' + p.name + '?')) return;
  const btn = document.getElementById('paintReset');
  btn.disabled = true;
  setPaintMsg('Restaurando…');
  try {
    const r = await fetch(apiUrl('/api/paint/reset'), {
      method:'POST',
      headers:{...headers, 'Content-Type':'application/json'},
      body:JSON.stringify({slug:p.slug})
    });
    const j = await r.json();
    if (!j.ok) throw new Error(j.error || 'no se pudo restaurar');
    setPaintMsg(j.ats_running
      ? 'Restaurado. Cierra ATS y vuelve a abrirlo para verlo.'
      : 'Restaurado. Abre ATS para verlo.');
    await loadPaints();
  } catch(e) { setPaintMsg('Error: ' + e.message, true); }
  btn.disabled = false;
};
loadPaints();
async function poll() {
  try {
    const r = await fetch('/api/status' + q, {headers});
    const s = await r.json();
    document.getElementById('conn').textContent = s.active ? 'ATS en vivo' : 'ATS sin telemetría';
    document.getElementById('conn').className = 'small' + (s.active ? '' : ' err');
    document.querySelector('#status b').textContent = s.speed_kmh ?? '--';
    document.getElementById('rpm').textContent = s.rpm ?? '--';
    document.getElementById('detail').textContent =
      [s.truck, s.cargo, s.city_src && (s.city_src + ' → ' + s.city_dst)].filter(Boolean).join(' · ');
    order.forEach(id => {
      const on = s.actions && s.actions[id] === true;
      const b = document.getElementById('b-' + id);
      b.classList.toggle('on', !!on);
    });
  } catch(e) {
    document.getElementById('conn').textContent = 'Sin conexión con la PC';
    document.getElementById('conn').className = 'small err';
  }
  setTimeout(poll, 400);
}
poll();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "ATSRelay/1.0"

    def _authorized(self) -> bool:
        token = self.server.token
        if not token:
            return True
        query = parse_qs(urlparse(self.path).query)
        return (self.headers.get("X-ATS-Token") == token
                or query.get("token", [None])[0] == token)

    def _send(self, status: int, payload, content_type: str = "application/json") -> None:
        if isinstance(payload, (dict, list)):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        else:
            body = payload
        self.send_response(status)
        if content_type.startswith("text/") or content_type == "application/json":
            content_type += "; charset=utf-8"
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-ATS-Token")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self._send(204, b"")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        # La app web es pública; la telemetría y los mandos exigen token.
        if path.startswith("/api/") and not self._authorized():
            self._send(401, {"error": "token inválido"})
            return
        if path == "/qr":
            # El QR lleva el token dentro: no se sirve sin la clave.
            if not self._authorized():
                self._send(401, {"error": "token inválido"})
                return
            port = self.server.server_address[1]
            token = self.server.token
            suffix = "?token=" + quote(token, safe="") if token else ""
            url = f"http://{lan_ip()}:{port}/{suffix}"
            local = f"http://127.0.0.1:{port}/{suffix}"
            self._send(200, qr_page(url, local), "text/html")
            return
        routes = {
            "/api/status": lambda: compact_status(),
            "/api/dash": lambda: dash_status(),
            "/api/telemetry": lambda: {
                "ts": utcnow(),
                "telemetry": full_telemetry(),
            },
            "/api/schema": lambda: {
                "source": tx.SOURCE,
                "mmf_name": tx.MMF_NAME,
                "size_bytes": tx.SHM_SIZE,
                "endianness": "little",
                "revision": 12,
                "fields": [
                    {"name": n, "offset": o, "type": t, "unit": u}
                    for n, o, t, u in FIELDS
                ],
                "actions": action_defs(),
            },
            "/api/actions": lambda: action_defs(),
            "/api/info": lambda: {
                "service": "ats-dash-relay",
                "version": 2,
                "name": socket.gethostname(),
                "http_port": self.server.server_address[1],
                "discovery_port": getattr(self.server, "discovery_port", None),
                "token_required": bool(self.server.token),
                "paint": True,
                "web": bool(getattr(self.server, "web_dir", None)),
                "platform": "windows" if pc.IS_WINDOWS else "linux",
                "features": ["dash", "paint", "discovery", "web"],
            },
            "/api/paint": lambda: {
                "ok": True,
                "paints": paint_api.list_paints(),
                "ats_running": paint_api.ats_running(),
                "installed": paint_api.INSTALL.exists(),
            },
            "/health": lambda: {"ok": True, "ts": utcnow()},
        }
        if path == "/api/paint/preview":
            query = parse_qs(urlparse(self.path).query)
            slug = (query.get("slug") or [""])[0]
            try:
                self._send(200, paint_api.preview_path(slug).read_bytes(), "image/png")
            except paint_api.PaintError as exc:
                self._send(404, {"error": str(exc)})
            return
        if path == "/":
            served = None
            root = getattr(self.server, "web_dir", None)
            if root:
                served = static_response(root, path)
            if served:
                self._send(200, served[0], served[1])
            else:
                self._send(200, HTML, "text/html")
        elif path in routes:
            self._send(200, routes[path]())
        else:
            served = None
            root = getattr(self.server, "web_dir", None)
            if root:
                served = static_response(root, path)
            if served:
                self._send(200, served[0], served[1])
            else:
                self._send(404, {"error": "no encontrado"})

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Content-Length inválido") from exc
        if length < 0 or length > MAX_BODY:
            raise OverflowError("cuerpo demasiado grande")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw or b"{}")

    def do_POST(self) -> None:
        if not self._authorized():
            self._send(401, {"error": "token inválido"})
            return
        path = urlparse(self.path).path
        if path in ("/api/paint", "/api/paint/reset", "/api/paint/preview_img"):
            try:
                data = self._read_json()
            except OverflowError:
                self._send(413, {"error": "cuerpo demasiado grande"})
                return
            except (ValueError, json.JSONDecodeError):
                self._send(400, {"error": "JSON inválido"})
                return
            if not isinstance(data, dict):
                self._send(400, {"error": "JSON inválido"})
                return
            slug = data.get("slug", "")
            try:
                if path == "/api/paint/reset":
                    result = paint_api.reset_paint(slug)
                elif path == "/api/paint/preview_img":
                    image = data.get("image")
                    image_bytes = paint_api.decode_image(image) if image else None
                    png = paint_api.render_preview(
                        image_bytes,
                        mode=data.get("mode", "foto"),
                        fit=data.get("fit", "cubrir"),
                        zoom=float(data.get("zoom", 1.0)),
                        ox=float(data.get("ox", 0.0)),
                        oy=float(data.get("oy", 0.0)),
                    )
                    self._send(200, png, "image/png")
                    return
                else:
                    image = data.get("image")
                    image_bytes = paint_api.decode_image(image) if image else None
                    result = paint_api.apply_paint(
                        slug, image_bytes=image_bytes, colors=data.get("colors"),
                        mode=data.get("mode", "colores"),
                        fit=data.get("fit", "cubrir"),
                        zoom=float(data.get("zoom", 1.0)),
                        ox=float(data.get("ox", 0.0)),
                        oy=float(data.get("oy", 0.0)),
                    )
            except paint_api.PaintError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send(500, {"ok": False, "error": f"fallo interno: {exc}"})
                return
            self._send(200, {"ok": True, **result, "ts": utcnow()})
            return
        if path != "/api/press":
            self._send(404, {"error": "no encontrado"})
            return
        try:
            data = self._read_json()
        except OverflowError:
            self._send(413, {"error": "cuerpo demasiado grande"})
            return
        except (ValueError, json.JSONDecodeError):
            self._send(400, {"error": "JSON inválido"})
            return
        action = data.get("action")
        if action not in cc.ACTIONS:
            self._send(400, {"error": "acción no válida",
                             "valid": list(cc.ACTIONS)})
            return
        keys = cc.parse_controls()
        key = keys.get(action)
        extra = {}
        if action == "light":
            desired = data.get("on")
            if desired is None:
                desired = not lights_values()["truck_b.lightsBeamLow"]
            desired = bool(desired)
            ok = set_headlights(desired)
            extra["on"] = desired
        else:
            ok = bool(key) and cc.press(action, keys)
        self._send(200 if ok else 500, {
            "ok": ok,
            "action": action,
            "key": key,
            **extra,
            "ts": utcnow(),
        })


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


DISCOVERY_MAGIC = b"ATS_DASH_DISCOVER_V1"
DISCOVERY_PORT = 49321


def print_qr(url: str) -> bool:
    """Dibuja un QR de la URL en la consola para abrirla con el celular."""
    try:
        import qrcode
    except ImportError:
        return False
    try:
        qr = qrcode.QRCode(border=1, error_correction=qrcode.constants.ERROR_CORRECT_L)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
        return True
    except (OSError, ValueError):
        return False


def start_discovery(port: int, http_port: int, token_required: bool):
    """Responde por UDP a la app de escritorio en la misma red.

    No envía el token: solo el nombre del equipo, el puerto HTTP y si hace
    falta clave. Así la app puede encontrar el relay sin conocer la IP.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    except OSError:
        pass
    sock.bind(("", port))

    reply = json.dumps({
        "service": "ats-dash-relay",
        "version": 2,
        "name": socket.gethostname(),
        "port": http_port,
        "token_required": token_required,
    }).encode("utf-8")

    def loop() -> None:
        while True:
            try:
                data, addr = sock.recvfrom(512)
            except OSError:
                break
            if data.strip() != DISCOVERY_MAGIC:
                continue
            try:
                sock.sendto(reply, addr)
            except OSError:
                pass

    threading.Thread(target=loop, name="ats-discovery", daemon=True).start()
    return sock


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default=None,
                    help="clave de la LAN (por defecto se genera y se guarda)")
    ap.add_argument("--no-token", action="store_true",
                    help="desactiva la clave (sólo en una red de confianza)")
    ap.add_argument("--web-dir", help="carpeta de la app web a servir")
    ap.add_argument("--discovery-port", type=int, default=DISCOVERY_PORT,
                    help="puerto UDP para que la app encuentre el relay")
    ap.add_argument("--no-discovery", action="store_true",
                    help="no responder al descubrimiento automático")
    ap.add_argument("--open-browser", action="store_true", default=None,
                    help="abrir el panel en el navegador al arrancar")
    ap.add_argument("--no-browser", action="store_true",
                    help="no abrir el navegador")
    ap.add_argument("--qr", action="store_true",
                    help="mostrar un QR de la URL para el celular")
    ap.add_argument("--no-qr", action="store_true",
                    help="no mostrar el QR")
    ap.add_argument("--install-plugin", action="store_true",
                    help="copiar scs-telemetry.dll a la carpeta de ATS y salir")
    ap.add_argument("--ats-dir", help="carpeta de instalación de ATS")
    ap.add_argument("--check", action="store_true",
                    help="mostrar el estado y salir sin arrancar el relay")
    args = ap.parse_args()

    ats_dir = Path(args.ats_dir) if args.ats_dir else None
    if args.install_plugin:
        ok, message = pc.install_plugin(ats_dir)
        print(("OK: " if ok else "ERROR: ") + message, flush=True)
        return 0 if ok else 1

    web_dir = find_web_dir(args.web_dir)
    plugin = pc.plugin_path(ats_dir)
    if args.check:
        print(f"Plataforma: {'Windows' if pc.IS_WINDOWS else 'Linux'}", flush=True)
        print(f"Telemetría: {tx.SOURCE}", flush=True)
        print(f"Plugin: {plugin if plugin else 'no encontrado'}", flush=True)
        print(f"Plugin instalado: {'sí' if pc.plugin_installed(ats_dir) else 'no'}",
              flush=True)
        print(f"App web: {web_dir if web_dir else 'no encontrada'}", flush=True)
        print(f"Token: {pc.token_file()}", flush=True)
        print(f"ATS en ejecución: {'sí' if pc.ats_running() else 'no'}", flush=True)
        live = tx.read_fields(tx.build_fields())
        if "error" in live:
            print(f"Telemetría en vivo: no ({live['error']})", flush=True)
        else:
            speed = float(live.get("truck_f.speed") or 0) * 3.6
            rpm = float(live.get("truck_f.engineRpm") or 0)
            active = bool(live.get("sdkActive"))
            print(f"Telemetría en vivo: {'sí' if active else 'no'} · "
                  f"{speed:.0f} km/h · {rpm:.0f} rpm · "
                  f"marcha {live.get('truck_i.gear', 0)}", flush=True)
            if not active:
                print("  El plugin está instalado pero ATS aún no escribe. "
                      "Abre ATS (y reinícialo si acabas de instalar el DLL).",
                      flush=True)
        return 0

    if args.no_token:
        token = ""
    elif args.token:
        token = args.token
    else:
        token = pc.load_or_create_token()

    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as exc:
        print(f"ERROR: no se pudo abrir el puerto {args.port}: {exc}",
              file=sys.stderr, flush=True)
        print("Cierra el otro ATS Dash o arranca con --port 8766.",
              file=sys.stderr, flush=True)
        return 1
    server.daemon_threads = True
    server.token = token
    server.web_dir = web_dir
    port = server.server_address[1]
    server.discovery_port = None if args.no_discovery else args.discovery_port
    suffix = "?token=" + quote(token, safe="") if token else ""
    discovery = None
    if not args.no_discovery:
        try:
            discovery = start_discovery(args.discovery_port, port, bool(token))
        except OSError as exc:
            print(f"Aviso: descubrimiento UDP no disponible en "
                  f"{args.discovery_port}: {exc}", flush=True)
    local_url = f"http://127.0.0.1:{port}/{suffix}"
    lan_url = f"http://{lan_ip()}:{port}/{suffix}"
    print(f"Relay ATS en {lan_url}", flush=True)
    print(f"Panel local: {local_url}", flush=True)
    print(f"QR grande: http://127.0.0.1:{port}/qr{suffix}", flush=True)
    if not args.no_qr and (args.qr or getattr(sys.stdout, "isatty", lambda: False)()):
        print("\nEscanea este QR con el celular (misma WiFi):", flush=True)
        if not print_qr(lan_url):
            print("  (instala «qrcode» para ver el QR: pip install qrcode)", flush=True)
        print(flush=True)
    if discovery is not None:
        print(f"Descubrimiento LAN: UDP {args.discovery_port}", flush=True)
    print(f"Telemetría: {tx.SOURCE} · {len(FIELDS)} campos · "
          f"{len(tx.ACTIONS)} botones", flush=True)
    if web_dir:
        print(f"App web: {web_dir}", flush=True)
    else:
        print("App web: no encontrada; se usará el panel básico", flush=True)
    if pc.IS_WINDOWS:
        if pc.plugin_installed(ats_dir):
            print(f"Plugin ATS: instalado ({plugin})", flush=True)
        else:
            print("Plugin ATS: NO instalado. Ejecuta este programa con "
                  "--install-plugin (o el acceso «Instalar plugin ATS»).",
                  flush=True)
    if not args.no_browser and (args.open_browser or getattr(sys, "frozen", False)):
        # El lanzador abre el QR con las credenciales; desde ahí se entra al tablero.
        try:
            webbrowser.open(f"http://127.0.0.1:{port}/qr{suffix}")
        except OSError:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if discovery is not None:
            discovery.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
