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
    POST /api/paint/create -> añade una pintura nueva (nombre, imagen y colores)
    POST /api/paint/delete -> quita una pintura del mod (deja backup del ZIP)
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import socket
import ssl
import sys
import threading
import time
import uuid
import webbrowser
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import actions_catalog as catalog
import ats_control_center as cc
import paint_api
import platform_compat as pc
import public_tls
import telemetry_export as tx

FIELDS = tx.build_fields()
MAX_BODY = 25 * 1024 * 1024


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def full_telemetry() -> dict:
    """Lee los 3546 campos del struct tal cual los expone telemetry_export."""
    return tx.read_fields(FIELDS)


def action_states(values: dict) -> dict:
    """Estado ON/OFF de cada mando, incluidos los que se calculan.

    Las luces tienen tres modos aunque ATS sólo tenga un ciclo; el estado
    permite que el botón «Posición» no se confunda con «Bajas». Las marchas
    se calculan del número de marcha porque no hay un booleano por modo.
    """
    parked = bool(values.get("truck_b.lightsParking"))
    low = bool(values.get("truck_b.lightsBeamLow"))
    high = bool(values.get("truck_b.lightsBeamHigh"))
    gear = values.get("truck_i.gear") or 0
    computed = {
        "lights_off": not (parked or low or high),
        "lights_parking_only": parked and not low and not high,
        "lights_low_only": low and not high,
        "gear_neutral": gear == 0,
        "gear_reverse": gear < 0,
        "gear_drive": gear > 0,
    }
    result = {}
    for action in catalog.ACTIONS:
        state = action["state"]
        if state in computed:
            result[action["id"]] = computed[state]
        elif state:
            result[action["id"]] = bool(values.get(state))
        else:
            result[action["id"]] = None
    return result


def action_defs() -> list[dict]:
    """Catálogo completo con tecla real, estado y si el mando es usable."""
    values = full_telemetry()
    states = action_states(values)
    result = []
    for row in cc.binding_rows():
        item = dict(row)
        item["on"] = states.get(item["id"])
        # Las acciones semánticas (apagar luces, apagar guiños…) no tienen una
        # tecla fija: las resuelve el relay con la telemetría.
        item["ready"] = bool(item["key"]) or item["id"] in catalog.SEMANTIC_ACTIONS
        result.append(item)
    return result


def lights_values() -> dict:
    values = full_telemetry()
    return {
        name: bool(values.get(name))
        for name in ("truck_b.lightsParking", "truck_b.lightsBeamLow",
                     "truck_b.lightsBeamHigh")
    }


def light_mode(values: dict) -> str:
    """Modo real del mando de luces: off, parking, low o high."""
    if values.get("truck_b.lightsBeamHigh"):
        return "high"
    if values.get("truck_b.lightsBeamLow"):
        return "low"
    if values.get("truck_b.lightsParking"):
        return "parking"
    return "off"


def _wait_light_change(before: str, seconds: float = 1.2) -> bool:
    """Espera a que el juego refleje la pulsación, sin volver a pulsar.

    La telemetría llega con cierto retraso; pulsar dos veces por impaciencia
    hacía que el ciclo se saltara un modo (y encendía las luces dos veces).
    """
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        time.sleep(0.1)
        if light_mode(full_telemetry()) != before:
            return True
    return False


def set_lights(mode: str) -> bool:
    """Lleva las luces a apagado, posición o bajas con el ciclo de ATS.

    ATS cicla con L: apagado → posición → bajas → apagado. Las altas son un
    interruptor aparte (K): si están puestas hay que quitarlas primero.
    """
    mode = mode if mode in ("off", "parking", "low") else "off"
    keys = cc.parse_controls()
    if not keys.get("light"):
        return False
    for _ in range(8):
        current = light_mode(full_telemetry())
        if mode == "off" and current == "off":
            return True
        if mode == "parking" and current == "parking":
            return True
        if mode == "low" and current == "low":
            return True
        before = current
        if current == "high":
            # Las altas se apagan con K; las bajas siguen encendidas.
            if not cc.press("hblight", keys):
                return False
        elif mode == "parking" and current == "low":
            # Desde bajas, L pasa por apagado antes de llegar a posición.
            if not cc.press("light", keys):
                return False
        elif not cc.press("light", keys):
            return False
        if not _wait_light_change(before):
            return False
    return light_mode(full_telemetry()) == mode or (
        mode == "low" and light_mode(full_telemetry()) == "low")


