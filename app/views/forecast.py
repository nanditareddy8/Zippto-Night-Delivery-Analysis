"""Bonus: next 4 weeks, and whether nights build a habit."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import DAY, NIGHT, band, lakh, line_labels, load, note, page, results, show, table, table_file, trend

res, f = results(), load()
fc, wk, bt = table_file("bonus_forecast_daily"), table_file("bonus_forecast_weekly"), table_file("bonus_forecast_backtest")
t = res["forecast"]["trend"]
page("Night orders have levelled off below break-even",
     f"Expect about {wk.forecast.mean():,.0f} night orders a week for the next 4 weeks. If nothing changes, that loses another {lakh(-wk.forecast_cm_after_store.sum())}. "
     f"With the ₹25 fee for everyone it loses {lakh(-wk.fee_cm_after_store.sum())}, so the fee alone is not enough.")
d = f[f.is_night & f.since_launch].groupby("order_date").size()
fig = go.Figure([band(fc.order_date, fc.lo80, fc.hi80, "80% range"),
                 go.Scatter(x=d.index, y=d.values, name="Actual", line=dict(color=DAY, width=2.5), hovertemplate="%{x|%d %b}: %{y}<extra></extra>"),
                 go.Scatter(x=fc.order_date, y=fc.forecast, name="Forecast", line=dict(color=NIGHT, width=2.5, dash="5px,3px"), hovertemplate="%{x|%d %b}: %{y:.0f}<extra></extra>")])
fig.update_yaxes(rangemode="tozero")
st.subheader("Night orders a day", anchor=False)
show(fig, 400, legend=True, key="fc", alt=f"Line chart of night orders a day. Actual: about {d.head(7).mean():.0f} a day in the first week and {d.tail(7).mean():.0f} in the latest. "
     f"Forecast: about {fc.forecast.tail(7).mean():.0f} a day four weeks from now.")
table(pd.DataFrame({"Week": wk.week.astype(str), "Night orders": wk.forecast, "Low": wk.lo80, "High": wk.hi80, "Per store each night": wk.orders_per_store_night,
                    "Result, no change": wk.forecast_cm_after_store, "Result, everyone pays ₹25": wk.fee_cm_after_store}),
      {"Per store each night": lambda v: f"{v:.1f}", "Result, no change": lakh, "Result, everyone pays ₹25": lakh})
note(f"The early fall came only from the free-delivery group ({t['free_delivery']['weekly_growth_pct']:.1f}% a week). Orders from users who pay ₹25 held steady "
     f"({t['control']['weekly_growth_pct']:+.1f}% a week, p = {t['control']['p']:.2f}).")

st.subheader("How the method was chosen", anchor=False)
table(pd.DataFrame({"Method": bt.method, "Average miss, daily": [f"{v:.1f}%" for v in bt.daily_error_pct], "Average miss, weekly": [f"{v:.1f}%" for v in bt.weekly_error_pct]}))
note(f"Each method forecast weeks 13 to 16 without seeing them. The simplest one won, so it is the one used: {res['forecast']['method'].lower()}. "
     "With only 8 weeks of history, a season or a festival could still change the picture.")

st.header("Do nights build a habit?", anchor=False)
h = table_file("bonus_habit").query("kind == 'night'")
fig = go.Figure([go.Scatter(x=g.week, y=g.back_pct, name=n, mode="lines+markers", line=dict(color=c, width=3), marker=dict(size=8), hovertemplate="Week %{x}: %{y:.0f}%<extra>" + n + "</extra>")
                 for k, n, c in (("free_delivery", "Free delivery", NIGHT), ("control", "Paid ₹25", DAY)) for g in [h[(h.experiment_group == k) & (h.week > 9)]]])
fig.update_yaxes(ticksuffix="%", range=[0, 50]).update_xaxes(dtick=1)
last = h[h.week == 16].set_index("experiment_group")
st.subheader("Week 9 night customers who ordered at night again", anchor=False)
show(line_labels(fig), 320, xtitle="Week", key="habit", alt="Line chart of week 9 night customers who ordered at night again. " +
     " ".join(trend(n, h[(h.experiment_group == k) & (h.week > 9)].week, h[(h.experiment_group == k) & (h.week > 9)].back_pct, "{:.0f}%".format) for k, n in (("free_delivery", "Free delivery"), ("control", "Paid ₹25"))))
st.markdown(f"For a small group, yes. About a third of the first week's night customers order at night in any later week, against {last.all_users_pct['control']:.0f}% of all users. "
            f"But that group is not growing, and free delivery did not make it more loyal: by week 16, {last.back_pct['free_delivery']:.0f}% came back with free delivery and {last.back_pct['control']:.0f}% without.")

st.header("Do night customers order more by day?", anchor=False)
b, cd = table_file("bonus_night_users_day_orders"), res["bonus_causal_day_orders"]
table(pd.DataFrame({"Customers": ["Never ordered at night", "Ordered at night"], "Day orders before launch": b.pre_day_orders, "Day orders since launch": b.post_day_orders,
                    "Change": b.change}), {c: (lambda v: f"{v:.2f}") for c in ("Day orders before launch", "Day orders since launch", "Change")})
st.markdown(f"No. Their daytime orders per person barely moved. In the experiment, free night delivery changed day orders by {cd['lift_pct']:+.1f}%, "
            f"which could easily be chance (p = {cd['p_value']:.2f}).")
