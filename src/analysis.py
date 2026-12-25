"""Unit economics, experiment readout, bonus analyses and report figures.

Reads the parquet files written by src/pipeline.py.
Usage (from repo root):  python src/analysis.py
"""
import json
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data" / "processed"
OUT = ROOT / "outputs"
FIG = ROOT / "report" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
RNG = np.random.default_rng(42)

# Same colours as the dashboard, darkened for white paper. Amber: night, free delivery, losses. Blue: day, gains.
NIGHT, DAY, COST, RULE, INK, MUTED = "#d97f00", "#5f6db0", "#b3bad6", "#c9cddd", "#0c0e1b", "#50566f"
plt.rcParams.update({
    "font.family": ["Arial", "DejaVu Sans"], "axes.unicode_minus": False, "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": RULE, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.grid": True, "grid.color": "#e9ebf3", "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titleweight": "bold", "axes.titlesize": 11, "axes.titlecolor": INK, "axes.titlelocation": "left",
    "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight",
})

con = duckdb.connect()
for t in ["fact_orders", "store_nights", "exp_assign", "customers"]:
    con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{(P / (t + '.parquet')).as_posix()}')")
f = con.sql("SELECT * FROM fact_orders").df()
store_nights = con.sql("SELECT * FROM store_nights").df()
exp = con.sql("SELECT * FROM exp_assign").df()
cust = con.sql("SELECT * FROM customers").df()
results = {}


def save(df, name):
    df.to_csv(OUT / f"{name}.csv", index=False)
    return df


# =============================================================================
# M2. Unit economics
# =============================================================================
sl = f[f.since_launch].copy()
STORE_COST_TOTAL = store_nights.night_store_cost.sum()


def econ(g: pd.DataFrame, store_cost: float) -> dict:
    n = len(g)
    d = {
        "orders": n,
        "gmv_per_order": g.gmv.mean(),
        "discount_per_order": g.discount.mean(),
        "goods_margin_per_order": g.goods_margin.mean(),        # 22% x (GMV - discount)
        "delivery_fee_per_order": g.delivery_fee.mean(),
        "net_revenue_per_order": g.net_revenue.mean(),
        "rider_per_order": g.rider_cost.mean(),
        "packaging_per_order": g.packaging_cost.mean(),
        "store_cost_per_order": store_cost / n if n else np.nan,
    }
    d["cm_before_store_per_order"] = d["net_revenue_per_order"] - d["rider_per_order"] - d["packaging_per_order"]
    d["cm_per_order"] = d["cm_before_store_per_order"] - d["store_cost_per_order"]
    d["total_cm"] = d["cm_per_order"] * n
    return d


rows = []
for dn, g in sl.groupby("day_night"):
    rows.append({"slice": dn, **econ(g, STORE_COST_TOTAL if dn == "Night" else 0)})
rows.append({"slice": "All", **econ(sl, STORE_COST_TOTAL)})
econ_dn = save(pd.DataFrame(rows), "econ_day_night")

rows = []
for (hb), g in sl.groupby("hour_band"):
    rows.append({"hour_band": hb, **econ(g, STORE_COST_TOTAL if hb.startswith("1") else 0)})
econ_band = save(pd.DataFrame(rows), "econ_hour_band")

rows = []
for (city, dn), g in sl.groupby(["city", "day_night"]):
    sc = store_nights.loc[store_nights.city == city, "night_store_cost"].sum() if dn == "Night" else 0
    rows.append({"city": city, "day_night": dn, **econ(g, sc)})
econ_city = save(pd.DataFrame(rows), "econ_city_day_night")

rows = []
for h, g in sl[sl.is_night].groupby("hour"):
    rows.append({"hour": h, "orders": len(g), "cm_before_store_per_order": (g.net_revenue - g.rider_cost - g.packaging_cost).mean(),
                 "store_cost_alloc_per_order": g.night_store_cost.mean(), "cm_per_order": g.contribution_margin.mean()})
save(pd.DataFrame(rows), "econ_night_hour")

# time of day x city. contribution_margin already carries each store-night's share of the store cost.
band_city = sl.groupby(["hour_band", "city"]).agg(orders=("order_id", "count"), cm_per_order=("contribution_margin", "mean"),
                                                  total_cm=("contribution_margin", "sum")).reset_index()
save(band_city, "econ_band_city")

# refunds are not in the cost sheet's margin. Two ways they could count: the goods come back (lose the 22% margin) or they do not (lose it all)
rs = sl.groupby("day_night").agg(cm=("contribution_margin", "mean"), refund=("refund_amount", "mean")).reset_index()
rs["cm_goods_returned"] = rs.cm - 0.22 * rs.refund
rs["cm_goods_lost"] = rs.cm - rs.refund
save(rs, "econ_refund_sensitivity")

# Break-even: night orders needed per store-night to cover INR 2,300
night = sl[sl.is_night]
var_cm_night = (night.net_revenue - night.rider_cost - night.packaging_cost).mean()
sn_orders = store_nights.night_orders
be = {
    "store_nights": int(len(store_nights)),
    "night_store_cost_total": float(STORE_COST_TOTAL),
    "avg_orders_per_store_night": float(sn_orders.mean()),
    "variable_cm_per_night_order": float(var_cm_night),
    "breakeven_orders_per_store_night": float(2300 / var_cm_night),
    "share_store_nights_profitable": float(((store_nights.night_orders * var_cm_night) >= 2300).mean()),
}
# city-level break-even
be_city = night.assign(vcm=night.net_revenue - night.rider_cost - night.packaging_cost).groupby("city").agg(
    night_orders=("order_id", "count"), vcm=("vcm", "mean")).reset_index()
