"""Headless dashboard test: python tests/test_app.py"""
import re
import json
import sys
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
fails = []


def run(view, label, **state):
    at = AppTest.from_file(str(APP / "views" / f"{view}.py"), default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    check(label, not at.exception and not at.error, [e.value for e in at.exception] + [e.value for e in at.error])
    return at, {m.label: m.value for m in at.metric}


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label, "" if ok else detail)
    if not ok:
        fails.append(label)


entry = AppTest.from_file(str(APP / "streamlit_app.py"), default_timeout=60).run()
check("app opens on the summary", not entry.exception and entry.title[0].value.startswith("Midnight orders lose"))
check("phone navigation has all 8 tabs", len(entry.get("page_link")) == 8, len(entry.get("page_link")))
check("phone bar has one menu button and does not repeat the tab name", sum(h.body.count('id="menu"') for h in entry.get("html")) == 1 and not any('id="menu"' in h.body and "Summary" in h.body for h in entry.get("html")))
for v in ("summary", "experiment", "forecast", "answers", "data"):
    page_run = run(v, f"page {v}")[0]
    if v == "experiment":
        verdict = next((h.proto.body for h in page_run.get("html") if "Verdict:" in h.proto.body), "")
        check("  the verdict matches Q12 and the week 16 result", all(w in verdict for w in ("14.9% more", "by 31%", "week 16", "about 0%")), verdict)

_, m = run("explore", "explore: no filters")
check("  orders since launch = 173,726", m["Orders"] == "173,726", m)
_, m = run("explore", "explore: night only", band="1 Night 00-04")
check("  night margin matches Q6", m["Margin per order"] == "-₹21.5" and m["On time"] == "80.3%", m)
_, m = run("explore", "explore: Hyderabad nights", city="Hyderabad", band="1 Night 00-04")
check("  Hyderabad night margin matches Q7", m["Margin per order"] == "-₹52.1", m)
_, m = run("explore", "explore: free-delivery nights", group="free_delivery", band="1 Night 00-04")
check("  15,754 orders, matches Q12", m["Orders"] == "15,754", m)
_, m = run("explore", "explore: all 16 weeks", weeks=(1, 16))
check("  316,981 orders, matches Q1", m["Orders"] == "316,981", m)
at, _ = run("explore", "explore: nights before launch (no orders)", band="1 Night 00-04", weeks=(1, 8))
check("  shows a message, not an error", len(at.info) == 1)
run("explore", "explore: drill to stores", drill_city="Mumbai")
at, m = run("explore", "explore: city filter on Mumbai", city="Mumbai", drill_city="Hyderabad")
check("  drill-down still offers every city", list(at.selectbox(key="drill_city").options) == ["All cities", "Bengaluru", "Gurugram", "Hyderabad", "Mumbai"])
check("  and shows Hyderabad stores while the totals stay on Mumbai", m["Orders"] == "53,326" and all(s.startswith("SHYD") for s in at.selectbox(key="drill_store").options[1:]), at.selectbox(key="drill_store").options)
for metric in ("cm", "orders", "gmv", "aov", "repeat", "ontime"):
    run("explore", f"explore: drill to hours, {metric}", drill_city="Mumbai", drill_store="SMUM00", metric=metric)

