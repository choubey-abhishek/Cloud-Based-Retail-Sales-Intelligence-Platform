-- Fill the star schema from accepted_transactions (DuckDB). Expects empty target tables.

-- One row per calendar day, including days without sales, so that time series have
-- no gaps.
INSERT INTO dim_date
WITH bounds AS (
    SELECT
        CAST(CAST(min(invoice_datetime) AS DATE) AS TIMESTAMP) AS first_day,
        CAST(CAST(max(invoice_datetime) AS DATE) AS TIMESTAMP) AS last_day
    FROM accepted_transactions
),
days AS (
    SELECT CAST(unnest(generate_series(first_day, last_day, INTERVAL 1 DAY)) AS DATE) AS d
    FROM bounds
)
SELECT
    year(d) * 10000 + month(d) * 100 + day(d),
    d,
    year(d),
    quarter(d),
    month(d),
    strftime(d, '%B'),
    day(d),
    isodow(d),
    isodow(d) >= 6
FROM days;

-- Descriptions vary for the same code. Use the most frequent one, then the first
-- alphabetically, so that rebuilds always give the same result.
INSERT INTO dim_product
WITH description_counts AS (
    SELECT stock_code, description, count(*) AS uses
    FROM accepted_transactions
    GROUP BY stock_code, description
)
SELECT stock_code, description
FROM description_counts
QUALIFY row_number() OVER (
    PARTITION BY stock_code
    ORDER BY (description IS NULL), uses DESC, description
) = 1;

INSERT INTO dim_customer
SELECT
    customer_id,
    TRUE,
    CAST(min(invoice_datetime) AS DATE),
    CAST(max(invoice_datetime) AS DATE)
FROM accepted_transactions
WHERE customer_id IS NOT NULL
GROUP BY customer_id
UNION ALL
SELECT 'UNKNOWN', FALSE, NULL, NULL;

INSERT INTO fact_sales
SELECT
    transaction_key,
    invoice_no,
    year(invoice_datetime) * 10000 + month(invoice_datetime) * 100 + day(invoice_datetime),
    stock_code,
    coalesce(customer_id, 'UNKNOWN'),
    invoice_datetime,
    country,
    transaction_type,
    quantity,
    unit_price,
    line_revenue
FROM accepted_transactions;