be_city["store_nights"] = be_city.city.map(store_nights.groupby("city").size())
be_city["orders_per_store_night"] = be_city.night_orders / be_city.store_nights
be_city["breakeven_orders_per_store_night"] = 2300 / be_city.vcm
save(be_city, "econ_breakeven_city")
# weekly trajectory of night orders per store-night
wk = night.groupby("week").agg(night_orders=("order_id", "count")).reset_index()
wk["orders_per_store_night"] = wk.night_orders / (16 * 7)
wk["cm_per_night_order"] = (night.groupby("week").apply(lambda g: (g.net_revenue - g.rider_cost - g.packaging_cost).sum(), include_groups=False).values - 16 * 7 * 2300) / wk.night_orders
save(wk, "econ_night_weekly")
be["weekly"] = wk.to_dict("records")
results["breakeven"] = be

# =============================================================================
# M4. Experiment readout
# =============================================================================
users = exp[["customer_id", "experiment_group"]].merge(cust[["customer_id", "city", "signup_date"]], on="customer_id", how="left")
pre = f[~f.since_launch].groupby("customer_id").agg(pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"))
nt = f[f.since_launch & f.is_night].copy()
nt["vcm"] = nt.net_revenue - nt.rider_cost - nt.packaging_cost
post_n = nt.groupby("customer_id").agg(night_orders=("order_id", "count"), night_gmv=("gmv", "sum"), night_vcm=("vcm", "sum"))
dy = f[f.since_launch & ~f.is_night].copy()
dy["cm"] = dy.contribution_margin
post_d = dy.groupby("customer_id").agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum"), day_cm=("cm", "sum"))
U = users.join(pre, on="customer_id").join(post_n, on="customer_id").join(post_d, on="customer_id").fillna(
    {"pre_orders": 0, "pre_gmv": 0, "night_orders": 0, "night_gmv": 0, "night_vcm": 0, "day_orders": 0, "day_gmv": 0, "day_cm": 0})
U["treat"] = (U.experiment_group == "free_delivery").astype(int)
U["converted"] = (U.night_orders > 0).astype(int)
U["tenure_days"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(U.signup_date)).dt.days
U["pre_active"] = (U.pre_orders > 0).astype(int)
T, C = U[U.treat == 1], U[U.treat == 0]

# --- randomisation checks
n_t, n_c = len(T), len(C)
srm_chi2, srm_p = stats.chisquare([n_t, n_c])
balance = []
for col, label in [("pre_orders", "Pre-launch orders / user (wk 1-8)"), ("pre_gmv", "Pre-launch GMV / user"),
                   ("pre_active", "Share active pre-launch"), ("tenure_days", "Tenure at launch (days)")]:
    t_, p_ = stats.ttest_ind(T[col], C[col], equal_var=False)
    pooled_sd = np.sqrt((T[col].var() + C[col].var()) / 2)
    balance.append({"covariate": label, "free_delivery": T[col].mean(), "control": C[col].mean(),
                    "std_diff": (T[col].mean() - C[col].mean()) / pooled_sd, "p_value": p_})
ct = pd.crosstab(U.experiment_group, U.city)
chi2_city, p_city, _, _ = stats.chi2_contingency(ct)
balance.append({"covariate": "City mix (chi-square)", "free_delivery": np.nan, "control": np.nan, "std_diff": np.nan, "p_value": p_city})
balance = save(pd.DataFrame(balance), "exp_balance")
# contamination check: delivery fee actually charged at night by group
fee = nt.groupby(["experiment_group", "delivery_fee"]).size().unstack(fill_value=0)
results["randomisation"] = {"n_free_delivery": n_t, "n_control": n_c, "srm_chi2": srm_chi2, "srm_p": srm_p,
                            "city_mix_p": p_city, "night_fee_by_group": fee.to_dict()}


def diff_means(x, y, ratio=True):
    """Welch difference in means with 95% CI; % lift CI via delta method."""
    mx, my = x.mean(), y.mean()
    vx, vy = x.var(ddof=1) / len(x), y.var(ddof=1) / len(y)
    se = np.sqrt(vx + vy)
    t_, p_ = stats.ttest_ind(x, y, equal_var=False)
    out = {"treatment": mx, "control": my, "diff": mx - my, "diff_lo": mx - my - 1.96 * se, "diff_hi": mx - my + 1.96 * se, "p_value": p_}
    if ratio:
        lift = mx / my - 1
        se_l = np.sqrt(vx / my**2 + mx**2 * vy / my**4)
        out.update({"lift_pct": 100 * lift, "lift_lo": 100 * (lift - 1.96 * se_l), "lift_hi": 100 * (lift + 1.96 * se_l)})
    return out


def ratio_metric(num_t, den_t, num_c, den_c):
    """Ratio-of-sums metric (e.g. AOV = GMV/orders) at user level, delta-method SE (clustered by user)."""
    def est(n, d):
        r = n.sum() / d.sum()
        nbar, dbar = n.mean(), d.mean()
        v = (np.var(n, ddof=1) - 2 * r * np.cov(n, d)[0, 1] + r**2 * np.var(d, ddof=1)) / (len(n) * dbar**2)
        return r, v
    rt, vt = est(num_t, den_t)
    rc, vc = est(num_c, den_c)
    se = np.sqrt(vt + vc)
    z = (rt - rc) / se
    return {"treatment": rt, "control": rc, "diff": rt - rc, "diff_lo": rt - rc - 1.96 * se, "diff_hi": rt - rc + 1.96 * se,
            "p_value": 2 * stats.norm.sf(abs(z)), "lift_pct": 100 * (rt / rc - 1)}


# conversion: two-proportion z-test
pt, pc = T.converted.mean(), C.converted.mean()
se_conv = np.sqrt(pt * (1 - pt) / n_t + pc * (1 - pc) / n_c)
se_pool = np.sqrt(U.converted.mean() * (1 - U.converted.mean()) * (1 / n_t + 1 / n_c))
conv = {"treatment": pt, "control": pc, "diff": pt - pc, "diff_lo": pt - pc - 1.96 * se_conv, "diff_hi": pt - pc + 1.96 * se_conv,
        "p_value": 2 * stats.norm.sf(abs((pt - pc) / se_pool)), "lift_pct": 100 * (pt / pc - 1)}

Tc, Cc = T[T.converted == 1], C[C.converted == 1]
metrics = {
    "Night conversion (% of assigned users with >=1 night order)": conv,
    "Night orders per assigned user (Q12, ITT)": diff_means(T.night_orders, C.night_orders),
    "Night orders per night customer (frequency, conditional)": diff_means(Tc.night_orders, Cc.night_orders),
    "Night AOV (GMV per night order)": ratio_metric(T.night_gmv.values, T.night_orders.values, C.night_gmv.values, C.night_orders.values),
    "Night CM per night order, before store cost": ratio_metric(T.night_vcm.values, T.night_orders.values, C.night_vcm.values, C.night_orders.values),
    "Night CM per assigned user, before store cost": diff_means(T.night_vcm, C.night_vcm),
    "Day orders per assigned user (halo / cannibalisation)": diff_means(T.day_orders, C.day_orders),
    "Day CM per assigned user": diff_means(T.day_cm, C.day_cm),
    "Total CM per assigned user, day + night, before store cost": diff_means(T.night_vcm + T.day_cm, C.night_vcm + C.day_cm),
}
results["conversion_mde_points"] = float(100 * (1.96 + 0.8416) * se_pool)  # smallest change this test could catch 80% of the time
results["novelty_slope_tests"] = len(metrics)
# CUPED variance reduction on the primary metric (covariate: pre-launch orders)
theta = np.cov(U.night_orders, U.pre_orders)[0, 1] / U.pre_orders.var()
U["night_cuped"] = U.night_orders - theta * (U.pre_orders - U.pre_orders.mean())
cup = diff_means(U.loc[U.treat == 1, "night_cuped"], U.loc[U.treat == 0, "night_cuped"])
metrics["Night orders per assigned user, CUPED-adjusted"] = cup

# bootstrap CI for the Q12 lift (user-level resampling) as a check on the delta method
bt = []
tn, cn = T.night_orders.values, C.night_orders.values
for _ in range(2000):
    bt.append(RNG.choice(tn, len(tn)).mean() / RNG.choice(cn, len(cn)).mean() - 1)
bt = np.array(bt) * 100
results["q12_bootstrap_lift_ci"] = [float(np.percentile(bt, 2.5)), float(np.percentile(bt, 97.5))]
results["cuped_theta"] = float(theta)
results["cuped_variance_reduction_pct"] = float(100 * (1 - U.night_cuped.var() / U.night_orders.var()))

exp_tbl = save(pd.DataFrame([{"metric": k, **v} for k, v in metrics.items()]), "exp_results")

# total night margin per user INCLUDING the fixed store cost under each policy (full-rollout scenario)
nights_store_cost_per_user = STORE_COST_TOTAL / len(U)   # fixed cost does not change with the policy
scen = pd.DataFrame([
    {"policy": "Everyone pays fee (control)", "night_orders_8wk": C.night_orders.mean() * len(U),
     "night_vcm_8wk": C.night_vcm.mean() * len(U)},
    {"policy": "Everyone free delivery", "night_orders_8wk": T.night_orders.mean() * len(U),
     "night_vcm_8wk": T.night_vcm.mean() * len(U)},
])
scen["night_store_cost_8wk"] = STORE_COST_TOTAL
scen["night_cm_8wk"] = scen.night_vcm_8wk - scen.night_store_cost_8wk
scen["cm_per_night_order"] = scen.night_cm_8wk / scen.night_orders_8wk
save(scen, "exp_rollout_scenarios")

# does the effect differ by city?
ct_rows = []
for city, g in U.groupby("city"):
    a, b = g[g.treat == 1], g[g.treat == 0]
    m = diff_means(a.night_vcm, b.night_vcm)
    ct_rows.append({"city": city, "users": len(g), **diff_means(a.night_orders, b.night_orders),
                    "margin_diff": m["diff"], "margin_lo": m["diff_lo"], "margin_hi": m["diff_hi"]})
exp_city = save(pd.DataFrame(ct_rows), "exp_city")
se_c = (exp_city.lift_hi - exp_city.lift_lo) / (2 * 1.96)
pooled = (exp_city.lift_pct / se_c**2).sum() / (1 / se_c**2).sum()
results["city_lift_heterogeneity_p"] = float(stats.chi2.sf((((exp_city.lift_pct - pooled) / se_c) ** 2).sum(), len(exp_city) - 1))

# city-level policy scenario: keep the INR 25 night fee (control behaviour) everywhere,
# with 4 night stores (today) or fewer
cs = []
for city, g in U.groupby("city"):
    gc = g[g.treat == 0]
    orders = gc.night_orders.mean() * len(g)
    vcm = gc.night_vcm.sum() / gc.night_orders.sum()
    half = 1.96 * gc.night_vcm.std() / np.sqrt(len(gc)) * len(g)   # sampling error only
    for stores_n in (4, 3, 2):
        cost = stores_n * 56 * 2300
        cs.append({"city": city, "night_stores": stores_n, "night_orders_8wk": orders,
                   "orders_per_store_night": orders / (stores_n * 56), "vcm_per_order": vcm,
                   "night_cm_8wk": orders * vcm - cost, "cm_per_night_order": (orders * vcm - cost) / orders,
                   "night_cm_lo": orders * vcm - cost - half, "night_cm_hi": orders * vcm - cost + half,
                   "breakeven_orders_per_store_night": 2300 / vcm, "keep_to_break_even_pct": 100 * cost / (orders * vcm)})
cs = save(pd.DataFrame(cs), "scenario_city_fee_consolidation")

# Can one store serve another store's customers? If each customer had "their" store, repeat orders would come from the same one.
seq = night.sort_values("ts_ist")
prev = seq.groupby("customer_id").store_id.shift()
rep = seq[prev.notna()].assign(other=lambda d: d.store_id != prev[prev.notna()])
per_night = night.groupby(["store_id", "order_date"]).agg(n=("order_id", "count"), ot=("on_time", "mean"), mins=("delivered_minutes", "mean"))
busy, quiet = per_night[per_night.n >= per_night.n.quantile(0.8)], per_night[per_night.n <= per_night.n.quantile(0.2)]
results["store_overlap"] = {
    "repeat_orders": int(len(rep)), "from_other_store_pct": float(100 * rep.other.mean()), "expected_if_any_store_pct": 75.0,
    "minutes_same_store": float(rep[~rep.other].delivered_minutes.mean()), "minutes_other_store": float(rep[rep.other].delivered_minutes.mean()),
    "on_time_busiest_fifth_pct": float(100 * busy.ot.mean()), "on_time_quietest_fifth_pct": float(100 * quiet.ot.mean()),
    "busiest_fifth_from": int(busy.n.min()), "busiest_store_night": int(per_night.n.max())}

# The plan: fee everywhere, and as few stores as keeps the average night within the busiest night a store has already handled
KEEP = 0.90
WEAK = ["Gurugram", "Hyderabad"]
PLAN = {"Bengaluru": 3, "Mumbai": 3, "Gurugram": 2, "Hyderabad": 2}
g4 = cs[cs.night_stores == 4].set_index("city")
g4["gross"] = g4.night_orders_8wk * g4.vcm_per_order                     # margin before store cost if everyone pays the fee
g4["half"] = g4.night_cm_hi - g4.night_cm_8wk
fee_users = U[U.treat == 0].groupby("city").size()
g4["refund"] = nt[nt.experiment_group == "control"].groupby("city").refund_amount.sum() * U.groupby("city").size() / fee_users
REFUND = {"before_refunds": 0.0, "goods_returned": 0.22, "goods_lost": 1.0}   # share of refunded GMV that is lost margin


def outcome(stores, keep=KEEP, refund=0.0):
    """8-week night margin by city. Orders fall to `keep` only where stores are cut. 0 stores = no nights."""
    k = pd.Series({c: 0.0 if n == 0 else 1.0 if n == 4 else keep for c, n in stores.items()})
    return k * (g4.gross - refund * g4.refund) - pd.Series(stores) * 56 * 2300


ALL = lambda n: dict.fromkeys(PLAN, n)
OPTIONS = [
    ("No change: free for half of users, 4 stores", None),
    ("Fee for everyone, 4 stores", ALL(4)),
    ("Close nights everywhere", ALL(0)),
    ("Fee, close Gurugram and Hyderabad, 3 stores elsewhere", {**PLAN, **dict.fromkeys(WEAK, 0)}),
    ("The plan: fee, 3 + 3 + 2 + 2 stores", PLAN),
    ("Next step if it works: fee, 2 stores everywhere", ALL(2)),
]
today = {k: float((night.contribution_margin - m * night.refund_amount).sum()) for k, m in REFUND.items()}
options = save(pd.DataFrame([{"option": name, **(today if st is None else {k: float(outcome(st, refund=m).sum()) for k, m in REFUND.items()})} for name, st in OPTIONS]), "econ_options")

plan_cost = sum(PLAN.values()) * 56 * 2300
pc = pd.DataFrame({"stores": pd.Series(PLAN), "orders_per_store_now": g4.orders_per_store_night,
                   "orders_per_store_all_stay": g4.night_orders_8wk / (pd.Series(PLAN) * 56), "needed": 2300 / g4.vcm_per_order,
                   "needed_refunds_returned": 2300 / (g4.vcm_per_order - 0.22 * g4.refund / g4.night_orders_8wk),
                   "result_4_stores": g4.night_cm_8wk, "result_plan": outcome(PLAN), "result_none_move": g4.gross * pd.Series(PLAN) / 4 - pd.Series(PLAN) * 56 * 2300})
pc["orders_per_store_plan"] = KEEP * pc.orders_per_store_all_stay
pc["keep_to_break_even_pct"] = 100 * pd.Series(PLAN) * 56 * 2300 / g4.gross
pc["result_change"] = pc.result_plan - pc.result_4_stores
save(pc.rename_axis("city").reset_index(), "econ_plan_city")
total = outcome(PLAN)
half_plan = float(KEEP * np.sqrt((g4.half ** 2).sum()))
results["plan"] = {
    "keep": KEEP, "stores": PLAN, "total_8wk": float(total.sum()), "lo": float(total.sum() - half_plan), "hi": float(total.sum() + half_plan),
    "all_stay_8wk": float(outcome(PLAN, 1.0).sum()), "none_move_8wk": float(pc.result_none_move.sum()), "orders_8wk": float(KEEP * g4.night_orders_8wk.sum()),
    "fee_only_8wk": float(g4.night_cm_8wk.sum()), "total_goods_returned": float(outcome(PLAN, refund=0.22).sum()), "total_goods_lost": float(outcome(PLAN, refund=1.0).sum()),
    "today_goods_returned": today["goods_returned"], "today_goods_lost": today["goods_lost"],
    "beats_closing_pct": {k: float(100 * plan_cost / (g4.gross - m * g4.refund).sum()) for k, m in REFUND.items()},
    "two_stores_orders_per_night": {c: float(g4.night_orders_8wk[c] / 112) for c in PLAN}, "busiest_store_night": results["store_overlap"]["busiest_store_night"]}

# what if a cost is 10% worse than the cost sheet says? (the plan, 90% of orders kept)
fee_n = night[night.experiment_group == "control"]
po = results["plan"]["orders_8wk"]
w_ = g4.night_orders_8wk / g4.night_orders_8wk.sum()
goods = float((fee_n.groupby("city").goods_margin.mean() * w_).sum())
sens = pd.DataFrame([
    ("Goods margin 19.8% instead of 22%", -0.1 * goods * po), ("Rider ₹63.80 instead of ₹58", -5.8 * po),
    ("Store ₹2,530 a night instead of ₹2,300", -0.1 * plan_cost), ("Packaging ₹7.70 instead of ₹7", -0.7 * po)], columns=["change", "effect"])
sens["result"] = results["plan"]["total_8wk"] + sens.effect
save(sens, "econ_cost_sensitivity")
results["plan"]["rider_cost_break_even"] = float(58 + results["plan"]["total_8wk"] / po)
# which orders lose money before any store cost is counted?
results["small_orders"] = {g_: {"loses_before_store_pct": float(100 * (d_.net_revenue - d_.rider_cost - d_.packaging_cost < 0).mean()),
                                "basket_to_cover_costs": float((58 + 7 - (25 if g_ == "control" else 0)) / 0.22)} for g_, d_ in night.groupby("experiment_group")}

# regression-adjusted ITT (controls for the small pre-period imbalances found above)
Xr = pd.get_dummies(U[["treat", "pre_orders", "pre_active", "tenure_days", "city"]], columns=["city"], drop_first=True).astype(float)
Xr.insert(0, "const", 1.0)
yr = U.night_orders.values
br, *_ = np.linalg.lstsq(Xr.values, yr, rcond=None)
res_r = yr - Xr.values @ br
# HC1 robust SE
XtXi = np.linalg.inv(Xr.values.T @ Xr.values)
meat = (Xr.values * res_r[:, None] ** 2).T @ Xr.values
V = XtXi @ meat @ XtXi * len(yr) / (len(yr) - Xr.shape[1])
se_t = np.sqrt(V[1, 1])
results["regression_adjusted_itt"] = {"effect": float(br[1]), "lo": float(br[1] - 1.96 * se_t), "hi": float(br[1] + 1.96 * se_t),
                                      "lift_pct_vs_control": float(100 * br[1] / C.night_orders.mean())}

# --- novelty effect: weekly lift in night orders per assigned user
wl = []
for w in range(9, 17):
    per = f[f.since_launch & f.is_night & (f.week == w)].groupby("customer_id").size()
    x = U.customer_id.map(per).fillna(0)
    r = diff_means(x[U.treat == 1], x[U.treat == 0])
    wl.append({"week": w, **r})
wl = save(pd.DataFrame(wl), "exp_weekly_lift")
slope = stats.linregress(wl.week, wl.lift_pct)
results["novelty_slope_pp_per_week"] = float(slope.slope)
results["novelty_slope_p"] = float(slope.pvalue)
# weekly conversion (share of users ordering at night that week)
wc = []
for w in range(9, 17):
    act = set(f[f.since_launch & f.is_night & (f.week == w)].customer_id)
    a = U.customer_id.isin(act)
    wc.append({"week": w, "free_delivery": a[U.treat == 1].mean(), "control": a[U.treat == 0].mean()})
save(pd.DataFrame(wc), "exp_weekly_active")

# =============================================================================
# Bonus 1: do night users order more during the day too?
# =============================================================================
night_users = set(nt.customer_id)
U["night_user"] = U.customer_id.isin(night_users)
pre_day = f[~f.since_launch].groupby("customer_id").size()
post_day = f[f.since_launch & ~f.is_night].groupby("customer_id").size()
U["pre_day_orders"] = U.customer_id.map(pre_day).fillna(0)
U["post_day_orders"] = U.customer_id.map(post_day).fillna(0)
did = U.groupby("night_user")[["pre_day_orders", "post_day_orders"]].mean()
did["change"] = did.post_day_orders - did.pre_day_orders
did["change_pct"] = 100 * did.change / did.pre_day_orders
did = did.reset_index()
save(did, "bonus_night_users_day_orders")
x = U.post_day_orders - U.pre_day_orders
did_est = diff_means(x[U.night_user], x[~U.night_user], ratio=False)
results["bonus_did"] = did_est
results["bonus_causal_day_orders"] = metrics["Day orders per assigned user (halo / cannibalisation)"]

# Habit check: of the customers who ordered at night in week 9, how many order at night in each later week?
grp = U.set_index("customer_id").experiment_group
hab = []
for name, frame in (("night", nt), ("day", dy)):
    wk_ids = {w: set(g.customer_id) for w, g in frame.groupby("week")}
    for who in ("free_delivery", "control"):
        members = set(grp[grp == who].index)
        start = wk_ids[9] & members
        for w in range(9, 17):
            hab.append({"kind": name, "experiment_group": who, "week": w, "customers": len(start),
                        "back_pct": 100 * len(start & wk_ids[w]) / len(start), "all_users_pct": 100 * len(wk_ids[w] & members) / len(members)})
save(pd.DataFrame(hab), "bonus_habit")

# =============================================================================
# Bonus 2: 4-week night demand forecast
# The method was picked by a test on past weeks, not by taste: each method forecasts weeks it has not seen.
# =============================================================================
days = pd.date_range("2026-09-28", "2026-11-22")
by_day = nt.groupby(["order_date", "experiment_group"]).size().unstack(fill_value=0)
by_day.index = pd.to_datetime(by_day.index)
by_day = by_day.reindex(days, fill_value=0)
total_day = by_day.sum(axis=1).values.astype(float)


def f_trend(y, h):
    """log(orders) = straight-line trend + day of week"""
    t = np.arange(len(y) + h)
    X = np.column_stack([np.ones(len(t)), t] + [(t % 7 == k).astype(float) for k in range(1, 7)])
    b_, *_ = np.linalg.lstsq(X[:len(y)], np.log(y), rcond=None)
    return np.exp(X[len(y):] @ b_)


def f_last_week(y, h):
    return np.resize(y[-7:], h)


def f_four_weeks(y, h):
    """average of the same weekday over the last 4 weeks"""
    return np.resize(y[-28:].reshape(-1, 7).mean(axis=0), h)


METHODS = {"Trend + day of week": f_trend, "Repeat last week": f_last_week, "Average of last 4 weeks": f_four_weeks}
bt_rows = []
for name, fn in METHODS.items():
    day_err, week_err = [], []
    for weeks_seen in (4, 5, 6, 7):  # stand at the end of week 12, 13, 14, 15 and forecast everything after it
        cut = 7 * weeks_seen
        p_, act = fn(total_day[:cut], 56 - cut), total_day[cut:]
        day_err += list(np.abs(p_ - act) / act)
        week_err += list((p_.reshape(-1, 7).sum(1) - act.reshape(-1, 7).sum(1)) / act.reshape(-1, 7).sum(1))
    bt_rows.append({"method": name, "daily_error_pct": 100 * np.mean(day_err), "weekly_error_pct": 100 * np.mean(np.abs(week_err)),
                    "weekly_bias_pct": 100 * np.mean(week_err), "weekly_rmse_pct": 100 * np.sqrt(np.mean(np.square(week_err)))})
backtest = save(pd.DataFrame(bt_rows), "bonus_forecast_backtest")
best = backtest.sort_values("daily_error_pct").iloc[0]
FN = METHODS[best.method]

fut = pd.DataFrame({"order_date": pd.date_range(days[-1] + pd.Timedelta(days=1), periods=28)})
fut["week"] = ((fut.order_date - pd.Timestamp("2026-08-03")).dt.days // 7) + 1
free_f, ctrl_f = FN(by_day["free_delivery"].values.astype(float), 28), FN(by_day["control"].values.astype(float), 28)
fut["forecast"] = free_f + ctrl_f
fut["fee_for_all"] = ctrl_f * len(U) / n_c          # control users pay the fee, scaled up to everyone
# 80% ranges: day-to-day noise around the weekday average, plus how far weekly forecasts missed in the backtest
last4 = total_day[-28:].reshape(4, 7)
day_sd = np.sqrt(((last4 - last4.mean(0)) ** 2).sum() / 21) / last4.mean()
wk_sd = float(best.weekly_rmse_pct) / 100
fut["lo80"], fut["hi80"] = fut.forecast * (1 - 1.2816 * np.hypot(day_sd, wk_sd)), fut.forecast * (1 + 1.2816 * np.hypot(day_sd, wk_sd))
save(fut, "bonus_forecast_daily")

vcm_free, vcm_ctrl = (metrics["Night CM per night order, before store cost"][k] for k in ("treatment", "control"))
fw = fut.assign(free=free_f, ctrl=ctrl_f).groupby("week").agg(forecast=("forecast", "sum"), fee_for_all=("fee_for_all", "sum"), free=("free", "sum"), ctrl=("ctrl", "sum")).reset_index()
half = 1.2816 * np.hypot(day_sd / np.sqrt(7), wk_sd)
fw["lo80"], fw["hi80"] = fw.forecast * (1 - half), fw.forecast * (1 + half)
fw["orders_per_store_night"] = fw.forecast / (16 * 7)
fw["forecast_cm_after_store"] = fw.free * vcm_free + fw.ctrl * vcm_ctrl - 16 * 7 * 2300
fw["fee_orders_per_store_night"] = fw.fee_for_all / (16 * 7)
fw["fee_cm_after_store"] = fw.fee_for_all * vcm_ctrl - 16 * 7 * 2300
fw = save(fw.drop(columns=["free", "ctrl"]), "bonus_forecast_weekly")
trend = {}
for g_ in ("free_delivery", "control"):
    wk_g = by_day[g_].values.reshape(8, 7).sum(1)
    r_ = stats.linregress(np.arange(8), np.log(wk_g))
    trend[g_] = {"weekly_growth_pct": float(100 * (np.exp(r_.slope) - 1)), "p": float(r_.pvalue)}
results["forecast"] = {"method": best.method, "daily_error_pct": float(best.daily_error_pct), "weekly_error_pct": float(best.weekly_error_pct),
                       "backtest": backtest.to_dict("records"), "trend": trend, "weeks": fw.to_dict("records")}

# =============================================================================
# Data quality: what each mistake would have done to the answers (one mistake at a time, everything else done right)
# =============================================================================
raw = con.sql(f"SELECT * FROM read_csv('{(ROOT / 'data' / 'raw' / 'orders.csv').as_posix()}', all_varchar = true, header = true)").df()
raw["gmv"] = raw.gmv.astype(float)
for c in ("discount", "delivery_fee"):
    raw[c] = raw[c].astype(float)
is_utc = raw.created_at.str.endswith("Z")
naive = pd.to_datetime(raw.created_at.str.replace("T", " ").str.replace("Z", ""))
raw["ist"], raw["naive"] = naive + pd.to_timedelta(np.where(is_utc, 330, 0), unit="min"), naive
raw["test"] = raw.is_test.str.lower() == "true"
rider = pd.read_csv(ROOT / "data" / "raw" / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order


def answers(dedup=True, ts="ist", drop_test=True, statuses=("DELIVERED",), refund_by_own_time=False):
    x_ = raw.drop_duplicates("order_id") if dedup else raw
    x_ = x_[~x_.test] if drop_test else x_
    d_ = x_[x_.status.isin(statuses)]
    s_ = d_[d_[ts] >= "2026-09-28"]
    n_ = s_[s_[ts].dt.hour < 4]
    rf = x_[(x_.status == "REFUNDED")]
    own = rf[(rf[ts] >= "2026-09-28") & (rf[ts].dt.hour < 4)] if refund_by_own_time else rf[rf.order_id.str[:-2].isin(set(n_.order_id))]
    cm = (0.22 * (n_.gmv - n_.discount) + n_.delivery_fee - n_[ts].dt.hour.map(rider) - 7).sum() - STORE_COST_TOTAL
    return {"q1": len(d_), "q3": 100 * len(n_) / len(s_), "q6": cm / len(n_), "q9": 100 * -own.gmv.sum() / n_.gmv.sum(),
            "aov_day": s_[s_[ts].dt.hour >= 4].gmv.mean()}


ok = answers()
no_dup, no_utc, no_test, canc, own_t = answers(dedup=False), answers(ts="naive"), answers(drop_test=False), answers(statuses=("DELIVERED", "CANCELLED")), answers(refund_by_own_time=True)
q2 = pd.read_csv(OUT / "answer_Q2.csv").set_index("city")
blr = f[f.since_launch & (f.city == "Bengaluru")]
exact = raw.drop_duplicates("order_id").set_index("order_id").city.reindex(blr.order_id).values == "Bengaluru"
R0, R2, P2 = (lambda v: f"{v:,.0f}"), (lambda v: ("-" if v < 0 else "") + f"₹{abs(v):,.2f}"), (lambda v: f"{v:.2f}%")
CR = lambda v: f"₹{v / 1e7:.2f} Cr"
save(pd.DataFrame([
    ["Leave UTC times as they are", "Q3 night share of orders", P2(ok["q3"]), P2(no_utc["q3"])],
    ["Leave UTC times as they are", "Q6 margin per night order", R2(ok["q6"]), R2(no_utc["q6"])],
    ["Sort refunds by their own time", "Q9 night refund rate", P2(ok["q9"]), P2(own_t["q9"])],
    ["Leave city names as they are", "Q2 Bengaluru net GMV", CR(q2.net_gmv["Bengaluru"]), CR(blr.net_gmv[exact].sum())],
    ["Ignore the refund rows", "Q2 Bengaluru net GMV", CR(q2.net_gmv["Bengaluru"]), CR(q2.gmv["Bengaluru"])],
    ["Count cancelled orders", "Q1 delivered orders", R0(ok["q1"]), R0(canc["q1"])],
    ["Keep duplicate rows", "Q1 delivered orders", R0(ok["q1"]), R0(no_dup["q1"])],
    ["Keep test orders", "Q1 delivered orders", R0(ok["q1"]), R0(no_test["q1"])],
], columns=["mistake", "answer", "correct", "wrong"]), "dq_if_not_fixed")

(OUT / "analysis_results.json").write_text(json.dumps(results, indent=2, default=float), encoding="utf-8")

# =============================================================================
# Figures for the report
# =============================================================================
# 1. margin waterfall night vs day
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
for ax, dn in zip(axes, ["Day", "Night"]):
    r = econ_dn[econ_dn.slice == dn].iloc[0]
    steps = [("22% goods\nmargin", r.goods_margin_per_order), ("Delivery\nfee", r.delivery_fee_per_order),
             ("Rider", -r.rider_per_order), ("Packaging", -r.packaging_per_order), ("Night\nstore", -r.store_cost_per_order)]
    run = 0
    for i, (lab, v) in enumerate(steps):
        ax.bar(i, v, bottom=run, color=DAY if v >= 0 else COST, width=0.6)
        if abs(v) > 0.05: ax.text(i, run + v + (3 if v >= 0 else -3), f"{v:+.0f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=8, color=INK)
        run += v
    ax.bar(len(steps), run, color=DAY if run >= 0 else NIGHT, width=0.6)
    ax.text(len(steps), run + (3 if run >= 0 else -3), f"{run:+.1f}", ha="center", va="bottom" if run >= 0 else "top", fontsize=9, fontweight="bold")
    ax.axhline(0, color=MUTED, lw=0.8)
    ax.set_xticks(range(len(steps) + 1), [s[0] for s in steps] + ["Left\nover"], fontsize=8)
    ax.set_ylim(-40, 165)
    ax.set_title(f"{dn} order since launch (₹ per order)", pad=10)
fig.savefig(FIG / "fig_margin_waterfall.png"); plt.close(fig)

# 2. CM per night order by city
ec = econ_city[econ_city.day_night == "Night"].sort_values("cm_per_order")
fig, ax = plt.subplots(figsize=(6.5, 2.8))
ax.barh(ec.city, ec.cm_before_store_per_order, color=DAY, height=0.55, label="before store cost")
ax.barh(ec.city, ec.cm_per_order, color=NIGHT, height=0.3, label="after store cost")
for y_, v in enumerate(ec.cm_per_order):
    ax.text(v - 2, y_, f"{v:.1f}", va="center", ha="right", fontsize=8)
ax.axvline(0, color=MUTED, lw=0.8); ax.set_xlim(-68, 60)
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=8)
ax.set_title("Margin per night order by city (₹)")
fig.savefig(FIG / "fig_city_night_cm.png"); plt.close(fig)

# 3. night orders per store-night vs breakeven, by week
fig, ax = plt.subplots(figsize=(6.5, 2.8))
ax.plot(wk.week, wk.orders_per_store_night, color=DAY, lw=2, marker="o", ms=5, label="actual")
ax.plot(fw.week, fw.orders_per_store_night, color=NIGHT, lw=2, ls="--", label="forecast, no change")
ax.axhline(be["breakeven_orders_per_store_night"], color=INK, lw=1.2, ls=":")
ax.text(9, be["breakeven_orders_per_store_night"] + 1, f"break-even today: {be['breakeven_orders_per_store_night']:.0f} orders / store-night", color=MUTED, fontsize=8)
be_fee = 2300 / metrics["Night CM per night order, before store cost"]["control"]
ax.axhline(be_fee, color=MUTED, lw=1.2, ls=":")
ax.text(9, be_fee + 1, f"break-even if everyone pays the ₹25 fee: {be_fee:.0f}", color=MUTED, fontsize=8)
results["breakeven_with_fee"] = float(be_fee)
ax.set_xlabel("week"); ax.set_ylim(0, max(55, be["breakeven_orders_per_store_night"] + 8)); ax.legend(fontsize=8, loc="lower right")
ax.set_title("Night orders per store-night")
fig.savefig(FIG / "fig_breakeven.png"); plt.close(fig)

# 4. weekly experiment lift (novelty check)
fig, ax = plt.subplots(figsize=(6.5, 2.8))
ax.fill_between(wl.week, wl.lift_lo, wl.lift_hi, color=NIGHT, alpha=0.18, lw=0)
ax.plot(wl.week, wl.lift_pct, color=NIGHT, lw=2, marker="o", ms=5)
ax.axhline(0, color=MUTED, lw=0.8)
ax.set_xlabel("week"); ax.set_ylabel("lift %")
ax.set_title("Free delivery lift in night orders per user, by week (95% CI)")
fig.savefig(FIG / "fig_weekly_lift.png"); plt.close(fig)

# 6. orders per store each night: 4 stores against the plan
pp = pc.loc[["Gurugram", "Hyderabad", "Mumbai", "Bengaluru"]]
fig, ax = plt.subplots(figsize=(6.5, 3))
yy = np.arange(4)
ax.barh(yy + 0.2, pp.orders_per_store_now, height=0.36, color=COST, label="4 stores")
ax.barh(yy - 0.2, pp.orders_per_store_plan, height=0.36, color=DAY, label="the plan, 90% stay")
for y_, a_, b_ in zip(yy, pp.orders_per_store_now, pp.orders_per_store_plan):
    ax.text(a_ + 0.8, y_ + 0.2, f"{a_:.0f}", va="center", fontsize=8); ax.text(b_ + 0.8, y_ - 0.2, f"{b_:.0f}", va="center", fontsize=8, fontweight="bold")
ax.axvline(pc.needed.mean(), color=NIGHT, lw=1.6)
ax.text(pc.needed.mean() + 0.6, 3.62, f"needed: {pc.needed.mean():.0f}", color=NIGHT, fontsize=8)
ax.set_yticks(yy, [f"{c}, {n} stores" for c, n in zip(pp.index, pp.stores)]); ax.set_ylim(-0.6, 3.95); ax.set_xlim(0, 62)
ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.45, -0.1), ncol=2); ax.set_title("Orders per store each night, everyone pays ₹25", pad=8)
fig.savefig(FIG / "fig_city_plan.png"); plt.close(fig)

# 7. the options side by side
short = ["No change", "Fee, 4 stores", "Close nights", "Fee, close 2 cities", "The plan", "Next step: 2 stores"]
fig, ax = plt.subplots(figsize=(6.5, 3))
yy = np.arange(len(short))[::-1]
v = options.before_refunds / 1e5
ax.barh(yy, v, height=0.52, color=[DAY if x >= 0 else NIGHT for x in v])
ax.scatter(options.goods_lost / 1e5, yy, marker="|", s=150, color=INK, zorder=3, label="if refunded goods are written off")
for y_, x in zip(yy, v):
    ax.text(x + (0.2 if x >= 0 else -0.2), y_ + 0.0, "0" if x == 0 else f"{x:+.1f}", va="center", ha="left" if x >= 0 else "right", fontsize=8.5, fontweight="bold", bbox=dict(fc="white", ec="none", pad=0.6))
ax.axvline(0, color=MUTED, lw=0.8); ax.set_yticks(yy, short); ax.set_xlim(-11.5, 7)
ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.4, -0.1)); ax.set_title("8-week night result (₹ lakh)")
fig.savefig(FIG / "fig_options.png"); plt.close(fig)

