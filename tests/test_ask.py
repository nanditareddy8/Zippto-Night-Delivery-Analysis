"""The Ask page must answer correctly or refuse: python tests/test_ask.py

Answers are compared with the 12 published answers or with a separate pandas calculation, not just with the SQL text.
"""
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from nl2sql import NotUnderstood, to_sql  # noqa: E402

f = pd.read_parquet(ROOT / "data" / "processed" / "fact_orders.parquet")
con = duckdb.connect()
con.register("fact_orders", f)
s = f[f.since_launch]
n = s[s.is_night]
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else detail)
    if not ok:
        fails.append(name)


def ask(q):
    try:
        return con.sql(to_sql(q)[0]).df()
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


def one(q, want, tol=.006):
    r = ask(q)
    ok = not isinstance(r, str) and len(r) == 1 and abs(float(r.iloc[0, 0]) - want) <= tol
    check(f"{q} = {want:,.2f}", ok, r)


def col(q, first, want, tol=.51):
    """First column must read as `first` in order, second column must match `want`."""
    r = ask(q)
    ok = not isinstance(r, str) and list(r.iloc[:, 0]) == list(first) and all(abs(float(a) - float(b)) <= tol for a, b in zip(r.iloc[:, 1], want))
    check(q, ok, r)


# single numbers
one("How many delivered orders are there?", 316981)
one("night repeat rate since launch", 85.72)
one("What is the night repeat rate?", 85.72)
one("What share of orders since launch are night orders?", 16.89)
one("orders in weeks 9 to 12", f.week.between(9, 12).sum())
one("GMV last week", round(f[f.week == 16].gmv.sum()), 1)
one("orders in the last 2 weeks", (f.week >= 15).sum())
one("How many riders do we have?", f.rider_id.nunique())
one("margin at night since launch", -21.52)
one("average order value by day in Mumbai since launch" .replace("by day", "during the day"), s[~s.is_night & (s.city == "Mumbai")].gmv.mean())
one("margin with promo codes", f[f.promo_code.notna()].contribution_margin.mean())
one("margin without promo codes", f[f.promo_code.isna()].contribution_margin.mean())
one("night orders in the free delivery group", 15754)
one("night orders in the control group", 13589)
one("evening orders in Hyderabad", ((f.city == "Hyderabad") & f.hour.between(16, 21)).sum())
one("refund rate at night since launch", 2.72)

# tables and rankings
by = lambda d, k, c="contribution_margin": d.groupby(k)[c].mean()
g = by(n, "store_id").sort_values(ascending=False)
col("Top 3 stores by margin at night", g.index[:3], g[:3], .01)
g = by(n, "store_id").sort_values()
col("worst 3 stores by margin at night", g.index[:3], g[:3], .01)
g = by(n, "city").sort_values()
col("Which city loses the most at night?", g.index, g, .01)
col("which city has the lowest margin at night", g.index, g, .01)
g = f.groupby("city").size().sort_values(ascending=False)
col("which city has the most orders", g.index, g)
g = f.groupby("city").size().sort_values()
col("which city has the fewest orders", g.index, g)
g = by(s, "city", "on_time").mul(100).sort_values()
col("which city has the worst on-time % since launch", g.index, g, .01)
g = (s.groupby("city").refund_amount.sum() / s.groupby("city").gmv.sum() * 100).sort_values(ascending=False)
col("which city has the worst refund rate since launch", g.index, g, .01)
check("  Mumbai and Bengaluru both round to 1.97%, but the order never changes", {tuple(ask("which city has the worst refund rate since launch").city) for _ in range(30)} == {tuple(g.index)}, "")
g = f.groupby("city").gmv.sum()
col("gmv by city", g.index, g)
g = n.groupby("week").size()
col("night orders by week", g.index, g)
g = n.groupby(["city", "customer_id"]).size().ge(2).groupby("city").mean() * 100
col("night repeat rate by city", g.index, g, .01)
g = by(s, "day_night")
col("margin night vs day since launch", g.index, g, .01)
g = n.groupby("experiment_group").size()
col("night orders free delivery vs control", g.index, g)
g = by(f[f.city.isin(["Mumbai", "Hyderabad"])], "city")
col("margin in Mumbai and Hyderabad", g.index, g, .01)
g = f.groupby("hour").size()
col("orders per hour", g.index, g)

# must refuse, never guess
for q in ("What is the weather?", "", "blah", "margin excluding Mumbai", "orders not in Mumbai", "conversion rate by city", "margin next week", "orders in week 40", "why do nights lose money?",
          "orders in Delhi", "average orders by week", "orders at 2 am", "gmv growth by city", "margin by rider", "orders above 500 rupees", "best orders", "orders in October",
          "repeat rate and margin by city", "median margin", "orders per store night"):
    try:
        got = to_sql(q)[0]
        check(f"refuses: {q!r}", False, got.replace("\n", " "))
    except NotUnderstood as e:
        check(f"refuses: {q!r}", bool(str(e)))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
