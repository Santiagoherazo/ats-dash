"""Catálogo único de mandos del camión para el relay y la app.

Cada acción es una entrada ``mix`` real de ``controls_*.sii``. ``state`` apunta
al campo de telemetría que dice si está activa, o a un estado calculado por el
relay (``lights_off``, ``gear_neutral``...). Las acciones sin tecla en ATS se
muestran en la app como «sin tecla»; el botón «Asignar teclas» escribe los
bindings que falten (con respaldo previo) usando teclas que el juego acepta y
que el perfil todavía no ocupa.

Este módulo no importa nada del relay para poder usarse desde
``telemetry_export`` y desde ``ats_control_center`` sin ciclos.
"""
from __future__ import annotations

# Grupos que ve el usuario en la app.
GROUPS = [
    {"id": "lights", "label": "Luces", "icon": "low"},
    {"id": "brakes", "label": "Frenos", "icon": "pbrake"},
    {"id": "windows", "label": "Ventanas", "icon": "window"},
    {"id": "wipers", "label": "Limpias", "icon": "wipers"},
    {"id": "engine", "label": "Motor y cambio", "icon": "engine"},
    {"id": "axles", "label": "Ejes", "icon": "lift"},
    {"id": "cruise", "label": "Crucero", "icon": "cruise"},
    {"id": "trailer", "label": "Remolque", "icon": "trailer"},
    {"id": "game", "label": "Juego", "icon": "grid"},
]

# Estados que no son un campo directo de telemetría; los calcula el relay.
COMPUTED_STATES = {
    "lights_off", "lights_parking_only", "lights_low_only",
    "gear_neutral", "gear_reverse", "gear_drive",
}


def _a(action_id, label, group, state=None, key="", hold=False, icon="tap",
       kind="tap", c="green", title="", key_action=""):
    return {
        "id": action_id,
        "label": label,
        "title": title or label,
        "group": group,
        "state": state,
        "default_key": key,
        "key_action": key_action,
        "hold": bool(hold),
        "icon": icon,
        "kind": kind,
        "color": c,
    }


