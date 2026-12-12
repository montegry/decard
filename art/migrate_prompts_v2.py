# -*- coding: utf-8 -*-
"""Миграция art/prompts/{model,mcp,subagent,skill}.txt на концепцию v2 (2026-12-06):
арт рисуется БЕЗ рамки (full-bleed), рамка накладывается клиентом поверх,
редкость кодируется цветом рамки (art/prompts/frames.txt), а не свечением арта.
Меняет только общий style-блок и glow-фразы; описания карт не трогает."""
import io, os

ROOT = os.path.dirname(os.path.abspath(__file__))

OLD_STYLE = ("trading card game illustration, consistent art direction, vibrant digital painting, "
             "dark gradient background, space reserved at bottom for name/stats, ornate golden frame, "
             "no text, no letters, vertical 3:4")
NEW_STYLE = ("trading card game illustration, consistent art direction, vibrant digital painting, "
             "dark gradient background, full-bleed artwork filling the canvas edge to edge, "
             "main subject centered with breathing room near the borders, "
             "no frame, no border, no text, no letters, vertical 3:4")

GLOWS = [
    "soft blue-white common glow",
    "turquoise uncommon glow",
    "violet rare glow",
    "golden legendary glow",
]
NEUTRAL_GLOW = "subtle thematic glow accent"

V2_NOTE = ("# v2 (2026-12-06): арт без рамки, full-bleed; рамка накладывается клиентом.\n"
           "# Редкость — цветом рамки (см. frames.txt), свечение арта больше её не кодирует.\n")

for fname in ("model.txt", "mcp.txt", "subagent.txt", "skill.txt"):
    path = os.path.join(ROOT, "prompts", fname)
    text = io.open(path, encoding="utf-8").read()
    n_style = text.count(OLD_STYLE)
    text = text.replace(OLD_STYLE, NEW_STYLE)
    n_glow = 0
    for g in GLOWS:
        n_glow += text.count(g)
        text = text.replace(g, NEUTRAL_GLOW)
    if not text.startswith("# v2"):
        text = V2_NOTE + text
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"{fname}: style-блоков заменено {n_style}, glow-фраз {n_glow}")

print("миграция v2 завершена")
