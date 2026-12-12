"""Дашборд баланса Decard (W2 / T2.2), Streamlit.

Запуск: streamlit run simulator/dashboard.py
Данные: data/balance_report.json (генерируется simulator/balance_report.py).

Разделы: сводка, таблица карт (win rate), ценность за каст,
матрица матчапов, детектор выбросов.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from dashboard_data import (
    extreme_matchups,
    load_report,
    outliers,
    summary,
    wr_by_cost,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "data" / "balance_report.json"

st.set_page_config(page_title="Decard — баланс", layout="wide")
st.title("Decard — дашборд баланса")

if not REPORT_PATH.exists():
    st.error(f"Нет отчёта: {REPORT_PATH}. Сначала запустите `python -m simulator.balance_report`.")
    st.stop()

report = load_report(REPORT_PATH)

# ------------------------------------------------------------- сводка
s = summary(report)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Партий", s["games"])
c2.metric("WR первого", f"{s['first_player_winrate']}%")
c3.metric("Длина (раундов)", s["avg_rounds"])
c4.metric("Ничьих", s["draws"])
c5.metric("Каталог", s["catalog_version"])
st.caption(
    f"seed={s['seed']} · прогон {s['duration_sec']}с · "
    f"deck-WR — каноническая метрика (AGENTS.md §4)"
)

cards = pd.DataFrame(report["cards"])

# ------------------------------------------------------------- таблица карт
st.header("Win rate по картам")
f1, f2, f3 = st.columns(3)
type_filter = f1.multiselect("Тип", sorted(cards["type"].unique()), default=sorted(cards["type"].unique()))
role_filter = f2.multiselect("Роль", sorted(cards["role"].unique()), default=sorted(cards["role"].unique()))
only_flagged = f3.checkbox("Только выбросы / сломанные")
view = cards[cards["type"].isin(type_filter) & cards["role"].isin(role_filter)]
if only_flagged:
    flagged_ids = {o["id"] for o in outliers(report)}
    view = view[view["id"].isin(flagged_ids)]
st.dataframe(
    view.style.format({"deck_wr": "{:.2f}", "played_wr": "{:.2f}"}),
    use_container_width=True,
    hide_index=True,
)

# ------------------------------------------------------------- ценность за каст
st.header("Ценность за каст")
st.caption("Средний deck-WR карт по стоимости; точки — разброс min..max")
cost_df = pd.DataFrame(wr_by_cost(report)).set_index("cost")
st.bar_chart(cost_df[["avg_deck_wr"]])
st.dataframe(cost_df, use_container_width=True)

# ------------------------------------------------------------- матчапы
st.header("Матрица матчапов")
names = {c["id"]: c["name"] for c in report["cards"]}
pick = st.selectbox("Карта", options=sorted(names, key=lambda i: names[i]), format_func=lambda i: names[i])
ext = extreme_matchups(report, pick)
m1, m2 = st.columns(2)
m1.subheader("Худшие матчапы")
m1.dataframe(pd.DataFrame(ext["worst"]), hide_index=True, use_container_width=True)
m2.subheader("Лучшие матчапы")
m2.dataframe(pd.DataFrame(ext["best"]), hide_index=True, use_container_width=True)

# ------------------------------------------------------------- детектор выбросов
st.header("Детектор выбросов")
out = outliers(report)
if out:
    st.dataframe(
        pd.DataFrame(out)[["id", "name", "cost", "deck_wr", "deviation", "stat_delta", "reasons"]],
        hide_index=True,
        use_container_width=True,
    )
else:
    st.success("Выбросов не найдено.")
