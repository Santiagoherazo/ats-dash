#!/usr/bin/env python3
"""Compatibilidad Linux/Windows para el relay de ATS.

- Memoria compartida: /dev/shm/SCSTelemetry en Linux y el mapping con nombre
  ``Local\\SCSTelemetry`` que crea el plugin scs-telemetry en Windows.
- Teclado: xdotool en Linux y SendInput (scan codes) en Windows.
- Rutas: perfiles y mods de ATS según el sistema.
- Plugin: detecta la instalación de Steam y copia scs-telemetry.dll.

Todo lo específico de Windows se importa sólo cuando corre en Windows, así el
relay sigue funcionando en Linux sin dependencias extra.
"""
from __future__ import annotations

import ctypes
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

IS_WINDOWS = sys.platform.startswith("win")

SHM_SIZE = 32768
SHM_PATH = "/dev/shm/SCSTelemetry"
MMF_NAME = r"Local\SCSTelemetry"

# ───────────────────────── memoria compartida ─────────────────────────


def memory_source() -> str:
    """Nombre legible de la fuente de telemetría para logs y /api/schema."""
    return MMF_NAME if IS_WINDOWS else SHM_PATH


def resource_path(name: str) -> Path:
    """Ruta de un recurso empaquetado con PyInstaller o junto al código."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


class SharedTelemetry:
    """Lector del struct de telemetría con reconexión automática.

    En Windows el plugin crea el mapping al arrancar ATS. Si todavía no existe,
    ``mmap`` lo crea vacío; el plugin lo reutiliza cuando arranca. En Linux se
    reabre si el archivo cambia de inodo (el plugin lo recrea al reiniciar ATS).
    """

    def __init__(self) -> None:
        self._data: Optional[mmap.mmap] = None
        self._fd: Optional[int] = None
        self._identity = None
        self._lock = threading.Lock()

    def close(self) -> None:
        if self._data is not None:
            try:
                self._data.close()
            except (BufferError, ValueError):
                pass
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
        self._data = self._fd = self._identity = None

    def _open_linux(self) -> bool:
        try:
            st = os.stat(SHM_PATH)
        except OSError:
            self.close()
            return False
        identity = (st.st_dev, st.st_ino)
        if self._data is not None and self._identity == identity:
            return True
        self.close()
        try:
            fd = os.open(SHM_PATH, os.O_RDONLY)
            data = mmap.mmap(fd, SHM_SIZE, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            return False
        self._fd, self._data, self._identity = fd, data, identity
        return True

    def _open_windows(self) -> bool:
        if self._data is not None:
            return True
        try:
            # CreateFileMapping reutiliza el mapping si el plugin ya lo creó.
            self._data = mmap.mmap(-1, SHM_SIZE, tagname=MMF_NAME)
        except (OSError, ValueError):
            self._data = None
            return False
        return True

    def _open_if_needed(self) -> bool:
        if IS_WINDOWS:
            return self._open_windows()
        return self._open_linux()

    def read(self, reader):
        """Ejecuta ``reader(mmap)`` con el mapping abierto.

        Devuelve ``{"error": ...}`` si la telemetría no está disponible. El
        lock evita cerrar el mapping mientras otro hilo lo está leyendo.
        """
        with self._lock:
            if not self._open_if_needed() or self._data is None:
                return {"error": f"telemetría no disponible ({memory_source()})"}
            try:
                return reader(self._data)
            except (BufferError, ValueError, IndexError, struct.error) as exc:
                self.close()
                return {"error": f"no se pudo leer la telemetría: {exc}"}


# Instancia compartida por telemetry_export.
READER = SharedTelemetry()


# ───────────────────────── teclado ─────────────────────────

# Nombres de teclas de SCS → keysym de X11 (Linux).
LINUX_KEYS = {
    "lbracket": "bracketleft",
    "rbracket": "bracketright",
    "lshift": "Shift_L",
    "rshift": "Shift_R",
    "lctrl": "Control_L",
    "rctrl": "Control_R",
    "lalt": "Alt_L",
    "ralt": "Alt_R",
    "lcmd": "super",
    "rcmd": "super",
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
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "caps": "Caps_Lock",
    "backspace": "BackSpace",
    "del": "Delete",
    "ins": "Insert",
    "home": "Home",
    "end": "End",
    "pgup": "Prior",
    "pgdn": "Next",
    "pause": "Pause",
    "numlock": "Num_Lock",
    "numenter": "KP_Enter",
    "numplus": "KP_Add",
    "numminus": "KP_Subtract",
    "nummultiply": "KP_Multiply",
    "numslash": "KP_Divide",
    "numperiod": "KP_Decimal",
}
for _i in range(10):
    LINUX_KEYS[f"num{_i}"] = f"KP_{_i}"
    LINUX_KEYS[f"key{_i}"] = str(_i)
# X11 distingue mayúsculas en los nombres de keysym: «f13» no existe, «F13» sí.
for _i in range(1, 25):
    LINUX_KEYS[f"f{_i}"] = f"F{_i}"
X11_KEYSYMS = set(LINUX_KEYS.values())


def normalize_key(name: str) -> str:
    """Nombre de tecla listo para el backend de la plataforma."""
    raw = (name or "").strip()
    if IS_WINDOWS:
        return raw.lower()
    # parse_controls ya devuelve keysyms canónicos (Alt_R, Shift_R…); hay que
    # respetarlos tal cual porque X11 distingue mayúsculas.
    if raw in X11_KEYSYMS:
        return raw
    return LINUX_KEYS.get(raw.lower(), raw.lower())


# Virtual-Key codes de Windows.
WIN_VK = {
    "space": 0x20, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "backspace": 0x08, "caps": 0x14, "capslock": 0x14,
    "pause": 0x13, "numlock": 0x90, "scrolllock": 0x91,
    "del": 0x2E, "delete": 0x2E, "ins": 0x2D, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "printscreen": 0x2C, "prtsc": 0x2C,
    "larrow": 0x25, "uarrow": 0x26, "rarrow": 0x27, "darrow": 0x28,
    "lshift": 0xA0, "rshift": 0xA1, "lctrl": 0xA2, "rctrl": 0xA3,
    "lalt": 0xA4, "ralt": 0xA5, "lcmd": 0x5B, "rcmd": 0x5C,
    "lbracket": 0xDB, "rbracket": 0xDD, "semicolon": 0xBA,
    "apostrophe": 0xDE, "comma": 0xBC, "period": 0xBE,
    "slash": 0xBF, "backslash": 0xDC, "minus": 0xBD, "equal": 0xBB,
    "grave": 0xC0,
    "numenter": 0x0D, "numplus": 0x6B, "numminus": 0x6D,
    "nummultiply": 0x6A, "numslash": 0x6F, "numperiod": 0x6E,
}
for _i in range(1, 25):
    WIN_VK[f"f{_i}"] = 0x6F + _i  # VK_F1 = 0x70 … VK_F24 = 0x87
for _i in range(10):
    WIN_VK[f"num{_i}"] = 0x60 + _i
    WIN_VK[f"key{_i}"] = 0x30 + _i
for _i in range(1, 25):
    WIN_VK[f"f{_i}"] = 0x6F + _i

# Teclas que SendInput debe marcar como extendidas.
WIN_EXTENDED = {
    0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x23, 0x24, 0x21, 0x22,
    0xA3, 0xA5, 0x5B, 0x5C, 0x6F,
}

if IS_WINDOWS:
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _ULONG_PTR = ctypes.c_ulonglong
    _EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG), ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    _user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    _user32.SendInput.restype = wintypes.UINT
    _user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
    _user32.MapVirtualKeyW.restype = wintypes.UINT
    _user32.VkKeyScanW.argtypes = (wintypes.WORD,)
    _user32.VkKeyScanW.restype = ctypes.c_short
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.EnumWindows.argtypes = (_EnumWindowsProc, wintypes.LPARAM)
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = (wintypes.HWND,)
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = (wintypes.HWND,)
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.SetActiveWindow.argtypes = (wintypes.HWND,)
    _user32.SetActiveWindow.restype = wintypes.HWND
    _user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    _user32.AttachThreadInput.restype = wintypes.BOOL
    _shell32.SHGetFolderPathW.argtypes = (
        wintypes.HWND, ctypes.c_int, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
    )
    _shell32.SHGetFolderPathW.restype = ctypes.c_long
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_SCANCODE = 0x0008
    INPUT_KEYBOARD = 1
    SW_RESTORE = 9
    CREATE_NO_WINDOW = 0x08000000

TAP_SECONDS = 0.04


def _vk_for(name: str) -> Optional[int]:
    name = (name or "").strip().lower()
    if name in WIN_VK:
        return WIN_VK[name]
    if len(name) == 1:
        ch = name.upper()
        if "A" <= ch <= "Z" or "0" <= ch <= "9":
            return ord(ch)
        try:
            res = _user32.VkKeyScanW(ord(name[0]))
            if res != -1:
                return res & 0xFF
        except (AttributeError, OSError):
            pass
    return None


def _send_vk(vk: int, up: bool = False) -> bool:
    if not IS_WINDOWS or not vk:
        return False
    scan = _user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if vk in WIN_EXTENDED else 0)
    if up:
        flags |= KEYEVENTF_KEYUP
    inp = _INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = _KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    return _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) == 1


def _send_vk_chord(vk: int, up: bool = False) -> bool:
    """Envía la tecla sólo con wVk, sin scan code.

    Respaldo para juegos que leen el virtual-key en vez del scan code.
    """
    if not IS_WINDOWS or not vk:
        return False
    flags = KEYEVENTF_EXTENDEDKEY if vk in WIN_EXTENDED else 0
    if up:
        flags |= KEYEVENTF_KEYUP
    inp = _INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    return _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) == 1


def _hypr_focus() -> Optional[bool]:
    """Enfoca ATS en Hyprland. ``None`` si no hay Hyprland a mano."""
    if not shutil.which("hyprctl"):
        return None
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        base = Path(env["XDG_RUNTIME_DIR"]) / "hypr"
        try:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = sorted(base.iterdir())[-1].name
        except (OSError, IndexError):
            return None
    try:
        out = subprocess.check_output(["hyprctl", "-j", "clients"], env=env,
                                      stderr=subprocess.DEVNULL, text=True,
                                      timeout=3)
        clients = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    for client in clients:
        title = (client.get("title") or "").casefold()
        cls = (client.get("class") or "").casefold()
        if "american truck simulator" not in title and cls != "amtrucks":
            continue
        address = client.get("address")
        if not address:
            continue
        # Hyprland 0.56 interpreta «hyprctl dispatch» como Lua y falla con la
        # sintaxis de siempre; exec_cmd ejecuta el comando de verdad.
        subprocess.run(
            ["hyprctl", "eval",
             f'hl.exec_cmd("focuswindow address:{address}")'],
            env=env, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, check=False,
        )
        # El cambio de ventana ocurre en el compositor; sin esta pausa la
        # primera tecla se iba a la ventana anterior y el botón «no hacía nada».
        time.sleep(0.12)
        return True
    return False


def focus_ats() -> bool:
    """Enfoca la ventana de ATS. Hyprland/xdotool en Linux; Win32 en Windows."""
    if not IS_WINDOWS:
        hypr = _hypr_focus()
        if hypr is not None:
            return hypr
        try:
            ids = subprocess.check_output(
                ["xdotool", "search", "--onlyvisible", "--name",
                 "American Truck Simulator"],
                stderr=subprocess.DEVNULL, text=True,
            ).split()
            if not ids:
                ids = subprocess.check_output(
                    ["xdotool", "search", "--onlyvisible", "--class", "amtrucks"],
                    stderr=subprocess.DEVNULL, text=True,
                ).split()
            if not ids:
                return False
            subprocess.run(["xdotool", "windowactivate", "--sync", ids[0]],
                           stderr=subprocess.DEVNULL, check=False)
            subprocess.run(["xdotool", "windowfocus", "--sync", ids[0]],
                           stderr=subprocess.DEVNULL, check=False)
            time.sleep(0.08)
            return True
        except (OSError, subprocess.CalledProcessError):
            return False

    found = []

    def callback(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = _user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, title, length + 1)
        cls = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, cls, 256)
        text = title.value.casefold()
        if "american truck simulator" in text or cls.value.casefold() == "amtrucks":
            found.append(hwnd)
            return False
        return True

    try:
        _user32.EnumWindows(_EnumWindowsProc(callback), 0)
    except (OSError, ValueError):
        return False
    if not found:
        return False
    hwnd = found[0]
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
        fg = _user32.GetForegroundWindow()
        fg_tid = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = _kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(_user32.AttachThreadInput(cur_tid, fg_tid, True))
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
        _user32.SetActiveWindow(hwnd)
        if attached:
            _user32.AttachThreadInput(cur_tid, fg_tid, False)
        time.sleep(0.05)
        return _user32.GetForegroundWindow() == hwnd
    except (OSError, ValueError):
        return False


def send_key(key: str) -> bool:
    if not IS_WINDOWS:
        try:
            subprocess.run(["xdotool", "key", "--clearmodifiers", key],
                           stderr=subprocess.DEVNULL, check=True)
            return True
        except (OSError, subprocess.CalledProcessError):
            return False
    vk = _vk_for(key)
    if not vk:
        return False
    # Un toque completo: abajo, pausa corta y arriba. Sin el keyup la tecla
    # queda "pulsada" para Windows y los siguientes toques se ignoran.
    if _send_vk(vk):
        time.sleep(TAP_SECONDS)
        _send_vk(vk, up=True)
        return True
    if _send_vk_chord(vk):
        time.sleep(TAP_SECONDS)
        _send_vk_chord(vk, up=True)
        return True
    return False


def key_down(key: str) -> bool:
    if not IS_WINDOWS:
        try:
            subprocess.run(["xdotool", "keydown", "--clearmodifiers", key],
                           stderr=subprocess.DEVNULL, check=True)
            return True
        except (OSError, subprocess.CalledProcessError):
            return False
    vk = _vk_for(key)
    return bool(vk) and (_send_vk(vk) or _send_vk_chord(vk))


def key_up(key: str) -> bool:
    if not IS_WINDOWS:
        try:
            subprocess.run(["xdotool", "keyup", "--clearmodifiers", key],
                           stderr=subprocess.DEVNULL, check=False)
            return True
        except OSError:
            return False
    vk = _vk_for(key)
    return bool(vk) and (_send_vk(vk, up=True) or _send_vk_chord(vk, up=True))


def send_combo(keys: list[str], seconds: float = 0.05) -> bool:
    """Pulsa una tecla o combinación completa (modificadores incluidos).

    ``seconds`` es lo que queda abajo la tecla: 0.05 s para un toque normal y
    0.35 s para los mandos de pulsación mantenida (ventanas, claxon...).
    """
    names = [normalize_key(key) for key in keys if key]
    if not names:
        return False
    if not IS_WINDOWS:
        try:
            if len(names) == 1 and seconds <= 0.08:
                subprocess.run(
                    ["xdotool", "key", "--clearmodifiers", names[0]],
                    stderr=subprocess.DEVNULL, check=True,
                )
                return True
            subprocess.run(["xdotool", "keydown", *names],
                           stderr=subprocess.DEVNULL, check=True)
            time.sleep(max(0.04, seconds))
            subprocess.run(["xdotool", "keyup", *reversed(names)],
                           stderr=subprocess.DEVNULL, check=False)
            return True
        except (OSError, subprocess.CalledProcessError):
            return False
    vks = [_vk_for(name) for name in names]
    if any(vk is None for vk in vks):
        return False
    pressed: list[int] = []
    ok = True
    for vk in vks:
        if _send_vk(vk) or _send_vk_chord(vk):
            pressed.append(vk)
        else:
            ok = False
            break
    time.sleep(max(0.04, seconds))
    for vk in reversed(pressed):
        if not (_send_vk(vk, up=True) or _send_vk_chord(vk, up=True)):
            ok = False
    return ok


def ats_running() -> bool:
    if not IS_WINDOWS:
        try:
            return subprocess.run(
                ["pgrep", "-x", "amtrucks"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                check=False,
            ).returncode == 0
        except OSError:
            return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq amtrucks.exe", "/NH"],
            capture_output=True, text=True, check=False,
            creationflags=CREATE_NO_WINDOW, timeout=8,
        ).stdout.casefold()
        return "amtrucks.exe" in out
    except (OSError, subprocess.SubprocessError):
        return False


# ───────────────────────── rutas de ATS ─────────────────────────


def _windows_documents() -> Path:
    try:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_PERSONAL = 5 (Documents), incluye redirección a OneDrive.
        if _shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except (AttributeError, OSError):
        pass
    for candidate in (Path.home() / "Documents",
                      Path.home() / "OneDrive" / "Documents",
                      Path.home() / "OneDrive" / "Documentos"):
        if candidate.is_dir():
            return candidate
    return Path.home() / "Documents"


def default_controls_path() -> Path:
    env = os.environ.get("ATS_CONTROLS")
    if env:
        return Path(env)
    if IS_WINDOWS:
        base = _windows_documents() / "American Truck Simulator"
        patterns = [
            "steam_profiles/*/controls_windows.sii",
            "profiles/*/controls_windows.sii",
            "steam_profiles/*/controls.sii",
            "profiles/*/controls.sii",
        ]
        for pattern in patterns:
            found = [p for p in base.glob(pattern) if p.is_file()]
            if found:
                return max(found, key=lambda p: p.stat().st_mtime)
        return base / "controls_windows.sii"
    return Path(
        "/home/santiago/.local/share/American Truck Simulator/"
        "steam_profiles/53616E74696865/controls_linux.sii"
    )


def ats_user_dir() -> Path:
    """Carpeta de datos de ATS del usuario (mods, perfiles)."""
    env = os.environ.get("ATS_USER_DIR")
    if env:
        return Path(env)
    if IS_WINDOWS:
        return _windows_documents() / "American Truck Simulator"
    return Path.home() / ".local/share/American Truck Simulator"


def ats_mod_dir() -> Path:
    env = os.environ.get("ATS_MOD_DIR")
    if env:
        return Path(env)
    return ats_user_dir() / "mod"


# ───────────────────────── instalación del plugin ─────────────────────────


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    if IS_WINDOWS:
        try:
            import winreg
            for hive, key_name in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            ):
                for value_name in ("SteamPath", "InstallPath"):
                    try:
                        with winreg.OpenKey(hive, key_name) as key:
                            value = winreg.QueryValueEx(key, value_name)[0]
                            roots.append(Path(value))
                            break
                    except OSError:
                        continue
        except ImportError:
            pass
        roots.extend([
            Path(r"C:\Program Files (x86)\Steam"),
            Path(r"C:\Program Files\Steam"),
        ])
        for root in list(roots):
            vdf = root / "steamapps/libraryfolders.vdf"
            try:
                text = vdf.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for match in re.finditer(r'"path"\s*"([^"]+)"', text):
                roots.append(Path(match.group(1).replace("\\\\", "\\")))
    else:
        home = Path.home()
        roots.extend([
            home / ".local/share/Steam",
            home / ".steam/steam",
        ])
    unique: list[Path] = []
    for root in roots:
        try:
            resolved = root.expanduser().resolve()
        except OSError:
            continue
        if resolved not in unique:
            unique.append(resolved)
    return unique


def find_ats_dir() -> Optional[Path]:
    """Devuelve la carpeta del juego (la que contiene bin/win_x64)."""
    env = os.environ.get("ATS_GAME_DIR")
    if env:
        candidate = Path(env)
        if (candidate / "bin/win_x64/amtrucks.exe").is_file():
            return candidate
    for root in _steam_roots():
        candidate = root / "steamapps/common/American Truck Simulator"
        if (candidate / "bin/win_x64/amtrucks.exe").is_file():
            return candidate
    if not IS_WINDOWS:
        candidate = Path(
            "/home/santiago/.local/share/Steam/steamapps/common/"
            "American Truck Simulator"
        )
        if (candidate / "bin/win_x64/amtrucks.exe").is_file():
            return candidate
    return None


def plugin_path(ats_dir: Optional[Path] = None) -> Optional[Path]:
    game = ats_dir or find_ats_dir()
    if not game:
        return None
    return game / "bin/win_x64/plugins/scs-telemetry.dll"


def plugin_installed(ats_dir: Optional[Path] = None) -> bool:
    path = plugin_path(ats_dir)
    return bool(path and path.is_file())


def install_plugin(ats_dir: Optional[Path] = None) -> tuple[bool, str]:
    """Copia scs-telemetry.dll a la carpeta de plugins del juego.

    Devuelve (ok, mensaje). Hace copia .bak si ya había otro DLL distinto.
    """
    if not IS_WINDOWS:
        return False, "la instalación automática del plugin sólo aplica a Windows"
    source = resource_path("scs-telemetry.dll")
    if not source.is_file():
        # En desarrollo el DLL puede estar en relay/ o en la raíz del repo.
        for candidate in (
            Path(__file__).resolve().parent / "scs-telemetry.dll",
            Path(__file__).resolve().parent.parent / "scs-telemetry.dll",
        ):
            if candidate.is_file():
                source = candidate
                break
    if not source.is_file():
        return False, "no se encontró scs-telemetry.dll junto al servidor"
    game = ats_dir or find_ats_dir()
    if not game:
        return False, ("no se encontró la instalación de ATS; indica la carpeta "
                       "con --ats-dir o la variable ATS_GAME_DIR")
    target = game / "bin/win_x64/plugins/scs-telemetry.dll"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and target.read_bytes() == source.read_bytes():
            return True, f"el plugin ya estaba instalado en {target}"
        if target.is_file():
            backup = target.with_suffix(".dll.bak")
            if not backup.exists():
                backup.write_bytes(target.read_bytes())
        target.write_bytes(source.read_bytes())
    except OSError as exc:
        return False, f"no se pudo copiar el plugin (¿permisos de administrador?): {exc}"
    return True, f"plugin instalado en {target}"


# ───────────────────────── token y config ─────────────────────────


def config_dir() -> Path:
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
        return Path(base) / "ATS Dash Server"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "ats-dash"


def token_file() -> Path:
    return config_dir() / "token.txt"


def tls_dir() -> Path:
    return config_dir() / "tls"


def ensure_tls_files(lan_ip: str) -> Optional[tuple[Path, Path, Path]]:
    """Crea una CA local y un certificado para la IP de la LAN.

    Devuelve ``(ca_cert, server_cert, server_key)``. La CA se instala una sola
    vez en el celular; cuando cambia la IP sólo se regenera el certificado del
    servidor y el móvil sigue confiando en la misma CA.
    """
    try:
        import ipaddress
        from datetime import datetime, timedelta, timezone
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        return None

    base = tls_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    ca_cert_path = base / "ca.crt"
    ca_key_path = base / "ca.key"
    cert_path = base / "server.crt"
    key_path = base / "server.key"
    now = datetime.now(timezone.utc)

    def write_key(path: Path, key) -> None:
        path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    ca_key = ca_cert = None
    if ca_cert_path.is_file() and ca_key_path.is_file():
        try:
            ca_key = serialization.load_pem_private_key(
                ca_key_path.read_bytes(), password=None)
            ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
        except (OSError, ValueError, TypeError):
            ca_key = ca_cert = None

    if ca_key is None or ca_cert is None:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "ATS Dash Local CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ATS Dash"),
        ])
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None),
                           critical=True)
            .add_extension(x509.KeyUsage(
                digital_signature=True, content_commitment=False,
                key_encipherment=False, data_encipherment=False,
                key_agreement=False, encipher_only=False, decipher_only=False,
                key_cert_sign=True, crl_sign=True,
            ), critical=True)
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
                critical=False)
            .sign(ca_key, hashes.SHA256())
        )
        write_key(ca_key_path, ca_key)
        ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    if cert_path.is_file() and key_path.is_file():
        try:
            old = x509.load_pem_x509_certificate(cert_path.read_bytes())
            san = old.extensions.get_extension_for_class(
                x509.SubjectAlternativeName).value
            ips = {str(v) for v in san.get_values_for_type(x509.IPAddress)}
            expiry = getattr(old, "not_valid_after_utc", None)
            if expiry is None:
                expiry = old.not_valid_after.replace(tzinfo=timezone.utc)
            if lan_ip in ips and (expiry - now).days > 30:
                return ca_cert_path, cert_path, key_path
        except (OSError, ValueError, TypeError, x509.ExtensionNotFound):
            pass

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, lan_ip)])
    san = x509.SubjectAlternativeName([
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        x509.IPAddress(ipaddress.ip_address(lan_ip)),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=397))
        .add_extension(san, critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None),
                       critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False,
            key_encipherment=True, data_encipherment=False,
            key_agreement=False, encipher_only=False, decipher_only=False,
            key_cert_sign=False, crl_sign=False,
        ), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(
                ca_key.public_key()),
            critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    write_key(key_path, key)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return ca_cert_path, cert_path, key_path


def load_or_create_token() -> str:
    path = token_file()
    try:
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    except OSError:
        pass
    import secrets
    token = secrets.token_urlsafe(9)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token + "\n", encoding="utf-8")
        if not IS_WINDOWS:
            os.chmod(path, 0o600)
    except OSError:
        pass
    return token
