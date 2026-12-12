# -*- coding: utf-8 -*-
"""T2.1 — пайплайн ассетов: art/assets → client/assets + manifest.js.

Карты ресайзятся до ширины 512 (в руке карта ~130px, на десктопе хватит).
UI-иконки на чёрном фоне переводятся в прозрачность (luminance→alpha)
и кропаются по содержимому — иначе на столе видны чёрные квадраты.
FX: шиты копируются как есть (чёрный фон гасится mix-blend-mode: screen
на клиенте), в манифест пишется сетка кадров cols×rows; анимированные
файлы сохраняются с расширением .gif, чтобы браузер сам их проигрывал.
Имена карт: <id>_<Name>.webp → <id>.webp;
id 9000+ (generic) отсутствуют → placeholder.webp на клиенте.
Запуск: python art/build_client_assets.py
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "art" / "assets"
DST = ROOT / "client" / "assets"
CARD_WIDTH = 512
QUALITY = 85

# UI-ассеты на чёрном фоне → конвертируем в прозрачность (свечение/иконки).
# Остальные UI — полнокровные сцены (стол, рубашка, баннеры), копируются.
UI_TO_ALPHA = {"UI-003", "UI-004", "UI-005", "UI-006", "UI-007",
               "UI-008", "UI-009", "UI-010", "UI-020",
               "UI-021", "UI-022"}   # плашки статов (T3), когда будут сгенерированы

# Кнопки/плашки с тёмным, но НЕ чёрным телом: luminance→alpha им нельзя
# (тело станет полупрозрачным). Вместо этого заливка от краёв по почти-чёрным
# пикселям: прозрачными становятся только углы/поля, тело остаётся непрозрачным.
UI_CORNER_ALPHA = {"UI-015", "UI-016",  # аватары: круглые портреты на чёрном
                   "UI-023", "UI-024", "UI-025", "UI-026", "UI-027", "UI-028",
                   "UI-036", "UI-037", "UI-038", "UI-039", "UI-040",
                   "UI-041", "UI-042", "UI-043"}  # значки агент-хостов

# Сетки спрайт-шитов FX (проверены визуально по кадрам, см. PROGRESS.md).
FX_GRID = {"FX-002": (4, 2), "FX-003": (4, 2), "FX-004": (4, 2),
           "FX-006": (4, 2), "FX-007": (4, 2), "FX-008": (3, 2),
           "FX-009": (6, 2), "FX-010": (4, 2)}
# FX-001 и FX-005 — анимированные (GIF-кадры внутри файла), сетка не нужна.

_KIND_BY_DIR = {"model": "model", "mcp": "mcp", "skill": "skill",
                "subagent": "subagent"}


def build_cards() -> dict[str, str]:
    """cards/<type>/<id>_<name>.webp → client/assets/cards/<id>.webp"""
    out: dict[str, str] = {}
    dst = DST / "cards"
    dst.mkdir(parents=True, exist_ok=True)
    for sub, _kind in _KIND_BY_DIR.items():
        src_dir = SRC / "cards" / sub
        if not src_dir.is_dir():
            continue
        for f in sorted(src_dir.iterdir()):
            m = re.match(r"^(\d+)_", f.name)
            if not m or f.suffix.lower() not in (".webp", ".png", ".jpg"):
                continue
            cid = m.group(1).lstrip("0") or "0"
            target = dst / f"{cid}.webp"
            im = Image.open(f)
            if im.width > CARD_WIDTH:
                h = round(im.height * CARD_WIDTH / im.width)
                im = im.resize((CARD_WIDTH, h), Image.LANCZOS)
            im.save(target, "WEBP", quality=QUALITY)
            out[cid] = f"assets/cards/{cid}.webp"
    # заглушка для карт без арта и generic 9000+;
    # placeholder старого образца содержит ЗАПЕЧЁННУЮ рамку — вырезаем
    # внутренний арт, иначе в окне рамки v2 получается «рамка в рамке»
    ph = SRC / "cards" / "PLACEHOLDER_generic.webp"
    if ph.is_file():
        im = Image.open(ph).convert("RGB")
        x0, y0 = round(im.width * 0.06), round(im.height * 0.035)
        x1, y1 = round(im.width * 0.94), round(im.height * 0.735)
        im.crop((x0, y0, x1, y1)).save(dst / "placeholder.webp", "WEBP",
                                       quality=QUALITY)
        out["_placeholder"] = "assets/cards/placeholder.webp"
    return out


def black_to_alpha(im: Image.Image) -> Image.Image:
    """Чёрный фон → прозрачность. alpha=max(r,g,b), цвет сохраняется как есть.

    НЕ распремножаем: rgb*(255/alpha) раздувает тусклый гало до сплошного
    насыщенного квадрата при обычном альфа-блендинге (additive-арт на чёрном
    и additive-композит — разные модели; оригинальный вид сохраняет только
    прямое alpha=luminance)."""
    import numpy as np
    a = np.asarray(im.convert("RGB"), dtype=np.uint8)
    alpha = a.max(axis=2)
    out = np.dstack([a, alpha])
    return Image.fromarray(out, "RGBA")


def corners_to_alpha(im: Image.Image, thr: int = 14) -> Image.Image:
    """Прозрачные поля/углы: BFS-заливка от краёв по пикселям max(r,g,b)<=thr.
    Тело кнопки (даже тёмное) остаётся непрозрачным, т.к. отгорожено
    яркой рамкой. Границу смягчаем на 1 пиксель (альфа-переход)."""
    import numpy as np
    from collections import deque
    im = im.convert("RGBA")
    a = np.asarray(im).astype(np.uint8)
    h, w = a.shape[:2]
    dark = (a[:, :, :3].max(axis=2) <= thr)
    seen = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if dark[y, x] and not seen[y, x]:
                seen[y, x] = True; q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if dark[y, x] and not seen[y, x]:
                seen[y, x] = True; q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and dark[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True; q.append((ny, nx))
    a[seen, 3] = 0
    # смягчение: непрозрачные соседи дыры получают половинную альфу
    edge = np.zeros((h, w), dtype=bool)
    edge[1:, :] |= seen[:-1, :]; edge[:-1, :] |= seen[1:, :]
    edge[:, 1:] |= seen[:, :-1]; edge[:, :-1] |= seen[:, 1:]
    edge &= ~seen
    a[edge, 3] = np.minimum(a[edge, 3], 128)
    return Image.fromarray(a, "RGBA")


def crop_alpha(im: Image.Image, pad_ratio: float = 0.02) -> Image.Image:
    """Кроп по альфа-каналу с небольшим полем."""
    alpha = im.getchannel("A")
    bbox = alpha.point(lambda a: 255 if a > 8 else 0).getbbox()
    if not bbox:
        return im
    x0, y0, x1, y1 = bbox
    pad_x = round(im.width * pad_ratio)
    pad_y = round(im.height * pad_ratio)
    x0 = max(0, x0 - pad_x); y0 = max(0, y0 - pad_y)
    x1 = min(im.width, x1 + pad_x); y1 = min(im.height, y1 + pad_y)
    return im.crop((x0, y0, x1, y1))


def fx_to_alpha(im: Image.Image, lo: float = 18.0,
                hi: float = 70.0) -> Image.Image:
    """Чёрный фон FX → прозрачность со сглаженным порогом.

    Lossy-webp даёт шум 5–20 яркости по всему кадру — mix-blend screen
    его не гасит и на столе виден молочный прямоугольник. Здесь:
    alpha = smoothstep(lo, hi, max(r,g,b)); ниже lo — полностью прозрачно.
    Цвет НЕ распремножается (см. black_to_alpha): иначе тусклый гало
    превращается в сплошной цветной квадрат.
    Кроп НЕ применять: сетка кадров в манифесте считается по размеру шита.
    """
    import numpy as np
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    lum = a.max(axis=2)
    t = np.clip((lum - lo) / (hi - lo), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)                    # smoothstep
    alpha = (t * 255.0).astype(np.uint8)
    out = np.dstack([a.astype(np.uint8), alpha])
    return Image.fromarray(out, "RGBA")


def build_ui() -> dict[str, str]:
    """ui/ → client/assets/ui; иконки на чёрном — через black_to_alpha."""
    out: dict[str, str] = {}
    src_dir, dst_dir = SRC / "ui", DST / "ui"
    if not src_dir.is_dir():
        return out
    if dst_dir.is_dir():            # чистим устаревшие файлы
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(src_dir.iterdir()):
        if f.suffix.lower() not in (".webp", ".png", ".jpg"):
            continue
        key = f.stem.split("_")[0]  # UI-001 (stem, не name — иначе UI-029.png.webp)
        if not key or f.stem.startswith("_"):
            continue  # превью/служебные файлы иначе дают мусорный «.webp»
        target = dst_dir / f"{key}.webp"
        if key in UI_TO_ALPHA:
            im = crop_alpha(black_to_alpha(Image.open(f)))
            im.save(target, "WEBP", quality=QUALITY)
        elif key in UI_CORNER_ALPHA:
            # аватарам порог выше: убрать и поля, и чёрную подложку портрета
            thr = 24 if key in {"UI-015", "UI-016"} else 14
            corners_to_alpha(Image.open(f), thr=thr).save(target, "WEBP",
                                                         quality=QUALITY)
        elif f.suffix.lower() == ".webp":
            shutil.copy2(f, target)
        else:  # png/jpg → настоящий webp, а не переименованная копия
            Image.open(f).save(target, "WEBP", quality=QUALITY)
        out[key] = f"assets/ui/{key}.webp"
    return out


def gif_total_duration(im: Image.Image) -> int:
    """Суммарная длительность одного цикла анимированного файла, мс."""
    total = 0
    try:
        for i in range(im.n_frames):
            im.seek(i)
            total += im.info.get("duration", 100) or 100
    except EOFError:
        pass
    return total


def build_fx() -> dict[str, dict]:
    """fx/ → client/assets/fx; манифест несёт сетку кадров или флаг анимации."""
    out: dict[str, dict] = {}
    src_dir, dst_dir = SRC / "fx", DST / "fx"
    if not src_dir.is_dir():
        return out
    if dst_dir.is_dir():            # чистим устаревшие файлы
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(src_dir.iterdir()):
        if f.suffix.lower() not in (".webp", ".png", ".jpg"):
            continue
        key = f.name.split("_")[0]  # FX-006
        im = Image.open(f)
        if getattr(im, "is_animated", False):
            # покадрово в альфу → анимированный webp с прозрачностью
            frames, durs = [], []
            for i in range(im.n_frames):
                im.seek(i)
                frames.append(fx_to_alpha(im))
                durs.append(im.info.get("duration", 100) or 100)
            target = dst_dir / f"{key}.webp"
            frames[0].save(target, "WEBP", quality=QUALITY, save_all=True,
                           append_images=frames[1:], duration=durs, loop=0)
            out[key] = {"src": f"assets/fx/{key}.webp", "animated": True,
                        "dur": sum(durs), "w": im.width, "h": im.height}
        else:
            target = dst_dir / f"{key}.webp"
            fx_to_alpha(im).save(target, "WEBP", quality=QUALITY)
            cols, rows = FX_GRID.get(key, (1, 1))
            out[key] = {"src": f"assets/fx/{key}.webp", "cols": cols,
                        "rows": rows, "w": im.width, "h": im.height}
    return out


def build_frames() -> dict[str, str]:
    """frames/FRAME-<CLASS>-<rarity>.webp → client/assets/frames (концепция v2).

    Рамки уже с прозрачным окном (RGBA) — копируем с ресайзом до CARD_WIDTH.
    Исключение: RGB на чёрном фоне (генератор не отдал альфу) → black_to_alpha.
    """
    out: dict[str, str] = {}
    src_dir, dst_dir = SRC / "frames", DST / "frames"
    if not src_dir.is_dir():
        return out
    if dst_dir.is_dir():
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(src_dir.iterdir()):
        if not f.name.startswith("FRAME-") or f.suffix.lower() != ".webp":
            continue
        key = f.stem                       # FRAME-MCP-uncommon
        im = Image.open(f)
        if im.mode != "RGBA":
            im = black_to_alpha(im)        # чёрный фон → прозрачность
        if im.width > CARD_WIDTH:
            h = round(im.height * CARD_WIDTH / im.width)
            im = im.resize((CARD_WIDTH, h), Image.LANCZOS)
        target = dst_dir / f"{key}.webp"
        im.save(target, "WEBP", quality=QUALITY)
        out[key] = f"assets/frames/{key}.webp"
    return out


def main() -> None:
    DST.mkdir(parents=True, exist_ok=True)
    manifest = {
        "cards": build_cards(),
        "ui": build_ui(),
        "fx": build_fx(),
        "frames": build_frames(),
    }
    js = ("// сгенерировано art/build_client_assets.py — не редактировать\n"
          "window.ASSETS = " + json.dumps(manifest, ensure_ascii=False,
                                         indent=1) + ";\n")
    (DST / "manifest.js").write_text(js, encoding="utf-8")
    n_cards = len([k for k in manifest["cards"] if k != "_placeholder"])
    print(f"cards: {n_cards} (+placeholder), ui: {len(manifest['ui'])}, "
          f"fx: {len(manifest['fx'])}")
    total = (sum(1 for _ in DST.rglob("*.webp"))
             + sum(1 for _ in DST.rglob("*.png"))
             + sum(1 for _ in DST.rglob("*.gif")))
    size = sum(f.stat().st_size for f in DST.rglob("*") if f.is_file())
    print(f"итого файлов: {total}, вес: {size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
    # Жёсткое правило AGENTS.md §7: ни один ассет не уходит с чёрными краями.
    import subprocess
    import sys
    r = subprocess.run([sys.executable,
                        str(ROOT / "art" / "check_black_edges.py")])
    sys.exit(r.returncode)
