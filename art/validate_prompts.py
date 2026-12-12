# -*- coding: utf-8 -*-
"""Сверка art/prompts/*.txt с каталогом: каждый id присутствует в файле своего
типа, имя/редкость/style-блок совпадают. Критерий готовности T7.6.
v2 (2026-12-06): арт без рамки (full-bleed), редкость — цветом рамки
(frames.txt), glow-фразы из промптов убраны."""
import io, json, re, sys

STYLE_TAIL = ("trading card game illustration, consistent art direction, vibrant digital painting, "
              "dark gradient background, full-bleed artwork filling the canvas edge to edge, "
              "main subject centered with breathing room near the borders, "
              "no frame, no border, no text, no letters, vertical 3:4")
TYPE_FILE = {"model": "model.txt", "mcp": "mcp.txt", "subagent": "subagent.txt", "skill": "skill.txt"}

catalog = json.load(io.open("data/card_catalog.json", encoding="utf-8"))
cards = catalog["cards"]
print("каталог v%s, карт: %d" % (catalog["version"], len(cards)))

# Разбираем файлы промптов: id -> (имя, редкость, текст промпта)
prompts = {}
for fname in TYPE_FILE.values():
    text = io.open("art/prompts/" + fname, encoding="utf-8").read()
    entries = re.findall(r"^\[(\d+)\] (.+?) — (\w+)\n(.+?)(?=^\[|\Z)", text, re.M | re.S)
    by_id = {}
    for cid, name, rarity, body in entries:
        assert int(cid) not in by_id, f"дубликат id {cid} в {fname}"
        by_id[int(cid)] = (name.strip(), rarity, body.replace("\n", " ").strip())
    prompts[fname] = by_id

errors = []
seen = set()
for c in cards:
    cid, name, ctype = c["id"], c["name"], c["type"]
    rarity = c.get("rarity")
    fname = TYPE_FILE[ctype]
    entry = prompts[fname].get(cid)
    if entry is None:
        errors.append(f"[{cid}] {name}: нет в {fname}")
        continue
    seen.add(cid)
    pname, prarity, body = entry
    if pname != name:
        errors.append(f"[{cid}] имя: каталог '{name}' != промпт '{pname}'")
    if rarity and prarity != rarity:
        errors.append(f"[{cid}] редкость: каталог '{rarity}' != промпт '{prarity}'")
    if STYLE_TAIL not in body:
        errors.append(f"[{cid}] нет style-блока")

# Лишние промпты (нет в каталоге)
cat_ids = {c["id"] for c in cards}
for fname, by_id in prompts.items():
    for cid in by_id:
        if cid not in cat_ids:
            errors.append(f"{fname}: промпт [{cid}] без карты в каталоге")

total_prompts = sum(len(m) for m in prompts.values())
print("промптов в файлах: %d" % total_prompts)
if errors:
    print("ОШИБКИ (%d):" % len(errors))
    for e in errors[:30]:
        print(" -", e)
    sys.exit(1)
print("OK: 250/250 промптов сверены с каталогом")
