# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller: servidor ATS Dash (relay + telemetría + app web)."""
from pathlib import Path

ROOT = Path(SPECPATH)
PUBLIC = ROOT.parent / "public"
PAINT = ROOT / "paint-mod"

datas = [
    (str(PUBLIC), "web"),
    (str(PAINT), "paint-mod"),
]
plugin = ROOT / "scs-telemetry.dll"
if plugin.is_file():
    datas.append((str(plugin), "."))
lancert = ROOT / "lancert.exe"
if lancert.is_file():
    datas.append((str(lancert), "."))

a = Analysis(
    [str(ROOT / "ats_dash_server.py")],
    pathex=[str(ROOT), str(PAINT / "tools")],
    binaries=[],
    datas=datas,
    hiddenimports=["masklib"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ats-dash-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT.parent / "desktop" / "build" / "icon.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ATS-Dash-Server",
)
