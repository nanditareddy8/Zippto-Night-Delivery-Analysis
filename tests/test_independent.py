"""Recompute all 12 answers from the RAW files in pandas and compare with the SQL answers.

Uses no table made by the SQL pipeline: cleaning, night flag, refunds and margin are redone here.
Usage:  python tests/test_independent.py   (run src/pipeline.py first)
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
fails = []


def same(name, mine, sql, tol=0.006):
    ok = abs(float(mine) - float(sql)) <= tol
    print(f"{'PASS' if ok else 'FAIL'} {name}: raw recount {float(mine):,.4f} | SQL {float(sql):,.4f}")
    if not ok:
        fails.append(name)


def ans(q, key=None):
    d = pd.read_csv(OUT / f"answer_{q}.csv")
    return d.set_index(key) if key else d.iloc[0]


# ---- clean from raw
o = pd.read_csv(RAW / "orders.csv", dtype={"is_test": str})
stores = pd.read_csv(RAW / "stores.csv")
cost = json.loads((RAW / "cost_sheet.json").read_text())
rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
groups = pd.read_csv(RAW / "experiment_assignment.csv")

utc = o.source_system.eq("legacy_pos")
t = pd.to_datetime(o.created_at.str.replace("T", " ").str.replace("Z", ""))
o["ts"] = t.where(~utc, t + pd.Timedelta(hours=5, minutes=30))
dup_rows = int(o.order_id.duplicated().sum())
o = o.drop_duplicates("order_id")
o = o[o.is_test.str.lower() != "true"]
o["city"] = o.store_id.map(stores.set_index("store_id").city)  # city from the store, not the messy text

refunds = o[o.status == "REFUNDED"]
refund_by_order = (-refunds.gmv).groupby(refunds.order_id.str.replace("-R", "")).sum()
d = o[o.status == "DELIVERED"].copy()
d["refund"] = d.order_id.map(refund_by_order).fillna(0)
d["hour"] = d.ts.dt.hour
d["dn"] = d.hour.lt(4).map({True: "Night", False: "Day"})

launch = pd.Timestamp("2026-09-28")
s = d[d.ts >= launch].copy()
nights = (s.ts.max().normalize() - launch).days + 1
store_cost = cost["night_store_cost_per_store_per_night_inr"]
s["cm"] = (cost["gross_margin_on_goods"] * (s.gmv - s.discount) + s.delivery_fee
           - s.hour.map(rider) - cost["packaging_cost_per_order"])
n = s[s.dn == "Night"]

# ---- compare
same("Q1 delivered orders", len(d), ans("Q1").delivered_orders)
q2 = ans("Q2", "city")
for c, g in s.groupby("city"):
    same(f"Q2 net GMV {c}", g.gmv.sum() - g.refund.sum(), q2.net_gmv[c])
same("Q3 night share %", 100 * len(n) / len(s), ans("Q3").night_share_pct)
q4, q5, q6, q9 = (ans(q, "day_night") for q in ("Q4", "Q5", "Q6", "Q9"))
for k, g in s.groupby("dn"):
    fixed = store_cost * stores.night_enabled.sum() * nights if k == "Night" else 0
    same(f"Q4 AOV {k}", g.gmv.mean(), q4.aov_gmv[k])
    same(f"Q5 on-time % {k}", 100 * (g.delivered_minutes <= g.promised_minutes).mean(), q5.on_time_pct[k])
    same(f"Q6 margin/order {k}", (g.cm.sum() - fixed) / len(g), q6.cm_per_order[k])
    same(f"Q9 refund rate % {k}", 100 * g.refund.sum() / g.gmv.sum(), q9.refund_rate_pct[k])
q7 = ans("Q7", "city")
for c, g in n.groupby("city"):
    fixed = store_cost * stores[stores.city == c].night_enabled.sum() * nights
    same(f"Q7 margin/night order {c}", (g.cm.sum() - fixed) / len(g), q7.cm_per_night_order[c])
per_customer = n.groupby("customer_id").size()
same("Q8 night repeat %", 100 * (per_customer >= 2).mean(), ans("Q8").night_repeat_rate_pct)
same("Q10 duplicate rows", dup_rows, ans("Q10").duplicate_rows_removed)
same("Q11 UTC rows", utc.sum(), ans("Q11").utc_raw_rows)
q12 = ans("Q12", "experiment_group")
per_user = groups.customer_id.map(per_customer).fillna(0).groupby(groups.experiment_group).mean()
for g in per_user.index:
    same(f"Q12 night orders/user {g}", per_user[g], q12.night_orders_per_user[g], 0.0001)
same("Q12 lift %", 100 * (per_user["free_delivery"] / per_user["control"] - 1), q12.lift_pct["free_delivery"])

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
