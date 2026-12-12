"""Генерация 16 рамок (4 класса x 4 редкости) по art/prompts/frames.txt.
Сохранение: art/assets/frames/FRAME-{CLASS}-{rarity}.webp
"""
import json, os, re, time, urllib.request, uuid
from gt import tool

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'assets', 'frames')
LOG = os.path.join(OUT, 'frames_log.json')
MODEL = 'gpt-image-2.5-codex'
RARITIES = {
    'common': 'silver-blue steel with soft blue-white enamel inlays',
    'uncommon': 'turquoise alloy with glowing teal crystal inlays',
    'rare': 'violet amethyst metal with glowing purple gem inlays',
    'legendary': 'molten gold with radiant amber gem inlays',
}

def parse_frames(path):
    items, cur_id, cur_lines = [], None, []
    with open(path, encoding='utf-8') as f:
        for line in f:
            m = re.match(r'^\[(.+?)\]', line.rstrip())
            if m:
                if cur_id: items.append((cur_id, '\n'.join(cur_lines).strip()))
                cur_id, cur_lines = m.group(1), []
            elif cur_id and line.strip():
                cur_lines.append(line.rstrip())
    if cur_id: items.append((cur_id, '\n'.join(cur_lines).strip()))
    return items

os.makedirs(OUT, exist_ok=True)
frames = parse_frames(os.path.join(ROOT, 'prompts', 'frames.txt'))
state = {'done': 0, 'failed': 0, 'charged_rub': 0, 'errors': [], 'items': {}}
running = {}
queue = []
for fid, prompt in frames:
    for rar, block in RARITIES.items():
        queue.append((f'{fid}-{rar}', prompt.replace('{RARITY}', block)))

idx = 0
while idx < len(queue) or running:
    while idx < len(queue) and len(running) < 4:
        name, prompt = queue[idx]
        idx += 1
        path = os.path.join(OUT, f'{name}.webp')
        if os.path.exists(path):
            state['done'] += 1
            continue
        rid = f'frames-{name}-{uuid.uuid4().hex[:8]}'
        try:
            r = tool('lab_generate', {"model_id": MODEL, "prompt": prompt,
                    "params": {"aspect_ratio": "3:4"}, "count": 1,
                    "max_cost_rub": 8, "request_id": rid})
        except Exception:
            time.sleep(10)
            r = tool('lab_generate', {"model_id": MODEL, "prompt": prompt,
                    "params": {"aspect_ratio": "3:4"}, "count": 1,
                    "max_cost_rub": 8, "request_id": rid})
        gens = r.get('structuredContent', r).get('generations') or []
        if not gens:
            state['failed'] += 1
            state['errors'].append(f'{name}: no ids')
            continue
        running[gens[0]['id']] = (name, path)
        state['charged_rub'] += 8
    if not running:
        break
    time.sleep(5)
    for gid in list(running):
        try:
            gs = tool('lab_get_generation', {"id": gid}).get('structuredContent', {})
        except Exception:
            continue
        name, path = running[gid]
        st = gs.get('status')
        if st == 'done':
            urllib.request.urlretrieve(gs['results'][0]['url'], path)
            state['done'] += 1
            state['items'][name] = gid
            del running[gid]
        elif st == 'failed':
            state['failed'] += 1
            state['errors'].append(f"{name}: generation failed {str(gs)[:150]}")
            del running[gid]
        json.dump(state, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(state, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('FINISHED', json.dumps(state, ensure_ascii=False)[:400])
