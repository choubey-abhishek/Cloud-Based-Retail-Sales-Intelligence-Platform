-- FUTURE USE: BigQuery version of the warehouse tables. It has not been run, because no
-- cloud project is configured. Expects an existing dataset named retailpulse.
-- BigQuery does not enforce primary or foreign keys.

CREATE TABLE IF NOT EXISTS retailpulse.stg_sales (
    source_record_number  INT64 NOT NULL,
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

CREATE TABLE IF NOT EXISTS retailpulse.dim_date (
    date_key      INT64 NOT NULL,
    full_date     DATE NOT NULL,
    year          INT64 NOT NULL,
    quarter       INT64 NOT NULL,
    month         INT64 NOT NULL,
    month_name    STRING NOT NULL,
    day_of_month  INT64 NOT NULL,
    iso_weekday   INT64 NOT NULL,
    is_weekend    BOOL NOT NULL,
    PRIMARY KEY (date_key) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS retailpulse.dim_product (
    stock_code   STRING NOT NULL,
    description  STRING,
    PRIMARY KEY (stock_code) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS retailpulse.dim_customer (
    customer_id             STRING NOT NULL,
    is_identified           BOOL NOT NULL,
    first_transaction_date  DATE,
    last_transaction_date   DATE,
    PRIMARY KEY (customer_id) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS retailpulse.fact_sales (
    sales_line_id     INT64 NOT NULL,
    invoice_no        STRING NOT NULL,
    date_key          INT64 NOT NULL,
    stock_code        STRING NOT NULL,
    customer_id       STRING NOT NULL,
    invoice_datetime  DATETIME NOT NULL,
    country           STRING,
    transaction_type  STRING NOT NULL,
    quantity          INT64 NOT NULL,
    unit_price        NUMERIC NOT NULL,
    line_revenue      NUMERIC NOT NULL,
    PRIMARY KEY (sales_line_id) NOT ENFORCED,
    FOREIGN KEY (date_key) REFERENCES retailpulse.dim_date (date_key) NOT ENFORCED,
    FOREIGN KEY (stock_code) REFERENCES retailpulse.dim_product (stock_code) NOT ENFORCED,
    FOREIGN KEY (customer_id) REFERENCES retailpulse.dim_customer (customer_id) NOT ENFORCED
)
PARTITION BY DATETIME_TRUNC(invoice_datetime, MONTH)
CLUSTER BY stock_code, customer_id;
