"""Sanity tests: python tests/test_pipeline.py  (run after src/pipeline.py and src/analysis.py)"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from nl2sql import to_sql  # noqa: E402

f = pd.read_parquet(ROOT / "data" / "processed" / "fact_orders.parquet")
sn = pd.read_parquet(ROOT / "data" / "processed" / "store_nights.parquet")
raw = pd.read_csv(ROOT / "data" / "raw" / "orders.csv", dtype=str)
fails = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


check("order_id unique in fact_orders", f.order_id.is_unique)
check("no test orders", not f.order_id.str.startswith("T").any() and not (f.customer_id == "C_TEST_QA").any())
check("only 4 clean cities", set(f.city) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"})
check("no night orders before launch", not (f.is_night & ~f.since_launch).any())
check("night hours are 0-3 only", set(f[f.is_night].hour) <= {0, 1, 2, 3})
check("UTC rows = rows ending in Z", (raw.created_at.str.endswith("Z")).sum() == 102224)
check("duplicates = raw rows - distinct ids", len(raw) - raw.order_id.nunique() == 3702)
check("delivered = 316,981", len(f) == 316981)
check("store cost fully allocated", abs(float(f.night_store_cost.sum()) - float(sn.night_store_cost.astype(float).sum())) < 1e-3)
check("store-nights = 16 stores x 56 nights", len(sn) == 896)
check("refund <= gmv", (f.refund_amount <= f.gmv + 1e-9).all())
# independent pandas re-computation of Q12 (cross-check against the SQL answer)
e = pd.read_csv(ROOT / "data" / "raw" / "experiment_assignment.csv")
n = f[f.is_night & f.since_launch].drop(columns="experiment_group").merge(e, on="customer_id").groupby("experiment_group").size() / e.groupby("experiment_group").size()
q12 = pd.read_csv(ROOT / "outputs" / "answer_Q12.csv").set_index("experiment_group").night_orders_per_user
check("Q12 pandas == SQL", (abs(n - q12) < 1e-3).all())
# ask-the-data parser
sql, _ = to_sql("net gmv by city since launch")
check("ask: net gmv by city", "sum(gmv - refund_amount)" in sql and "city" in sql and "since_launch" in sql and "round(sum(gmv), 0)" not in sql)
sql, _ = to_sql("on-time % night vs day since launch")
check("ask: night vs day groups instead of filtering", "day_night" in sql and "WHERE since_launch" in sql)
sql, _ = to_sql("margin in mumbai at night in week 12")
check("ask: filters", "'Mumbai'" in sql and "is_night" in sql and "week = 12" in sql)
print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
