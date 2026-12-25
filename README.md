# Zippto Night Owl: do midnight orders pay?

India AI Open, Round 2, Data Analyst (Build). This repo analyses 16 weeks of Zippto orders. It answers whether midnight-to-4 AM delivery makes money and whether waiving the night delivery fee builds a habit.

| Deliverable | Where |
|---|---|
| Report (M1 to M4, M7 and bonus) | [`report/Zippto_Night_Owl_Report.pdf`](report/Zippto_Night_Owl_Report.pdf) |
| 1-page CFO memo (M6) | [`report/CFO_Memo.pdf`](report/CFO_Memo.pdf) |
| Answer table for the 12 questions, with queries (M3) | [`outputs/answers.md`](outputs/answers.md) · SQL in [`sql/03_questions.sql`](sql/03_questions.sql) |
| Data-quality log (M1) | [`outputs/data_quality_log.md`](outputs/data_quality_log.md) · SQL in [`sql/02_data_quality.sql`](sql/02_data_quality.sql) |
| Live dashboard (M5) | **https://nanditareddy8-zippto-night-delivery-ana-appstreamlit-app-3wlxbg.streamlit.app** (source in [`app/streamlit_app.py`](app/streamlit_app.py)) |

## Headline

- **A night order loses ₹21.5** after night store cost. A day order makes **+₹97.2**. Over the 8 weeks since launch, nights lost **₹6.3 lakh**.
- Break-even is **47 orders per store-night**. The actual average is **32.7**. Night orders have levelled off below break-even.
- Free delivery lifted night orders per user by **+14.9%** (95% CI 10.0% to 19.7%). That lift is a **novelty effect**: it was 37% in week 9 and about 0% in week 16. Free delivery also cut night margin per user by 31%.
- Counting day and night together, each user given free delivery brought in **₹7.5 less** margin (95% CI ₹1.2 to ₹13.8).
- A small loyal group does exist: about a third of week 9 night customers order at night in any later week. It is not growing, and night customers did not start ordering more during the day.
- **Decision:** stop free night delivery, charge ₹25 everywhere, and run nights from **10 stores instead of 16** (3 each in Bengaluru and Mumbai, 2 each in Gurugram and Hyderabad). If 90% of orders stay, nights make about **₹2.4 lakh** in 8 weeks, before refunds. After 4 weeks, close nights in any city that averages fewer than 38 orders per store each night.
- **Why not close nights?** The plan beats closing (₹0) if at least 76% of night orders stay. That is likely, because 75% of repeat night orders already come from a different store than the last one. If every refund is written off, closing would be better.

## The 12 answers

| # | Answer |
|---|---|
| 1 | 316,981 delivered orders |
| 2 | Net GMV since launch: Bengaluru ₹3,21,23,772 > Mumbai ₹2,91,64,027 > Gurugram ₹1,70,17,373 > Hyderabad ₹1,68,15,853 |
| 3 | 16.89% of orders since launch are night orders |
| 4 | AOV: night ₹475.08, day ₹575.30 |
| 5 | On-time: night 80.31%, day 66.58% |
| 6 | Contribution margin per order: night −₹21.52, day ₹97.17 |
| 7 | Hyderabad (−₹52.14 per night order) |
| 8 | Night repeat rate 85.72% |
| 9 | Refund rate: night 2.72%, day 1.81% |
| 10 | 3,702 duplicate rows removed |
| 11 | 102,224 raw rows have UTC timestamps |
| 12 | Night orders per assigned user: free delivery 0.7467, control 0.6501, lift +14.85% |

## Repo layout

```
data/raw/          original dataset (unchanged)
data/processed/    cleaned parquet tables written by the pipeline (used by the dashboard)
sql/01_clean.sql   cleaning: UTC to IST, city names, de-duplication, test orders, refunds, margin build-up
sql/02_data_quality.sql   every data issue with rows affected and before/after counts
sql/03_questions.sql      the 12 business questions
src/pipeline.py    runs the SQL and writes outputs/*.csv, answers.md, data_quality_log.md and parquet files
src/analysis.py    unit economics, experiment readout, novelty check, bonus analyses, figures
src/build_report.py  builds the report and memo PDFs from outputs/
app/               Streamlit dashboard and the "ask the data" question-to-SQL parser
tests/             15 data checks, a recount of all 12 answers from the raw file, Ask-page checks and dashboard checks
```

## Reproduce

```bash
pip install -r requirements.txt
python src/pipeline.py        # clean the data and answer the 12 questions
python src/analysis.py        # economics, experiment, forecast, figures
python tests/test_pipeline.py # all checks should PASS
python tests/test_independent.py # recounts the 12 answers from the raw file
python tests/test_ask.py      # the Ask page answers correctly or refuses
python tests/test_app.py      # opens every dashboard page
python src/build_report.py    # PDFs (needs Edge or Chrome)
streamlit run app/streamlit_app.py
```

## Key cleaning decisions

1. **UTC rows (`legacy_pos`, 'Z' suffix)** are shifted +05:30 *before* the night flag is set. Without this, 17,710 rows land in the wrong window.
2. **Duplicates** are removed *after* timestamps and city names are fixed. The app and POS copies of an order only match once both are normalised. No duplicate group disagrees on any field.
3. **Refunds** are tied to the original order's time and city. Refund rows are stamped about 6 hours later, so 2,946 of them fall in 00:00-04:00, but only 1,357 belong to night orders.
4. **Night store cost** is ₹2,300 × 16 night-enabled stores × 56 nights, charged whether or not a store gets orders, and spread over that store-night's orders.
