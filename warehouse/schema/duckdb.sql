-- Local warehouse tables (DuckDB). Every load is a full refresh, so all tables except
-- ingestion_runs are recreated. Foreign keys are logical: ingestion/load.py checks them
-- after each build, because enforced keys would block replacing the dimensions.

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id            VARCHAR PRIMARY KEY,
    source_name       VARCHAR NOT NULL,
    source_sha256     VARCHAR NOT NULL,
    source_encoding   VARCHAR NOT NULL,
    extracted_at_utc  TIMESTAMP NOT NULL,
    source_rows       BIGINT NOT NULL,
    accepted_rows     BIGINT NOT NULL,
    rejected_rows     BIGINT NOT NULL
);

CREATE OR REPLACE TABLE stg_sales (
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR NOT NULL,
    stock_code            VARCHAR NOT NULL,
    description           VARCHAR,
    quantity              INTEGER NOT NULL,
    invoice_datetime      TIMESTAMP NOT NULL,
    unit_price            DECIMAL(38, 4) NOT NULL,
    customer_id           VARCHAR,
    country               VARCHAR,
    transaction_type      VARCHAR NOT NULL,
    line_revenue          DECIMAL(38, 4) NOT NULL
);

-- Source text is kept as received, so every value is VARCHAR.
CREATE OR REPLACE TABLE rejected_records (
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR,
    stock_code            VARCHAR,
    description           VARCHAR,
    quantity              VARCHAR,
    invoice_date          VARCHAR,
    unit_price            VARCHAR,
    customer_id           VARCHAR,
    country               VARCHAR,
    rejection_reasons     VARCHAR NOT NULL
);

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
    sales_line_id     BIGINT PRIMARY KEY,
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
