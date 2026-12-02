#!/usr/bin/env python3
"""Edición de la pintura personalizada del W900 desde la app móvil.

La app manda una imagen (foto o PNG) y/o colores; este módulo regenera la
máscara DDS/TOBJ, actualiza los defs y reconstruye el ZIP del mod de forma
atómica, dejando un backup del ZIP anterior.
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil
import sys
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from PIL import Image

import platform_compat as pc

ROOT = Path(__file__).resolve().parent
PAINT_SRC = ROOT / "paint-mod"
if getattr(sys, "frozen", False):
    # En el ejecutable, _internal puede ser de sólo lectura. Trabajamos sobre
    # una copia en la carpeta de configuración del usuario.
    PAINT = pc.config_dir() / "paint-mod"
    if not PAINT.exists():
        try:
            shutil.copytree(PAINT_SRC, PAINT)
        except OSError:
            PAINT = PAINT_SRC
else:
    PAINT = PAINT_SRC
DEF = PAINT / "def/vehicle/truck/kenworth.w900/paint_job"
TEX = PAINT / "vehicle/truck/upgrade/paintjob/kenworth_w900/santi"
INSTALL = pc.ats_mod_dir() / "santi_custom_paint.zip"
BACKUPS = pc.config_dir() / "backups/paint"

sys.path.insert(0, str(PAINT / "tools"))
from masklib import (default_image, to_colormask, to_fullcolormask,  # noqa: E402
                     write_dds, write_tobj)

# Modo "foto": el mask guarda los colores reales y los 3 canales se pintan
# con rojo/verde/azul puros, así el juego compone la imagen original.
FULL_COLORS = {
    "base": [0.0, 0.0, 0.0],
    "r": [1.0, 0.0, 0.0],
    "g": [0.0, 1.0, 0.0],
    "b": [0.0, 0.0, 1.0],
}
DEFAULTS = {
    "santi_blue": {
        "base": [0.05, 0.06, 0.10],
        "r": [0.02, 0.35, 1.0],
        "g": [0.0, 0.95, 0.85],
        "b": [0.95, 0.05, 0.10],
    },
    "santi_red": {
        "base": [0.078431, 0.078431, 0.078431],
        "r": [0.949020, 0.019608, 0.019608],
        "g": [1.0, 0.749020, 0.050980],
        "b": [0.019608, 0.2, 0.949020],
    },
}

LOCK = threading.Lock()
SLUG_RE = re.compile(r"^[a-z0-9_]{1,12}$")
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
MASKS = {
    "base": "base_color",
    "r": "mask_r_color",
    "g": "mask_g_color",
    "b": "mask_b_color",
}
# Cabinas del W900: la pintura debe declararse para las cuatro o el juego
# sólo la muestra en la cabina diurna. Cada cabina usa su propio archivo,
# igual que las pinturas del juego (academy_a/b/c/d).
CABINS = ("day", "s72", "s86", "s72f")
CABIN_SUFFIX = {"day": "", "s72": "_b", "s86": "_c", "s72f": "_d"}


class PaintError(ValueError):
    """Error de validación o de estado que se puede mostrar al usuario."""


def ats_running() -> bool:
    return pc.ats_running()


def _ensure_writable() -> None:
    """En Windows el juego mantiene el ZIP abierto y no se puede reemplazar."""
    if pc.IS_WINDOWS and ats_running():
        raise PaintError("cierra American Truck Simulator para guardar: "
                         "el juego mantiene el mod de pintura abierto")


def _parse_color(text: str) -> list[float]:
    nums = [float(part.strip()) for part in text.split(",")]
    if len(nums) != 3:
        raise PaintError(f"color con formato raro: {text}")
    return nums


def _read_settings(slug: str) -> dict:
    path = DEF / f"{slug}_settings.sui"
    text = path.read_text(encoding="utf-8")
    name = re.search(r'(?m)^\s*name:\s*"([^"]*)"', text)
    colors = {}
    for key, field in MASKS.items():
        match = re.search(rf"(?m)^\s*{field}:\s*\(([^)]*)\)", text)
        colors[key] = _parse_color(match.group(1)) if match else [0.0, 0.0, 0.0]
    is_photo = all(
        all(abs(a - b) < 0.002 for a, b in zip(colors[key], FULL_COLORS[key]))
        for key in ("r", "g", "b")
    ) and all(v < 0.002 for v in colors["base"])
    return {
        "name": name.group(1) if name else slug,
        "colors": colors,
        "mode": "foto" if is_photo else "colores",
    }


def _paint_info(slug: str) -> dict:
    settings = _read_settings(slug)
    preview = TEX / f"{slug}_mask_preview.png"
    if not preview.exists():
        preview = TEX / "santi_mask_preview.png"
    return {
        "slug": slug,
        "name": settings["name"],
        "colors": settings["colors"],
        "mode": settings["mode"],
        "has_preview": preview.exists(),
    }


def _render_mask(image_bytes: bytes, mode: str, fit: str, zoom: float,
                 ox: float, oy: float):
    """Genera la textura que se aplicará, sin tocar ningún archivo."""
    image = _load_image(image_bytes)
    if mode == "foto":
        return to_fullcolormask(image, fit=fit, zoom=zoom, ox=ox, oy=oy)
    return to_colormask(image, fit=fit, zoom=zoom, ox=ox, oy=oy)


def render_preview(image_bytes: bytes | None, mode: str = "foto",
                   fit: str = "cubrir", zoom: float = 1.0,
                   ox: float = 0.0, oy: float = 0.0) -> bytes:
    """Vista previa en PNG de la máscara resultante (para la app)."""
    if image_bytes is None:
        image = default_image()
    else:
        image = _render_mask(image_bytes, mode, fit, zoom, ox, oy)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def list_paints() -> list[dict]:
    paints = []
    for path in sorted(DEF.glob("*.sii")):
        slug = path.stem
        if SLUG_RE.fullmatch(slug) and (DEF / f"{slug}_settings.sui").exists():
            paints.append(_paint_info(slug))
    return paints


def preview_path(slug: str) -> Path:
    if not SLUG_RE.fullmatch(slug or ""):
        raise PaintError("pintura no válida")
    for candidate in (TEX / f"{slug}_mask_preview.png", TEX / "santi_mask_preview.png"):
        if candidate.exists():
            return candidate
    raise PaintError("esta pintura todavía no tiene vista previa")


def _to_vec(value) -> str:
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        value = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise PaintError("color inválido; se esperaba [r,g,b] o #rrggbb")
    out = []
    for item in value:
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise PaintError("color inválido") from exc
        if not 0.0 <= number <= 1.0:
            raise PaintError("cada componente de color debe estar entre 0 y 1")
        out.append(number)
    return "(" + ", ".join(f"{number:.6f}" for number in out) + ")"


def decode_image(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise PaintError("imagen vacía")
    if value.startswith("data:"):
        try:
            _, encoded = value.split(",", 1)
        except ValueError as exc:
            raise PaintError("data URL inválida") from exc
    else:
        encoded = value
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise PaintError("base64 inválido") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise PaintError("la imagen supera los 15 MB")
    return raw


def _load_image(raw: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(raw))
    except Exception as exc:  # Pillow lanza varias excepciones distintas
        raise PaintError(f"imagen no válida: {exc}") from exc
    if image.width < 16 or image.height < 16:
        raise PaintError("la imagen es demasiado pequeña")
    if image.width * image.height > MAX_PIXELS:
        raise PaintError("la imagen tiene demasiados píxeles")
    try:
        image.load()
    except Exception as exc:
        raise PaintError(f"imagen no válida: {exc}") from exc
    return image.convert("RGB")


def _mask_paths(slug: str) -> tuple[Path, Path]:
    return TEX / f"{slug}_mask.dds", TEX / f"{slug}_mask.tobj"


def _ensure_own_mask(slug: str) -> None:
    """Cada pintura pasa a tener su propia máscara para no pisar a la otra."""
    dds, tobj = _mask_paths(slug)
    TEX.mkdir(parents=True, exist_ok=True)
    if not dds.exists():
        shared = TEX / "santi_mask.dds"
        if not shared.exists():
            raise PaintError("falta la máscara base del mod")
        shutil.copyfile(shared, dds)
    dds_mod = f"/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/{slug}_mask.dds"
    write_tobj(dds_mod, tobj)
    def_path = DEF / f"{slug}.sii"
    text = def_path.read_text(encoding="utf-8")
    new_mask = f"/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/{slug}_mask.tobj"
    text2, count = re.subn(
        r'(?m)^(\s*paint_job_mask:\s*")[^"]+(")',
        lambda match: match.group(1) + new_mask + match.group(2),
        text,
    )
    if count == 0:
        text2 = re.sub(
            r"(?m)^(\s*suitable_for\[\]:)",
            f'\tpaint_job_mask: "{new_mask}"\n\\1',
            text,
            count=1,
        )
    if text2 != text:
        def_path.write_text(text2, encoding="utf-8")


def _update_colors(slug: str, colors: dict) -> None:
    if not isinstance(colors, dict):
        raise PaintError("colores inválidos")
    path = DEF / f"{slug}_settings.sui"
    text = path.read_text(encoding="utf-8")
    for key, field in MASKS.items():
        if key not in colors:
            continue
        vec = _to_vec(colors[key])
        text2, count = re.subn(
            rf"(?m)^(\s*{field}:\s*)\([^)]*\)",
            lambda match: match.group(1) + vec,
            text,
        )
        if count == 0:
            raise PaintError(f"no se encontró {field} en {slug}")
        text = text2
    path.write_text(text, encoding="utf-8")


def _rebuild_zip() -> Path | None:
    INSTALL.parent.mkdir(parents=True, exist_ok=True)
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup = None
    if INSTALL.exists():
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
        backup = BACKUPS / f"{stamp}-santi_custom_paint.zip"
        counter = 1
        while backup.exists():
            backup = BACKUPS / f"{stamp}-{counter}-santi_custom_paint.zip"
            counter += 1
        shutil.copyfile(INSTALL, backup)
    tmp = INSTALL.with_name(INSTALL.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PAINT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(PAINT).as_posix()
            if (rel.startswith("tools/") or rel.startswith("__pycache__/")
                    or rel.endswith(".pyc") or rel.endswith("_preview.png")):
                continue
            archive.write(path, rel)
    os.replace(tmp, INSTALL)
    return backup


def _apply(slug: str, image_bytes: bytes | None, colors: dict | None,
           mode: str = "colores", fit: str = "cubrir", zoom: float = 1.0,
           ox: float = 0.0, oy: float = 0.0) -> dict:
    if not SLUG_RE.fullmatch(slug or ""):
        raise PaintError("pintura no válida")
    if not (DEF / f"{slug}.sii").exists():
        raise PaintError("esa pintura no existe en el mod")
    if mode not in ("foto", "colores"):
        raise PaintError("modo de pintura no válido")
    if image_bytes is None and not colors:
        raise PaintError("manda una imagen, colores o ambos")
    # En modo foto los canales deben ser rojo/verde/azul puros para que el
    # juego reconstruya los colores originales de la imagen.
    if mode == "foto" and image_bytes is not None:
        colors = dict(FULL_COLORS)
    with LOCK:
        _ensure_writable()
        _ensure_own_mask(slug)
        if image_bytes is not None:
            mask = _render_mask(image_bytes, mode, fit, zoom, ox, oy)
            mask.save(TEX / f"{slug}_mask_preview.png")
            dds, tobj = _mask_paths(slug)
            write_dds(mask, dds)
            write_tobj(
                f"/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/{slug}_mask.dds",
                tobj,
            )
        if colors:
            _update_colors(slug, colors)
        backup = _rebuild_zip()
    return {
        "paint": _paint_info(slug),
        "backup": str(backup) if backup else None,
        "ats_running": ats_running(),
    }


def apply_paint(slug: str, image_bytes: bytes | None = None,
                colors: dict | None = None, mode: str = "colores",
                fit: str = "cubrir", zoom: float = 1.0,
                ox: float = 0.0, oy: float = 0.0) -> dict:
    return _apply(slug, image_bytes, colors, mode, fit, zoom, ox, oy)


def reset_paint(slug: str) -> dict:
    buffer = io.BytesIO()
    default_image().save(buffer, "PNG")
    return _apply(slug, buffer.getvalue(),
                  DEFAULTS.get(slug, FULL_COLORS), "colores")


def slugify(name: str) -> str:
    """Mismo criterio que tools/add_paint.py: sólo minúsculas y números."""
    return (re.sub(r"[^a-z0-9]+", "", (name or "").lower().strip()) or "custom")[:12]


def create_paint(name: str, image_bytes: bytes | None = None,
                 colors: dict | None = None, mode: str = "foto",
                 fit: str = "cubrir", zoom: float = 1.0,
                 ox: float = 0.0, oy: float = 0.0) -> dict:
    """Crea una pintura nueva copiando la estructura de las existentes."""
    name = (name or "").strip()
    if not name or len(name) > 40 or '"' in name or "\\" in name or "\n" in name:
        raise PaintError("pon un nombre de 1 a 40 caracteres, sin comillas")
    slug = slugify(name)
    if not SLUG_RE.fullmatch(slug):
        raise PaintError("el nombre necesita al menos una letra o número")
    if mode not in ("foto", "colores"):
        raise PaintError("modo de pintura no válido")

    mask = "/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/santi_mask.tobj"
    with LOCK:
        _ensure_writable()
        if (DEF / f"{slug}.sii").exists() or (DEF / f"{slug}_settings.sui").exists():
            raise PaintError(f"ya existe una pintura «{slug}»; cambia el nombre")
        if image_bytes is not None:
            mask_obj = _render_mask(image_bytes, mode, fit, zoom, ox, oy)
            mask_obj.save(TEX / f"{slug}_mask_preview.png")
            dds, tobj = _mask_paths(slug)
            write_dds(mask_obj, dds)
            write_tobj(
                f"/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/{slug}_mask.dds",
                tobj,
            )
            mask = (f"/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/"
                    f"{slug}_mask.tobj")
            if mode == "foto":
                colors = dict(FULL_COLORS)
        colors = colors or DEFAULTS["santi_blue"]
        if not colors:
            raise PaintError("faltan los colores de la pintura nueva")

        for cab in CABINS:
            suffix = CABIN_SUFFIX[cab]
            (DEF / f"{slug}{suffix}.sii").write_text(
                "SiiNunit\n{\n"
                f"accessory_paint_job_data : {slug}{suffix}.kenworth.w900.paint_job\n{{\n"
                f'@include "{slug}_settings.sui"\n'
                f'\tpaint_job_mask: "{mask}"\n'
                f'\tsuitable_for[]: "{cab}.kenworth.w900.cabin"\n'
                "}\n}\n",
                encoding="utf-8",
            )
        (DEF / f"{slug}_settings.sui").write_text(
            f'\tname: "{name}"\n'
            "\tprice: 1\n\tunlock: 0\n"
            '\ticon: "kenworth_w900/paint_01"\n'
            f"\tbase_color: {_to_vec(colors.get('base', [0.05, 0.05, 0.05]))}\n"
            "\tbase_color_locked: false\n"
            f"\tmask_r_color: {_to_vec(colors.get('r', [1, 0, 0]))}\n"
            "\tmask_r_locked: false\n"
            f"\tmask_g_color: {_to_vec(colors.get('g', [0, 1, 0]))}\n"
            "\tmask_g_locked: false\n"
            f"\tmask_b_color: {_to_vec(colors.get('b', [0, 0, 1]))}\n"
            "\tmask_b_locked: false\n"
            '\tpart_type: "aftermarket"\n',
            encoding="utf-8",
        )
        backup = _rebuild_zip()
    return {
        "paint": _paint_info(slug),
        "backup": str(backup) if backup else None,
        "ats_running": ats_running(),
    }


def delete_paint(slug: str) -> dict:
    """Borra una pintura del mod (nunca la última que quede)."""
    if not SLUG_RE.fullmatch(slug or ""):
        raise PaintError("pintura no válida")
    if not (DEF / f"{slug}.sii").exists():
        raise PaintError("esa pintura no existe en el mod")
    with LOCK:
        _ensure_writable()
        if len(list_paints()) <= 1:
            raise PaintError("debe quedar al menos una pintura")
        for cab in CABINS:
            (DEF / f"{slug}{CABIN_SUFFIX[cab]}.sii").unlink(missing_ok=True)
        (DEF / f"{slug}_settings.sui").unlink(missing_ok=True)
        for path in (TEX / f"{slug}_mask.dds", TEX / f"{slug}_mask.tobj",
                     TEX / f"{slug}_mask_preview.png"):
            path.unlink(missing_ok=True)
        folder = TEX / slug
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
        backup = _rebuild_zip()
    return {
        "removed": slug,
        "backup": str(backup) if backup else None,
        "ats_running": ats_running(),
    }
