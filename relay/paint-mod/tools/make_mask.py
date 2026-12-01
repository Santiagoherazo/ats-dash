#!/usr/bin/env python3
"""Regenera la máscara por defecto (franjas + SANTI)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from masklib import default_image, write_dds, write_tobj

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vehicle/truck/upgrade/paintjob/kenworth_w900/santi"
OUT.mkdir(parents=True, exist_ok=True)

img = default_image()
img.save(OUT / "santi_mask_preview.png")
write_dds(img, OUT / "santi_mask.dds")
write_tobj("/vehicle/truck/upgrade/paintjob/kenworth_w900/santi/santi_mask.dds", OUT / "santi_mask.tobj")
print("Máscara por defecto regenerada en", OUT)
