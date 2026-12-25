"""Build report/Zippto_Night_Owl_Report.pdf and report/CFO_Memo.pdf from the pipeline outputs.

Results are read from outputs/, so they match the SQL. A few fixed inputs and descriptions
(cost-sheet rates, dates, the test-order count) are written in the text. Needs Microsoft Edge or Chrome for HTML -> PDF,
and the internet for the two web fonts (it falls back to Segoe UI or Arial).
Usage (from repo root):  python src/build_report.py
"""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, REP = ROOT / "outputs", ROOT / "report"
R = json.loads((OUT / "analysis_results.json").read_text())
A = {q: pd.read_csv(OUT / f"answer_{q}.csv") for q in [f"Q{i}" for i in range(1, 13)]}
E = pd.read_csv(OUT / "exp_results.csv").set_index("metric")
DN = pd.read_csv(OUT / "econ_day_night.csv").set_index("slice")
BAND = pd.read_csv(OUT / "econ_hour_band.csv")
CITY = pd.read_csv(OUT / "econ_city_day_night.csv")
BAL = pd.read_csv(OUT / "exp_balance.csv")
WL = pd.read_csv(OUT / "exp_weekly_lift.csv")
SCEN = pd.read_csv(OUT / "exp_rollout_scenarios.csv")
CS = pd.read_csv(OUT / "scenario_city_fee_consolidation.csv")
FW = pd.read_csv(OUT / "bonus_forecast_weekly.csv")
DID = pd.read_csv(OUT / "bonus_night_users_day_orders.csv")
FUN = pd.read_csv(OUT / "dq_funnel.csv")
SP = pd.read_csv(OUT / "dq_city_spellings.csv")
MIS = pd.read_csv(OUT / "dq_utc_night_misclassification.csv").iloc[0]
DUPS = pd.read_csv(OUT / "dq_duplicate_by_source.csv")
TRAP = pd.read_csv(OUT / "dq_refund_timestamp_trap.csv").iloc[0]
QSQL = (ROOT / "sql" / "03_questions.sql").read_text()


def inr(x, d=0):
    s = f"{abs(x):,.{d}f}"
    return ("-₹" if x < 0 and float(s.replace(",", "")) != 0 else "₹") + s


def lakh(x):
    """₹ lakh to one decimal, or two when it would round to a bare ₹0.1 or less."""
    return inr(x / 1e5, 1 if abs(x) >= 15000 else 2) + " lakh"


