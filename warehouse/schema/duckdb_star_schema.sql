-- Star schema (DuckDB). Rebuilt from accepted_transactions after every load.
-- Foreign keys are logical: ingestion/load.py checks them after each build, because
-- enforced keys would block replacing the dimensions.

CREATE OR REPLACE TABLE dim_date (
    date_key      INTEGER PRIMARY KEY,  -- yyyymmdd
    full_date     DATE NOT NULL,
    year          INTEGER NOT NULL,
    quarter       INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    VARCHAR NOT NULL,
    day_of_month  INTEGER NOT NULL,
    iso_weekday   INTEGER NOT NULL,     -- 1 = Monday, 7 = Sunday
    is_weekend    BOOLEAN NOT NULL
);

CREATE OR REPLACE TABLE dim_product (
    stock_code   VARCHAR PRIMARY KEY,
    description  VARCHAR
);

CREATE OR REPLACE TABLE dim_customer (
    customer_id             VARCHAR PRIMARY KEY,
    is_identified           BOOLEAN NOT NULL,
    first_transaction_date  DATE,
    last_transaction_date   DATE
);

CREATE OR REPLACE TABLE fact_sales (
    transaction_key   VARCHAR PRIMARY KEY,
    invoice_no        VARCHAR NOT NULL,
    date_key          INTEGER NOT NULL,  -- dim_date
    stock_code        VARCHAR NOT NULL,  -- dim_product
    customer_id       VARCHAR NOT NULL,  -- dim_customer
    invoice_datetime  TIMESTAMP NOT NULL,
    country           VARCHAR,
    transaction_type  VARCHAR NOT NULL,
    quantity          INTEGER NOT NULL,
    unit_price        DECIMAL(38, 4) NOT NULL,
    line_revenue      DECIMAL(38, 4) NOT NULL
);

-- The only definition of the headline metrics; see docs/data_dictionary.md.
CREATE OR REPLACE VIEW sales_metrics AS
SELECT
    coalesce(sum(line_revenue) FILTER (transaction_type = 'sale'), 0) AS gross_sales_value,
    coalesce(-sum(line_revenue) FILTER (transaction_type = 'return'), 0) AS return_value,
    coalesce(-sum(line_revenue) FILTER (transaction_type = 'cancellation'), 0)
        AS cancellation_value,
    coalesce(sum(line_revenue), 0) AS net_sales_value,
    coalesce(sum(quantity) FILTER (transaction_type = 'sale'), 0) AS total_quantity,
    count(DISTINCT invoice_no) FILTER (transaction_type = 'sale') AS invoice_count,
    count(DISTINCT stock_code) FILTER (transaction_type = 'sale') AS product_count,
    count(DISTINCT customer_id) FILTER (
        transaction_type = 'sale' AND customer_id <> 'UNKNOWN'
    ) AS customer_count,
    count(DISTINCT invoice_no) FILTER (transaction_type = 'cancellation')
        AS cancellation_count
FROM fact_sales;
