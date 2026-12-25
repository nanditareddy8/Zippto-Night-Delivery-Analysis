-- =====================================================================
-- 02_data_quality.sql  |  every issue, rows affected, fix, before/after
-- Each block starting with "-- @check <name>" is run by src/pipeline.py
-- =====================================================================

-- @check raw_row_count
SELECT count(*) AS raw_rows, count(DISTINCT order_id) AS distinct_order_ids FROM raw_orders;

-- @check utc_rows
-- legacy_pos stamps created_at in UTC ('...Z'); app stamps IST. Fix: +05:30.
SELECT source_system, was_utc, count(*) AS rows FROM stg_orders GROUP BY ALL ORDER BY ALL;

-- @check utc_night_misclassification
-- What would go wrong if UTC were read as IST: rows whose night/day flag flips
SELECT
  sum(CASE WHEN was_utc AND hour(strptime(created_at_raw,'%Y-%m-%dT%H:%M:%SZ')) < 4 AND hour(ts_ist) >= 4 THEN 1 ELSE 0 END) AS day_rows_wrongly_night,
  sum(CASE WHEN was_utc AND hour(strptime(created_at_raw,'%Y-%m-%dT%H:%M:%SZ')) >= 4 AND hour(ts_ist) < 4 THEN 1 ELSE 0 END) AS night_rows_wrongly_day
FROM stg_orders;

-- @check city_spellings
SELECT city_raw, city AS city_clean, count(*) AS rows FROM stg_orders GROUP BY ALL ORDER BY city_clean, rows DESC;

-- @check city_store_mismatch
SELECT count(*) AS rows_where_order_city_ne_store_city
FROM stg_orders o JOIN stores s USING (store_id) WHERE o.city <> s.city;

-- @check duplicates
-- Same order_id appears twice (once from app, once from legacy_pos, or exact repeats)
SELECT count(*) AS rows_in_duplicate_groups,
       count(DISTINCT order_id) AS duplicated_order_ids,
       count(*) - count(DISTINCT order_id) AS duplicate_rows_removed
FROM stg_orders WHERE order_id IN (SELECT order_id FROM stg_orders GROUP BY 1 HAVING count(*) > 1);

-- @check duplicate_groups_conflicting
-- After normalising time + city, do any duplicate copies disagree? (0 = safe to drop)
SELECT count(*) AS conflicting_groups FROM (
  SELECT order_id FROM stg_orders GROUP BY 1 HAVING count(*) > 1 AND
     count(DISTINCT (customer_id, store_id, rider_id, city, ts_ist, status, gmv, discount,
                     delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test)) > 1);

-- @check duplicate_by_source
SELECT CASE WHEN n_src = 2 THEN 'app + legacy_pos copy' ELSE 'exact repeat, same source' END AS dup_type,
       sum(n - 1) AS rows_removed
FROM (SELECT order_id, count(*) n, count(DISTINCT source_system) n_src FROM stg_orders GROUP BY 1 HAVING count(*) > 1)
GROUP BY 1;

-- @check duplicates_by_status
SELECT status, count(*) - count(DISTINCT order_id) AS duplicate_rows FROM stg_orders GROUP BY 1 ORDER BY 1;

-- @check test_orders
-- Flagged three consistent ways: is_test=True, order_id 'T...', customer C_TEST_QA, gmv = 1.00
SELECT count(*) AS test_rows_raw,
       (SELECT count(*) FROM dedup_orders WHERE is_test) AS test_rows_after_dedup,
       sum(gmv) AS test_gmv
FROM stg_orders WHERE is_test;

-- @check refunds
-- Refunds are separate negative-GMV rows, order_id '<id>-R', status REFUNDED
SELECT count(*) AS refund_rows, count(DISTINCT base_order_id) AS refunded_orders,
       round(sum(-gmv), 2) AS refunded_gmv,
       sum(CASE WHEN base_order_id NOT IN (SELECT order_id FROM clean_orders WHERE status='DELIVERED') THEN 1 ELSE 0 END) AS orphan_refunds
FROM clean_orders WHERE status = 'REFUNDED';

-- @check refund_timestamp_trap
-- Refund rows are stamped later than the order: classifying by refund time is wrong
SELECT
  sum(CASE WHEN hour(r.refund_ts) < 4 THEN 1 ELSE 0 END) AS refunds_stamped_at_night,
  sum(CASE WHEN f.is_night THEN 1 ELSE 0 END)           AS refunds_of_night_orders,
  round(avg(date_diff('minute', f.ts_ist, r.refund_ts)) / 60.0, 1) AS avg_hours_after_order
FROM refunds r JOIN fact_orders f USING (order_id);

-- @check cancelled
SELECT count(*) AS cancelled_orders_excluded, round(sum(gmv), 2) AS cancelled_gmv FROM clean_orders WHERE status = 'CANCELLED';

-- @check funnel
SELECT 'raw rows' AS step, count(*) AS rows FROM raw_orders
UNION ALL SELECT 'after de-duplication', count(*) FROM dedup_orders
UNION ALL SELECT 'after dropping test orders', count(*) FROM clean_orders
UNION ALL SELECT '  of which DELIVERED', count(*) FROM clean_orders WHERE status = 'DELIVERED'
UNION ALL SELECT '  of which REFUNDED rows', count(*) FROM clean_orders WHERE status = 'REFUNDED'
UNION ALL SELECT '  of which CANCELLED', count(*) FROM clean_orders WHERE status = 'CANCELLED';

-- @check other_validations
SELECT
  (SELECT count(*) FROM fact_orders WHERE gmv <= 0)                             AS nonpositive_gmv,
  (SELECT count(*) FROM fact_orders WHERE discount > gmv)                       AS discount_gt_gmv,
  (SELECT count(*) FROM fact_orders WHERE delivered_minutes IS NULL)            AS delivered_missing_minutes,
  (SELECT count(*) FROM fact_orders WHERE experiment_group = 'unassigned')      AS orders_without_assignment,
  (SELECT count(*) FROM fact_orders WHERE is_night AND NOT since_launch)        AS night_orders_before_launch,
  (SELECT count(*) FROM fact_orders WHERE is_night AND NOT night_enabled)       AS night_orders_non_night_store,
  (SELECT count(*) FROM fact_orders f JOIN customers c USING (customer_id) WHERE c.signup_date > f.order_date) AS orders_before_signup,
  (SELECT count(*) FROM store_nights WHERE night_orders = 0)                    AS empty_store_nights;
