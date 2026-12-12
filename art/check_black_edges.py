# -*- coding: utf-8 -*-
"""Автогейт «нет чёрных краёв» (AGENTS.md §7, правило 2026-12-12).

Сканирует client/assets/{ui,fx,frames}: у каждого изображения смотрит
внешнюю кайму (2% с каждой стороны, минимум 2px). Если >5% пикселей каймы
одновременно НЕпрозрачные (alpha>200) и почти чёрные (max(r,g,b)<20) —
это чёрная рамка/поля, ассет бракуется.

Полнокровные сцены (стол, фон лобби, экраны конца игры, рубашка) по смыслу
непрозрачны целиком — в FULLBLEED, не проверяются.
Запуск: python art/check_black_edges.py  (exit 1 при нарушениях).
Вызывается автоматически в конце build_client_assets.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "client" / "assets"
DIRS = ("ui", "fx", "frames")

# Намеренно непрозрачные полноэкранные изображения.
FULLBLEED = {"UI-001", "UI-002", "UI-017", "UI-018", "UI-019"}

BORDER_RATIO = 0.02   # ширина каймы от размера стороны
DARK_MAX = 20         # max(r,g,b) ниже — «почти чёрный»
ALPHA_OPAQUE = 200
FAIL_SHARE = 0.05     # >5% каймы — брак


def black_edge_share(path: Path) -> float:
    """Доля непрозрачных почти-чёрных пикселей во внешней кайме."""
    im = Image.open(path).convert("RGBA")
    a = np.asarray(im)
    h, w = a.shape[:2]
    bx = max(2, round(w * BORDER_RATIO))
    by = max(2, round(h * BORDER_RATIO))
    mask = np.zeros((h, w), dtype=bool)
    mask[:by, :] = True; mask[-by:, :] = True
    mask[:, :bx] = True; mask[:, -bx:] = True
    ring = a[mask]
    rgb = ring[:, :3].astype(int)
    # «чёрный» = тёмный И нейтральный (r≈g≈b): тёмно-синий/фиолетовый фон
    # портрета — это арт, а не чёрные поля генератора
    neutral = (rgb.max(axis=1) - rgb.min(axis=1)) <= 8
    bad = (ring[:, 3] > ALPHA_OPAQUE) & (rgb.max(axis=1) < DARK_MAX) & neutral
    return float(bad.mean()) if len(ring) else 0.0


def main() -> int:
    offenders = []
    checked = 0
    for d in DIRS:
        folder = ASSETS / d
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.webp")):
            key = f.stem.split("_")[0]
            if key in FULLBLEED:
                continue
            checked += 1
            share = black_edge_share(f)
            if share > FAIL_SHARE:
                offenders.append((f.relative_to(ROOT), share))
    if offenders:
        print("ЧЁРНЫЕ КРАЯ (нужна прозрачность/кроп, см. AGENTS.md §7):")
        for f, s in offenders:
            print(f"  {f}: {s:.0%} каймы — непрозрачный почти-чёрный")
        print(f"Итого брак: {len(offenders)} из {checked}")
        return 1
    print(f"гейт чёрных краёв: OK ({checked} ассетов чисто)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