def table(df, fmt=None, cls=""):
    fmt = fmt or {}
    h = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in df.columns:
            v = r[c]
            if c in fmt:
                v = fmt[c](v)
            elif pd.isna(v):
                v = ""
            elif isinstance(v, float):
                v = f"{v:,.2f}"
            elif isinstance(v, int):
                v = f"{v:,}"
            cells.append(f"<td>{html.escape(str(v))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def definition(q):
    return re.search(rf"-- @q {q}\s*\n.*?-- Definition: (.+?)\n", QSQL, flags=re.S)[1]


def qsql(q):
    m = re.search(rf"-- @q {q}\s*\n(.*?)(?=\n-- @q |\Z)", QSQL, flags=re.S)
    body = "\n".join(l for l in m.group(1).strip().splitlines() if not l.startswith("--"))
    return f"<pre>{html.escape(body.strip())}</pre>"


# ---------------------------------------------------------------- key numbers
night, day = DN.loc["Night"], DN.loc["Day"]
q12 = A["Q12"].set_index("experiment_group")
itt = E.loc["Night orders per assigned user (Q12, ITT)"]
conv = E.loc["Night conversion (% of assigned users with >=1 night order)"]
freq = E.loc["Night orders per night customer (frequency, conditional)"]
aov = E.loc["Night AOV (GMV per night order)"]
vcm_o = E.loc["Night CM per night order, before store cost"]
vcm_u = E.loc["Night CM per assigned user, before store cost"]
dayo = E.loc["Day orders per assigned user (halo / cannibalisation)"]
be = R["breakeven"]
w9, w16 = WL.iloc[0], WL.iloc[-1]
late_lift = WL[WL.week >= 14]
loss_8wk = night.total_cm
fee_cost = -vcm_u["diff"] * q12.loc["free_delivery", "assigned_users"]
blr = CITY[(CITY.city == "Bengaluru") & (CITY.day_night == "Night")].iloc[0]
q7 = A["Q7"].iloc[0]
cs4 = CS[CS.night_stores == 4].set_index("city")
cs2 = CS[CS.night_stores == 2].set_index("city")
ra = R["regression_adjusted_itt"]
tot = E.loc["Total CM per assigned user, day + night, before store cost"]
HAB = pd.read_csv(OUT / "bonus_habit.csv")
hab16 = HAB[(HAB.kind == "night") & (HAB.week == 16)].set_index("experiment_group")
RS = pd.read_csv(OUT / "econ_refund_sensitivity.csv").set_index("day_night")
BC = pd.read_csv(OUT / "econ_band_city.csv")
XC = pd.read_csv(OUT / "exp_city.csv")
NF = pd.read_csv(OUT / "dq_if_not_fixed.csv")
BT = pd.read_csv(OUT / "bonus_forecast_backtest.csv")
TR = R["forecast"]["trend"]
bc_show = BC.pivot(index="hour_band", columns="city", values="cm_per_order").reset_index()
bc_show["hour_band"] = bc_show.hour_band.str[2:]
xc_show = pd.DataFrame({"City": XC.city, "Users": XC.users, "Lift in night orders": [f"{v:+.1f}%" for v in XC.lift_pct], "95% CI": [f"{a:.1f}% to {b:.1f}%" for a, b in zip(XC.lift_lo, XC.lift_hi)],
                        "Night margin per user (₹)": XC.margin_diff})

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Playpen+Sans:wght@600&family=Roboto:ital,wght@0,300;0,400;0,500;0,600;1,400&display=block');
@page { size: A4; margin: 12mm 14mm; }
* { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
body { font-family: Roboto, 'Segoe UI', Arial, sans-serif; color: #0c0e1b; font-size: 10pt; line-height: 1.42; margin: 0; }
.band { background: #0c0e1b; color: #c6cdec; border-radius: 2.5mm; padding: 3mm 6mm; margin-bottom: 4mm; display: flex; align-items: center; gap: 6mm; border-bottom: 1mm solid #ffb02e; }
.band img { height: 15mm; width: auto; margin: 0; } .band span { border-left: 1px solid #35384b; padding-left: 6mm; font-weight: 300; font-size: 11.5pt; line-height: 1.35; }
h1, h2, h3 { font-family: 'Playpen Sans', 'Segoe UI', Arial, sans-serif; font-weight: 600; line-height: 1.25; break-after: avoid; }
h1 { font-size: 18pt; margin: 0 0 1.5mm; } h2 { font-size: 13.5pt; margin: 7mm 0 2mm; border-bottom: 2px solid #ffb02e; padding-bottom: 1mm; }
h3 { font-size: 10.5pt; margin: 3.5mm 0 1mm; } p { margin: 1.2mm 0; } ul { margin: 1mm 0; padding-left: 5mm; } li { margin: 0.6mm 0; } b { font-weight: 600; }
.sub { color: #50566f; font-size: 9.5pt; margin-bottom: 3mm; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 3mm; font-size: 8.6pt; page-break-inside: avoid; }
th { background: #0c0e1b; color: #fff; font-weight: 500; } th, td { padding: 1.2mm 1.6mm; text-align: center; } td { border-bottom: 1px solid #d5d8e4; font-variant-numeric: tabular-nums; }
th:first-child, td:first-child, .text th, .text td { text-align: left; }
pre { background: #f4f5fa; border: 1px solid #dfe2ee; border-radius: 1mm; padding: 2mm; font-size: 7.6pt; white-space: pre-wrap; margin: 1mm 0 3mm; page-break-inside: avoid; }
img { width: 100%; margin: 1mm 0 2mm; page-break-inside: avoid; } .pair { display: flex; gap: 4mm; align-items: center; break-inside: avoid; } .half { flex: 1; min-width: 0; }
.box { border-left: 4px solid #5f6db0; background: #f1f3fb; padding: 2.5mm 3.5mm; margin: 2.5mm 0; page-break-inside: avoid; }
.warn { border-left-color: #ffb02e; background: #fff5e2; }
.pb { page-break-before: always; } .def { color: #50566f; font-size: 7.8pt; width: 36%; } .small { font-size: 8.5pt; color: #50566f; }
.kpis { display: flex; gap: 3mm; margin: 2mm 0 3mm; } .kpi { flex: 1; border: 1px solid #d5d8e4; border-radius: 1.5mm; padding: 1.6mm 3mm; }
.kpi b { display: block; font-size: 15pt; font-weight: 400; line-height: 1.3; } .kpi.n b { color: #b46900; } .kpi span { font-size: 8pt; color: #50566f; display: block; line-height: 1.3; }
"""

# ---------------------------------------------------------------- CFO memo (1 page)
PLAN = R["plan"]
PC = pd.read_csv(OUT / "econ_plan_city.csv").set_index("city")
OPT = pd.read_csv(OUT / "econ_options.csv")
SENS = pd.read_csv(OUT / "econ_cost_sensitivity.csv")
OV, SMALL, BEAT = R["store_overlap"], R["small_orders"], PLAN["beats_closing_pct"]
RULE = PC.needed.max()
city_plan = pd.DataFrame([
    [c, inr(CITY[(CITY.city == c) & (CITY.day_night == "Night")].iloc[0].cm_per_order, 1), f"4 to {r.stores:.0f}", f"{r.orders_per_store_now:.0f} to {r.orders_per_store_plan:.0f}",
     lakh(r.result_4_stores), lakh(r.result_plan), f"{r.keep_to_break_even_pct:.0f}%"] for c, r in PC.loc[["Bengaluru", "Mumbai", "Hyderabad", "Gurugram"]].iterrows()],
    columns=["City", "Margin per night order now", "Night stores", "Orders per store each night", "8 weeks: fee, 4 stores", "8 weeks: the plan", "Orders that must stay"])
memo = f"""
<h1>CFO memo: Night Owl (00:00-04:00) delivery</h1>
<div class="sub">To: CFO, Head of Growth &nbsp;·&nbsp; Re: 8 weeks of night delivery in 4 cities and the free-delivery test &nbsp;·&nbsp; Data: 316,981 cleaned delivered orders, 3 Aug - 22 Nov 2026</div>

<div class="box warn"><b>Decision: stop free night delivery, and run nights from 10 stores instead of 16.</b>
Charge the ₹25 night fee everywhere. Keep 3 night stores each in Bengaluru and Mumbai, and 2 each in Gurugram and Hyderabad. If 90% of orders stay, a {lakh(-loss_8wk)} loss becomes a <b>{lakh(PLAN['total_8wk'])} gain</b> over 8 weeks, before refunds.
<b>After 4 weeks, close nights in any city that averages fewer than {RULE:.0f} orders per store each night.</b></div>

{table(city_plan, cls="text")}

<h3>Evidence 1: Nights lose money because too many stores share too few orders.</h3>
<p>A night order loses <b>{inr(-night.cm_per_order, 1)}</b>. A day order makes {inr(day.cm_per_order, 1)}. Before store cost a night order still makes {inr(night.cm_before_store_per_order, 1)}, but the open store costs {inr(night.store_cost_per_order, 1)} per order.
Customers are not tied to one store: {OV['from_other_store_pct']:.0f}% of repeat night orders come from a different store than the last one, and arrive just as fast. So fewer stores should keep most orders.</p>

<h3>Evidence 2: Free delivery buys orders at a loss, and the lift faded.</h3>
<p>Free delivery raised night orders per user by <b>{itt.lift_pct:.1f}%</b> (95% CI {itt.lift_lo:.0f}% to {itt.lift_hi:.0f}%), with no clear increase in night customers.
The lift fell from <b>{w9.lift_pct:.0f}% in week 9 to {round(w16.lift_pct) + 0:.0f}% in week 16</b>. Counting day orders too, each user given free delivery brought in {inr(-tot['diff'], 1)} less margin (95% CI {inr(-tot.diff_hi, 1)} to {inr(-tot.diff_lo, 1)}).</p>

<h3>Evidence 3: Growth is partly right about the habit, but it is small and not growing.</h3>
<p>About a third of the first week's night customers order at night in any later week. But only {hab16.all_users_pct['control']:.0f}% of all users do, that share is flat, and night customers did not start ordering more by day.</p>

<h3>Why not simply close nights?</h3>
<p>Closing gives ₹0. The plan beats that if at least {BEAT['before_refunds']:.0f}% of night orders stay. Charging the fee but keeping all 16 stores would still lose {lakh(-PLAN['fee_only_8wk'])}.</p>

<h3>Risks</h3>
<ul>
<li><b>Orders may not move.</b> If nobody switches from a closed store, the plan loses {lakh(-PLAN['none_move_8wk'])}. That is still a smaller loss than today's, and the 4-week check would catch it. Gurugram is the closest call: at 90% it only just breaks even.</li>
<li><b>Refunds are not in the cost sheet.</b> The gain shrinks to {lakh(PLAN['total_goods_returned'])} if refunded goods come back. If all are written off, the plan loses {lakh(-PLAN['total_goods_lost'])} and closing would be better. Finance should confirm which is true.</li>
<li><b>Costs are planned, not billed.</b> The gain is gone if riders cost {inr(PLAN['rider_cost_break_even'])}, not ₹58, or goods margin is 20%, not 22%.</li>
<li><b>The test is short.</b> It covers 8 weeks and one season, and both groups shared riders and stores.</li>
</ul>
"""

# ---------------------------------------------------------------- full report
dq_issues = pd.DataFrame([
    ["Duplicate rows", "Same order_id twice. " + "; ".join(f"{r.dup_type}: {int(r.rows_removed):,}" for _, r in DUPS.iterrows()),
     f"{A['Q10'].duplicate_rows_removed[0]:,}", "Kept one row per order_id (the app copy when there is one). Checked first that no duplicate group disagrees on any field once time and city are normalised (0 conflicts)."],
    ["UTC and IST mixed", "legacy_pos writes created_at in UTC ('...Z'); app writes IST", f"{A['Q11'].utc_raw_rows[0]:,}",
     f"Added 05:30 before taking the hour. Without this, {int(MIS.night_rows_wrongly_day):,} night rows would count as day and {int(MIS.day_rows_wrongly_night):,} day rows as night."],
    ["City spellings", "13 variants: Bombay, mumbai, BLR, Bangalore, 'bengaluru ', Gurgaon, Hyd …", f"{int(SP[SP.city_raw != SP.city_clean].rows.sum()):,}",
     "Trimmed, lower-cased and mapped to 4 cities. Checked against stores.csv: 0 mismatches."],
    ["Test orders", "is_test=True, ids starting with T, customer C_TEST_QA, ₹1 GMV (all 3 flags agree)", "917 (900 after de-dup)", "Dropped."],
    ["Refunds as negative rows", "Status REFUNDED, id ending in -R, negative GMV, 20-100% of the order", f"{FUN.rows[4]:,} rows",
     f"Linked to the original order and used to reduce net GMV. Refunds are stamped about {TRAP.avg_hours_after_order:.0f} hours after the order: {int(TRAP.refunds_stamped_at_night):,} fall in 00:00-04:00 but only {int(TRAP.refunds_of_night_orders):,} belong to night orders, so night/day and week are taken from the order time."],
    ["Cancelled orders", "Status CANCELLED", f"{FUN.rows[5]:,}", "Excluded, because we analyse delivered orders only."],
], columns=["Issue", "What it looks like", "Rows affected", "Fix"])

answers = [
    ("Q1", "Delivered orders after cleaning (16 weeks)", f"<b>{A['Q1'].delivered_orders[0]:,}</b>"),
    ("Q2", "Net GMV by city since launch, ranked", " &gt; ".join(f"{r['rank']}. {r.city} {inr(r.net_gmv)}" for _, r in A["Q2"].iterrows())),
    ("Q3", "Night share of orders since launch", f"<b>{A['Q3'].night_share_pct[0]:.2f}%</b> ({int(A['Q3'].night_orders[0]):,} of {A['Q3'].orders_since_launch[0]:,})"),
    ("Q4", "AOV night vs day since launch", f"Night <b>{inr(A['Q4'].aov_gmv[0], 2)}</b> · Day <b>{inr(A['Q4'].aov_gmv[1], 2)}</b>"),
    ("Q5", "On-time % night vs day", f"Night <b>{A['Q5'].on_time_pct[0]:.2f}%</b> (15-min promise) · Day <b>{A['Q5'].on_time_pct[1]:.2f}%</b> (10-min promise)"),
    ("Q6", "Contribution margin per order", f"Night <b>{inr(A['Q6'].cm_per_order[0], 2)}</b> · Day <b>{inr(A['Q6'].cm_per_order[1], 2)}</b>"),
    ("Q7", "Most negative CM per night order", f"<b>{q7.city}</b> ({inr(q7.cm_per_night_order, 2)}); then " + ", ".join(f"{r.city} {inr(r.cm_per_night_order, 2)}" for _, r in A['Q7'].iloc[1:].iterrows())),
    ("Q8", "Night repeat rate", f"<b>{A['Q8'].night_repeat_rate_pct[0]:.2f}%</b> ({int(A['Q8'].repeat_customers[0]):,} of {A['Q8'].night_customers[0]:,} night customers)"),
    ("Q9", "Refund rate night vs day", f"Night <b>{A['Q9'].refund_rate_pct[0]:.2f}%</b> · Day <b>{A['Q9'].refund_rate_pct[1]:.2f}%</b>"),
    ("Q10", "Duplicate rows removed", f"<b>{A['Q10'].duplicate_rows_removed[0]:,}</b> ({A['Q10'].of_which_non_test[0]:,} if test orders are removed first)"),
    ("Q11", "Raw rows with UTC timestamps", f"<b>{A['Q11'].utc_raw_rows[0]:,}</b>"),
    ("Q12", "Night orders per assigned user", f"Free delivery <b>{q12.loc['free_delivery', 'night_orders_per_user']:.4f}</b> · Control <b>{q12.loc['control', 'night_orders_per_user']:.4f}</b> · Lift <b>{q12.loc['free_delivery', 'lift_pct']:.2f}%</b>"),
]
ans_tbl = "<table class='text'><thead><tr><th>#</th><th>Question</th><th>Answer</th><th>How it is counted</th></tr></thead><tbody>" + "".join(
    f"<tr><td>{q}</td><td>{t}</td><td>{a}</td><td class='def'>{html.escape(definition(q))}</td></tr>" for q, t, a in answers) + "</tbody></table>"

exp_show = E.reset_index()[["metric", "treatment", "control", "diff", "diff_lo", "diff_hi", "p_value", "lift_pct"]].copy()
# conversion as a percentage, orders per user to 3 decimals, rupees to 2
for i, m in enumerate(exp_show.metric):
    k, d, u = (100, 1, "%") if "conversion" in m else (1, 3, "") if "orders per" in m else (1, 2, "")
    for c in ("treatment", "control", "diff", "diff_lo", "diff_hi"):
        exp_show[c] = exp_show[c].astype(object)
        exp_show.loc[i, c] = f"{E.reset_index().loc[i, c] * k:.{d}f}{u}"
exp_show.columns = ["Metric", "Free delivery", "Control", "Diff", "95% CI low", "95% CI high", "p-value", "Lift %"]
pfmt = {"p-value": lambda v: "<0.001" if v < 0.001 else f"{v:.3f}", "Lift %": lambda v: "" if pd.isna(v) else f"{v:+.1f}%"}

band_show = BAND[["hour_band", "orders", "gmv_per_order", "discount_per_order", "net_revenue_per_order", "rider_per_order", "packaging_per_order", "store_cost_per_order", "cm_per_order", "total_cm"]]
band_show = band_show.set_axis(["Hours", "Orders", "GMV", "Discount", "Net revenue", "Rider", "Packaging", "Night store", "Margin", "Total margin"], axis=1)
cs_show = CS[["city", "night_stores", "night_orders_8wk", "orders_per_store_night", "vcm_per_order", "night_cm_8wk", "cm_per_night_order"]].set_axis(["City", "Night stores", "Orders in 8 weeks", "Orders per store-night", "Margin before store cost", "Night margin, 8 weeks", "Margin per night order"], axis=1)
bal_show = BAL.set_axis(["Before launch", "Free delivery", "Control", "Std diff", "p-value"], axis=1)
did_show = DID.assign(night_user=DID.night_user.map({True: "Night users", False: "Other users"})).set_axis(["Day orders per user", "Before launch", "After launch", "Change", "Change %"], axis=1)
fw_show = FW[["week", "forecast", "lo80", "hi80", "orders_per_store_night", "forecast_cm_after_store", "fee_cm_after_store"]].set_axis(["Week", "Orders", "Low (80%)", "High (80%)", "Orders per store-night", "Result, no change", "Result, fee for all"], axis=1)
bt_show = pd.DataFrame({"Method": BT.method, "Average miss, daily": [f"{v:.1f}%" for v in BT.daily_error_pct], "Average miss, weekly": [f"{v:.1f}%" for v in BT.weekly_error_pct]})

report = f"""
<h1>Zippto Night Owl: do midnight orders pay?</h1>
<div class="sub">Data analysis report · 16 weeks of orders (3 Aug to 22 Nov 2026), night delivery launched 28 Sep 2026 · SQL (DuckDB) and Python · results are generated by the code in this repository</div>
<div class="kpis">
<div class="kpi n"><b>{inr(night.cm_per_order, 1)}</b><span>contribution margin per night order</span></div>
<div class="kpi"><b>{inr(day.cm_per_order, 1)}</b><span>contribution margin per day order</span></div>
<div class="kpi n"><b>{lakh(-loss_8wk)}</b><span>night loss in 8 weeks</span></div>
<div class="kpi"><b>+{itt.lift_pct:.1f}%</b><span>free-delivery lift (8-week average)</span></div>
<div class="kpi"><b>{round(w16.lift_pct) + 0:.0f}%</b><span>lift in week 16</span></div>
</div>
{memo.split('</h1>', 1)[1].split('<div class="sub">', 1)[1].split('</div>', 1)[1]}

<h2 class="pb">1. Data quality (M1)</h2>
<p>Cleaning steps, in order: parse timestamps to IST → fix city names → remove duplicates → drop test orders → separate delivered orders, refunds and cancellations. The SQL is in <code>sql/01_clean.sql</code>, and every check is in <code>sql/02_data_quality.sql</code>, which writes <code>outputs/data_quality_log.md</code>.</p>
{table(dq_issues, cls="text")}
<h3>Row counts before and after cleaning</h3>
{table(FUN.rename(columns=str.capitalize))}
<h3>What each mistake would have cost</h3>
{table(NF.set_axis(["Mistake", "Answer that breaks", "Correct", "It would say"], axis=1), cls="text")}
<p class="small">One mistake at a time, with everything else cleaned properly.</p>
<p class="small">Other checks, all 0: delivered orders with GMV ≤ 0, discount greater than GMV, missing delivery minutes, orders from customers with no experiment group, night orders before launch, night orders at stores that are not night-enabled, orders before the customer signed up, and store-nights with no orders.
Two ordering choices matter. Timestamps are converted <i>before</i> removing duplicates, because the app and legacy_pos copies of the same order only match once both are in IST. Refunds are tied to the <i>order</i> time, not the refund time.</p>

<h2>2. Unit economics (M2)</h2>
<p>Margin build-up, taken from the cost sheet: GMV → minus discount → 22% gross margin on goods → plus delivery fee = <b>net revenue</b> → minus rider cost (by hour of the order) → minus ₹7 packaging → minus night store cost = <b>contribution margin</b>.
The night store cost is ₹2,300 for each night-enabled store for each night since launch: 16 stores × 56 nights = 896 store-nights, or {lakh(be['night_store_cost_total'])}. It is charged whether or not the store gets orders, and is spread over that night's orders.</p>
<img src="figures/fig_margin_waterfall.png">
{table(band_show, {'Hours': lambda v: v[2:], 'Total margin': lambda v: inr(v)})}
<p class="small">Rupees per order, except Orders and Total margin.</p>
<h3>Margin per order by hour band and city (₹)</h3>
{table(bc_show.rename(columns={"hour_band": "Hours"}))}
<div class="pair"><div class="half"><img src="figures/fig_city_night_cm.png"></div><div class="half"><img src="figures/fig_breakeven.png"></div></div>
<div class="box warn"><b>Are night orders margin-positive? No.</b> Before store cost they are positive ({inr(night.cm_before_store_per_order, 1)}). After store cost they are negative in every city.
The store cost per order depends only on volume: with 2,300 / {night.cm_before_store_per_order:.1f}, break-even needs {be['breakeven_orders_per_store_night']:.0f} orders per store-night, and the actual average is {be['avg_orders_per_store_night']:.1f}.
Bengaluru ({blr.orders / 224:.0f} orders per store-night) is close. Gurugram and Hyderabad (about 23) are far below.
If everyone paid the ₹25 fee, the margin before store cost would be {inr(vcm_o.control, 1)} and break-even would fall to {R['breakeven_with_fee']:.0f} orders per store-night.</div>
<p><b>If refunds counted.</b> The cost sheet leaves refunds out, so Q6 does too. If refunded goods come back and only the 22% margin is lost, a night order loses {inr(-RS.cm_goods_returned['Night'], 1)}. If the goods are written off, it loses {inr(-RS.cm_goods_lost['Night'], 1)}. A day order still makes {inr(RS.cm_goods_lost['Day'], 1)} or more, so the conclusion holds.</p>
<h3>What are the options?</h3>
<div class="pair"><div class="half"><img src="figures/fig_options.png"></div><div class="half"><p>The fee alone is not enough: with all 16 stores open, nights still lose {lakh(-PLAN['fee_only_8wk'])} in 8 weeks. The stores have to be fuller.</p>
<p><b>The plan</b> is the ₹25 fee with 3 stores each in Bengaluru and Mumbai and 2 each in Gurugram and Hyderabad. At 90% of orders kept it makes <b>{lakh(PLAN['total_8wk'])}</b> (95% CI {lakh(PLAN['lo'])} to {lakh(PLAN['hi'])}, sampling error only).</p></div></div>
{table(OPT.set_axis(["8-week night result (₹)", "Before refunds", "Refunded goods come back", "Refunded goods written off"], axis=1), {k: (lambda v: inr(v)) for k in ("Before refunds", "Refunded goods come back", "Refunded goods written off")})}
<p class="small">Uses how control users (who paid ₹25) behaved, scaled to all users in each city. Where stores are cut, 90% of orders are assumed to stay.</p>
<p><b>Why not simply close nights?</b> Closing gives ₹0. We found no sign that nights bring in extra day orders, so there is nothing to add on either side. The plan beats ₹0 if at least {BEAT['before_refunds']:.0f}% of night orders stay ({BEAT['goods_returned']:.0f}% if refunded goods come back). If every refund is written off it needs {BEAT['goods_lost']:.0f}%, and closing would probably be the better choice.
Most of the gain comes from Bengaluru and Mumbai. Gurugram and Hyderabad add only {lakh(PC.result_plan[['Gurugram', 'Hyderabad']].sum())} at 90%, so they are the first to close if orders do not move. If refunded goods come back and are counted, closing those two and running 3 stores in the others is already about as good as the plan. A 4-week trial is a cheap way to find out.</p>
<h3>Will customers move to another store?</h3>
<div class="pair"><div class="half"><img src="figures/fig_city_plan.png"></div><div class="half"><p>The data suggests they can. If each customer had their own store, repeat orders would come from the same one. Instead, across {OV['repeat_orders']:,} repeat night orders, <b>{OV['from_other_store_pct']:.0f}% came from a different store</b> than the customer's previous one. With 4 stores open, pure chance would give {OV['expected_if_any_store_pct']:.0f}%.</p>
<p>Those orders were not slower ({OV['minutes_other_store']:.1f} minutes, against {OV['minutes_same_store']:.1f} from the same store). Busy stores cope too: on-time delivery is {OV['on_time_busiest_fifth_pct']:.0f}% on the busiest fifth of store-nights and {OV['on_time_quietest_fifth_pct']:.0f}% on the quietest.</p></div></div>
<p>This is strong evidence, not proof. The data has no addresses, and no store has been closed yet. So the plan assumes 10% of orders are lost and has a rule for week 4: <b>close nights in any city that averages fewer than {RULE:.0f} orders per store each night</b> ({PC.needed_refunds_returned.max():.0f} if refunded goods come back and are counted). If nobody at all switched from a closed store, the plan would lose {lakh(-PLAN['none_move_8wk'])}, which is still better than today or the fee alone.</p>
<p><b>Why not 2 stores everywhere now?</b> On paper it makes more, but Bengaluru would average up to {PLAN['two_stores_orders_per_night']['Bengaluru']:.0f} orders a night in one store and Mumbai {PLAN['two_stores_orders_per_night']['Mumbai']:.0f}. The most any store has ever handled is {OV['busiest_store_night']}. With 3 stores the averages stay below that, so 2 is the next step only if 3 works.</p>
<h3>What if a cost is 10% worse than the cost sheet says?</h3>
{table(SENS.set_axis(["One change at a time", "Effect on the plan (₹)", "8-week result (₹)"], axis=1), {"Effect on the plan (₹)": lambda v: inr(v), "8-week result (₹)": lambda v: inr(v)})}
<p>The goods margin matters most: a drop from 22% to 19.8% uses up the whole gain. Riders could cost up to {inr(PLAN['rider_cost_break_even'])} per order before the plan stops paying. This leaves room for slightly longer trips from fewer stores.</p>
<p><b>Small free baskets.</b> With free delivery an order must be at least {inr(SMALL['free_delivery']['basket_to_cover_costs'])} after discount to cover the rider and packaging, and {SMALL['free_delivery']['loses_before_store_pct']:.0f}% of free-delivery night orders are smaller than that. With the fee it takes only {inr(SMALL['control']['basket_to_cover_costs'])}, and {SMALL['control']['loses_before_store_pct']:.0f}% fall short.</p>
<h3>City detail with the ₹25 fee, if every order stays (best case)</h3>
{table(cs_show, {'Orders in 8 weeks': lambda v: f'{v:,.0f}', 'Orders per store-night': lambda v: f'{v:.1f}', 'Night margin, 8 weeks': lambda v: inr(v)})}

<h2>3. Answers to the 12 questions (M3)</h2>
<p>All answers use cleaned, delivered orders. Night = 00:00-04:00 IST. Since launch = 28 Sep 2026 onwards. Each answer's SQL follows; the full table is in <code>outputs/answers.md</code>.</p>
{ans_tbl}
""" + "".join(f"<h3>{q} query</h3>{qsql(q)}" for q in ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8", "Q9", "Q10", "Q11", "Q12"]) + f"""

<h2>4. Experiment readout: free night delivery vs control (M4)</h2>
<h3>Was the randomisation sound?</h3>
<p>{R['randomisation']['n_free_delivery']:,} users got free delivery and {R['randomisation']['n_control']:,} were control, all assigned on 28 Sep. A sample-ratio test against 50/50 gives p = {R['randomisation']['srm_p']:.2f}, so the split is fine. City mix p = {R['randomisation']['city_mix_p']:.2f}.
The treatment was applied cleanly: every control night order paid ₹25 and every free-delivery night order paid ₹0.
Pre-launch behaviour is balanced on orders and GMV. There are small but significant differences in the share of users active before launch and in tenure (standardised differences of 0.03 or less).
A regression adjusting for pre-launch orders, activity, tenure and city gives the same effect: +{ra['effect']:.4f} orders per user (95% CI {ra['lo']:.4f} to {ra['hi']:.4f}), a {ra['lift_pct_vs_control']:.1f}% lift.</p>
{table(bal_show, {'p-value': lambda v: f'{v:.3f}', 'Std diff': lambda v: '' if pd.isna(v) else f'{v:+.3f}'})}
<h3>Effects since launch</h3>
{table(exp_show, pfmt)}
<p class="small">Methods: Welch t-tests on user-level outcomes, with % lift CIs by the delta method. Conversion uses a two-proportion z-test. AOV and margin per order are ratios computed per user, with delta-method SEs clustered by user. A user-level bootstrap with 2,000 resamples gives a {R['q12_bootstrap_lift_ci'][0]:.1f}% to {R['q12_bootstrap_lift_ci'][1]:.1f}% CI for the main lift, which agrees with the delta method. CUPED with pre-launch orders cut variance by less than 0.1%, because pre-launch day behaviour predicts night ordering poorly.</p>
<div class="pair"><div class="half"><img src="figures/fig_weekly_lift.png"></div>
<div class="half"><p><b>Novelty effect.</b> The lift is {w9.lift_pct:.0f}% in week 9 and {WL.iloc[1].lift_pct:.0f}% in week 10. From week 11 it settles around 10%, and by week 16 it is {round(w16.lift_pct) + 0:.0f}% (CI {w16.lift_lo:.0f}% to {w16.lift_hi:.0f}%).
A linear trend fits -{abs(R['novelty_slope_pp_per_week']):.1f} pp a week (p = {R['novelty_slope_p']:.3f}). The share of users ordering at night each week shows the same thing: the two groups are equal by week 16.
The 8-week average of {itt.lift_pct:.1f}% overstates the long-run effect.</p></div></div>
<div class="box"><b>What the results say.</b> Free delivery made existing night customers order more often (frequency {freq.lift_pct:+.1f}%) but there is no clear sign it brought in new night customers (conversion {conv.lift_pct:+.1f}%, p = {conv.p_value:.2f}) and did not change basket size (AOV {aov.lift_pct:+.1f}%, p = {aov.p_value:.2f}).
Each night order lost the ₹25 fee, so margin per night order before store cost fell from {inr(vcm_o.control, 1)} to {inr(vcm_o.treatment, 1)}, and night margin per assigned user fell {abs(vcm_u.lift_pct):.0f}%.
Even with the extra orders spreading the fixed store cost, a full rollout of free delivery loses {lakh(-SCEN.iloc[1].night_cm_8wk)} in 8 weeks, against {lakh(-SCEN.iloc[0].night_cm_8wk)} with the fee.</div>
<p><b>Counting everything.</b> Free delivery may have added a little day margin ({inr(E.loc['Day CM per assigned user']['diff'], 1)} per user, not significant). Taking day and night together, each free-delivery user still brought in {inr(-tot['diff'], 1)} less (95% CI {inr(-tot.diff_hi, 1)} to {inr(-tot.diff_lo, 1)}, p = {tot.p_value:.2f}). The direction is likely, but the size is uncertain.</p>
<h3>Does it differ by city?</h3>
{table(xc_show, {'Users': lambda v: f'{v:,}'})}
<p class="small">The lifts look different, but a test of whether the cities really differ gives p = {R['city_lift_heterogeneity_p']:.2f}, so the gaps could be chance. Night margin fell in every city, with confidence intervals that exclude zero.</p>
<h3>Could this result be wrong?</h3>
<ul>
<li><b>Novelty.</b> This is the biggest risk. The steady-state lift may be close to zero, and 8 weeks is too short to be sure.</li>
<li><b>Interference.</b> Both groups share the same stores and riders. Extra treatment orders could slow control deliveries or take rider capacity from them. The effect on volume is probably small, but the on-time comparison by group is not clean.</li>
<li><b>Pre-launch imbalance.</b> The groups differ slightly in the share of users active before launch. The adjusted estimate is the same, so this does not change the conclusion.</li>
<li><b>Metric choice.</b> Orders per assigned user (Q12) counts users who never open the app at night, which shrinks the absolute difference. The % lift is unaffected. The conditional frequency metric suffers from selection, so we report it as descriptive only.</li>
<li><b>Data cleaning.</b> If UTC rows were not converted, about {int(MIS.night_rows_wrongly_day + MIS.day_rows_wrongly_night):,} rows would land in the wrong window, and night counts by group would be wrong.</li>
<li><b>Multiple comparisons.</b> We report 9 metrics. The main result (p&lt;0.001) and the novelty slope (p = {R['novelty_slope_p']:.3f}) still hold after a Bonferroni correction. The total-margin result (p = {tot.p_value:.2f}) would not, so treat it as supporting evidence.</li>
<li><b>Conversion.</b> The test could reliably detect a change of about {R['conversion_mde_points']:.1f} percentage points in conversion. A smaller gain could have been missed.</li>
</ul>

<h2>5. Dashboard (M5)</h2>
<p>A Streamlit app (<code>app/streamlit_app.py</code>) built on the same cleaned table. It shows orders, GMV, AOV, margin per order, repeat rate and on-time %, filtered by city, hour band, week and experiment group.
You can drill down from city to store to hour. The first page gives the answer and the recommendation. Other pages cover margin (a waterfall, a time-of-day by city table, a comparison of every option, and a what-if for the fee, stores, orders kept, rider cost and store cost), the experiment, the forecast, data quality, the 12 answers, and an "ask the data" box that turns plain-English questions into SQL you can see, and refuses the ones it does not understand.</p>

<h2>6. Bonus analyses</h2>
<h3>Do night users order more during the day too?</h3>
{table(did_show)}
<p>No. From before launch to after, night users' day orders changed {R['bonus_did']['diff']:+.3f} per user compared with non-night users (95% CI {R['bonus_did']['diff_lo']:+.3f} to {R['bonus_did']['diff_hi']:+.3f}).
That comparison is observational. The experiment gives a cleaner test: free delivery, which raised night orders, did not significantly change day orders ({dayo.lift_pct:+.1f}%, CI {dayo.lift_lo:+.1f}% to {dayo.lift_hi:+.1f}%).
So nights do not pay for themselves through extra daytime orders.</p>
<h3>Do nights build a habit?</h3>
<p>For a small group, yes. Of the control customers who ordered at night in week 9, {hab16.back_pct['control']:.0f}% ordered at night in week 16, against {hab16.all_users_pct['control']:.0f}% of all control users. The share stays near a third in every week between, so it is not fading.
But the group is not growing, and free delivery did not strengthen it: {hab16.back_pct['free_delivery']:.0f}% of its week 9 customers came back in week 16.
Some of these people may simply always have been night shoppers, so this shows loyalty, not proof that the service created it.</p>
<h3>4-week night demand forecast</h3>
<img src="figures/fig_forecast.png">
{table(fw_show, {'Week': lambda v: int(v), 'Orders': lambda v: f'{v:,.0f}', 'Low (80%)': lambda v: f'{v:,.0f}', 'High (80%)': lambda v: f'{v:,.0f}', 'Result, no change': lambda v: inr(v), 'Result, fee for all': lambda v: inr(v)})}
<p>Night orders have levelled off. The early fall came only from the free-delivery group ({TR['free_delivery']['weekly_growth_pct']:.1f}% a week, p = {TR['free_delivery']['p']:.3f}). Control orders held steady ({TR['control']['weekly_growth_pct']:+.1f}% a week, p = {TR['control']['p']:.2f}). Charging everyone the fee shrinks the loss but does not remove it, which is why the store plan matters.</p>
{table(bt_show, cls="text")}
<p class="small">How the method was chosen: standing at the end of weeks 12, 13, 14 and 15, each method forecast the weeks up to 16 without seeing them. The simplest method had the smallest daily and weekly miss, so it is the one used. Ranges are 80% and combine day-to-day noise with the misses in this test. With only 8 weeks of history, a season or festival could change the picture.</p>
<h3>"Ask the data" chat</h3>
<p>The dashboard's Ask page turns questions like "margin by city for night orders since launch" into DuckDB SQL. It shows the SQL, which you can edit, then runs it and charts the result. It needs no API key. It says in plain words how it read the question, and if any word is not understood it refuses instead of guessing. <code>tests/test_ask.py</code> checks its answers against the 12 answers and separate pandas counts.</p>

<h2>7. AI judgment (M7)</h2>
<p>AI did most of the building in this project. Claude Code wrote the SQL, the Python, the dashboard and the first draft of this report. This section says what it did, how the work was checked, and where it went wrong.</p>
<h3>Where AI helped</h3>
<ul>
<li><b>Finding the mess.</b> Its profiling queries on 340k raw rows surfaced the 13 city spellings, the UTC rows tied to <code>source_system</code>, the test orders and the separate refund rows.</li>
<li><b>Building.</b> It wrote the cleaning SQL, the unit economics, the experiment statistics, the Streamlit app and the script that makes this PDF.</li>
</ul>
<h3>How the work was checked</h3>
<ul>
<li><b>All 12 answers were counted a second way.</b> <code>tests/test_independent.py</code> starts again from the raw CSV in pandas, uses none of the SQL tables, and gets the same 12 answers. AI wrote both versions, so a misread definition could still be in both. The definitions come from <code>questions.md</code> and the cost sheet.</li>
<li><b>15 data checks</b> in <code>tests/test_pipeline.py</code>. One of them confirms that the store cost shared across orders adds back to 896 store-nights × ₹2,300.</li>
<li><b>Two methods for the main experiment result.</b> The delta-method and bootstrap confidence intervals agree, and so does the estimate adjusted for pre-launch differences.</li>
<li><b>Looking at the output.</b> The dashboard was opened in a browser and the charts were viewed as images. Both turned up mistakes that the code had not reported.</li>
<li><b>A person using the dashboard.</b> Clicking through the Explore page showed that picking one city hid the others in the drill-down. It was fixed, and a test now covers it.</li>
</ul>
<h3>Where AI was wrong</h3>
<div class="box warn"><b>Its first recommendation rested on a guess.</b> AI's first memo said to cut every city to 2 night stores at once, using a model where every order stays. It did not say how many had to stay, or that with the ₹25 fee Bengaluru already makes money with 4 stores. This showed up only when it was asked to go back over every section and say what could be better. Its first correction was wrong too: it said to leave Bengaluru and Mumbai alone, although the same model shows 2 stores could pay there. The next version cut only the two weak cities. It also never compared the plan with closing nights, or checked whether customers use more than one store. When those checks were added, they changed the advice again: 3 stores in the two bigger cities, 2 in the others, and a clear rule for closing.</div>
<p style="break-after:avoid"><b>Mistakes a person caught by using the dashboard.</b> AI's tests passed on both of these.</p>
<ul>
<li><b>A phone menu that was hard to use.</b> AI built it as a row of tabs that had to be dragged sideways, so some pages were out of sight. It is now one Menu button that lists every page.</li>
<li><b>Sections nobody asked for.</b> AI had added two drop-downs to the Data page, a raw log of every check and a list of city spellings. The person asked whether the brief needed them. It did not, so they were removed. The checks are still in the repo.</li>
</ul>
<p>Other mistakes that were found and fixed:</p>
<ul>
<li><b>A forecast that lost to a simple guess.</b> The first forecast used a trend line and reported a 4.4% error, which sounded good. Nobody had compared it with just repeating last week. In a wider test on past weeks the trend missed by {BT.daily_error_pct[0]:.1f}% a day and repeating last week by {BT.daily_error_pct[1]:.1f}%. It had also blamed a general decline that came only from the free-delivery group.</li>
<li><b>A chat that answered anything.</b> Asked "What is the weather?", the Ask page returned a count of orders. It now refuses questions it does not understand.</li>
<li><b>A conclusion that went too far.</b> The first draft said nights do not build a habit. Following the week 9 customers showed a small loyal group, so the wording was corrected.</li>
<li><b>A typed number.</b> AI entered 93,291 as the number of rows with a misspelled city. Adding up the counts gave {int(SP[SP.city_raw != SP.city_clean].rows.sum()):,}. The dashboard now calculates it.</li>
<li><b>This section.</b> AI's first draft described checks that had not happened. It was rewritten to match what was done.</li>
</ul>
<p><b>A trap that was avoided.</b> An early query showed night-hour rows from before launch. They were refunds, stamped about {TRAP.avg_hours_after_order:.0f} hours after the original order. Sorting refunds by their own time would have put {int(TRAP.refunds_stamped_at_night):,} of them in the night window instead of {int(TRAP.refunds_of_night_orders):,}.</p>
<p class="small">How to reproduce: <code>pip install -r requirements.txt</code>, then <code>python src/pipeline.py</code>, <code>python src/analysis.py</code>, <code>python tests/test_pipeline.py</code>, <code>python tests/test_independent.py</code>, <code>python tests/test_ask.py</code>, <code>python tests/test_app.py</code>, <code>python src/build_report.py</code>, and <code>streamlit run app/streamlit_app.py</code>.</p>
"""


BRAND = '<div class="band"><img src="../app/assets/logo.svg" alt="Zippto Night Owl"><span>Internal Analytics &amp;<br>Delivery Experiment Dashboard</span></div>'


def write_pdf(name, body):
    page = f"<!doctype html><html><head><meta charset='utf-8'><title>{name}</title><style>{CSS}</style></head><body>{BRAND}{body}</body></html>"
    src = REP / f"{name}.html"
    src.write_text(page, encoding="utf-8")
    browser = next((p for p in [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe", shutil.which("chromium"), shutil.which("google-chrome")] if p and Path(p).exists()), None)
    if not browser:
        print(f"Wrote {src} (no Edge/Chrome found for PDF)")
        return
    pdf = REP / f"{name}.pdf"
    subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=10000", f"--print-to-pdf={pdf}", src.resolve().as_uri()],
                   check=True, timeout=120, capture_output=True)
    print(f"Wrote {pdf}")


write_pdf("CFO_Memo", memo)
write_pdf("Zippto_Night_Owl_Report", report)
