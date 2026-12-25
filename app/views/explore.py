"""Filter and drill into the orders."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import DAY, NIGHT, kpis, line_labels, load, note, page, rupee, show, table, trend, unit_axis

f = load()
page("Explore the orders", "Pick one option in each filter. Everything on this page updates.")

BANDS = {b: b[2:] for b in sorted(f.hour_band.unique())}  # '1 Night 00-04' -> 'Night 00-04'


def follow_city():
    """Picking a city at the top opens the drill-down on that city. Any other city can still be chosen there."""
    st.session_state.drill_city = st.session_state.city or "All cities"
    st.session_state.pop("drill_store", None)


c1, c2 = st.columns(2, gap="large")
city = c1.pills("City", sorted(f.city.unique()), selection_mode="single", key="city", on_change=follow_city)
bands = c2.pills("Time of day", list(BANDS), format_func=BANDS.get, selection_mode="single", key="band")
group = c1.pills("Experiment group", ["free_delivery", "control"], selection_mode="single", key="group",
                 format_func={"free_delivery": "Free delivery", "control": "Paid ₹25"}.get)
weeks = c2.slider("Weeks (night delivery started in week 9)", 1, 16, (9, 16), key="weeks")
note("Nothing selected means everything is included. Click a selected option again to clear it.")

every_city = f[f.week.between(*weeks)]
for col, picked in (("hour_band", bands), ("experiment_group", group)):
    if picked:
        every_city = every_city[every_city[col] == picked]
x = every_city[every_city.city == city] if city else every_city
if x.empty:
    st.info("No orders match these filters. Night orders only exist from week 9.")
    st.stop()

k = kpis(x)
cols = st.columns(6)
for c, (label, value, tip) in zip(cols, [
        ("Orders", f"{k['orders']:,}", None), ("GMV", f"₹{k['gmv'] / 1e7:,.2f} Cr", "Value of goods ordered, before discounts and refunds"),
        ("Average order", rupee(k["aov"]), None), ("Margin per order", rupee(k["cm"], 1), "After rider, packaging and night store cost"),
        ("Repeat rate", f"{k['repeat']:.1f}%", "Customers with 2 or more orders in this selection"),
        ("On time", f"{k['ontime']:.1f}%", "Night promise is 15 minutes, day promise is 10")]):
    c.metric(label, value, help=tip)

colour = {"Night": NIGHT, "Day": DAY}
w = x.groupby(["week", "day_night"]).agg(orders=("order_id", "count"), cm=("contribution_margin", "mean")).reset_index()
left, right = st.columns(2, gap="large")
with left:
    st.subheader("Orders each week", anchor=False)
    show(go.Figure([go.Bar(x=g.week, y=g.orders, name=n, marker_color=colour[n], hovertemplate="Week %{x}: %{y:,} orders<extra>" + n + "</extra>")
                    for n, g in w.groupby("day_night")]).update_layout(barmode="stack").update_xaxes(dtick=1), 320, xtitle="Week", legend=True, key="wk_orders",
         alt="Bar chart of orders each week. " + " ".join(trend(n, g.week, g.orders, "{:,}".format) for n, g in w.groupby("day_night")))
with right:
    st.subheader("Margin per order each week", anchor=False)
    show(unit_axis(line_labels(go.Figure([go.Scatter(x=g.week, y=g.cm, name=n, mode="lines+markers", line=dict(color=colour[n], width=3), marker=dict(size=8),
                               customdata=[rupee(v, 1) for v in g.cm], hovertemplate="Week %{x}: %{customdata}<extra>" + n + "</extra>") for n, g in w.groupby("day_night")]))
         .update_yaxes(rangemode="tozero").update_xaxes(dtick=1), w.cm, "₹"), 320, xtitle="Week", key="wk_margin",
         alt="Line chart of margin per order each week. " + " ".join(trend(n, g.week, g.cm, lambda v: rupee(v, 1)) for n, g in w.groupby("day_night")))

st.header("Drill down", anchor=False)
note("Choose any city to see its stores, then a store to see its hours. The time, group and week filters above still apply.")
METRICS = {"cm": "Margin per order", "orders": "Orders", "gmv": "GMV", "aov": "Average order", "repeat": "Repeat rate", "ontime": "On time"}
a, b, c = st.columns(3)
metric = a.selectbox("Measure", list(METRICS), format_func=METRICS.get, key="metric")
pick_city = b.selectbox("City", ["All cities"] + sorted(f.city.unique()), key="drill_city")
sub, dim = every_city, "city"
if pick_city != "All cities":
    sub, dim = every_city[every_city.city == pick_city], "store_id"
pick_store = c.selectbox("Store", ["All stores"] + (sorted(sub.store_id.unique()) if dim == "store_id" else []),
                         disabled=dim == "city", key="drill_store")
if dim == "store_id" and pick_store != "All stores":
    sub, dim = sub[sub.store_id == pick_store], "hour"
g = pd.DataFrame([{"key": key, **kpis(part)} for key, part in sub.groupby(dim)])

money, pct = metric in ("cm", "gmv", "aov"), metric in ("repeat", "ontime")
labels = [f"{h:02d}:00" for h in g.key] if dim == "hour" else g.key
text = [rupee(v, 1 if metric == "cm" else 0) if money else f"{v:.1f}%" if pct else f"{v:,.0f}" for v in g[metric]]
fig = go.Figure(go.Bar(x=labels, y=g[metric], text=text, textposition="outside" if len(g) < 9 else "none", cliponaxis=False,
                       textfont=dict(color="#fff"), marker_color=[NIGHT if metric == "cm" and v < 0 else DAY for v in g[metric]],
                       customdata=text, hovertemplate="%{x}: %{customdata}<extra></extra>"))
unit_axis(fig, g[metric], "₹" if money else "%" if pct else "")
fig.update_xaxes(type="category")
show(fig, 360, key="drill", alt=f"Bar chart of {METRICS[metric]}. " + ", ".join(f"{k} {t}" for k, t in zip(labels, text)) + ".")
table(g.rename(columns={"key": {"city": "City", "store_id": "Store", "hour": "Hour"}[dim], **METRICS}).assign(**({"Hour": labels} if dim == "hour" else {})),
      {"GMV": rupee, "Average order": rupee, "Margin per order": lambda v: rupee(v, 1), "Repeat rate": lambda v: f"{v:.1f}%", "On time": lambda v: f"{v:.1f}%"})
