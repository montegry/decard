"""Шаг 3: перегенерация карт по промптам v2 (арт без рамки).
Очередь: model -> subagent -> mcp -> skill. Замена файлов в art/assets/cards/<cat>/.
Ограничение бюджета этого запуска: CHARGE_CAP_RUB (по договорённости с владельцем).
Резюмируемо: записи manifest со style='v2' и status='done' пропускаются.
"""
import json, os, re, time, urllib.request, uuid
from gt import tool

ROOT = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(ROOT, 'assets', 'manifest.json')
LOG = os.path.join(ROOT, 'assets', 'cards_v2_log.json')
MODEL = 'gpt-image-2.5-codex'
CHARGE_CAP_RUB = 1008         # остаток очереди: 126 генераций x 8 ₽
CONCURRENCY = 4
POLL_SEC = 5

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
    s = re.sub(r'\s*—.*$', '', s)
    return re.sub(r'[^0-9A-Za-zА-Яа-я]+', '_', s).strip('_')

man = json.load(open(MANIFEST, encoding='utf-8'))
by_id = {it['id']: it for it in man['items']}
queue = []
for cat in ['model', 'subagent', 'mcp', 'skill']:
    for cid, (head, prompt) in parse(os.path.join(ROOT, 'prompts', f'{cat}.txt')).items():
        it = by_id.get(cid)
        if it and it.get('style') == 'v2' and it.get('status') == 'done':
            continue  # уже сгенерировано в v2 (резюме)
        queue.append((cat, cid, head, prompt))

state = {'done': 0, 'failed': 0, 'charged_rub': 0, 'errors': [], 'stopped_by_budget': False}
running = {}
idx = 0

def save():
    json.dump(state, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(man, open(MANIFEST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

while idx < len(queue) or running:
    while idx < len(queue) and len(running) < CONCURRENCY:
        if state['charged_rub'] + 8 > CHARGE_CAP_RUB:
            state['stopped_by_budget'] = True
            break
        cat, cid, head, prompt = queue[idx]
        idx += 1
        q = tool('lab_quote', {"model_id": MODEL, "prompt": prompt,
                               "params": {"aspect_ratio": "3:4"}, "count": 1})
        qs = q.get('structuredContent', q)
        if not qs.get('can_run'):
            state['stopped_by_budget'] = True
            state['errors'].append(f"{cid}: quote blocked {qs.get('blocked_reason')}")
            break
        rid = f'cards2-{cid}-{uuid.uuid4().hex[:8]}'
        args = {"model_id": MODEL, "prompt": prompt, "params": {"aspect_ratio": "3:4"},
                "count": 1, "max_cost_rub": qs['charge_rub'], "request_id": rid}
        try:
            r = tool('lab_generate', args)
        except Exception:
            time.sleep(10)
            r = tool('lab_generate', args)
        gens = r.get('structuredContent', r).get('generations') or []
        if not gens:
            state['failed'] += 1
            state['errors'].append(f'{cid}: no ids')
            continue
        fname = f'{cid}_{slug(head)}.webp'
        path = os.path.join(ROOT, 'assets', 'cards', cat, fname)
        running[gens[0]['id']] = (cat, cid, head, fname, path)
        state['charged_rub'] += qs['charge_rub']
        save()
    if not running:
        break
    time.sleep(POLL_SEC)
    for gid in list(running):
        try:
            gs = tool('lab_get_generation', {"id": gid}).get('structuredContent', {})
        except Exception:
            continue
        cat, cid, head, fname, path = running[gid]
        st = gs.get('status')
        if st == 'done':
            try:
                urllib.request.urlretrieve(gs['results'][0]['url'], path)
                # замена: удалить старый файл этой карты, если имя изменилось
                it = by_id.get(cid) or {"id": cid, "category": cat}
                old = it.get('file')
                new_rel = os.path.relpath(path, ROOT).replace('\\', '/')
                if old and old != new_rel:
                    oldp = os.path.join(ROOT, old)
                    if os.path.exists(oldp):
                        os.remove(oldp)
                it.update({"id": cid, "category": cat, "title": re.sub(r'\s*—.*$', '', head),
                           "aspect_ratio": "3:4", "file": new_rel,
                           "prompt_file": f"prompts/{cat}.txt", "status": "done",
                           "style": "v2", "generation_id": gid})
                if cid not in by_id:
                    man['items'].append(it)
                    by_id[cid] = it
                state['done'] += 1
            except Exception as e:
                state['failed'] += 1
                state['errors'].append(f'{cid}: download failed {e}')
            del running[gid]
        elif st == 'failed':
            state['failed'] += 1
            state['errors'].append(f"{cid}: generation failed {str(gs)[:150]}")
            del running[gid]
        save()
save()
print('FINISHED', json.dumps(state, ensure_ascii=False)[:500])