PLAN = json.loads((APP.parent / "outputs" / "analysis_results.json").read_text())["plan"]
OPT = pd.read_csv(APP.parent / "outputs" / "econ_options.csv").set_index("option").before_refunds
N = pd.read_parquet(APP.parent / "data" / "processed" / "fact_orders.parquet").query("since_launch and is_night")
x = N[N.experiment_group == "control"].assign(v=lambda d: d.net_revenue - d.rider_cost - d.packaging_cost).groupby("city").v.sum()
who = pd.read_parquet(APP.parent / "data" / "processed" / "exp_assign.parquet").merge(pd.read_parquet(APP.parent / "data" / "processed" / "customers.parquet")[["customer_id", "city"]], on="customer_id")
size = who.groupby("city").size() / who[who.experiment_group == "control"].groupby("city").size()
again = .9 * (x * size).sum() - 10 * 56 * 2300
check("plan total recounted from the orders", abs(again - PLAN["total_8wk"]) < 1, (again, PLAN["total_8wk"]))
check("no-change option is the real night loss (Q6 total)", abs(OPT.iloc[0] - N.contribution_margin.sum()) < 1)
check("at the break-even share the plan makes nothing", abs(PLAN["beats_closing_pct"]["before_refunds"] / 100 * (x * size).sum() - 10 * 56 * 2300) < 1)
s = N.sort_values(["customer_id", "ts_ist"])
same = s.customer_id.eq(s.customer_id.shift())
moved = 100 * s.store_id.ne(s.store_id.shift())[same].mean()
SO = json.loads((APP.parent / "outputs" / "analysis_results.json").read_text())["store_overlap"]
check("share of repeat orders from another store recounted", abs(moved - SO["from_other_store_pct"]) < .1, (moved, SO))
_, m = run("margin", "margin: memo plan")
check("  actual night loss is 6.3 lakh", m["What actually happened"] == "-₹6.3 lakh", m)
check("  memo plan total matches the scenario file", m["Night result over 8 weeks"] == f"₹{PLAN['total_8wk'] / 1e5:.1f} lakh" == "₹2.4 lakh", m)
_, m = run("margin", "margin: fee, 4 stores", sim_strong=4, sim_weak=4)
check("  matches the rollout scenario (-3.7 lakh)", m["Night result over 8 weeks"] == "-₹3.7 lakh", m)
_, m = run("margin", "margin: free, 4 stores", sim_strong=4, sim_weak=4, sim_fee="Free")
check("  matches the rollout scenario (-8.9 lakh)", m["Night result over 8 weeks"] == "-₹8.9 lakh", m)
_, m = run("margin", "margin: weak cities closed", sim_weak=0)
check("  leaves only Bengaluru and Mumbai", m["Night result over 8 weeks"] == f"₹{OPT['Fee, close Gurugram and Hyderabad, 3 stores elsewhere'] / 1e5:.1f} lakh", m)
_, m = run("margin", "margin: 2 stores everywhere", sim_strong=2, sim_weak=2)
check("  matches the next step in the options file", m["Night result over 8 weeks"] == f"₹{OPT['Next step if it works: fee, 2 stores everywhere'] / 1e5:.1f} lakh", m)
_, m = run("margin", "margin: store cost up 10%", sim_store=2500)
check("  each extra ₹200 a night costs 10 stores x 56 nights", m["Night result over 8 weeks"] == f"₹{(PLAN['total_8wk'] - 200 * 560) / 1e5:.1f} lakh", m)
_, m = run("margin", "margin: riders at ₹68", sim_rider=68)
check("  the plan no longer pays", m["Night result over 8 weeks"].startswith("-") and 67 < PLAN["rider_cost_break_even"] < 68, m)
_, m = run("margin", "margin: every night store closed", sim_strong=0, sim_weak=0)
check("  costs nothing", m["Night result over 8 weeks"] == "₹0.0 lakh", m)
run("margin", "margin: 1 store, half the orders", sim_strong=1, sim_weak=1, sim_kept=50, wf_band="4 Evening 16-22")

for q in ("aov by hour band night vs day", "night orders by week and group", "refund rate night vs day since launch", "margin by city for night orders since launch"):
    run("ask", f"ask: {q}", question=q)
at, _ = run("ask", "ask: a question it cannot answer", question="What is the weather?")
check("  says so and shows no number", len(at.info) == 1 and "weather" not in str(at.metric) and not at.get("plotly_chart") and not any("<table" in h.proto.body for h in at.get("html")))
at = AppTest.from_file(str(APP / "views" / "ask.py"), default_timeout=60)
at.session_state["question"] = "orders"
at.session_state["sql_orders"] = "SELECT * FROM read_text('README.md')"
at.run()
check("ask: SQL cannot read files on the server", len(at.error) == 1 and not at.exception)

# units and negative rupees
from ui import amount, rupee, short, unit_of  # noqa: E402

check("negative rupees read -₹1.77", rupee(-1.7651, 2) == "-₹1.77" and rupee(-.001, 1) == "₹0.0" and short(-630000, "₹") == "-₹6.30 lakh")
check("units follow the column name", [unit_of(c) for c in ("cm_per_order", "net_gmv", "refund_rate_pct", "on_time_pct", "orders", "avg_delivered_min", "refund_rate")]
      == ["₹", "₹", "%", "%", "", " min", ""] and amount(2.72, "%", 2) == "2.72%")
for q, sign in (("margin by city for night orders since launch", "₹"), ("refund rate night vs day since launch", "%"),
                ("on-time % night vs day since launch", "%"), ("net gmv by city since launch", "₹"), ("aov by hour band", "₹")):
    at, _ = run("ask", f"ask units: {q}", question=q)
    spec = json.loads(at.get("plotly_chart")[0].proto.spec)
    ticks, labels = spec["layout"]["yaxis"]["ticktext"], [t for tr in spec["data"] for t in tr["text"]]
    check(f"  {sign} on every axis and bar label", all(sign in t for t in ticks + labels), ticks + labels)
