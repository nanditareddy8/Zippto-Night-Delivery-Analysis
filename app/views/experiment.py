"""Free night delivery vs paying the fee."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import DAY, NIGHT, band, lakh, line_labels, note, page, results, rupee, show, table, table_file, trend

res = results()
rz, e = res["randomisation"], table_file("exp_results").set_index("metric")
itt = e.loc["Night orders per assigned user (Q12, ITT)"]
per_user = e.loc["Night CM per assigned user, before store cost"]
conv = e.loc["Night conversion (% of assigned users with >=1 night order)"]
page("Free delivery brought more orders, but the boost faded",
     f"Half of {rz['n_free_delivery'] + rz['n_control']:,} users got free night delivery. The rest paid ₹25.")
last = table_file("exp_weekly_lift").iloc[-1]
st.html(f"""<p style="margin:0;max-width:62ch;font-size:1.25rem;line-height:1.5"><strong style="color:{NIGHT}">Verdict: do not make night delivery free.</strong> It brought {itt.lift_pct:.1f}% more night orders but cut night margin per user by {abs(per_user.lift_pct):.0f}%, and by week {last.week:.0f} the boost was about {round(last.lift_pct) + 0:.0f}%.</p>""")

whole = e.loc["Total CM per assigned user, day + night, before store cost"]
c = st.columns(4)
c[0].metric("Night orders per user", f"{itt.lift_pct:+.1f}%", help=f"95% interval {itt.lift_lo:.1f}% to {itt.lift_hi:.1f}%")
c[1].metric("Night margin per user", f"-{abs(per_user.lift_pct):.0f}%", help="Before store cost")
c[2].metric("Day and night margin per user", rupee(whole["diff"], 1), help=f"95% interval {rupee(whole.diff_lo, 1)} to {rupee(whole.diff_hi, 1)}")
c[3].metric("Users who tried nights", f"{100 * conv['diff']:+.1f} points", help=f"Not significant, p = {conv.p_value:.2f}. The test could catch a change of about {res['conversion_mde_points']:.1f} points.")
note(f"Counting day orders too, each user given free nights brought in {rupee(-whole['diff'], 1)} less over 8 weeks. The range runs from {rupee(-whole.diff_hi, 1)} to {rupee(-whole.diff_lo, 1)}, so the size is uncertain.")

w = table_file("exp_weekly_lift")
st.header("Week by week", anchor=False)
fig = go.Figure([band(w.week, w.lift_lo, w.lift_hi, "95% interval"),
                 go.Scatter(x=w.week, y=w.lift_pct, name="Extra night orders", mode="lines+markers", line=dict(color=NIGHT, width=3), marker=dict(size=9),
                            hovertemplate="Week %{x}: %{y:.1f}%<extra></extra>")])
fig.update_yaxes(ticksuffix="%")
fig.update_xaxes(dtick=1)
show(fig, 380, xtitle="Week", legend=True, key="lift", alt="Line chart with a 95% interval. " + trend("Extra night orders from free delivery", w.week, w.lift_pct, lambda v: f"{v + 0:.0f}%"))
note(f"The boost fell about {abs(res['novelty_slope_pp_per_week']):.0f} points a week (p = {res['novelty_slope_p']:.3f}). "
     "By week 16 it is close to zero, though the interval still allows a small effect either way.")

l, r = st.columns(2, gap="large")
with l:
    st.subheader("Users ordering at night each week", anchor=False)
    a = table_file("exp_weekly_active")
    show(line_labels(go.Figure([go.Scatter(x=a.week, y=100 * a[k], name=n, mode="lines+markers", line=dict(color=col, width=3), marker=dict(size=8),
                               hovertemplate="Week %{x}: %{y:.1f}%<extra>" + n + "</extra>")
                    for k, n, col in (("free_delivery", "Free delivery", NIGHT), ("control", "Paid ₹25", DAY))]))
         .update_yaxes(ticksuffix="%", rangemode="tozero").update_xaxes(dtick=1), 320, xtitle="Week", key="active",
         alt="Line chart of users ordering at night each week. " + " ".join(trend(n, a.week, 100 * a[k], "{:.1f}%".format) for k, n in (("free_delivery", "Free delivery"), ("control", "Paid ₹25"))))
with r:
    st.subheader("If one policy applied to everyone", anchor=False)
    s = table_file("exp_rollout_scenarios")
    table(pd.DataFrame({"Policy": ["Everyone pays ₹25", "Free for everyone"], "Night orders": s.night_orders_8wk, "8-week result": s.night_cm_8wk,
                        "Per order": s.cm_per_night_order}), {"8-week result": lakh, "Per order": lambda v: rupee(v, 1)})
    note("Free delivery brings more orders but a bigger loss, because each order gives up ₹25.")

st.header("Did it work better in some cities?", anchor=False)
ct = table_file("exp_city")
table(pd.DataFrame({"City": ct.city, "Extra night orders": [f"{v:+.0f}%" for v in ct.lift_pct], "95% interval": [f"{a:.0f}% to {b:.0f}%" for a, b in zip(ct.lift_lo, ct.lift_hi)],
                    "Night margin per user": ct.margin_diff}), {"Night margin per user": lambda v: rupee(v, 1)})
note(f"The lifts look different, but the gaps between cities could be chance (p = {res['city_lift_heterogeneity_p']:.2f}). Free delivery lowered night margin in every city.")

st.header("Every measure", anchor=False)
NAMES = [("Users with a night order", 100, "%"), ("Night orders per user", 1, ""), ("Night orders per night customer", 1, ""), ("Night average order", 1, "₹"),
         ("Margin per night order", 1, "₹"), ("Night margin per user", 1, "₹"), ("Day orders per user", 1, ""), ("Day margin per user", 1, "₹"),
         ("Day and night margin per user", 1, "₹"),
         ("Night orders per user, variance-adjusted", 1, "")]


def val(v, m, u):
    return rupee(v, 1) if u == "₹" else f"{v * m:.1f}%" if u == "%" else f"{v:.3f}"


def gap(v, m, u):
    return f"{v * m:.1f} pts" if u == "%" else val(v, m, u)


table(pd.DataFrame([{"Measure": n, "Free delivery": val(x.treatment, m, u), "Paid ₹25": val(x.control, m, u), "Difference": gap(x["diff"], m, u),
                     "95% interval": f"{gap(x.diff_lo, m, u)} to {gap(x.diff_hi, m, u)}", "p": "<0.001" if x.p_value < .001 else f"{x.p_value:.2f}"}
                    for (n, m, u), (_, x) in zip(NAMES, e.iterrows())]))
note("Margins here are before store cost. Orders per night customer compares only people who chose to order, so read it as a description, not proof.")

st.header("Was the test fair?", anchor=False)
st.markdown(f"Yes, mostly. The groups are {rz['n_free_delivery']:,} and {rz['n_control']:,} users, close enough to an even split (p = {rz['srm_p']:.2f}). "
            "Before launch they ordered and spent about the same. There were small differences in how many were active and how long they had been customers, "
            f"but adjusting for them gives the same {res['regression_adjusted_itt']['lift_pct_vs_control']:.1f}% lift.")
st.markdown("It could still mislead in two ways: 8 weeks is short, and both groups share the same riders and stores.")
with st.expander("Balance before launch"):
    b = table_file("exp_balance")
    table(pd.DataFrame({"Measure": b.covariate, "Free delivery": b.free_delivery, "Paid ₹25": b.control, "p": b.p_value}),
          {"Free delivery": lambda v: f"{v:,.2f}", "Paid ₹25": lambda v: f"{v:,.2f}", "p": lambda v: f"{v:.3f}"})
