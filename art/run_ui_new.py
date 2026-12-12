"""Шаг 2: генерация новых UI-элементов UI-021..028 в art/assets/ui."""
import json, os, re, time, urllib.request, uuid
from gt import tool

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'assets', 'ui')
LOG = os.path.join(OUT, 'ui_new_log.json')
MODEL = 'gpt-image-2.5-codex'
# модель не знает 2:1 и 3:1 — ближайшее поддерживаемое 21:9
AR = {'UI-021': '21:9', 'UI-022': '21:9', 'UI-023': '21:9', 'UI-024': '21:9',
      'UI-025': '21:9', 'UI-026': '1:1', 'UI-027': '21:9', 'UI-028': '4:5'}

def parse(path):
    items, cur_id, cur_head, cur_lines = {}, None, None, []
    with open(path, encoding='utf-8') as f:
        for line in f:
            m = re.match(r'^\[(.+?)\]\s*(.*)', line.rstrip())
            if m:
                if cur_id: items[cur_id] = (cur_head, '\n'.join(cur_lines).strip())
                cur_id, cur_head, cur_lines = m.group(1), m.group(2), []
            elif cur_id and line.strip():
                cur_lines.append(line.rstrip())
    if cur_id: items[cur_id] = (cur_head, '\n'.join(cur_lines).strip())
    return items

def slug(s):
    s = re.sub(r'\s*[(:].*$', '', s)
    return re.sub(r'[^0-9A-Za-zА-Яа-я]+', '_', s).strip('_')

ui = parse(os.path.join(ROOT, 'prompts', 'ui.txt'))
queue = [(k, ui[k]) for k in sorted(ui) if k in AR]
state = {'done': 0, 'failed': 0, 'charged_rub': 0, 'errors': [], 'files': {}}
running = {}
idx = 0
while idx < len(queue) or running:
    while idx < len(queue) and len(running) < 4:
        uid, (head, prompt) = queue[idx]
        idx += 1
        path = os.path.join(OUT, f'{uid}_{slug(head)}.webp')
        if os.path.exists(path):
            state['done'] += 1
            continue
        rid = f'ui-{uid}-{uuid.uuid4().hex[:8]}'
        args = {"model_id": MODEL, "prompt": prompt, "params": {"aspect_ratio": AR[uid]},
                "count": 1, "max_cost_rub": 8, "request_id": rid}
        try:
            r = tool('lab_generate', args)
        except Exception:
            time.sleep(10)
            r = tool('lab_generate', args)
        gens = r.get('structuredContent', r).get('generations') or []
        if not gens:
            state['failed'] += 1
            state['errors'].append(f'{uid}: no ids')
            continue
        running[gens[0]['id']] = (uid, path)
        state['charged_rub'] += 8
    if not running:
        break
    time.sleep(5)
    for gid in list(running):
        try:
            gs = tool('lab_get_generation', {"id": gid}).get('structuredContent', {})
        except Exception:
            continue
        uid, path = running[gid]
        st = gs.get('status')
        if st == 'done':
            urllib.request.urlretrieve(gs['results'][0]['url'], path)
            state['done'] += 1
            state['files'][uid] = os.path.basename(path)
            del running[gid]
        elif st == 'failed':
            state['failed'] += 1
            state['errors'].append(f"{uid}: failed {str(gs)[:150]}")
            del running[gid]
        json.dump(state, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(state, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('FINISHED', json.dumps(state, ensure_ascii=False)[:400])
