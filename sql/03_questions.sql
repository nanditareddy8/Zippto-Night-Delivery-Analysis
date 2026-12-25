-- =====================================================================
-- 03_questions.sql  |  the 12 business questions
-- Tables come from 01_clean.sql. fact_orders = cleaned, de-duplicated,
-- non-test, DELIVERED orders with IST timestamps and refunds attached.
-- Night = hour(ts_ist) in 00-03 (00:00-04:00 IST). Since launch = ts_ist >= 2026-09-28.
-- =====================================================================

-- @q Q1
-- How many delivered orders after cleaning (all 16 weeks)?
-- Definition: Status DELIVERED, after removing duplicates and test orders. Refund rows and cancelled orders are not counted.
SELECT count(*) AS delivered_orders FROM fact_orders;

-- @q Q2
-- Net GMV (GMV minus refunds) by city since launch, ranked.
-- Definition: GMV before discounts, minus refunds. A refund counts in the city and period of its original order.
-- Refunds are attributed to the original order (refund rows are stamped later).
SELECT rank() OVER (ORDER BY sum(gmv - refund_amount) DESC) AS rank,
       city,
       round(sum(gmv), 2)                 AS gmv,
       round(sum(refund_amount), 2)       AS refunds,
       round(sum(gmv - refund_amount), 2) AS net_gmv
FROM fact_orders WHERE since_launch
GROUP BY city ORDER BY net_gmv DESC;

-- @q Q3
-- Share of orders since launch that are night orders (%).
-- Definition: Night is 00:00 to 03:59:59 IST by the time the order was placed. Night orders divided by all orders.
SELECT count(*) AS orders_since_launch,
       sum(is_night::INT) AS night_orders,
       round(100.0 * sum(is_night::INT) / count(*), 2) AS night_share_pct
FROM fact_orders WHERE since_launch;

-- @q Q4
-- Average order value (GMV) of night and day orders since launch.
-- Definition: GMV before discounts and refunds, divided by orders.
SELECT day_night, count(*) AS orders, round(avg(gmv), 2) AS aov_gmv
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;

-- @q Q5
-- On-time % (delivered_minutes <= promised_minutes), night vs day, since launch.
-- Definition: Delivered minutes at or below promised minutes. The promise is 15 minutes at night and 10 by day.
SELECT day_night, round(100.0 * avg(on_time::INT), 2) AS on_time_pct,
       round(avg(promised_minutes), 1) AS avg_promised_min, round(avg(delivered_minutes), 2) AS avg_delivered_min
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;

-- @q Q6
-- Contribution margin per order, night vs day, since launch.
-- Definition: 22% of (GMV minus discount), plus delivery fee, minus rider, packaging and night store cost for all 896 store-nights. Refunds are not deducted, as in the cost sheet.
-- CM = 22% x (GMV - discount) + delivery fee - rider cost(hour) - packaging 7
--      - night store cost (INR 2,300 x every night-enabled store x every night since launch,
--        including store-nights with no orders), spread over night orders.
WITH v AS (
  SELECT day_night, count(*) AS orders,
         sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider, sum(packaging_cost) AS packaging,
         sum(net_revenue - rider_cost - packaging_cost) AS cm_before_store
  FROM fact_orders WHERE since_launch GROUP BY 1),
sc AS (SELECT sum(night_store_cost) AS store_cost, count(*) AS store_nights FROM store_nights)
SELECT v.day_night, v.orders,
       round(v.net_revenue / v.orders, 2)  AS net_revenue_per_order,
       round(v.rider / v.orders, 2)        AS rider_per_order,
       round(v.packaging / v.orders, 2)    AS packaging_per_order,
       round(CASE WHEN v.day_night = 'Night' THEN sc.store_cost ELSE 0 END / v.orders, 2) AS store_cost_per_order,
       round((v.cm_before_store - CASE WHEN v.day_night = 'Night' THEN sc.store_cost ELSE 0 END) / v.orders, 2) AS cm_per_order
FROM v CROSS JOIN sc ORDER BY 1 DESC;

-- @q Q7
-- City with the most negative contribution margin per night order (since launch).
-- Definition: Same margin as Q6. Each city carries the cost of its own 4 night stores.
WITH v AS (
  SELECT city, count(*) AS night_orders, sum(net_revenue - rider_cost - packaging_cost) AS cm_before_store
  FROM fact_orders WHERE since_launch AND is_night GROUP BY 1),
sc AS (SELECT city, sum(night_store_cost) AS store_cost FROM store_nights GROUP BY 1)
SELECT v.city, v.night_orders,
       round(v.cm_before_store / v.night_orders, 2)                   AS cm_before_store_per_order,
       round(sc.store_cost / v.night_orders, 2)                       AS store_cost_per_order,
       round((v.cm_before_store - sc.store_cost) / v.night_orders, 2) AS cm_per_night_order
FROM v JOIN sc USING (city) ORDER BY cm_per_night_order ASC;

-- @q Q8
-- Night repeat rate: of customers with >=1 night order since launch, % with >=2.
-- Definition: Customers with 2 or more night orders divided by customers with at least 1.
SELECT count(*) AS night_customers,
       sum((n >= 2)::INT) AS repeat_customers,
       round(100.0 * sum((n >= 2)::INT) / count(*), 2) AS night_repeat_rate_pct
FROM (SELECT customer_id, count(*) n FROM fact_orders WHERE since_launch AND is_night GROUP BY 1);

-- @q Q9
-- Refund rate (refunded GMV as % of GMV), night vs day, since launch (by original order time).
-- Definition: Refunded GMV divided by GMV. A refund counts as night or day by when its order was placed.
SELECT day_night, round(sum(gmv), 2) AS gmv, round(sum(refund_amount), 2) AS refunded_gmv,
       round(100.0 * sum(refund_amount) / sum(gmv), 2) AS refund_rate_pct
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;

-- @q Q10
-- Duplicate order rows removed (same order_id appearing more than once in raw).
-- Definition: Extra copies of an order_id across all raw rows, including test orders.
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed,
       (SELECT count(*) - count(DISTINCT order_id) FROM stg_orders WHERE NOT is_test) AS of_which_non_test
FROM stg_orders;

-- @q Q11
-- Raw rows with timestamps in UTC (source_system = legacy_pos, ISO 'Z' suffix).
-- Definition: Raw rows whose time ends in Z, before any cleaning. All come from legacy_pos.
SELECT count(*) AS utc_raw_rows FROM raw_orders WHERE created_at LIKE '%Z';

-- @q Q12
-- Night orders per assigned user since launch, free_delivery vs control, % lift.
-- Definition: Night orders divided by every assigned user, including those who never ordered at night.
WITH g AS (
  SELECT e.experiment_group, count(DISTINCT e.customer_id) AS assigned_users,
         count(f.order_id) AS night_orders
  FROM exp_assign e
  LEFT JOIN fact_orders f ON f.customer_id = e.customer_id AND f.is_night AND f.since_launch
  GROUP BY 1)
SELECT experiment_group, assigned_users, night_orders,
       round(night_orders / assigned_users, 4) AS night_orders_per_user,
       round(100.0 * ((night_orders / assigned_users) /
             (SELECT night_orders / assigned_users FROM g WHERE experiment_group = 'control') - 1), 2) AS lift_pct
FROM g ORDER BY 1 DESC;