# 5. forecast
fig, ax = plt.subplots(figsize=(10, 3))
ax.plot(days, total_day, color=DAY, lw=1.5, label="actual")
ax.plot(fut.order_date, fut.forecast, color=NIGHT, lw=1.5, ls="--", label="forecast, no change")
ax.fill_between(fut.order_date, fut.lo80, fut.hi80, color=NIGHT, alpha=0.18, lw=0, label="80% interval")
ax.legend(fontsize=8, loc="lower left", ncol=3); ax.set_ylim(0); ax.set_title("Daily night orders: actual and 4-week forecast")
ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
fig.savefig(FIG / "fig_forecast.png"); plt.close(fig)

print(econ_dn.round(2).to_string())
print(econ_band.round(2).to_string())
print(be_city.round(2).to_string())
print(json.dumps({k: v for k, v in be.items() if k != "weekly"}, indent=1))
print(wk.round(2).to_string())
print(balance.round(4).to_string())
print(results["randomisation"])
print(exp_tbl.round(4).to_string())
print(scen.round(1).to_string())
print(wl[["week", "treatment", "control", "lift_pct", "lift_lo", "lift_hi", "p_value"]].round(3).to_string())
print("novelty slope", slope.slope, slope.pvalue, "boot", results["q12_bootstrap_lift_ci"], "cuped vr", results["cuped_variance_reduction_pct"])
print(did.round(3).to_string()); print(did_est)
print(fw.round(1).to_string()); print(backtest.round(2).to_string()); print(trend); print(results["plan"])
print(cs.round(1).to_string()); print(options.round(0).to_string()); print(pc.round(1).T.to_string()); print(sens.round(0).to_string()); print(results["store_overlap"], results["small_orders"]); print(exp_city.round(2).to_string(), results["city_lift_heterogeneity_p"], results["conversion_mde_points"])
print(pd.DataFrame(hab).query("week in (10, 13, 16)").round(1).to_string()); print(pd.read_csv(OUT / "dq_if_not_fixed.csv").to_string()); print(rs.round(2).to_string())

(OUT / "analysis_results.json").write_text(json.dumps(results, indent=2, default=float), encoding="utf-8")  # final write incl. figure-derived values
