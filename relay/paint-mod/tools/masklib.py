"""Utilidades para convertir imágenes en máscaras de pintura de ATS (DDS BC3 + TOBJ)."""
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

TOBJ_HEADER = bytes.fromhex(
    "010ab1700000000000000000000000000000000001000000020003030300020200"
    "000000000100005600000000000000"
)


def _bold_font(size: int):
    """Fuente bold multiplataforma, con respaldo si no hay ninguna."""
    candidates = (
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
    )
    for candidate in candidates:
        try:
            if Path(candidate).is_file():
                return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def default_image(size: int = 2048) -> Image.Image:
    img = Image.new("RGB", (size, size), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for x in range(-size, size * 2, 360):
        d.polygon([(x, 0), (x + 180, 0), (x + 180 + size // 2, size), (x + size // 2, size)], fill=(255, 0, 0))
    for x in range(-size, size * 2, 360):
        d.polygon([(x + 190, 0), (x + 245, 0), (x + 245 + size // 2, size), (x + 190 + size // 2, size)], fill=(0, 255, 0))
    for x in range(-size, size * 2, 720):
        d.polygon([(x + 270, 0), (x + 305, 0), (x + 305 + size // 2, size), (x + 270 + size // 2, size)], fill=(0, 0, 255))
    font = _bold_font(300)
    text = "SANTI"
    box = d.textbbox((0, 0), text, font=font, stroke_width=14)
    d.text(
        ((size - (box[2] - box[0])) // 2, (size - (box[3] - box[1])) // 2 - 120),
        text, font=font, fill=(255, 255, 0), stroke_width=14, stroke_fill=(0, 255, 255),
    )
    return img


def _place(image: Image.Image, size: int = 2048, fit: str = "cubrir",
           zoom: float = 1.0, ox: float = 0.0, oy: float = 0.0) -> Image.Image:
    """Coloca la imagen en un lienzo cuadrado negro.

    fit="cubrir" rellena el cuadrado recortando; fit="contener" deja bordes
    negros. zoom escala después del ajuste y ox/oy desplazan en fracciones
    del lado del lienzo (útil para centrar una foto en la cabina).
    """
    image = image.convert("RGB")
    if image.width < 1 or image.height < 1:
        raise ValueError("imagen vacía")
    zoom = min(4.0, max(0.25, float(zoom)))
    if fit not in ("cubrir", "contener"):
        fit = "cubrir"
    scale = (max if fit == "cubrir" else min)(size / image.width, size / image.height) * zoom
    w = max(1, round(image.width * scale))
    h = max(1, round(image.height * scale))
    resized = image.resize((w, h), Image.Resampling.LANCZOS) if (w, h) != image.size else image
    canvas = Image.new("RGB", (size, size), (0, 0, 0))
    canvas.paste(resized, (round((size - w) / 2 + ox * size),
                           round((size - h) / 2 + oy * size)))
    return canvas


def to_fullcolormask(image: Image.Image, size: int = 2048, fit: str = "cubrir",
                     zoom: float = 1.0, ox: float = 0.0, oy: float = 0.0) -> Image.Image:
    """Mantiene los colores reales de la imagen en los 3 canales de la máscara.

    Con mask_r_color=(1,0,0), mask_g_color=(0,1,0) y mask_b_color=(0,0,1)
    el juego compone cada píxel con sus colores originales (foto real).
    """
    return _place(image, size, fit, zoom, ox, oy)


def to_colormask(image: Image.Image, size: int = 2048, fit: str = "cubrir",
                 zoom: float = 1.0, ox: float = 0.0, oy: float = 0.0) -> Image.Image:
    """Convierte la imagen a canales puros R/G/B para los 3 colores editables."""
    image = _place(image, size, fit, zoom, ox, oy)
    a = np.asarray(image, dtype=np.int32)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    out = np.zeros_like(a)
    # El canal azul tiene prioridad baja, verde media, roja alta.
    b_dom = (b >= r) & (b >= g) & (b > 24)
    g_dom = (g >= r) & (g > 24) & ~b_dom
    r_dom = (r > 24) & ~g_dom & ~b_dom
    out[b_dom] = (0, 0, 255)
    out[g_dom] = (0, 255, 0)
    out[r_dom] = (255, 0, 0)
    return Image.fromarray(out.astype(np.uint8), "RGB")


def _to565(c: np.ndarray) -> np.ndarray:
    r = ((c[:, 0] >> 3) & 31).astype(np.uint16)
    g = ((c[:, 1] >> 2) & 63).astype(np.uint16)
    b = ((c[:, 2] >> 3) & 31).astype(np.uint16)
    return (r << 11) | (g << 5) | b


def _from565(v: np.ndarray) -> np.ndarray:
    r = (((v >> 11) & 31) * 255 // 31).astype(np.int32)
    g = (((v >> 5) & 63) * 255 // 63).astype(np.int32)
    b = ((v & 31) * 255 // 31).astype(np.int32)
    return np.stack([r, g, b], axis=1)


def write_dds(image: Image.Image, path: Path) -> None:
    rgb = np.asarray(image.convert("RGB"), dtype=np.int32)
    h, w = rgb.shape[:2]
    assert h % 4 == 0 and w % 4 == 0
    blocks = rgb.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    c0, c1 = _to565(blocks.max(axis=1)), _to565(blocks.min(axis=1))
    swap = c0 <= c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = _from565(c0), _from565(c1)
    cand = [p0, p1, (2 * p0 + p1) // 3, (p0 + 2 * p1) // 3]
    idx = np.stack([((blocks - c[:, None, :]) ** 2).sum(axis=2) for c in cand], axis=2).argmin(axis=2).astype(np.uint8)
    packed = np.zeros((len(c0), 4), dtype=np.uint8)
    for i in range(16):
        packed[:, i // 4] |= (idx[:, i] & 3) << (2 * (i % 4))
    colors = np.stack([(c0 & 0xFF).astype(np.uint8), (c0 >> 8).astype(np.uint8),
                       (c1 & 0xFF).astype(np.uint8), (c1 >> 8).astype(np.uint8)], axis=1)
    alpha = np.tile(np.array([255, 255, 0, 0, 0, 0, 0, 0], np.uint8), (len(c0), 1))
    data = np.concatenate([alpha, colors, packed], axis=1).tobytes()
    header = struct.pack("<4sI6I11I", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000,
                         h, w, (w // 4) * 16, 0, 1, *([0] * 11))
    pf = struct.pack("<II4s5I", 32, 0x4, b"DXT5", 0, 0, 0, 0, 0)
    tail = struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    path.write_bytes(header + pf + tail + data)


def write_tobj(dds_mod_path: str, path: Path) -> None:
    path.write_bytes(TOBJ_HEADER + dds_mod_path.encode() + b"\x00")
