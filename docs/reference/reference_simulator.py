#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЭТАЛОННЫЙ СИМУЛЯТОР Decard v0.2.0
Грунд-трус для калибровки нового движка (game_core).
Критерий приёмки T1.2/T1.3: на seed=7, N=3000 воспроизводит:
  first-player winrate = 75.4% ± 1.5%
  avg game length      = 7.8 ± 0.3 ходов
Запуск: python reference_simulator.py [--games N] [--seed S]
Выход: data/balance_report.json
"""
import json, copy, random, statistics, argparse
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
CATALOG = json.load(open(BASE / "card_catalog.json", encoding="utf-8"))["cards"]

class Player:
    def __init__(self, deck, rng):
        self.rng = rng
        self.deck = deck[:]; rng.shuffle(self.deck)
        self.hand = [self.deck.pop() for _ in range(3)]
        self.board = []
        self.hp = 25

def cast_spell(c, me, opp, rng, value):
    s = c["spell"]; kind = s["kind"]
    cell = value[c["id"]]
    if kind == "draw":
        n = 0
        for _ in range(s["n"]):
            if me.deck: me.hand.append(me.deck.pop()); n += 1
        cell[1] += n
    elif kind == "burn":
        killable = [b for b in opp.board if b["card"]["health"] <= s["dmg"]]
        if opp.hp <= s["dmg"] or not killable:
            opp.hp -= s["dmg"]; cell[1] += s["dmg"]
        else:
            t = max(killable, key=lambda b: b["card"]["cost"]); opp.board.remove(t)
            cell[1] += s["dmg"]
    elif kind == "buff":
        if not me.board: return False
        t = max(me.board, key=lambda b: b["card"]["attack"])
        t["card"]["attack"] += s["atk"]; t["card"]["health"] += s["hp"]
        cell[1] += s["atk"] + s["hp"]
    elif kind == "buff_all":
        if not me.board: return False
        for b in me.board:
            b["card"]["attack"] += s["atk"]; b["card"]["health"] += s["hp"]
        cell[1] += (s["atk"] + s["hp"]) * len(me.board)
    elif kind == "removal":
        if not opp.board: return False
        t = max(opp.board, key=lambda b: b["card"]["cost"])
        opp.board.remove(t); cell[1] += t["card"]["cost"]
    return True

def play_game(deck0, deck1, rng, value, max_turns=60):
    P = [Player(deck0, rng), Player(deck1, rng)]
    played = [{}, {}]
    for turn in range(1, max_turns + 1):
        for pi in (0, 1):
            me, opp = P[pi], P[1 - pi]
            mana = min(10, turn)
            if me.deck: me.hand.append(me.deck.pop())
            me.hand.sort(key=lambda c: -c["cost"])
            for c in list(me.hand):                 # 1) существа
                if "spell" in c: continue
                if c["cost"] <= mana:
                    mana -= c["cost"]; me.hand.remove(c)
                    me.board.append({"card": copy.deepcopy(c), "ready": "charge" in c["keywords"]})
                    played[pi][c["id"]] = played[pi].get(c["id"], 0) + 1
                    if "battlecry_draw" in c["keywords"] and me.deck:
                        me.hand.append(me.deck.pop())
            for c in list(me.hand):                 # 2) заклинания
                if "spell" not in c: continue
                if c["cost"] <= mana and cast_spell(c, me, opp, rng, value):
                    mana -= c["cost"]; me.hand.remove(c)
                    played[pi][c["id"]] = played[pi].get(c["id"], 0) + 1
            taunts = [b for b in opp.board if "taunt" in b["card"]["keywords"]]
            for b in [b for b in me.board if b["ready"]]:
                c = b["card"]
                if taunts:
                    t = taunts[0]; t["card"]["health"] -= c["attack"]
                    if t["card"]["health"] <= 0: opp.board.remove(t); taunts.remove(t)
                else:
                    if opp.board and rng.random() < 0.35:
                        t = rng.choice(opp.board); t["card"]["health"] -= c["attack"]
                        if t["card"]["health"] <= 0: opp.board.remove(t)
                    else:
                        opp.hp -= c["attack"]
                if opp.hp <= 0: return pi, turn, played
            for b in me.board: b["ready"] = True
    return None, max_turns, played

def run(N=3000, seed=7):
    rng = random.Random(seed)
    first = second = draws = 0; lengths = []
    card_stats = {}; value = defaultdict(lambda: [0, 0])
    for _ in range(N):
        pool = copy.deepcopy(CATALOG); rng.shuffle(pool)
        w, t, pl = play_game(pool[:20], pool[20:40], rng, value)
        lengths.append(t)
        if w == 0: first += 1
        elif w == 1: second += 1
        else: draws += 1
        for pi in (0, 1):
            for cid_, n in pl[pi].items():
                st = card_stats.setdefault(cid_, [0, 0]); st[0] += n; st[1] += n * (w == pi)
    for cid_, (played, _) in card_stats.items():
        if cid_ in value: value[cid_][0] = played
    rows = []
    for c in CATALOG:
        st = card_stats.get(c["id"], [0, 0])
        if st[0] < 30: continue
        r = {"name": c["name"], "type": c["type"], "cost": c["cost"],
             "played": st[0], "winrate": st[1] / st[0]}
        if "spell" in c:
            r["role"] = "spell:" + c["spell"]["kind"]
            casts = value[c["id"]][0]
            r["avg_value"] = round(value[c["id"]][1] / casts, 2) if casts else 0
        else:
            r["role"] = "creature"; r["stats"] = f'{c["attack"]}/{c["health"]}'
        rows.append(r)
    rows.sort(key=lambda r: -r["winrate"])
    report = {"games": N, "seed": seed, "catalog_version": "0.2.0",
              "first_player_winrate": first / N, "second_player_winrate": second / N,
              "avg_game_length": round(statistics.mean(lengths), 1), "cards": rows}
    out = BASE / "data"; out.mkdir(exist_ok=True)
    json.dump(report, open(out / "balance_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return report

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    r = run(a.games, a.seed)
    print(f"games={r['games']} seed={r['seed']}")
    print(f"first_player_winrate={r['first_player_winrate']:.3f} (эталон 0.754)")
    print(f"avg_game_length={r['avg_game_length']} (эталон 7.8)")
