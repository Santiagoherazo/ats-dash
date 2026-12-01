#!/usr/bin/env python3
"""Añade una pintura nueva al mod, opcionalmente desde una imagen propia.

Uso:
  python3 tools/add_paint.py --name "Mi diseño" --image /ruta/mi_imagen.png
  python3 tools/add_paint.py --name "Rojo limpio" --r 1,0,0 --g 0,1,0 --b 0,0,1
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from masklib import to_colormask, write_dds, write_tobj

ROOT = Path(__file__).resolve().parents[1]
DEF = ROOT / "def/vehicle/truck/kenworth.w900/paint_job"
TEX = ROOT / "vehicle/truck/upgrade/paintjob/kenworth_w900"
INSTALL = Path("/home/santiago/.local/share/American Truck Simulator/mod/santi_custom_paint.zip")


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "", name.lower().strip())
    return (s or "custom")[:12]


def vec(text: str) -> str:
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 3:
        raise SystemExit("Se esperaban 3 números separados por comas")
    return "(" + ", ".join(f"{float(p):.6f}" for p in parts) + ")"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="Nombre que aparecerá en el juego")
    ap.add_argument("--image", help="PNG/JPG propio; se convierte a máscara de colores")
    ap.add_argument("--r", default="1,0,0", help="Color del canal rojo")
    ap.add_argument("--g", default="0,1,0", help="Color del canal verde")
    ap.add_argument("--b", default="0,0,1", help="Color del canal azul")
    ap.add_argument("--base", default="0.05,0.05,0.05", help="Color base")
    args = ap.parse_args()

    slug = slugify(args.name)
    main_sii = DEF / f"{slug}.sii"
    if main_sii.exists():
        raise SystemExit(f"Ya existe una pintura con slug '{slug}'; cambia el nombre")

    if args.image:
        src = Path(args.image).expanduser()
        if not src.is_file():
            raise SystemExit(f"No existe la imagen: {src}")
        out = TEX / slug
        out.mkdir(parents=True, exist_ok=True)
        img = to_colormask(Image.open(src))
        img.save(out / f"{slug}_mask_preview.png")
        write_dds(img, out / f"{slug}_mask.dds")
        write_tobj(f"/vehicle/truck/upgrade/paintjob/kenworth_w900/{slug}/{slug}_mask.dds",
                   out / f"{slug}_mask.tobj")
        mask = f"/vehicle/truck/upgrade/paintjob/kenworth_w900/{slug}/{slug}_mask.tobj"
    else:
        mask = "/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/santi_mask.tobj"

    (DEF / f"{slug}.sii").write_text(
        "SiiNunit\n{\n"
        f"accessory_paint_job_data : {slug}.kenworth.w900.paint_job\n{{\n"
        f'@include "{slug}_settings.sui"\n'
        f'\tpaint_job_mask: "{mask}"\n'
        '\tsuitable_for[]: "day.kenworth.w900.cabin"\n'
        "}\n}\n"
    )
    (DEF / f"{slug}_settings.sui").write_text(
        f'\tname: "{args.name}"\n'
        "\tprice: 1\n\tunlock: 0\n"
        '\ticon: "paintjob/academy_truck"\n'
        f"\tbase_color: {vec(args.base)}\n\tbase_color_locked: false\n"
        f"\tmask_r_color: {vec(args.r)}\n\tmask_r_locked: false\n"
        f"\tmask_g_color: {vec(args.g)}\n\tmask_g_locked: false\n"
        f"\tmask_b_color: {vec(args.b)}\n\tmask_b_locked: false\n"
        '\tpart_type: "aftermarket"\n'
    )
    shutil.copyfile(DEF / "accessory/santi_red.sii", DEF / f"accessory/{slug}.sii")

    with zipfile.ZipFile(INSTALL, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT).as_posix()
            if rel.startswith("tools/") or rel.endswith("_preview.png"):
                continue
            z.write(p, rel)

    print(f"Pintura '{args.name}' añadida como {slug}.kenworth.w900.paint_job")
    print(f"ZIP actualizado: {INSTALL} ({INSTALL.stat().st_size} bytes)")
    print("Reinicia ATS para verla en la tienda de pintura.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
