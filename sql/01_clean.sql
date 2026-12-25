-- =====================================================================
-- 01_clean.sql  |  Zippto Night Owl - data cleaning (DuckDB SQL)
-- Run from repo root:  python src/pipeline.py
-- Order of operations matters:
--   1. parse timestamps to IST (legacy_pos rows are UTC, suffix 'Z')
--   2. normalise city spellings
--   3. de-duplicate (the same order arrives from app AND legacy_pos)
--   4. drop test orders
--   5. split delivered orders / refunds / cancellations
-- =====================================================================

-- 0. Raw load: everything as text so nothing is silently coerced
CREATE OR REPLACE TABLE raw_orders AS
SELECT *, row_number() OVER () AS raw_row
FROM read_csv('data/raw/orders.csv', all_varchar = true, header = true);

CREATE OR REPLACE TABLE stores    AS SELECT * FROM read_csv('data/raw/stores.csv', header = true);
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv('data/raw/customers.csv', header = true);
CREATE OR REPLACE TABLE riders    AS SELECT * FROM read_csv('data/raw/riders.csv', header = true);
CREATE OR REPLACE TABLE exp_assign AS SELECT * FROM read_csv('data/raw/experiment_assignment.csv', header = true);
CREATE OR REPLACE TABLE rider_cost AS SELECT * FROM read_csv('data/raw/cost_rider_by_hour.csv', header = true);

-- 1 + 2. Standardise timestamps and city
CREATE OR REPLACE TABLE stg_orders AS
SELECT
    raw_row,
    order_id,
    replace(order_id, '-R', '')                       AS base_order_id,
    customer_id, store_id, rider_id,
    city                                              AS city_raw,
    CASE lower(trim(city))
        WHEN 'mumbai' THEN 'Mumbai'   WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd'     THEN 'Hyderabad'
    END                                               AS city,
    created_at                                        AS created_at_raw,
    source_system,
    created_at LIKE '%Z'                              AS was_utc,
    CASE WHEN created_at LIKE '%Z'
         THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE   -- UTC -> IST (+05:30)
         ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
    END                                               AS ts_ist,
    status,
    gmv::DOUBLE                                       AS gmv,
    discount::DOUBLE                                  AS discount,
    delivery_fee::DOUBLE                              AS delivery_fee,
    nullif(trim(promo_code), '')                      AS promo_code,
    promised_minutes::INT                             AS promised_minutes,
    try_cast(delivered_minutes AS DOUBLE)             AS delivered_minutes,
    (lower(is_test) = 'true' OR order_id LIKE 'T%' OR customer_id = 'C_TEST_QA') AS is_test
FROM raw_orders;

-- 3. De-duplicate: one row per order_id. After normalising time + city every
--    duplicate group is identical on all business columns (verified in dq checks),
--    so we keep the 'app' copy (native IST) and drop the rest.
CREATE OR REPLACE TABLE dedup_orders AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id
                                 ORDER BY (source_system = 'app') DESC, raw_row) AS rn
    FROM stg_orders)
WHERE rn = 1;

-- 4. Drop test orders
CREATE OR REPLACE TABLE clean_orders AS
SELECT * FROM dedup_orders WHERE NOT is_test;

-- 5a. Refunds: separate negative rows, linked to the original order by order_id.
--     Refund rows are stamped ~6h AFTER the order, so night/day and week must be
--     taken from the ORIGINAL order, not the refund timestamp.
CREATE OR REPLACE TABLE refunds AS
SELECT base_order_id AS order_id,
       sum(-gmv)      AS refund_amount,
       min(ts_ist)    AS refund_ts
FROM clean_orders
WHERE status = 'REFUNDED'
GROUP BY 1;

-- 5b. Delivered-order fact table with every derived field the analysis needs
CREATE OR REPLACE TABLE fact_orders AS
WITH base AS (
    SELECT o.*,
           hour(o.ts_ist)                                         AS hour,
           hour(o.ts_ist) < 4                                     AS is_night,
           o.ts_ist >= TIMESTAMP '2026-09-28 00:00:00'            AS since_launch,
           CAST(o.ts_ist AS DATE)                                 AS order_date,
           (date_diff('day', DATE '2026-08-03', CAST(o.ts_ist AS DATE)) // 7) + 1 AS week,
           coalesce(r.refund_amount, 0)                           AS refund_amount,
           e.experiment_group,
           s.night_enabled
    FROM clean_orders o
    LEFT JOIN refunds r     ON r.order_id = o.order_id
    LEFT JOIN exp_assign e  ON e.customer_id = o.customer_id
    LEFT JOIN stores s      ON s.store_id = o.store_id
    WHERE o.status = 'DELIVERED'
),
store_night AS (   -- orders per store-night, to spread the fixed night store cost
    SELECT store_id, order_date, count(*) AS orders_in_store_night
    FROM base WHERE is_night AND since_launch GROUP BY 1, 2
)
SELECT b.order_id, b.customer_id, b.store_id, b.rider_id, b.city,
       b.ts_ist, b.order_date, b.week, b.hour, b.is_night, b.since_launch,
       CASE WHEN b.is_night THEN 'Night' ELSE 'Day' END                 AS day_night,
       CASE WHEN b.hour < 4  THEN '1 Night 00-04'
            WHEN b.hour < 11 THEN '2 Morning 06-11'
            WHEN b.hour < 16 THEN '3 Afternoon 11-16'
            WHEN b.hour < 22 THEN '4 Evening 16-22'
            ELSE '5 Late 22-24' END                                   AS hour_band,
       b.source_system, b.was_utc,
       coalesce(b.experiment_group, 'unassigned')                       AS experiment_group,
       b.night_enabled,
       b.gmv, b.discount, b.delivery_fee, b.promo_code,
       b.promised_minutes, b.delivered_minutes,
       b.delivered_minutes <= b.promised_minutes                        AS on_time,
       b.refund_amount,
       b.gmv - b.refund_amount                                          AS net_gmv,
       -- Unit economics (cost_sheet.json): net revenue = 22% x (GMV - discount) + delivery fee
       0.22 * (b.gmv - b.discount)                                      AS goods_margin,
       0.22 * (b.gmv - b.discount) + b.delivery_fee                     AS net_revenue,
       rc.rider_cost_per_order                                          AS rider_cost,
       7.0::DOUBLE                                                      AS packaging_cost,
       CASE WHEN b.is_night AND b.since_launch
            THEN 2300.0 / sn.orders_in_store_night ELSE 0 END           AS night_store_cost,
       0.22 * (b.gmv - b.discount) + b.delivery_fee
         - rc.rider_cost_per_order - 7.0
         - CASE WHEN b.is_night AND b.since_launch
                THEN 2300.0 / sn.orders_in_store_night ELSE 0 END        AS contribution_margin
FROM base b
JOIN rider_cost rc ON rc.hour = b.hour
LEFT JOIN store_night sn ON sn.store_id = b.store_id AND sn.order_date = b.order_date;

-- Calendar of every night-enabled store x every night since launch.
-- The night store cost is paid for each of these, with or without orders.
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, d::DATE AS night_date,
       coalesce(n.orders, 0) AS night_orders,
       2300.0::DOUBLE AS night_store_cost
FROM stores s
CROSS JOIN range(DATE '2026-09-28', DATE '2026-11-23', INTERVAL 1 DAY) t(d)
LEFT JOIN (SELECT store_id, order_date, count(*) orders FROM fact_orders
           WHERE is_night AND since_launch GROUP BY 1, 2) n
       ON n.store_id = s.store_id AND n.order_date = d::DATE
WHERE s.night_enabled;
