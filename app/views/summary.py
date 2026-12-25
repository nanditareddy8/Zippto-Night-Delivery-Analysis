"""The answer on one page."""
import plotly.graph_objects as go
import streamlit as st

from ui import NIGHT, DAY, lakh, load, note, page, results, rows, rupee, show, table_file, trend

f, res, be = load(), results(), results()["breakeven"]
s = f[f.since_launch]
n, d = s[s.is_night], s[~s.is_night]
night_cm, day_cm, night_total = n.contribution_margin.mean(), d.contribution_margin.mean(), n.contribution_margin.sum()

page("Midnight orders lose money. Free delivery makes it worse.",
     f"Zippto has delivered from midnight to 4 am for 8 weeks in 4 cities. Nights have lost {lakh(-night_total)} so far. "
     "The chart shows what one order earns, by the hour it was placed.")

# 24-hour chart: one bar per hour, zero line at the point where an order earns nothing
hourly = s.groupby("hour").contribution_margin.mean()
top, bottom = 104.0, -30.0
zero = 100 * top / (top - bottom)
bars = ""


def clock(h):
    return f"{h % 12 or 12} {'am' if h % 24 < 12 else 'pm'}"


for h, v in hourly.items():
    size = 100 * abs(v) / (top - bottom)
    y = zero if v < 0 else zero - size
    tip = f"{clock(h)} to {clock(h + 1)}: {rupee(v, 1)} per order"
    bars += (f'<i class="{"l" if h < 8 else "r" if h > 15 else ""}" tabindex="0" role="img" aria-label="{tip}" data-tip="{tip}" style="left:{h / 24 * 100:.2f}%;top:{y:.2f}%;height:{size:.2f}%;'
             f'background:{NIGHT if h < 4 else DAY}"></i>')
hours = "".join(f'<span class="hr" style="left:{h / 24 * 100:.2f}%">{t}</span>'
                for h, t in [(0, "12 am"), (6, "6 am"), (12, "12 pm"), (18, "6 pm")])
st.html(f"""<div class="day">
<div class="fig n"><b>{rupee(night_cm, 1)}</b><span>per night order, after paying to keep the stores open</span></div>
<div class="plot" role="group" aria-label="Margin per order by hour. Midnight to 4 am is below zero, 4 to 6 am is closed, 6 am to midnight is about 90 to 100 rupees.">
{bars}<div class="zero" style="top:{zero:.2f}%"></div>
<span class="z0" style="top:{zero:.2f}%">₹0</span><span class="shut" style="top:{zero:.2f}%">(Closed)</span>{hours}</div>
<div class="fig d"><b>{rupee(day_cm, 1)}</b><span>per day order</span></div></div>""")

a, b = st.columns(2, gap="large")
with a:
    st.header("Too few orders to pay for an open store", anchor=False)
    note(f"Orders per store each night. The white line is break-even, about {be['breakeven_orders_per_store_night']:.0f} orders.")
    c = table_file("econ_breakeven_city").sort_values("orders_per_store_night", ascending=False)
    rows([(r.city, f"{r.orders_per_store_night:.0f} of {r.breakeven_orders_per_store_night:.0f} needed", r.orders_per_store_night / 55 * 100,
           r.breakeven_orders_per_store_night / 55 * 100, NIGHT) for r in c.itertuples()])
with b:
    st.header("The free-delivery boost wore off", anchor=False)
    note("Extra night orders per user from free delivery, compared with users who paid ₹25.")
    w = table_file("exp_weekly_lift")
    fig = go.Figure(go.Scatter(x=w.week, y=w.lift_pct, mode="lines+markers+text", line=dict(color=NIGHT, width=3), marker=dict(size=9),
                               text=[f"{v + 0:+.0f}%" if i == 0 else "0%" if i == len(w) - 1 and abs(v) < .5 else "" for i, v in enumerate(w.lift_pct)],
                               textposition="top center", textfont=dict(color="#fff", size=16),
                               hovertemplate="Week %{x}: %{y:.1f}%<extra></extra>"))
    fig.update_yaxes(ticksuffix="%", range=[-6, 46], nticks=5)
    fig.update_xaxes(range=[8.6, 16.4], dtick=1)
    show(fig, 270, xtitle="Week", alt="Line chart. " + trend("Extra night orders from free delivery", w.week, w.lift_pct, lambda v: f"{v + 0:.0f}%"))

pl = res["plan"]
pc = table_file("econ_plan_city").set_index("city")
st.html(f"""<div class="call"><strong>Stop free night delivery, and run nights from 10 stores instead of 16.</strong>
<ul><li>Charge every night order the ₹25 fee.</li>
<li>Go from 4 night stores to 3 in Bengaluru and Mumbai, and to 2 in Gurugram and Hyderabad.</li>
<li>Check after 4 weeks. Close nights in any city that averages fewer than {pc.needed.max():.0f} orders per store each night.</li></ul></div>""")
note(f"If 90% of orders stay, this turns a {lakh(-night_total)} loss into a gain of about {lakh(pl['total_8wk'])} over 8 weeks, before refunds. "
     f"It beats closing nights if at least {pl['beats_closing_pct']['before_refunds']:.0f}% stay. The Margin page compares every option.")
