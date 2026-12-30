-- FUTURE USE: BigQuery staging table. It has not been run; see docs/bigquery_sandbox.md.
-- Expects an existing dataset named retailpulse.
--
-- Each load must REPLACE the contents of stg_sales, never append to them.
-- Not partitioned: Sandbox partitions expire 60 days after their own date, which would
-- remove historical sales.
-- The star schema tables are created by transformations/bigquery_star_schema.sql.

CREATE TABLE IF NOT EXISTS retailpulse.stg_sales (
    transaction_key       STRING NOT NULL,  -- from accepted_transactions in DuckDB
    invoice_no            STRING NOT NULL,
    stock_code            STRING NOT NULL,
    description           STRING,
    quantity              INT64 NOT NULL,
    invoice_datetime      DATETIME NOT NULL,  -- the source gives no time zone
    unit_price            NUMERIC NOT NULL,
    customer_id           STRING,
    country               STRING,
    transaction_type      STRING NOT NULL,
    line_revenue          NUMERIC NOT NULL
);
