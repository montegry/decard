# -*- coding: utf-8 -*-
"""Калибровка data/frame_layout.json по сгенерированным рамкам.
Рисует рамку на контрастном фоне + прямоугольники зон контракта.
Запуск: python art/calibrate_frames.py  → art/assets/frames/_calib_*.png
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
FRAMES = ROOT / "art" / "assets" / "frames"
LAYOUT = json.loads((ROOT / "data" / "frame_layout.json")
                    .read_text(encoding="utf-8"))

COLORS = {
    "art_window": (255, 0, 255),     # маджента — окно арта
    "mana": (80, 160, 255),
    "class_icon": (255, 200, 60),
    "keywords": (120, 255, 120),
    "description": (255, 120, 200),
    "name": (255, 255, 255),
    "attack": (255, 140, 40),
    "health": (255, 60, 60),
}

W, H = 543, 724  # половина исходника — достаточно для проверки

OVR = LAYOUT.get("overrides", {})

def eff_zones(frame_id: str) -> dict:
    """общие ← класс ← конкретная рамка (как в клиенте)."""
    cls = frame_id.split("-")[1]
    out = {z: dict(r) for z, r in LAYOUT["zones"].items()}
    for src in (OVR.get(cls), OVR.get(frame_id)):
        if src and "zones" in src:
            for z, r in src["zones"].items():
                if z in out:
                    out[z].update(r)
    return out

for f in sorted(FRAMES.glob("FRAME-*.webp")):
    im = Image.open(f).convert("RGBA").resize((W, H), Image.LANCZOS)
    bg = Image.new("RGBA", (W, H), (40, 20, 60, 255))   # тёмный фон
    bg.alpha_composite(im)
    dr = ImageDraw.Draw(bg)
    for zone, rect in eff_zones(f.stem).items():
        x0 = round(rect["x"] * W); y0 = round(rect["y"] * H)
        x1 = round((rect["x"] + rect["w"]) * W)
        y1 = round((rect["y"] + rect["h"]) * H)
        c = COLORS.get(zone, (255, 255, 255))
        dr.rectangle([x0, y0, x1, y1], outline=c, width=2)
        dr.text((x0 + 3, y0 + 2), zone, fill=c)
    out = FRAMES / f"_calib_{f.stem}.png"
    bg.convert("RGB").save(out, "PNG")
    print(out.name)
print("готово")