ACTIONS = [
    # ── Luces ────────────────────────────────────────────────────────────
    _a("light", "Luces", "lights", "truck_b.lightsBeamLow", "l",
       icon="low", kind="rocker", title="Ciclo de luces (apagado → posición → bajas)"),
    _a("lightoff", "Apagar", "lights", "lights_off", icon="power",
       kind="rocker", key_action="light", title="Apagar todas las luces"),
    _a("lightpark", "Posición", "lights", "lights_parking_only", icon="park",
       kind="rocker", c="amber", key_action="light", title="Luces de estacionamiento"),
    _a("lighton", "Bajas", "lights", "lights_low_only", icon="low",
       kind="rocker", key_action="light", title="Luces bajas"),
    _a("hblight", "Largas", "lights", "truck_b.lightsBeamHigh", "k",
       icon="high", kind="rocker", c="blue", title="Luces altas"),
    _a("beacon", "Baliza", "lights", "truck_b.lightsBeacon", "o",
       icon="beacon", kind="rocker", c="amber", title="Baliza giratoria"),
    _a("flasher4way", "Emergencia", "lights", "truck_b.lightsHazard", "f",
       icon="hazard", kind="hazard", c="red", title="Balizas de emergencia"),
    _a("cabinlight", "Luz cabina", "lights", None, icon="sun",
       kind="rocker", c="amber", title="Luz interior de la cabina"),
    _a("lblinker", "Izquierda", "lights", "truck_b.blinkerLeftActive", "lbracket",
       icon="left", kind="turn", title="Direccional izquierda"),
    _a("rblinker", "Derecha", "lights", "truck_b.blinkerRightActive", "rbracket",
       icon="right", kind="turn", title="Direccional derecha"),
    _a("blinkoff", "Apagar guiños", "lights", None, icon="hazard",
       c="red", title="Apagar direccionales y balizas de emergencia"),

    # ── Frenos ───────────────────────────────────────────────────────────
    _a("parkingbrake", "Freno mano", "brakes", "truck_b.parkBrake", "space",
       icon="pbrake", kind="knob", c="red", title="Freno de estacionamiento"),
    _a("trailerbrake", "Freno remolque", "brakes", None, hold=True,
       icon="trailer", kind="hold", c="red", title="Freno del remolque (mantener)"),
    _a("handbrake", "Mano remolque", "brakes", None, hold=True,
       icon="pbrake", kind="hold", c="red", title="Freno de mano del remolque (mantener)"),
    _a("motorbrake", "Freno motor", "brakes", "truck_b.motorBrake", "b",
       icon="brake", kind="rocker", c="amber", title="Freno de motor"),
    _a("engbrakeup", "Motor +", "brakes", None, icon="plus",
       title="Subir fuerza del freno de motor"),
    _a("engbrakedwn", "Motor −", "brakes", None, icon="minus",
       title="Bajar fuerza del freno de motor"),
    _a("engbrakeauto", "Motor auto", "brakes", None, icon="brake",
       title="Freno de motor automático"),
    _a("retarderup", "Retarder +", "brakes", None, "semicolon",
       icon="plus", title="Subir nivel de retardador"),
    _a("retarderdown", "Retarder −", "brakes", None, "apostrophe",
       icon="minus", title="Bajar nivel de retardador"),
    _a("retarderauto", "Retarder auto", "brakes", None, icon="retarder",
       title="Retardador automático"),

    # ── Ventanas y parasoles ─────────────────────────────────────────────
    _a("lwinopen", "Vent. izq. abre", "windows", None, hold=True,
       icon="window", kind="hold", title="Abrir ventana izquierda (mantener)"),
    _a("lwinclose", "Vent. izq. cierra", "windows", None, hold=True,
       icon="window", kind="hold", title="Cerrar ventana izquierda (mantener)"),
    _a("rwinopen", "Vent. der. abre", "windows", None, hold=True,
       icon="window", kind="hold", title="Abrir ventana derecha (mantener)"),
    _a("rwinclose", "Vent. der. cierra", "windows", None, hold=True,
       icon="window", kind="hold", title="Cerrar ventana derecha (mantener)"),
    _a("winlshadeup", "Parasol izq. sube", "windows", None, hold=True,
       icon="shade", kind="hold", title="Subir parasol izquierdo (mantener)"),
    _a("winlshadedwn", "Parasol izq. baja", "windows", None, hold=True,
       icon="shade", kind="hold", title="Bajar parasol izquierdo (mantener)"),
    _a("winrshadeup", "Parasol der. sube", "windows", None, hold=True,
       icon="shade", kind="hold", title="Subir parasol derecho (mantener)"),
    _a("winrshadedwn", "Parasol der. baja", "windows", None, hold=True,
       icon="shade", kind="hold", title="Bajar parasol derecho (mantener)"),

    # ── Limpiaparabrisas ─────────────────────────────────────────────────
    _a("wipers", "Limpias", "wipers", "truck_b.wipers", "p",
       icon="wipers", kind="rocker", title="Ciclo de limpiaparabrisas"),
    _a("wipers0", "Limp. 0", "wipers", None, icon="wipers",
       title="Limpiaparabrisas apagado"),
    _a("wipers1", "Limp. 1", "wipers", None, icon="wipers",
       title="Limpiaparabrisas velocidad 1"),
    _a("wipers2", "Limp. 2", "wipers", None, icon="wipers",
       title="Limpiaparabrisas velocidad 2"),
    _a("wipers3", "Limp. 3", "wipers", None, icon="wipers",
       title="Limpiaparabrisas velocidad 3"),
    _a("wipers4", "Limp. 4", "wipers", None, icon="wipers",
       title="Limpiaparabrisas velocidad 4"),
    _a("wipersback", "Limp. atrás", "wipers", None, icon="wipers",
       title="Limpiar el parabrisas una vez"),

    # ── Motor, cambio y diferencial ──────────────────────────────────────
    _a("engine", "Motor", "engine", "truck_b.engineEnabled", "e",
       icon="power", kind="start", title="Encender / apagar motor"),
    _a("ignitionon", "Encendido", "engine", None, icon="key",
       title="Encendido (eléctrico)"),
    _a("ignitionoff", "Apagado", "engine", None, icon="key",
       title="Apagado (eléctrico)"),
    _a("ignitionstrt", "Arrancar", "engine", None, icon="key", kind="start",
       title="Arrancar motor"),
    _a("gearup", "Subir", "engine", None, "lshift", icon="uarrow",
       title="Subir marcha"),
    _a("geardown", "Bajar", "engine", None, "lctrl", icon="darrow",
       title="Bajar marcha"),
    _a("gear0", "Neutral", "engine", "gear_neutral", icon="gear",
       title="Punto muerto"),
    _a("gearreverse", "Reversa", "engine", "gear_reverse", icon="reverse",
       title="Marcha atrás"),
    _a("geardrive", "Drive", "engine", "gear_drive", icon="gear",
       title="Marcha de avance"),
    _a("diflock", "Diferencial", "engine", "truck_b.differentialLock", "v",
       icon="diff", kind="rocker", c="amber", title="Bloqueo del diferencial"),

    # ── Ejes y suspensión ────────────────────────────────────────────────
    _a("liftaxle", "Levantar eje", "axles", "truck_b.liftAxleIndicator", "u",
       icon="lift", kind="rocker", c="amber", title="Levantar eje del camión"),
    _a("liftaxlet", "Eje remolque", "axles", "truck_b.trailerLiftAxleIndicator",
       icon="trailer", kind="rocker", c="amber", title="Levantar eje del remolque"),
    _a("frontsuspup", "Susp. del. sube", "axles", None, hold=True,
       icon="susp", kind="hold", title="Subir suspensión delantera (mantener)"),
    _a("frontsuspdwn", "Susp. del. baja", "axles", None, hold=True,
       icon="susp", kind="hold", title="Bajar suspensión delantera (mantener)"),
    _a("rearsuspup", "Susp. tras. sube", "axles", None, hold=True,
       icon="susp", kind="hold", title="Subir suspensión trasera (mantener)"),
    _a("rearsuspdwn", "Susp. tras. baja", "axles", None, hold=True,
       icon="susp", kind="hold", title="Bajar suspensión trasera (mantener)"),
    _a("trlrsuspup", "Susp. rem. sube", "axles", None, hold=True,
       icon="susp", kind="hold", title="Subir suspensión del remolque (mantener)"),
    _a("trlrsuspdwn", "Susp. rem. baja", "axles", None, hold=True,
       icon="susp", kind="hold", title="Bajar suspensión del remolque (mantener)"),
    _a("suspreset", "Susp. normal", "axles", None, icon="susp",
       title="Volver a la suspensión normal"),
    _a("slideaxlefwd", "Eje adelante", "axles", None, hold=True,
       icon="uarrow", kind="hold", title="Desplazar eje hacia adelante (mantener)"),
    _a("slideaxlebwd", "Eje atrás", "axles", None, hold=True,
       icon="darrow", kind="hold", title="Desplazar eje hacia atrás (mantener)"),
    _a("slideaxleman", "Eje manual", "axles", None, icon="lift",
       title="Modo manual de desplazamiento de eje"),

    # ── Control de crucero ───────────────────────────────────────────────
    _a("cruiectrl", "Crucero", "cruise", "truck_b.cruiseControl", "c",
       icon="cruise", kind="rocker", title="Activar / desactivar control de crucero"),
    _a("cruiectrlinc", "Crucero +", "cruise", None, icon="plus",
       title="Subir velocidad de crucero"),
    _a("cruiectrldec", "Crucero −", "cruise", None, icon="minus",
       title="Bajar velocidad de crucero"),
    _a("cruiectrlres", "Reanudar", "cruise", None, icon="cruise",
       title="Reanudar velocidad de crucero"),

    # ── Remolque y bocinas ───────────────────────────────────────────────
    _a("attach", "Acoplar", "trailer", None, "t", icon="attach",
       kind="wide", title="Acoplar / desacoplar remolque"),
    _a("horn", "Claxon", "trailer", None, "h", hold=True,
       icon="horn", kind="horn", title="Claxon (mantener)"),
    _a("airhorn", "Aire", "trailer", None, "n", hold=True,
       icon="airhorn", kind="horn", title="Bocina de aire (mantener)"),
    _a("lighthorn", "Luces+claxon", "trailer", None, "j", hold=True,
       icon="lighthorn", kind="horn", title="Destello y claxon (mantener)"),

    # ── Juego ────────────────────────────────────────────────────────────
    _a("quickpark", "Aparcar", "game", None, "q", icon="park",
       title="Aparcamiento rápido"),
    _a("showmirrors", "Espejos", "game", None, "f2", icon="mirror",
       title="Mostrar / ocultar espejos"),
    _a("showhud", "HUD", "game", None, "f3", icon="hud",
       title="Mostrar / ocultar HUD"),
    _a("navmap", "Mapa", "game", None, "m", icon="map",
       title="Abrir el mapa"),
    _a("radio", "Radio", "game", None, "r", icon="radio",
       title="Abrir la radio"),
    _a("pause", "Pausa", "game", "paused", "pause", icon="pause",
       title="Pausa"),
    _a("screenshot", "Captura", "game", None, "f10", icon="camera",
       title="Hacer una captura"),
    _a("photo_mode", "Modo foto", "game", None, "equal", icon="camera",
       title="Modo fotografía"),
]

