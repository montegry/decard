"""Серийная генерация day1 через GPTunneL MCP.
Читает batches/day1.txt, гоняет до 4 параллельных генераций,
скачивает результаты в art/assets и обновляет assets/manifest.json.
Идемпотентность: уникальный request_id на каждый запуск; при таймауте
повторяет тот же вызов с тем же request_id.
"""
import json, os, re, time, urllib.request, uuid
from gt import tool

ROOT = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(ROOT, 'assets', 'manifest.json')
LOG = os.path.join(ROOT, 'assets', 'batch_log.json')
MODEL = 'gpt-image-2.5-codex'
ALLOWED_AR = {"auto","1:1","5:4","4:5","4:3","3:4","3:2","2:3","16:9","9:16","21:9"}
AR_FIX = {"3:1": "21:9"}
CONCURRENCY = 4
POLL_SEC = 5

def parse_batch(path):
    items, cur_id, cur_lines = [], None, []
    with open(path, encoding='utf-8') as f:
        for line in f:
            m = re.match(r'^\[(.+?)\]\s*(.*)', line.rstrip())
            if m:
                if cur_id: items.append((cur_id, '\n'.join(cur_lines).strip()))
                cur_id, cur_lines = m.group(1), []
            elif cur_id and line.strip():
                cur_lines.append(line.rstrip())
    if cur_id: items.append((cur_id, '\n'.join(cur_lines).strip()))
    return items

def load_manifest():
    with open(MANIFEST, encoding='utf-8') as f:
        return json.load(f)

def save_manifest(man):
    with open(MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)

def save_log(state):
    with open(LOG, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)

def download(url, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    urllib.request.urlretrieve(url, path)

def main():
    man = load_manifest()
    by_id = {it['id']: it for it in man['items']}
    batch = parse_batch(os.path.join(ROOT, 'batches', 'day1.txt'))
    todo = [(i, p) for i, p in batch if by_id.get(i, {}).get('status') != 'done']
    state = {'done': 0, 'failed': 0, 'running': 0, 'total': len(todo),
             'charged_rub': 0, 'errors': []}
    save_log(state)
    running = {}  # gid -> (item_id, prompt, request_id, file_path)

    def launch(item_id, prompt):
        it = by_id[item_id]
        ar = AR_FIX.get(it['aspect_ratio'], it['aspect_ratio'])
        if ar not in ALLOWED_AR: ar = 'auto'
        q = tool('lab_quote', {"model_id": MODEL, "prompt": prompt,
                               "params": {"aspect_ratio": ar}, "count": 1})
        qs = q.get('structuredContent', q)
        if not qs.get('can_run'):
            state['errors'].append(f"{item_id}: quote blocked {qs.get('blocked_reason')}")
            state['failed'] += 1
            return None
        charge = qs['charge_rub']
        rid = f"decard-{item_id}-{uuid.uuid4().hex[:8]}"
        args = {"model_id": MODEL, "prompt": prompt,
                "params": {"aspect_ratio": ar}, "count": 1,
                "max_cost_rub": charge, "request_id": rid}
        try:
            r = tool('lab_generate', args)
        except Exception:
            time.sleep(10)
            r = tool('lab_generate', args)  # повтор с тем же request_id
        rs = r.get('structuredContent', r)
        gens = rs.get('generations') or []
        if not gens:
            state['errors'].append(f"{item_id}: no generation ids: {str(rs)[:200]}")
            state['failed'] += 1
            return None
        gid = gens[0]['id']
        state['charged_rub'] += charge
        ext = '.webp'
        path = os.path.join(ROOT, it['file'] + ext) if not it['file'].endswith('.webp') else os.path.join(ROOT, it['file'])
        it['request_id'] = rid
        it['generation_id'] = gid
        return gid, path

    idx = 0
    while idx < len(todo) or running:
        while idx < len(todo) and len(running) < CONCURRENCY:
            item_id, prompt = todo[idx]
            res = launch(item_id, prompt)
            idx += 1
            if res:
                gid, path = res
                running[gid] = (item_id, path)
                state['running'] = len(running)
                save_log(state); save_manifest(man)
        if not running:
            break
        time.sleep(POLL_SEC)
        for gid in list(running):
            try:
                g = tool('lab_get_generation', {"id": gid})
                gs = g.get('structuredContent', g)
            except Exception as e:
                continue
            st = gs.get('status')
            item_id, path = running[gid]
            if st == 'done':
                url = gs['results'][0]['url']
                try:
                    download(url, path)
                    by_id[item_id]['status'] = 'done'
                    by_id[item_id]['file'] = os.path.relpath(path, ROOT).replace('\\', '/')
                    state['done'] += 1
                except Exception as e:
                    state['errors'].append(f"{item_id}: download failed {e}")
                    state['failed'] += 1
                    by_id[item_id]['status'] = 'failed'
                del running[gid]
            elif st == 'failed':
                by_id[item_id]['status'] = 'failed'
                state['failed'] += 1
                state['errors'].append(f"{item_id}: generation failed {str(gs)[:200]}")
                del running[gid]
            state['running'] = len(running)
            save_log(state); save_manifest(man)
    save_log(state); save_manifest(man)
    print('FINISHED', json.dumps(state, ensure_ascii=False))

if __name__ == '__main__':
    main()
