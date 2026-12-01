#!/usr/bin/env python3
"""Panel local para ATS: lee telemetría y envía las teclas configuradas en el juego."""

from __future__ import annotations

import argparse
import re
import struct
import sys
import time
from pathlib import Path
from typing import Dict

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

ACTIONS = {
    "light": ("Luces", "parking_lights"),
    "hblight": ("Alta", "high_beam"),
    "lblinker": ("Direccional izq.", "left_active"),
    "rblinker": ("Direccional der.", "right_active"),
    "flasher4way": ("Emergencia", "hazard"),
    "beacon": ("Baliza", "beacon"),
    "wipers": ("Limpiaparabrisas", "wipers"),
    "parkingbrake": ("Freno de mano", "park_brake"),
    "engine": ("Motor", "engine"),
    "attach": ("Acoplar remolque", None),
    "horn": ("Claxon", None),
    "airhorn": ("Aire", None),
    "lighthorn": ("Luces+claxon", None),
}

DEFAULT_KEYS = {
    "light": "l",
    "hblight": "k",
    "lblinker": "lbracket",
    "rblinker": "rbracket",
    "flasher4way": "f",
    "beacon": "o",
    "wipers": "p",
    "parkingbrake": "space",
    "engine": "e",
    "attach": "t",
    "horn": "h",
    "airhorn": "n",
    "lighthorn": "j",
}

# El claxon necesita la tecla mantenida un instante; untap rápido no se oye.
HOLD_ACTIONS = {"horn", "airhorn", "lighthorn"}
HOLD_SECONDS = 0.35

def xkey(name: str) -> str:
    return pc.normalize_key(name)


def parse_controls(path: Path | None = None) -> Dict[str, str]:
    """Lee los bindings reales de controls_*.sii; devuelve acción → tecla."""
    path = Path(path) if path else pc.default_controls_path()
    found: Dict[str, str] = {}
    if not path.exists():
        return {key: pc.normalize_key(value) for key, value in DEFAULT_KEYS.items()}
    pattern = re.compile(r'config_lines\[\d+\]:\s*"mix\s+(\w+)\s+`(.*)`"')
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line.strip())
        if not match or match.group(1) not in ACTIONS:
            continue
        expr = match.group(2)
        keys = re.findall(r"keyboard\.([A-Za-z0-9]+)\?0", expr)
        if keys:
            found[match.group(1)] = pc.normalize_key(keys[0])
    result = {key: pc.normalize_key(value) for key, value in DEFAULT_KEYS.items()}
    result.update(found)
    return result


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
    key = keys.get(action)
    if not key:
        return False
    focus_ats()
    if action not in HOLD_ACTIONS:
        return pc.send_key(key)
    # Claxon: mantener la tecla el tiempo suficiente para que ATS lo suene.
    ok = pc.key_down(key)
    time.sleep(HOLD_SECONDS)
    pc.key_up(key)
    return ok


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
        label, state_key = ACTIONS[action]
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