BY_ID = {a["id"]: a for a in ACTIONS}
GROUP_BY_ID = {g["id"]: g for g in GROUPS}

# ── teclas para el botón «Asignar teclas» ───────────────────────────────
# Sólo se usan teclas que el perfil todavía no tenga ocupadas. F13–F20 no
# existen en la mayoría de teclados y son perfectas para mandos externos.
BIND_KEYS = (
    ["f13", "f14", "f15", "f16", "f17", "f18", "f19", "f20",
     "minus", "comma", "period", "slash", "backslash"]
    + [f"key{i}" for i in range(10)]
)

# Mandos que el relay resuelve con telemetría y no con una tecla propia.
SEMANTIC_ACTIONS = {"lightoff", "lightpark", "lighton", "blinkoff"}

# Orden de importancia: primero lo que no se puede hacer con otro mando.
BIND_ORDER = [
    # ventanas y parasoles
    "lwinopen", "lwinclose", "rwinopen", "rwinclose",
    "winlshadeup", "winlshadedwn", "winrshadeup", "winrshadedwn",
    # frenos que necesitan pulsación mantenida
    "trailerbrake", "handbrake",
    "engbrakeup", "engbrakedwn", "engbrakeauto", "retarderauto",
    "cruiectrlinc", "cruiectrldec", "cruiectrlres", "cabinlight",
    # suspensión del camión
    "frontsuspup", "frontsuspdwn", "rearsuspup", "rearsuspdwn", "suspreset",
    # remolque, ejes y motor
    "liftaxlet", "trlrsuspup", "trlrsuspdwn",
    "slideaxlefwd", "slideaxlebwd", "slideaxleman",
    "ignitionon", "ignitionoff", "ignitionstrt",
    "gear0", "gearreverse", "geardrive",
    # velocidades del limpiaparabrisas
    "wipers0", "wipers1", "wipers2", "wipers3", "wipers4", "wipersback",
]


def actions_in_group(group_id: str) -> list[dict]:
    return [a for a in ACTIONS if a["group"] == group_id]


def key_action(action_id: str) -> str:
    """Acción cuya tecla sirve para esta (las luces usan el ciclo de ``light``)."""
    return BY_ID.get(action_id, {}).get("key_action") or action_id
