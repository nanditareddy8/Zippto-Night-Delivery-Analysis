"""Plain-English question in, SQL and answer out."""
import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

from nl2sql import NotUnderstood, to_sql
from ui import DAY, NIGHT, amount, load, note, page, short, show, table, unit_axis, unit_of

page("Ask the data", "Type a question about orders. It becomes a database query you can read, change and run again. If part of a question is not understood, it says so instead of guessing.")
EXAMPLES = {"Margin by city at night": "margin by city for night orders since launch", "On time, night vs day": "on-time % night vs day since launch",
            "Night orders by week and group": "night orders by week and group", "Net GMV by city": "net gmv by city since launch",
            "Refund rate, night vs day": "refund rate night vs day since launch",
            "Best 3 stores at night": "top 3 stores by margin at night"}


COLOURS = {"Night": NIGHT, "Day": DAY, "free_delivery": NIGHT, "control": DAY}  # same meaning as every other page


def heading(col):
    """refund_rate_pct -> 'Refund rate (%)'"""
    text = col.replace("cm_per", "margin_per").replace("_pct", " (%)").replace("_", " ")
    text = (text[:1].upper() + text[1:]).replace("gmv", "GMV").replace("Gmv", "GMV").replace("Aov", "Average order value")
    return text + {"₹": " (₹)", " min": "utes"}.get(unit_of(col), "")


def places(values):
    """No decimals for whole numbers, otherwise two."""
    return 0 if (values.dropna() % 1 == 0).all() else 2


def use_example():
    if st.session_state.example:
        st.session_state.question = EXAMPLES[st.session_state.example]


st.session_state.setdefault("question", "margin by city for night orders since launch")
st.pills("Try one of these", list(EXAMPLES), key="example", on_change=use_example)
question = st.text_input("Your question", key="question")
if not question.strip():
    st.stop()
try:
    sql, meaning = to_sql(question)
except NotUnderstood as why:
    st.info(str(why))
    st.stop()
note(f"Read as: {meaning}")
with st.expander("The query"):
    sql = st.text_area("SQL", sql, height=150, label_visibility="collapsed", key=f"sql_{question}")
con = duckdb.connect()
con.register("orders_view", load())
con.execute("CREATE TABLE fact_orders AS SELECT * FROM orders_view")
con.unregister("orders_view")
con.execute("SET enable_external_access = false")  # visitors can edit the SQL, so it may only see this table
con.execute("SET lock_configuration = true")
try:
    out = con.sql(sql).df()
except Exception as err:
    st.error(f"That query did not run. {err}")
    st.stop()
dims = [c for c in out.columns if not pd.api.types.is_numeric_dtype(out[c]) or c in ("week", "hour")]
nums = [c for c in out.columns if c not in dims]
if 1 < len(out) <= 120 and dims and nums:
    shade = dims[1] if len(dims) > 1 else dims[0] if dims[0] in ("day_night", "experiment_group") else None
    y, unit = out[nums[0]], unit_of(nums[0])
    d = places(y)
    plot = out.assign(_label=[short(v, unit, d) for v in y], _full=[amount(v, unit, d) for v in y])
    fig = px.bar(plot, x=dims[0], y=nums[0], color=shade, barmode="group", color_discrete_map=COLOURS,
                 text="_label" if len(out) <= 8 else None, custom_data=["_full"],
                 color_discrete_sequence=[NIGHT, DAY, "#ffffff", "#59648f", "#c6cdec"])
    fig.update_traces(textposition="outside", textangle=0, textfont_color="#fff", cliponaxis=False, hovertemplate="%{x}: %{customdata[0]}")
    lo, hi = min(0, y.min()), max(0, y.max())
    unit_axis(fig, y, unit).update_yaxes(range=[lo * 1.15, hi * 1.15] if hi > lo else None)
    st.subheader(heading(nums[0]), anchor=False)
    said = [" ".join(str(r[c]) for c in dims) + " " + r["_full"] for _, r in plot.head(12).iterrows()]
    show(fig, 360, legend=len(dims) > 1, key="ask", alt=f"Bar chart of {heading(nums[0])}. " + ", ".join(said) + (". The table below has every value." if len(plot) > 12 else "."))
if len(out) > 1000:
    note(f"Showing the first 1,000 of {len(out):,} rows.")
    out = out.head(1000)
flags = [c for c in out.columns if pd.api.types.is_bool_dtype(out[c])]
table(out.astype({c: str for c in flags}), {c: (lambda v, u=unit_of(c), d=places(out[c]): amount(v, u, d)) for c in nums if c not in flags}, tall=True)
