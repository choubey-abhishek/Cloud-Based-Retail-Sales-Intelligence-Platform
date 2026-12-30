-- FUTURE USE: BigQuery version of duckdb_star_schema.sql. It has not been run in
-- BigQuery; see docs/bigquery_sandbox.md. Run the whole file as one script.
--
-- Order: check staging, build temporary tables, check them, then replace the warehouse.
-- A failed check stops the script before any warehouse table is touched. The final
-- replacements are separate statements, so rerun the script if one of them fails.

-- 1. Check staging

ASSERT (SELECT COUNT(*) FROM retailpulse.stg_sales) > 0
    AS 'stg_sales is empty';

ASSERT NOT EXISTS (
    SELECT source_record_number
    FROM retailpulse.stg_sales
    GROUP BY source_record_number
    HAVING COUNT(*) > 1
) AS 'stg_sales contains a source record more than once';

ASSERT NOT EXISTS (
    SELECT invoice_no
    FROM retailpulse.stg_sales
    GROUP BY
        invoice_no, stock_code, description, quantity,
        invoice_datetime, unit_price, customer_id, country
    HAVING COUNT(*) > 1
) AS 'stg_sales contains identical transactions';

-- 2. Build temporary tables

CREATE TEMP TABLE new_dim_date AS
WITH bounds AS (
    SELECT
        CAST(MIN(invoice_datetime) AS DATE) AS first_day,
        CAST(MAX(invoice_datetime) AS DATE) AS last_day
    FROM retailpulse.stg_sales
)
SELECT
    CAST(FORMAT_DATE('%Y%m%d', d) AS INT64) AS date_key,
    d AS full_date,
    EXTRACT(YEAR FROM d) AS year,
    EXTRACT(QUARTER FROM d) AS quarter,
    EXTRACT(MONTH FROM d) AS month,
    FORMAT_DATE('%B', d) AS month_name,
    EXTRACT(DAY FROM d) AS day_of_month,
    CAST(FORMAT_DATE('%u', d) AS INT64) AS iso_weekday,
    FORMAT_DATE('%u', d) IN ('6', '7') AS is_weekend
FROM bounds, UNNEST(GENERATE_DATE_ARRAY(first_day, last_day)) AS d;

CREATE TEMP TABLE new_dim_product AS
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

CREATE TEMP TABLE new_dim_customer AS
SELECT
    customer_id,
    TRUE AS is_identified,
    CAST(MIN(invoice_datetime) AS DATE) AS first_transaction_date,
    CAST(MAX(invoice_datetime) AS DATE) AS last_transaction_date
FROM retailpulse.stg_sales
WHERE customer_id IS NOT NULL
GROUP BY customer_id
UNION ALL
SELECT 'UNKNOWN', FALSE, CAST(NULL AS DATE), CAST(NULL AS DATE);

CREATE TEMP TABLE new_fact_sales AS
SELECT
    source_record_number AS sales_line_id,
    invoice_no,
    CAST(FORMAT_DATETIME('%Y%m%d', invoice_datetime) AS INT64) AS date_key,
    stock_code,
    COALESCE(customer_id, 'UNKNOWN') AS customer_id,
    invoice_datetime,
    country,
    transaction_type,
    quantity,
    unit_price,
    line_revenue
FROM retailpulse.stg_sales;

-- 3. Check the temporary tables

ASSERT (SELECT COUNT(*) FROM new_dim_product)
    = (SELECT COUNT(DISTINCT stock_code) FROM new_dim_product)
    AS 'dim_product has duplicate keys';

ASSERT (SELECT COUNT(*) FROM new_dim_customer)
    = (SELECT COUNT(DISTINCT customer_id) FROM new_dim_customer)
    AS 'dim_customer has duplicate keys';

-- Inner joins drop sales without a match, and duplicate keys would add rows.
ASSERT (
    SELECT COUNT(*)
    FROM new_fact_sales AS f
    INNER JOIN new_dim_date AS d ON f.date_key = d.date_key
    INNER JOIN new_dim_product AS p ON f.stock_code = p.stock_code
    INNER JOIN new_dim_customer AS c ON f.customer_id = c.customer_id
) = (SELECT COUNT(*) FROM retailpulse.stg_sales)
    AS 'fact_sales does not match its dimensions';

-- 4. Replace the warehouse

CREATE OR REPLACE TABLE retailpulse.dim_date AS
SELECT * FROM new_dim_date;

CREATE OR REPLACE TABLE retailpulse.dim_product AS
SELECT * FROM new_dim_product;

CREATE OR REPLACE TABLE retailpulse.dim_customer AS
SELECT * FROM new_dim_customer;

CREATE OR REPLACE TABLE retailpulse.fact_sales
CLUSTER BY stock_code, customer_id AS
SELECT * FROM new_fact_sales;
