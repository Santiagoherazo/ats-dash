#!/usr/bin/env python3
"""Panel local para ATS: lee telemetría y envía las teclas configuradas en el juego."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import sys
import time
from pathlib import Path
from typing import Dict

import actions_catalog as catalog
import platform_compat as pc

SHM_PATH = pc.SHM_PATH
SHM_SIZE = pc.SHM_SIZE
CONTROLS_PATH = pc.default_controls_path()

# Offsets calculados con offsetof() sobre scs-telemetry-common.hpp del plugin.
BOOL_OFFSETS = {
    "electric": 1575,
    "engine": 1576,
    "wipers": 1577,
    "left_active": 1578,
    "right_active": 1579,
    "left_on": 1580,
    "right_on": 1581,
    "parking_lights": 1582,
    "low_beam": 1583,
    "high_beam": 1584,
    "beacon": 1585,
    "brake": 1586,
    "reverse": 1587,
    "hazard": 1588,
    "park_brake": 1566,
}
OFF_SDK_ACTIVE = 0
OFF_TIME = 8
OFF_SPEED = 948
OFF_RPM = 952

# Compatibilidad con el resto del relay: id → (etiqueta, campo de estado).
ACTIONS = {a["id"]: (a["label"], a["state"]) for a in catalog.ACTIONS}

# Sólo se usan como respaldo si el perfil no tiene archivo de controles.
DEFAULT_KEYS = {
    a["id"]: a["default_key"] for a in catalog.ACTIONS if a["default_key"]
}

# Los mandos de pulsación mantenida (ventanas, suspensión, claxon) necesitan
# que la tecla quede abajo un instante; un toque rápido no llega al juego.
HOLD_ACTIONS = {a["id"] for a in catalog.ACTIONS if a["hold"]}
HOLD_SECONDS = 0.35

# Las direccionales se apagan con su propia tecla; para el resto de mandos no
# tocamos esos bindings nunca.
BLINKER_ACTIONS = {"lblinker", "rblinker", "flasher4way"}

# El panel tkinter lee el struct compacto; la app web lee telemetría completa.
GUI_STATE = {
    "light": "parking_lights", "hblight": "high_beam",
    "lblinker": "left_active", "rblinker": "right_active",
    "flasher4way": "hazard", "beacon": "beacon", "wipers": "wipers",
    "parkingbrake": "park_brake", "engine": "engine",
}

MIX_RE = re.compile(r'^\s*config_lines\[(\d+)\]:\s*"mix\s+(\w+)\s+`(.*)`"\s*$')
NEGATED_RE = re.compile(r"\(\s*!\s*(?:keyboard\.[A-Za-z0-9]+\?0|any_\w+)\s*\)")


def xkey(name: str) -> str:
    return pc.normalize_key(name)


def _binding_keys(expr: str) -> list[str]:
    """Teclas de una expresión ``mix``; ignora alternativas negadas.

    ``keyboard.lctrl?0 & keyboard.f13?0`` → ``["lctrl", "f13"]``.
    ``semantical.lwinopen?0`` → ``[]``.
    """
    clean = NEGATED_RE.sub("", expr)
    for alt in clean.split("|"):
        keys = re.findall(r"keyboard\.([A-Za-z0-9]+)\?0", alt)
        if keys:
            return keys
    return []


def parse_controls(path: Path | None = None) -> Dict[str, str]:
    """Lee los bindings reales de controls_*.sii; devuelve acción → tecla(s).

    Las combinaciones se devuelven unidas con ``+`` (``lctrl+f13``). Si una
    acción no tiene tecla en el perfil, no aparece en el resultado: la app la
    muestra como «sin tecla» en vez de inventar una.
    """
    path = Path(path) if path else pc.default_controls_path()
    if not path.exists():
        return {key: pc.normalize_key(value) for key, value in DEFAULT_KEYS.items()}
    found: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = MIX_RE.match(line)
        if not match or match.group(2) not in ACTIONS:
            continue
        keys = _binding_keys(match.group(3))
        if keys:
            found[match.group(2)] = "+".join(pc.normalize_key(key) for key in keys)
    return found


def _bind_plan(path: Path | None = None) -> dict:
    """Calcula qué teclas se asignarían, sin escribir nada todavía."""
    path = Path(path) if path else pc.default_controls_path()
    if not path.exists():
        return {"ok": False, "error": f"no encontré {path.name}"}
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    by_action: dict[str, tuple[int, str]] = {}
    for index, line in enumerate(lines):
        match = MIX_RE.match(line.rstrip("\r\n"))
        if match and match.group(2) in ACTIONS:
            by_action[match.group(2)] = (index, match.group(3))
    used = set(re.findall(r"keyboard\.([A-Za-z0-9]+)\?0", text))
    free = [key for key in catalog.BIND_KEYS if key not in used]
    pending: list[str] = []
    already: list[str] = []
    missing: list[str] = []
    for action in catalog.BIND_ORDER:
        entry = by_action.get(action)
        if entry is None:
            missing.append(action)
        elif _binding_keys(entry[1]):
            already.append(action)
        else:
            pending.append(action)
    plain = pending[:len(free)]
    combo = pending[len(free):len(free) * 2]
    rest = pending[len(free) * 2:]
    assigned = []
    for action, key in zip(plain, free):
        # Sin modificadores: cualquier combinación con Alt queda excluida para
        # que el toque simple no dispare también la versión con Alt derecho.
        assigned.append((action, key,
                         f"(keyboard.{key}?0 & (! any_alt))", False))
    for action, key in zip(combo, free):
        assigned.append((action, key,
                         f"(keyboard.ralt?0 & keyboard.{key}?0)", True))
    return {
        "ok": True, "path": path, "lines": lines, "by_action": by_action,
        "free": free, "pending": pending, "already": already,
        "missing": missing, "assigned": assigned, "unbound": rest,
    }


def binding_plan(path: Path | None = None) -> dict:
    """Resumen legible para el diálogo «Asignar teclas» de la app."""
    plan = _bind_plan(path)
    if not plan["ok"]:
        return plan
    return {
        "ok": True,
        "path": str(plan["path"]),
        "pending": plan["pending"],
        "already": plan["already"],
        "missing": plan["missing"],
        "assigned": [{"id": a, "key": k, "combo": combo}
                     for a, k, _expr, combo in plan["assigned"]],
        "unbound": plan["unbound"],
        "free_keys": plan["free"],
        "ats_running": pc.ats_running(),
    }


def bind_missing_actions(path: Path | None = None) -> dict:
    """Escribe en ``controls_*.sii`` las teclas que falten, con respaldo.

    No toca ninguna acción que ya tenga tecla. Usa primero F13–F20 y teclas
    que el perfil no ocupe; si hacen falta más, las combina con Alt derecho.
    El archivo se reescribe en el sitio sólo después de copiar el original.
    """
    plan = _bind_plan(path)
    if not plan["ok"]:
        return plan
    path, lines, by_action = plan["path"], plan["lines"], plan["by_action"]
    assigned = plan["assigned"]
    if not assigned:
        return {"ok": True, "changed": 0, "assigned": [],
                "already": plan["already"], "unbound": plan["unbound"],
                "backup": None, "path": str(path)}

    for action, key, binding, _combo in assigned:
        index, expr = by_action[action]
        new_expr = binding + (f" | {expr}" if expr else "")
        old_line = lines[index]
        body = re.sub(r"(`).*(`\"\s*)$",
                      lambda m: m.group(1) + new_expr + m.group(2),
                      old_line.rstrip("\r\n"))
        if body == old_line.rstrip("\r\n"):
            continue
        ending = old_line[len(old_line.rstrip("\r\n")):]
        lines[index] = body + ending

    new_text = "".join(lines)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    counter = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.bak-{stamp}-{counter}")
        counter += 1
    shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_text, encoding="utf-8", newline="")
    os.replace(tmp, path)

    keys_now = parse_controls(path)
    not_bound = [a for a, _, _, _ in assigned
                 if not keys_now.get(catalog.key_action(a))]
    if not_bound:
        shutil.copy2(backup, path)
        return {"ok": False, "error": "la verificación falló; restauré el original",
                "missing": not_bound}
    return {
        "ok": True,
        "changed": len(assigned),
        "assigned": [{"id": a, "key": k, "combo": combo}
                     for a, k, _expr, combo in assigned],
        "already": plan["already"],
        "unbound": plan["unbound"],
        "backup": str(backup),
        "path": str(path),
    }


def binding_rows(path: Path | None = None) -> list[dict]:
    """Estado de binding de todo el catálogo, para /api/actions y la app."""
    keys = parse_controls(path)
    rows = []
    for action in catalog.ACTIONS:
        action_id = action["id"]
        semantic = action_id in catalog.SEMANTIC_ACTIONS
        key = keys.get(catalog.key_action(action_id), "")
        ready = bool(key) or semantic
        rows.append({
            "id": action_id,
            "label": action["label"],
            "title": action["title"],
            "group": action["group"],
            "icon": action["icon"],
            "kind": action["kind"],
            "color": action["color"],
            "hold": action["hold"],
            "state": action["state"],
            "key": key,
            "bound": ready,
            "ready": ready,
            "direct": not semantic,
        })
    return rows


class Telemetry:
    """Lectura compacta del struct, con backend Linux/Windows."""

    def __init__(self) -> None:
        self._reader = pc.SharedTelemetry()

    def close(self) -> None:
        self._reader.close()

    def read(self) -> dict:
        def reader(data) -> dict:
            state = {"active": bool(data[OFF_SDK_ACTIVE])}
            state["time"] = int.from_bytes(data[OFF_TIME:OFF_TIME + 8], "little")
            state["speed"] = round(
                struct.unpack_from("<f", data, OFF_SPEED)[0] * 3.6, 1
            )
            state["rpm"] = round(struct.unpack_from("<f", data, OFF_RPM)[0])
            for name, offset in BOOL_OFFSETS.items():
                state[name] = bool(data[offset])
            return state

        state = self._reader.read(reader)
        if "error" in state:
            return {"active": False, "error": state["error"]}
        return state


def focus_ats() -> bool:
    return pc.focus_ats()


def send_key(key: str) -> bool:
    return pc.send_key(key)


def press(action: str, keys: Dict[str, str]) -> bool:
    """Pulsa la tecla (o combinación) de una acción.

    Las acciones de ``HOLD_ACTIONS`` dejan la tecla abajo ``HOLD_SECONDS``
    para que ATS mueva la ventana, la suspensión o haga sonar el claxon.
    """
    key = keys.get(action)
    if not key:
        return False
    # Si ATS no está delante, la tecla caería en otra ventana (terminal,
    # navegador…). Mejor no enviar nada que escribir en el sitio equivocado.
    if not focus_ats():
        return False
    parts = [part for part in key.split("+") if part]
    seconds = HOLD_SECONDS if action in HOLD_ACTIONS else 0.05
    return pc.send_combo(parts, seconds)


def build_gui(keys: Dict[str, str]) -> None:
    import tkinter as tk
    from tkinter import ttk

    telemetry = Telemetry()
    root = tk.Tk()
    root.title("ATS Control Center")
    root.geometry("640x520")
    root.minsize(560, 460)

    header = ttk.Frame(root, padding=(12, 10))
    header.pack(fill="x")
    tk.Label(header, text="ATS Control Center", font=("DejaVu Sans", 16, "bold")).pack(anchor="w")
    status_var = tk.StringVar(value="Telemetría: esperando ATS...")
    status_label = tk.Label(header, textvariable=status_var, fg="#c05050", anchor="w")
    status_label.pack(fill="x", pady=(4, 0))

    grid = ttk.Frame(root, padding=(12, 4))
    grid.pack(fill="both", expand=True)
    buttons = []
    state_labels = {}
    order = [
        "light", "hblight", "lblinker", "rblinker", "flasher4way", "beacon",
        "wipers", "parkingbrake", "engine", "attach", "horn", "airhorn", "lighthorn",
    ]
    for index, action in enumerate(order):
        label = catalog.BY_ID[action]["label"]
        state_key = GUI_STATE.get(action)
        row, col = divmod(index, 2)
        cell = ttk.Frame(grid, padding=6)
        cell.grid(row=row, column=col, sticky="nsew", padx=4, pady=4)
        grid.rowconfigure(row, weight=1)
        grid.columnconfigure(col, weight=1)
        key_text = keys.get(action, "?")
        btn = tk.Button(
            cell,
            text=f"{label}\n[{key_text}]",
            height=2,
            command=lambda a=action: handle_press(a),
        )
        btn.pack(fill="both", expand=True)
        buttons.append((action, btn))
        if state_key:
            lbl = tk.Label(cell, text="—", fg="#666666")
            lbl.pack(fill="x")
            state_labels[state_key] = lbl

    footer = ttk.Frame(root, padding=(12, 8))
    footer.pack(fill="x")
    msg_var = tk.StringVar(value="")
    tk.Label(footer, textvariable=msg_var, anchor="w").pack(fill="x")
    tk.Label(
        footer,
        text="Los botones envían las teclas que ATS tiene configuradas. "
             "El juego debe estar enfocado.",
        foreground="#777777",
        anchor="w",
        wraplength=600,
    ).pack(fill="x")

    def handle_press(action: str) -> None:
        ok = press(action, keys)
        msg_var.set(("Enviado " if ok else "No se pudo enviar ") + ACTIONS[action][0])

    def poll() -> None:
        state = telemetry.read()
        if state.get("active"):
            status_var.set(
                f"Telemetría activa · {state['speed']} km/h · {state['rpm']} rpm"
            )
            status_label.configure(fg="#2e8b57")
        else:
            status_var.set("Telemetría inactiva: inicia ATS con el plugin instalado")
            status_label.configure(fg="#c05050")
        for state_key, lbl in state_labels.items():
            on = bool(state.get(state_key))
            lbl.configure(text="ON" if on else "OFF", fg="#2e8b57" if on else "#666666")
        for action, btn in buttons:
            state_key = ACTIONS[action][1]
            if state_key and state.get(state_key):
                btn.configure(activebackground="#b7e4c7")
        root.after(250, poll)

    def on_close() -> None:
        telemetry.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    poll()
    root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="gui",
                        choices=["gui", "status", "press", "bindings"])
    parser.add_argument("action", nargs="?", help="acción para 'press'")
    args = parser.parse_args()
    keys = parse_controls()

    if args.command == "bindings":
        for action in ACTIONS:
            print(f"{action:14s} {keys.get(action, '-')}")
        return 0
    if args.command == "press":
        if not args.action or args.action not in ACTIONS:
            print("Acción no válida. Opciones: " + ", ".join(ACTIONS), file=sys.stderr)
            return 2
        ok = press(args.action, keys)
        print("OK" if ok else "FALLO")
        return 0 if ok else 1
    if args.command == "status":
        state = Telemetry().read()
        for key, value in state.items():
            print(f"{key}: {value}")
        return 0 if state.get("active") else 1
    build_gui(keys)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
