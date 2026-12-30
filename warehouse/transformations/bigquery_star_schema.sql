-- FUTURE USE: BigQuery version of duckdb_star_schema.sql. It has not been run.
-- Full refresh in one transaction; readers keep seeing the old data until it commits.

BEGIN TRANSACTION;

DELETE FROM retailpulse.fact_sales WHERE TRUE;
DELETE FROM retailpulse.dim_date WHERE TRUE;
DELETE FROM retailpulse.dim_product WHERE TRUE;
DELETE FROM retailpulse.dim_customer WHERE TRUE;

INSERT INTO retailpulse.dim_date (
    date_key, full_date, year, quarter, month, month_name, day_of_month, iso_weekday, is_weekend
)
WITH bounds AS (
    SELECT DATE(MIN(invoice_datetime)) AS first_day, DATE(MAX(invoice_datetime)) AS last_day
    FROM retailpulse.stg_sales
)
SELECT
    CAST(FORMAT_DATE('%Y%m%d', d) AS INT64),
    d,
    EXTRACT(YEAR FROM d),
    EXTRACT(QUARTER FROM d),
    EXTRACT(MONTH FROM d),
    FORMAT_DATE('%B', d),
    EXTRACT(DAY FROM d),
    CAST(FORMAT_DATE('%u', d) AS INT64),
    FORMAT_DATE('%u', d) IN ('6', '7')
FROM bounds, UNNEST(GENERATE_DATE_ARRAY(first_day, last_day)) AS d;

INSERT INTO retailpulse.dim_product (stock_code, description)
WITH description_counts AS (
    SELECT stock_code, description, COUNT(*) AS uses
    FROM retailpulse.stg_sales
    GROUP BY stock_code, description
)
SELECT stock_code, description
FROM description_counts
WHERE TRUE
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY stock_code
    ORDER BY (description IS NULL), uses DESC, description
) = 1;

INSERT INTO retailpulse.dim_customer (
    customer_id, is_identified, first_transaction_date, last_transaction_date
)
SELECT customer_id, TRUE, DATE(MIN(invoice_datetime)), DATE(MAX(invoice_datetime))
FROM retailpulse.stg_sales
WHERE customer_id IS NOT NULL
GROUP BY customer_id
UNION ALL
SELECT 'UNKNOWN', FALSE, CAST(NULL AS DATE), CAST(NULL AS DATE);

INSERT INTO retailpulse.fact_sales (
    sales_line_id, invoice_no, date_key, stock_code, customer_id, invoice_datetime,
    country, transaction_type, quantity, unit_price, line_revenue
)
SELECT
    source_record_number,
    invoice_no,
    CAST(FORMAT_DATETIME('%Y%m%d', invoice_datetime) AS INT64),
    stock_code,
    COALESCE(customer_id, 'UNKNOWN'),
    invoice_datetime,
    country,
    transaction_type,
    quantity,
    unit_price,
    line_revenue
FROM retailpulse.stg_sales;

COMMIT TRANSACTION;