def set_headlights(on: bool) -> bool:
    """Compatibilidad: botón de encendido/apagado de bajas."""
    return set_lights("low" if on else "off")


def clear_blinkers() -> bool:
    """Apaga direccionales y emergencia usando el estado real.

    Sirve de red de seguridad: si la app o el jugador dejaron un guiño
    encendido, este mando lo apaga sin adivinar qué tecla pulsar.
    """
    keys = cc.parse_controls()
    for _ in range(3):
        values = full_telemetry()
        if values.get("truck_b.lightsHazard"):
            if not cc.press("flasher4way", keys):
                return False
        elif values.get("truck_b.blinkerLeftActive"):
            if not cc.press("lblinker", keys):
                return False
        elif values.get("truck_b.blinkerRightActive"):
            if not cc.press("rblinker", keys):
                return False
        else:
            return True
        time.sleep(0.25)
    values = full_telemetry()
    return not (values.get("truck_b.lightsHazard")
                or values.get("truck_b.blinkerLeftActive")
                or values.get("truck_b.blinkerRightActive"))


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
    result["actions"] = action_states(values)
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
    state["actions"] = action_states(v)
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


def ca_mobileconfig(ca_pem: bytes) -> str | None:
    """Perfil .mobileconfig para instalar la CA local en iPhone/iPad."""
    try:
        der = ssl.PEM_cert_to_DER_cert(ca_pem.decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return None
    b64 = base64.b64encode(der).decode("ascii")
    lines = "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
    uid = lambda: str(uuid.uuid4()).upper()  # noqa: E731
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadCertificateFileName</key><string>ATS-Dash-CA.cer</string>
      <key>PayloadContent</key>
      <data>
{lines}
      </data>
      <key>PayloadDescription</key><string>Certificado local del servidor ATS Dash</string>
      <key>PayloadDisplayName</key><string>ATS Dash Local CA</string>
      <key>PayloadIdentifier</key><string>local.atsdash.ca.{uid()}</string>
      <key>PayloadType</key><string>com.apple.security.root</string>
      <key>PayloadUUID</key><string>{uid()}</string>
      <key>PayloadVersion</key><integer>1</integer>
    </dict>
  </array>
  <key>PayloadDescription</key><string>Permite que el celular abra el tablero de ATS Dash con cámara en vivo.</string>
  <key>PayloadDisplayName</key><string>ATS Dash · Certificado local</string>
  <key>PayloadIdentifier</key><string>local.atsdash.profile.{uid()}</string>
  <key>PayloadRemovalDisallowed</key><false/>
  <key>PayloadType</key><string>Configuration</string>
  <key>PayloadUUID</key><string>{uid()}</string>
  <key>PayloadVersion</key><integer>1</integer>
</dict>
</plist>
"""


def watch_public_cert(server, ip: str) -> None:
    """Consigue/renueva el certificado público sin retrasar el arranque.

    El relay abre el puerto al instante con el certificado que ya exista y
    este hilo, en segundo plano, emite uno nuevo sólo si no hay ninguno
    vigente (Lancert puede tardar minutos y antes bloqueaba el arranque).
    """
    last = 0.0
    delay = 0
    while True:
        if delay:
            time.sleep(delay)
        try:
            usable = [c for c in public_tls.list_certs()
                      if c["days"] is None or c["days"] > 30]
            public = public_tls.ensure_public_cert(ip, issue=not usable)
            if public:
                mtime = Path(public["cert"]).stat().st_mtime
                if (mtime != last or server.ssl_context is None
                        or getattr(server, "tls_host", None) != public["host"]):
                    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    context.minimum_version = ssl.TLSVersion.TLSv1_2
                    context.load_cert_chain(public["cert"], public["key"])
                    server.ssl_context = context
                    server.tls_host = public["host"]
                    server.https_port = server.server_address[1]
                    last = mtime
                    print(f"Certificado público listo: {public['host']}",
                          flush=True)
            delay = 12 * 3600 if public else 300
        except (OSError, ssl.SSLError):
            delay = 300


def qr_page(url: str, local_url: str = "", ca_url: str = "",
            https: bool = False, http_url: str = "") -> str:
    """Página de conexión: certificado local (si hace falta) y QR del tablero."""
    svg = qr_svg(url)
    if svg is None:
        return (
            "<!doctype html><meta charset='utf-8'>"
            "<body style='background:#0b0f14;color:#e8eef4;font-family:system-ui;padding:40px'>"
            "<p>No se pudo generar el QR (falta el módulo <code>qrcode</code>).</p>"
            f"<p>Abre esta dirección en el celular:</p><p><code>{escape(url)}</code></p>"
            "</body>"
        )
    ca_svg = qr_svg(ca_url, 300) if ca_url else None
    if ca_svg:
        left = f"""
    <section class="cert">
      <h2><span class="badge">1</span> Prepara el celular (solo una vez)</h2>
      <p class="mini">La cámara en vivo necesita una conexión segura. Escanea este QR
         con el celular e instala el certificado local de ATS Dash.</p>
      <div class="card small">{ca_svg}</div>
      <a class="abrir" href="{escape(ca_url)}">Descargar el certificado</a>
      <details>
        <summary>Android / iPhone: cómo se instala</summary>
        <p class="mini"><b>Android:</b> abre el enlace y acepta; el sistema pide un
           nombre y el tipo «Certificado de CA». Si no aparece, ve a Ajustes →
           Seguridad → Cifrado y credenciales → Instalar certificado → Certificado de CA.</p>
        <p class="mini"><b>iPhone:</b> Safari descarga un perfil; abre Ajustes → General →
           VPN y gestión de dispositivos → instala «ATS Dash». Luego ve a Ajustes →
           General → Información → Ajustes de confianza de certificados y activa
           «ATS Dash Local CA».</p>
        <p class="mini">Si ya lo instalaste antes, salta directo al paso 2.</p>
      </details>
    </section>"""
        right_head = '<h2><span class="badge">2</span> Escanea este QR</h2>'
        cols = "cols"
        status = ""
    else:
        left = ""
        right_head = "<h2>Escanea este QR</h2>"
        cols = "cols solo"
        if https:
            status = ('<p class="ok">✔ Conexión segura activa: la cámara del '
                      'celular funciona en tiempo real.</p>')
        else:
            status = ('<p class="aviso">La cámara en vivo no está disponible '
                      '(falta el módulo <code>cryptography</code> en el servidor). '
                      'Puedes usar el escáner por foto.</p>')
    fallback = ""
    if http_url:
        fallback = (f'<p class="mini">¿El celular no abre la conexión segura? '
                    f'Usa el tablero por HTTP (sin cámara en vivo): '
                    f'<a href="{escape(http_url)}">{escape(http_url)}</a></p>')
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
     color:#e8eef4;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;padding:22px}}
main{{display:flex;flex-direction:column;align-items:center;gap:16px;max-width:1000px;width:100%}}
h1{{font-size:22px;margin:0;letter-spacing:.02em}}
h2{{font-size:16px;margin:0;color:#dbe7f3;display:flex;align-items:center;gap:8px}}
p{{margin:0;color:#9aa8b5;font-size:14px;text-align:center;line-height:1.45}}
.mini{{font-size:12.5px;text-align:left;color:#8fa0b1;line-height:1.55}}
.cols{{display:grid;gap:18px;width:100%;grid-template-columns:1fr}}
@media(min-width:820px){{
  .cols{{grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start}}
  .cols.solo{{grid-template-columns:minmax(0,520px);justify-content:center}}
}}
section{{display:flex;flex-direction:column;align-items:center;gap:12px;width:100%}}
.card{{background:#fff;padding:14px;border-radius:20px;
      box-shadow:0 18px 60px rgba(0,0,0,.55);line-height:0;max-width:100%}}
.card.small{{padding:10px;border-radius:16px}}
.card svg{{width:100%;height:auto;max-width:360px}}
.cert{{border:1px solid #243040;border-radius:18px;padding:16px;
      background:linear-gradient(180deg,#111923,#0b0f14)}}
.badge{{background:#1b2733;border:1px solid #2a3b4d;color:#8fd0ff;border-radius:999px;
      width:24px;height:24px;display:grid;place-items:center;font-size:13px;flex:none}}
details{{width:100%;background:#0d141b;border:1px solid #1f2b38;border-radius:12px;padding:10px 12px}}
summary{{cursor:pointer;font-size:13px;color:#bcd3e6}}
summary + p{{margin-top:8px}}
.ok{{color:#7ee2a8}}
.aviso{{color:#ffd28a}}
code{{background:#101820;border:1px solid #223040;border-radius:10px;padding:8px 12px;
      font-size:13px;color:#bcd3e6;word-break:break-all;display:inline-block;max-width:100%}}
.abrir{{margin-top:2px;color:#8fd0ff;font-size:14px;text-decoration:none;
       border:1px solid #2a3b4d;border-radius:12px;padding:10px 16px;background:#101820}}
.abrir:hover{{background:#16222e}}
</style>
</head>
<body>
<main>
  <h1>📱 Conectar el celular</h1>
  <div class="{cols}">
    {left}
    <section class="board">
      {status}
      {right_head}
      <div class="card">{svg}</div>
      <p>El celular debe estar en la misma WiFi que este PC.</p>
      <code>{escape(url)}</code>
      {fallback}
      <a class="abrir" href="{escape(local_url or "/")}">Abrir el tablero en este PC →</a>
    </section>
  </div>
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


class RelayHTTPServer(ThreadingHTTPServer):
    """HTTP y HTTPS en el mismo puerto.

    El celular exige TLS para la cámara en vivo, pero el PC y los enlaces
    viejos siguen usando HTTP. Se mira el primer byte: 0x16 es un ClientHello
    de TLS; cualquier otra cosa es una petición HTTP normal.
    """

    ssl_context: ssl.SSLContext | None = None

    def get_request(self):
        sock, addr = self.socket.accept()
        context = self.ssl_context
        if context is None:
            return sock, addr
        try:
            sock.settimeout(2.0)
            first = sock.recv(1, socket.MSG_PEEK)
            sock.settimeout(None)
        except OSError:
            try:
                sock.close()
            except OSError:
                pass
            raise
        if first != b"\x16":
            return sock, addr
        try:
            tls = context.wrap_socket(sock, server_side=True,
                                      do_handshake_on_connect=False)
        except (ssl.SSLError, OSError):
            try:
                sock.close()
            except OSError:
                pass
            raise
        return tls, addr


class Handler(BaseHTTPRequestHandler):
    server_version = "ATSRelay/1.0"

    def _authorized(self) -> bool:
        token = self.server.token
        if not token:
            return True
        query = parse_qs(urlparse(self.path).query)
        return (self.headers.get("X-ATS-Token") == token
                or query.get("token", [None])[0] == token)

    def _send(self, status: int, payload, content_type: str = "application/json",
              filename: str | None = None) -> None:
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
        if filename:
            self.send_header("Content-Disposition", f'inline; filename="{filename}"')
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

    def _serve_ca(self, path: str) -> None:
        """Entrega la CA local: perfil .mobileconfig para iOS, .crt para el resto."""
        ca = getattr(self.server, "ca_cert", None)
        if not ca or not Path(ca).is_file():
            self._send(404, {"error": "certificado no disponible"})
            return
        pem = Path(ca).read_bytes()
        ua = self.headers.get("User-Agent", "")
        ios = ("iPhone" in ua or "iPad" in ua or "iPod" in ua)
        if path == "/ca.mobileconfig" or (path == "/ca" and ios):
            profile = ca_mobileconfig(pem)
            if profile:
                self._send(200, profile.encode("utf-8"),
                           "application/x-apple-aspen-config",
                           filename="ats-dash-ca.mobileconfig")
                return
        self._send(200, pem, "application/x-x509-ca-cert",
                   filename="ats-dash-ca.crt")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        # La app web es pública; la telemetría y los mandos exigen token.
        if path.startswith("/api/") and not self._authorized():
            self._send(401, {"error": "token inválido"})
            return
        if path in ("/ca", "/ca.crt", "/ca.mobileconfig"):
            self._serve_ca(path)
            return
        if path == "/qr":
            # El QR lleva el token dentro: no se sirve sin la clave.
            if not self._authorized():
                self._send(401, {"error": "token inválido"})
                return
            port = self.server.server_address[1]
            token = self.server.token
            suffix = "?token=" + quote(token, safe="") if token else ""
            ip = lan_ip()
            http_url = f"http://{ip}:{port}/{suffix}"
            local = f"http://127.0.0.1:{port}/{suffix}"
            https_port = getattr(self.server, "https_port", None)
            tls_host = getattr(self.server, "tls_host", None)
            https_url = (f"https://{tls_host or ip}:{https_port}/{suffix}"
                         if https_port else "")
            ca_url = f"http://{ip}:{port}/ca" if getattr(self.server, "ca_cert", None) else ""
            self._send(200, qr_page(https_url or http_url, local, ca_url,
                                    bool(https_url), http_url), "text/html")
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
            "/api/actions": lambda: {
                "groups": catalog.GROUPS,
                "actions": action_defs(),
                "ats_running": pc.ats_running(),
            },
            "/api/bind": lambda: cc.binding_plan(),
            "/api/info": lambda: {
                "service": "ats-dash-relay",
                "version": 2,
                "name": socket.gethostname(),
                "http_port": getattr(self.server, "http_port",
                                     self.server.server_address[1]),
                "https_port": getattr(self.server, "https_port", None),
                "tls": bool(getattr(self.server, "ssl_context", None)),
                "tls_host": getattr(self.server, "tls_host", None),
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
        if path in ("/api/paint", "/api/paint/reset", "/api/paint/preview_img",
                    "/api/paint/create", "/api/paint/delete"):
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
                elif path == "/api/paint/delete":
                    result = paint_api.delete_paint(slug)
                elif path == "/api/paint/create":
                    image = data.get("image")
                    image_bytes = paint_api.decode_image(image) if image else None
                    result = paint_api.create_paint(
                        data.get("name", ""),
                        image_bytes=image_bytes, colors=data.get("colors"),
                        mode=data.get("mode", "foto"),
                        fit=data.get("fit", "cubrir"),
                        zoom=float(data.get("zoom", 1.0)),
                        ox=float(data.get("ox", 0.0)),
                        oy=float(data.get("oy", 0.0)),
                    )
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
        if path not in ("/api/press", "/api/bind"):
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
        if path == "/api/bind":
            if not data.get("confirm"):
                self._send(400, {"ok": False,
                                 "error": "hace falta confirmar la escritura"})
                return
            if pc.ats_running():
                # ATS reescribe sus controles al salir: escribir ahora se
                # perdería (o peor, se mezclaría con el archivo del juego).
                self._send(409, {"ok": False,
                                 "error": "cierra American Truck Simulator "
                                          "antes de asignar las teclas"})
                return
            try:
                result = cc.bind_missing_actions()
            except Exception as exc:
                self._send(500, {"ok": False, "error": f"fallo al escribir: {exc}"})
                return
            print(f"bind changed={result.get('changed', 0)} "
                  f"ok={result.get('ok')}", flush=True)
            self._send(200 if result.get("ok") else 500,
                       {**result, "ts": utcnow()})
            return
        action = data.get("action")
        if action not in cc.ACTIONS:
            self._send(400, {"error": "acción no válida",
                             "valid": list(cc.ACTIONS)})
            return
        keys = cc.parse_controls()
        key = keys.get(catalog.key_action(action))
        extra = {}
        if action == "light":
            desired = data.get("mode", data.get("on"))
            if desired in ("off", "parking", "low"):
                mode = desired
            elif desired is None:
                order = ["off", "parking", "low"]
                current = light_mode(full_telemetry())
                mode = order[(order.index(current) + 1) % len(order)]
            else:
                mode = "low" if bool(desired) else "off"
            ok = set_lights(mode)
            extra["mode"] = light_mode(full_telemetry())
        elif action == "lightoff":
            ok = set_lights("off")
            extra["mode"] = light_mode(full_telemetry())
        elif action == "lightpark":
            ok = set_lights("parking")
            extra["mode"] = light_mode(full_telemetry())
        elif action == "lighton":
            ok = set_lights("low")
            extra["mode"] = light_mode(full_telemetry())
        elif action == "blinkoff":
            ok = clear_blinkers()
        else:
            ok = bool(key) and cc.press(action, keys)
        # Deja rastro en el journal: si algo se enciende solo, se ve qué
        # acción y qué tecla lo provocó.
        print(f"press {action} key={key or '-'} ok={ok}", flush=True)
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


def start_discovery(port: int, http_port: int, token_required: bool,
                    https_port: int | None = None):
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
        "https_port": https_port,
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
    ap.add_argument("--no-https", action="store_true",
                    help="no aceptar HTTPS en el puerto del relay")
    ap.add_argument("--no-public-cert", action="store_true",
                    help="no pedir certificado público (Lancert/Let's Encrypt)")
    ap.add_argument("--tls-cert", help="certificado TLS propio (PEM)")
    ap.add_argument("--tls-key", help="clave privada TLS propia (PEM)")
    ap.add_argument("--tls-host", help="nombre del certificado TLS propio")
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
        public = [c for c in public_tls.list_certs() if c["ip"] == lan_ip()]
        if public:
            cert = max(public, key=lambda c: c["days"] if c["days"] is not None else 0)
            print(f"Certificado público: {cert['host']} · {cert['days']} días",
                  flush=True)
        else:
            print("Certificado público: no emitido", flush=True)
        tls = pc.ensure_tls_files(lan_ip())
        if tls:
            print(f"HTTPS local: sí ({tls[1]})", flush=True)
        else:
            print("HTTPS local: no (falta el módulo «cryptography»)", flush=True)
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
        server = RelayHTTPServer((args.host, args.port), Handler)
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
    server.http_port = port
    server.discovery_port = None if args.no_discovery else args.discovery_port
    ip = lan_ip()
    suffix = "?token=" + quote(token, safe="") if token else ""

    # HTTPS en el mismo puerto: la cámara en vivo exige contexto seguro.
    # 1) certificado indicado por argumentos, 2) público de Lancert/Let's
    # Encrypt, 3) CA local (el celular tendría que instalarla una vez).
    ca_cert = None
    tls_host = None
    https_port = None
    cert_path = key_path = None
    if not args.no_https:
        if args.tls_cert and args.tls_key:
            cert_path = Path(args.tls_cert)
            key_path = Path(args.tls_key)
            tls_host = args.tls_host or ""
        elif not args.no_public_cert:
            # Sólo se usa lo que ya está emitido: pedir uno nuevo puede tardar
            # minutos y se hace en segundo plano (watch_public_cert).
            public = public_tls.ensure_public_cert(ip, issue=False)
            if public:
                cert_path = Path(public["cert"])
                key_path = Path(public["key"])
                tls_host = public["host"]
                print(f"Certificado público: {tls_host} "
                      f"(Lancert/Let's Encrypt)", flush=True)
            else:
                print("Aviso: no se pudo obtener el certificado público; "
                      "se usará el certificado local.", flush=True)
        if cert_path is None:
            tls = pc.ensure_tls_files(ip)
            if not tls:
                print("Aviso: falta el módulo «cryptography»; sin HTTPS no hay "
                      "cámara en vivo (queda el escáner por foto).", flush=True)
            else:
                ca_cert = tls[0]
                cert_path, key_path = tls[1], tls[2]
                tls_host = ""
        if cert_path is not None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            try:
                context.load_cert_chain(cert_path, key_path)
            except (OSError, ssl.SSLError) as exc:
                print(f"Aviso: no se pudo cargar el certificado HTTPS: {exc}",
                      flush=True)
            else:
                server.ssl_context = context
                https_port = port
    server.https_port = https_port
    server.ca_cert = ca_cert
    server.tls_host = tls_host
    if not args.no_https and not args.tls_cert and not args.no_public_cert:
        threading.Thread(target=watch_public_cert, args=(server, ip),
                         name="ats-cert", daemon=True).start()

    discovery = None
    if not args.no_discovery:
        try:
            discovery = start_discovery(args.discovery_port, port, bool(token),
                                        https_port)
        except OSError as exc:
            print(f"Aviso: descubrimiento UDP no disponible en "
                  f"{args.discovery_port}: {exc}", flush=True)
    local_url = f"http://127.0.0.1:{port}/{suffix}"
    lan_url = f"http://{ip}:{port}/{suffix}"
    magazine = (f"https://{tls_host or ip}:{https_port}/{suffix}"
                if https_port else "")
    print(f"Relay ATS en {lan_url}", flush=True)
    print(f"Panel local: {local_url}", flush=True)
    print(f"QR grande: http://127.0.0.1:{port}/qr{suffix}", flush=True)
    if https_port:
        print(f"Cámara en vivo (HTTPS): {magazine}", flush=True)
        if ca_cert:
            print(f"Certificado para el celular: http://{ip}:{port}/ca", flush=True)
        elif tls_host:
            print(f"Certificado público: {tls_host}", flush=True)
    if not args.no_qr and (args.qr or getattr(sys.stdout, "isatty", lambda: False)()):
        print("\nEscanea este QR con el celular (misma WiFi):", flush=True)
        if not print_qr(magazine or lan_url):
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
