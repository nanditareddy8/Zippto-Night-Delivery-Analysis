"""Where the money goes, and what would fix it."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import DAY, P, NIGHT, SOFT, lakh, load, note, page, results, rows, rupee, show, table, table_file, unit_axis

NIGHTS, COST = 56, 2300
eb, be = table_file("econ_hour_band"), results()["breakeven"]
night = eb.iloc[0]
page(f"Keeping stores open costs {rupee(night.store_cost_per_order)} per night order",
     f"Before that cost a night order makes {rupee(night.cm_before_store_per_order, 1)}. The night fee is waived for half of users, riders cost more and baskets are smaller, "
     "so there is not enough left to pay for the store.")

BANDS = {b: b[2:] for b in eb.hour_band}
sel = st.segmented_control("Time of day", list(BANDS), format_func=BANDS.get, default=eb.hour_band[0], key="wf_band") or eb.hour_band[0]
r = eb[eb.hour_band == sel].iloc[0]
steps = [("Goods margin", r.goods_margin_per_order), ("Delivery fee", r.delivery_fee_per_order), ("Rider", -r.rider_per_order),
         ("Packaging", -r.packaging_per_order), ("Night store", -r.store_cost_per_order)]
steps = [s for s in steps if abs(s[1]) > .005]
fig = go.Figure(go.Waterfall(
    x=[s[0].replace(" ", "<br>").replace("Packaging", "Packing") for s in steps] + ["Left<br>over"], y=[s[1] for s in steps] + [0], measure=["relative"] * len(steps) + ["total"],
    text=[rupee(s[1], 1) for s in steps] + [rupee(r.cm_per_order, 1)], textposition="outside", textfont=dict(color="#fff", size=13), constraintext="none", textangle=0, cliponaxis=False,
    connector=dict(line=dict(color=SOFT, width=1)), increasing=dict(marker=dict(color=DAY)), decreasing=dict(marker=dict(color="#59648f", line=dict(color=DAY, width=1))),
    totals=dict(marker=dict(color=NIGHT if r.cm_per_order < 0 else "#ffffff")), hoverinfo="skip"))
unit_axis(fig, [-45, 165], "₹").update_yaxes(range=[-45, 165])
fig.update_xaxes(tickangle=0, tickfont_size=13)
show(fig, 400, key="waterfall", alt=f"Chart of one {BANDS[sel]} order. " + ", ".join(f"{n} {rupee(v, 1)}" for n, v in steps) + f". Left over: {rupee(r.cm_per_order, 1)}.")
note("Goods margin is 22% of the order value after discount. A night store costs ₹2,300 a night: 16 stores for 56 nights is ₹20.6 lakh.")
rf = table_file("econ_refund_sensitivity").set_index("day_night")
note(f"The cost sheet does not mention refunds, so they are not taken off. If they were, a night order would lose between {rupee(-rf.cm_goods_returned['Night'], 1)} (goods come back) "
     f"and {rupee(-rf.cm_goods_lost['Night'], 1)} (goods are lost). A day order would still make at least {rupee(rf.cm_goods_lost['Day'])}.")


# ---- what-if: uses how each experiment group actually behaved, scaled to all users in the city
@st.cache_data
def behaviour():
    f = load()
    n = f[f.since_launch & f.is_night]
    n = n.assign(before_store=n.net_revenue - n.rider_cost - n.packaging_cost).groupby("customer_id").before_store.agg(["count", "sum"])
    u = pd.read_parquet(P / "exp_assign.parquet")[["customer_id", "experiment_group"]].merge(
        pd.read_parquet(P / "customers.parquet")[["customer_id", "city"]], on="customer_id").join(n, on="customer_id").fillna({"count": 0, "sum": 0})
    g = u.groupby(["experiment_group", "city"]).agg(users=("customer_id", "count"), orders=("count", "sum"), margin=("sum", "sum")).reset_index()
    scale = g.city.map(u.groupby("city").size()) / g.users
    return g.assign(orders=g.orders * scale, margin=g.margin * scale)


pl, ov = results()["plan"], results()["store_overlap"]
st.header("What should Zippto do with nights?", anchor=False)
note(f"The 8-week result of each choice, before refunds. Where stores are cut, {100 * pl['keep']:.0f}% of orders are assumed to stay.")
op = table_file("econ_options")
top = op.before_refunds.abs().max()
rows([(o.option, lakh(o.before_refunds).replace(" ", "\u00a0").replace("-", "-\u2060") if o.before_refunds else "₹0", abs(o.before_refunds) / top * 100, None, NIGHT if o.before_refunds < 0 else DAY) for o in op.itertuples()])
note("Amber bars are losses and blue bars are gains.")
note(f"<b>Why not close nights?</b> Closing gives ₹0. The plan beats that if at least {pl['beats_closing_pct']['before_refunds']:.0f}% of night orders stay, or {pl['beats_closing_pct']['goods_returned']:.0f}% if refunded goods come back. "
     f"If every refund is written off, it needs {pl['beats_closing_pct']['goods_lost']:.0f}%, and closing would probably be better.")
note(f"<b>Why customers may move to another store.</b> When someone orders at night again, the order comes from a different store {ov['from_other_store_pct']:.0f}% of the time. "
     f"That is what you would see if any of a city's 4 stores can serve them. Delivery is just as fast either way, and just as punctual on busy nights as on quiet ones.")

st.header("Try your own plan", anchor=False)
note("It opens on the plan in the CFO memo. Change the stores, the orders kept or the costs and see the 8-week result.")
a, b, c = st.columns(3, gap="large")
fee = a.segmented_control("Night delivery fee", ["₹25", "Free"], default="₹25", key="sim_fee") or "₹25"
WEAK = ["Gurugram", "Hyderabad"]
strong = b.slider("Night stores in Bengaluru and Mumbai", 0, 4, 3, key="sim_strong")
weak = b.slider("Night stores in Gurugram and Hyderabad", 0, 4, 2, key="sim_weak")
kept = a.slider("Night orders kept in cities with fewer stores", 50, 100, 90, step=5, format="%d%%", key="sim_kept", disabled=strong == weak == 4)
rider = c.slider("Rider cost per night order", 45, 75, 58, format="₹%d", key="sim_rider")
store = c.slider("Cost to keep one store open for a night", 1500, 3000, COST, step=100, format="₹%d", key="sim_store")
g = behaviour()
g = g[g.experiment_group == ("control" if fee == "₹25" else "free_delivery")].copy()
g["margin"] -= (rider - 58) * g.orders
g["stores"] = [weak if c in WEAK else strong for c in g.city]
g["keep"] = g.stores.map(lambda n: 1.0 if n == 4 else 0.0 if n == 0 else kept / 100)
cost = g.stores * NIGHTS * store
g["result"] = g.margin * g.keep - cost
g["need"] = 100 * cost / g.margin
total, today = g.result.sum(), load().query("since_launch and is_night").contribution_margin.sum()
m1, m2 = st.columns(2)
m1.metric("Night result over 8 weeks", lakh(total))
m2.metric("What actually happened", lakh(today))
big = max(abs(g.result).max(), 1)
rows([(f"{r.city}, {r.stores} stores", f"{lakh(r.result)}, {r.orders * r.keep / (r.stores * NIGHTS):.0f} orders per store each night" if r.stores else "No nights, ₹0", abs(r.result) / big * 100, None, NIGHT if r.result < 0 else DAY)
      for r in g.sort_values("result", ascending=False).itertuples()])
cut = g[g.stores.between(1, 3)]
if len(cut):
    parts = [f"{r.city} {r.need:.0f}%" if r.need <= 100 else f"{r.city} cannot break even" for r in cut.sort_values("need").itertuples()]
    note("Share of night orders each city must keep to break even: " + ", ".join(parts) + ".")
if (g.orders * g.keep / (g.stores.clip(lower=1) * NIGHTS)).max() > pl["busiest_store_night"]:
    note(f"<b>Careful:</b> at least one city would average more orders per store than any store has ever handled in one night ({pl['busiest_store_night']}).")
sens = table_file("econ_cost_sensitivity").set_index("change").result
note(f"The memo plan stays above zero until riders cost about {rupee(pl['rider_cost_break_even'])} per order. If store costs rose 10% it would still make {lakh(sens.iloc[2])}. "
     f"If the goods margin were 10% lower it would only break even, so check that number first.")
note(f"Refunds are not included. They would cut the memo plan to {lakh(pl['total_goods_returned'])} if goods come back, or {lakh(pl['total_goods_lost'])} if they are written off. "
     "This also assumes people behave as they did in the experiment.")

st.header("By time of day and city", anchor=False)
bc = table_file("econ_band_city")
grid = bc.pivot(index="hour_band", columns="city", values="cm_per_order").reset_index()
table(grid.assign(hour_band=grid.hour_band.str[2:]).rename(columns={"hour_band": "Time of day"}), {c: (lambda v: rupee(v, 1)) for c in bc.city.unique()})
note("Margin per order after every cost. Only the night row is negative, and it is far worse in Gurugram and Hyderabad.")

st.header("By city", anchor=False)
ec = table_file("econ_city_day_night")
r1 = lambda v: rupee(v, 1)
table(pd.DataFrame({"City": ec.city, "Time": ec.day_night, "Orders": ec.orders, "Net revenue": ec.net_revenue_per_order, "Rider": ec.rider_per_order,
                    "Packaging": ec.packaging_per_order, "Night store": ec.store_cost_per_order, "Margin per order": ec.cm_per_order, "Total margin": ec.total_cm}),
      {"Net revenue": r1, "Rider": r1, "Packaging": r1, "Night store": r1, "Margin per order": r1, "Total margin": lakh})
note(f"Only {100 * be['share_store_nights_profitable']:.0f}% of the {be['store_nights']} store-nights since launch had enough orders to break even.")
