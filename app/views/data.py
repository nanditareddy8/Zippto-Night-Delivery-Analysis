"""What was wrong with the data and how it was fixed."""
import pandas as pd
import streamlit as st

from ui import DAY, OUT, NIGHT, note, page, rows, table, table_file

fun, sp = table_file("dq_funnel"), table_file("dq_city_spellings")
flip, trap = table_file("dq_utc_night_misclassification").iloc[0], table_file("dq_refund_timestamp_trap").iloc[0]
tests, ans = table_file("dq_test_orders").iloc[0], {q: table_file(f"answer_{q}") for q in ("Q10", "Q11")}
raw = fun.rows.iloc[0]
wrong = int(flip.day_rows_wrongly_night + flip.night_rows_wrongly_day)
page(f"{raw:,} raw rows became {fun.rows.iloc[3]:,} clean orders", "The biggest trap was the clock. One system saved time in UTC, which hides night orders in the evening.")
NAMES = ["Raw rows", "After removing duplicates", "After removing test orders", "Delivered orders", "Refund rows", "Cancelled orders"]
rows([(n, f"{v:,}", v / raw * 100, None, NIGHT if n == "Delivered orders" else DAY) for n, v in zip(NAMES, fun.rows)])
note("The last three add up to the row above them.")

st.header("What was fixed", anchor=False)
table(pd.DataFrame([
    ["Same order saved twice", int(ans["Q10"].duplicate_rows_removed[0]), "Kept one row per order. No two copies disagreed."],
    ["Time saved in UTC", int(ans["Q11"].utc_raw_rows[0]), f"Added 5 hours 30 minutes. Otherwise {wrong:,} rows switch between night and day."],
    ["City spelled another way", int(sp[sp.city_raw != sp.city_clean].rows.sum()), f"{len(sp)} spellings became 4 cities, checked against the store list."],
    ["Test orders", int(tests.test_rows_raw), "Removed."],
    ["Refunds saved as negative rows", int(fun.rows.iloc[4]), f"Tied to the original order. By their own time, {int(trap.refunds_stamped_at_night):,} look like night refunds. Only {int(trap.refunds_of_night_orders):,} are."],
    ["Cancelled orders", int(fun.rows.iloc[5]), "Left out. Only delivered orders are counted."],
], columns=["Problem", "Rows", "Fix"]))
st.header("What each mistake would have cost", anchor=False)
w = table_file("dq_if_not_fixed")
table(w.set_axis(["Mistake", "Answer that breaks", "Correct", "It would say"], axis=1))
note("One mistake at a time, with everything else cleaned properly.")
with st.expander("All 13 city spellings"):
    table(sp.rename(columns={"city_raw": "In the raw file", "city_clean": "Changed to", "rows": "Rows"}))
with st.expander("Every check, with its query"):
    st.markdown((OUT / "data_quality_log.md").read_text(encoding="utf-8"))
