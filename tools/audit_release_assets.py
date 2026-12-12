# -*- coding: utf-8 -*-
"""Аудит полноты артов Decard перед релизом.

Проверяет исходники art/assets/cards и собранные client/assets/cards:
ID каталога, повторы ID и байтовые дубли, читаемость/размеры, кандидатов
на чёрные поля. Не изменяет изображения.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "art" / "assets" / "cards"
CLIENT = ROOT / "client" / "assets" / "cards"
CATALOG = ROOT / "data" / "card_catalog.json"


def black_edge_share(im: Image.Image) -> float:
    rgba = np.asarray(im.convert("RGBA"))
    h, w = rgba.shape[:2]
    bx, by = max(2, round(w * 0.02)), max(2, round(h * 0.02))
    mask = np.zeros((h, w), dtype=bool)
    mask[:by, :] = True
    mask[-by:, :] = True
    mask[:, :bx] = True
    mask[:, -bx:] = True
    ring = rgba[mask]
    rgb = ring[:, :3].astype(int)
    neutral = (rgb.max(axis=1) - rgb.min(axis=1)) <= 8
    bad = ((ring[:, 3] > 200) & (rgb.max(axis=1) < 20) & neutral)
    return float(bad.mean()) if len(ring) else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    catalog_doc = json.loads(CATALOG.read_text(encoding="utf-8"))
    catalog_ids = {int(c["id"]) for c in catalog_doc["cards"]}
    files = sorted(p for p in SOURCE.rglob("*")
                   if p.suffix.lower() in {".webp", ".png", ".jpg", ".jpeg"})
    by_id: dict[int, list[Path]] = defaultdict(list)
    hashes: dict[str, list[str]] = defaultdict(list)
    dimensions: Counter = Counter()
    invalid, black_candidates = [], []
    mtimes = []
    for path in files:
        match = re.match(r"^(\d+)_", path.name)
        if match:
            by_id[int(match.group(1))].append(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes[digest].append(str(path.relative_to(ROOT)))
        mtimes.append(path.stat().st_mtime)
        try:
            with Image.open(path) as im:
                im.load()
                dimensions[f"{im.width}x{im.height}"] += 1
                share = black_edge_share(im)
                if share > 0.05 and path.name != "PLACEHOLDER_generic.webp":
                    black_candidates.append({
                        "file": str(path.relative_to(ROOT)), "share": round(share, 4)})
        except Exception as exc:
            invalid.append({"file": str(path.relative_to(ROOT)), "error": str(exc)})
    client_ids = {int(p.stem) for p in CLIENT.glob("*.webp") if p.stem.isdigit()}
    source_ids = set(by_id)
    duplicate_ids = {str(cid): [str(p.relative_to(ROOT)) for p in paths]
                     for cid, paths in by_id.items() if len(paths) > 1}
    duplicate_images = [paths for paths in hashes.values() if len(paths) > 1]
    report = {
        "catalog_version": catalog_doc.get("version"),
        "catalog_cards": len(catalog_ids),
        "source_images": len(files),
        "source_card_ids": len(source_ids),
        "client_card_images": len(client_ids),
        "by_type": {d.name: len(list(d.glob("*.*")))
                    for d in sorted(SOURCE.iterdir()) if d.is_dir()},
        "missing_source_for_catalog": sorted(catalog_ids - source_ids),
        "missing_client_for_catalog": sorted(catalog_ids - client_ids),
        "extra_source_ids": sorted(source_ids - catalog_ids),
        "duplicate_ids": duplicate_ids,
        "exact_duplicate_images": duplicate_images,
        "invalid_images": invalid,
        "dimensions": dict(dimensions),
        "black_edge_candidates": black_candidates,
        "oldest_source": datetime.fromtimestamp(min(mtimes)).isoformat() if mtimes else None,
        "newest_source": datetime.fromtimestamp(max(mtimes)).isoformat() if mtimes else None,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    failed = bool(report["missing_source_for_catalog"]
                  or report["missing_client_for_catalog"]
                  or duplicate_ids or duplicate_images or invalid)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