at = AppTest.from_file(str(APP / "views" / "ask.py"), default_timeout=60)
at.session_state["question"] = "orders"
at.session_state["sql_orders"] = "SELECT * FROM fact_orders"
at.run()
check("ask: a query returning every row still works", not at.exception and not at.error, [e.value for e in at.exception])
for f in APP.rglob("*.py"):
    s = f.read_text(encoding="utf-8")
    check(f"no other minus style in {f.name}", "\u2212₹" not in s.replace("₹\u2212", "") and 'tickprefix="₹"' not in s and "₹%{y" not in s)

# Streamlit's sanitiser drops a style block that contains "<", which would leave the page unstyled
from ui import BRAND, CSS, skeleton  # noqa: E402

for name, block in (("page", CSS), ("brand", BRAND), ("skeleton", skeleton("x"))):
    check(f"style block survives the sanitiser: {name}", "<" not in block.split("<style>")[1].split("</style>")[0])

# every chart has a description for screen readers
for v, n in (("summary", 1), ("explore", 3), ("margin", 1), ("experiment", 2), ("forecast", 2), ("ask", 1)):
    at, _ = run(v, f"chart descriptions: {v}")
    said = [h.proto.body for h in at.get("html") if 'class="sr"' in h.proto.body]
    check(f"  {n} charts, {n} descriptions", len(at.get("plotly_chart")) == len(said) == n and not any("nan" in s for s in said), said)

# Answers Table: cards by default, one click to the table, same content in both
at, _ = run("answers", "answers: one question per screen")
cards = " ".join(h.proto.body for h in at.get("html"))
check("  12 questions, each with its definition and query", cards.count("<details><summary>Show query</summary>") == 12 and cards.count('class="x">Close') == 12 and cards.count('<p class="def">') == 12 and cards.count("SELECT") >= 12)
check("  slides run 1 to 12, with a number to jump to each", [int(q) for q in re.findall(r"Question (\d+) of 12", cards)] == list(range(1, 13)) and cards.count('aria-label="Go to question') == 12)
check("  the 12 answers are on the slides", all(f"{t}<" in cards for t in ("316,981", "₹32,123,772", "₹29,164,027", "₹17,017,373", "₹16,815,853", "16.89%", "₹475.08", "₹575.30", "80.31%", "66.58%", "-₹21.52", "₹97.17", "Hyderabad, at -₹52.14", "85.72%", "2.72%", "1.81%", "3,702", "102,224", "0.7467", "0.6501", "Lift 14.85%")))
spans = [(float(x), float(w)) for x, w in re.findall(r'style="left:([\d.]+)%?;width:([\d.]+)%"', cards)]
check("  11 card bars, none outside its track", len(spans) == 11 and all(w > 0 and x + w <= 100.02 for x, w in spans), spans)
fly = {int(q): (float(n), float(d)) for q, n, d in re.findall(r'Question (\d+) of 12(?:(?!</section>).)*?<i class="n[^>]*width:([\d.]+)%"></i></span><span><i class="d[^>]*width:([\d.]+)%', cards)}
want = {6: 21.52 / 97.17, 4: 475.08 / 575.30, 5: 80.31 / 66.58, 9: 2.72 / 1.81}
check("  night and day bars are in proportion", fly.keys() == want.keys() and all(abs(n / d - want[q]) < .005 and max(n, d) <= 100 for q, (n, d) in fly.items()), fly)
check("  only the night margin is striped as a loss", cards.count(' loss"') == 1 and 'loss"' in cards[cards.index("Question 6 of"):cards.index("Question 7 of")])
check("  rings and dots match their figures", re.findall(r"--to:([\d.]+)%", cards) == ["16.89", "85.72"] and cards.count('<i class="on">') == 31, cards.count('<i class="on">'))
at.button(key="flip").click().run()
grid = next((h.proto.body for h in at.get("html") if 'class="scroll answers"' in h.proto.body), "")
check("  table view has 12 rows, each with its query", not at.exception and grid.count("<tr>") == 13 and grid.count("SELECT") >= 12, [e.value for e in at.exception])
check("  same figures in the table", all(t in grid for t in ("316,981", "₹32,123,772", "16.89%", "-₹21.52", "Hyderabad -₹52.14", "85.72%", "3,702", "102,224", "14.85%")))
at.button(key="flip").click().run()
check("  and back to the slides", any('class="deck"' in h.proto.body for h in at.get("html")))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
