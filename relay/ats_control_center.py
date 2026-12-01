#!/usr/bin/env python3
"""Panel local para ATS: lee telemetría y envía las teclas configuradas en el juego."""

from __future__ import annotations

import argparse
import mmap
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Optional

SHM_PATH = "/dev/shm/SCSTelemetry"
SHM_SIZE = 21600
CONTROLS_PATH = Path(
    os.environ.get(
        "ATS_CONTROLS",
        "/home/santiago/.local/share/American Truck Simulator/"
        "steam_profiles/53616E74696865/controls_linux.sii",
    )
)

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
    "lblinker": "bracketleft",
    "rblinker": "bracketright",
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

KEYMAP = {
    "lbracket": "bracketleft",
    "rbracket": "bracketright",
    "lshift": "shift",
    "rshift": "shift",
    "lctrl": "ctrl",
    "rctrl": "ctrl",
    "lalt": "alt",
    "ralt": "alt",
    "larrow": "Left",
    "rarrow": "Right",
    "uarrow": "Up",
    "darrow": "Down",
    "space": "space",
    "semicolon": "semicolon",
    "apostrophe": "apostrophe",
    "comma": "comma",
    "period": "period",
    "slash": "slash",
    "backslash": "backslash",
    "minus": "minus",
    "equal": "equal",
    "grave": "grave",
    "enter": "Return",
    "escape": "Escape",
    "tab": "Tab",
}


def xkey(name: str) -> str:
    name = (name or "").strip().lower()
    return KEYMAP.get(name, name)


def parse_controls(path: Path = CONTROLS_PATH) -> Dict[str, str]:
    """Lee los bindings reales de controls_linux.sii; devuelve action -> keysym."""
    found: Dict[str, str] = {}
    if not path.exists():
        return dict(DEFAULT_KEYS)
    pattern = re.compile(r'config_lines\[\d+\]:\s*"mix\s+(\w+)\s+`(.*)`"')
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = pattern.match(line.strip())
        if not match or match.group(1) not in ACTIONS:
            continue
        expr = match.group(2)
        keys = re.findall(r"keyboard\.([A-Za-z0-9]+)\?0", expr)
        if keys:
            found[match.group(1)] = xkey(keys[0])
    result = dict(DEFAULT_KEYS)
    result.update(found)
    return result


class Telemetry:
    def __init__(self) -> None:
        self._mmap: Optional[mmap.mmap] = None
        self._fd: Optional[int] = None
        self._identity = None

    def close(self) -> None:
        if self._mmap:
            self._mmap.close()
        if self._fd is not None:
            os.close(self._fd)
        self._mmap = self._fd = self._identity = None

    def _open_if_needed(self) -> bool:
        try:
            st = os.stat(SHM_PATH)
        except OSError:
            self.close()
            return False
        identity = (st.st_dev, st.st_ino)
        if self._mmap is not None and self._identity == identity:
            return True
        self.close()
        try:
            fd = os.open(SHM_PATH, os.O_RDONLY)
            data = mmap.mmap(fd, SHM_SIZE, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            return False
        self._fd, self._mmap, self._identity = fd, data, identity
        return True

    def read(self) -> dict:
        state = {"active": False}
        if not self._open_if_needed() or self._mmap is None:
            return state
        data = self._mmap
        active = bool(data[OFF_SDK_ACTIVE])
        state["active"] = active
        state["time"] = int.from_bytes(data[OFF_TIME:OFF_TIME + 8], "little")
        state["speed"] = round(
            struct.unpack_from("<f", data, OFF_SPEED)[0] * 3.6, 1
        )
        state["rpm"] = round(struct.unpack_from("<f", data, OFF_RPM)[0])
        for name, offset in BOOL_OFFSETS.items():
            state[name] = bool(data[offset])
        return state


def focus_ats() -> bool:
    """Intenta enfocar la ventana de ATS con xdotool; devuelve si lo logró."""
    try:
        ids = subprocess.check_output(
            ["xdotool", "search", "--onlyvisible", "--name", "American Truck Simulator"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).split()
        if not ids:
            ids = subprocess.check_output(
                ["xdotool", "search", "--onlyvisible", "--class", "amtrucks"],
                stderr=subprocess.DEVNULL,
                text=True,
            ).split()
        if not ids:
            return False
        subprocess.run(["xdotool", "windowactivate", "--sync", ids[0]],
                       stderr=subprocess.DEVNULL, check=False)
        subprocess.run(["xdotool", "windowfocus", "--sync", ids[0]],
                       stderr=subprocess.DEVNULL, check=False)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def send_key(keysym: str) -> bool:
    try:
        subprocess.run(
            ["xdotool", "key", "--clearmodifiers", keysym],
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def press(action: str, keys: Dict[str, str]) -> bool:
    keysym = keys.get(action)
    if not keysym:
        return False
    focus_ats()
    if action not in HOLD_ACTIONS:
        return send_key(keysym)
    # Claxon: mantener la tecla el tiempo suficiente para que ATS lo suene.
    try:
        subprocess.run(["xdotool", "keydown", "--clearmodifiers", keysym],
                       stderr=subprocess.DEVNULL, check=True)
        time.sleep(HOLD_SECONDS)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False
    finally:
        subprocess.run(["xdotool", "keyup", "--clearmodifiers", keysym],
                       stderr=subprocess.DEVNULL, check=False)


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
        text="Los botones envían las teclas que ATS tiene en controls_linux.sii. "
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
