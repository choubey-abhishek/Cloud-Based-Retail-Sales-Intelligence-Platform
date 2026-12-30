-- Pipeline tables (DuckDB). transaction_key is a hash of all business columns, so the
-- same transaction cannot be stored twice, even if it arrives in a different file.

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id               VARCHAR PRIMARY KEY,
    status               VARCHAR NOT NULL CHECK (status IN ('succeeded', 'skipped', 'failed')),
    load_mode            VARCHAR NOT NULL CHECK (load_mode IN ('full', 'incremental')),
    source_name          VARCHAR NOT NULL,
    source_sha256        VARCHAR,
    started_at_utc       TIMESTAMP NOT NULL,
    finished_at_utc      TIMESTAMP NOT NULL,
    duration_seconds     DOUBLE NOT NULL,
    source_rows          BIGINT,
    accepted_rows        BIGINT,  -- valid, including already_loaded_rows
    rejected_rows        BIGINT,
    already_loaded_rows  BIGINT,
    quality_score        DOUBLE,
    error_message        VARCHAR
);

CREATE TABLE IF NOT EXISTS data_quality_results (
    run_id            VARCHAR NOT NULL,
    rule              VARCHAR NOT NULL,
    severity          VARCHAR NOT NULL,
    affected_records  BIGINT NOT NULL,
    affected_share    DOUBLE NOT NULL,
    PRIMARY KEY (run_id, rule)
);

-- Source text exactly as received.
CREATE TABLE IF NOT EXISTS raw_transactions (
    run_id                VARCHAR NOT NULL,
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR,
    stock_code            VARCHAR,
    description           VARCHAR,
    quantity              VARCHAR,
    invoice_date          VARCHAR,
    unit_price            VARCHAR,
    customer_id           VARCHAR,
    country               VARCHAR,
    ingested_at_utc       TIMESTAMP NOT NULL,
    PRIMARY KEY (run_id, source_record_number)
);

CREATE TABLE IF NOT EXISTS rejected_transactions (
    run_id                VARCHAR NOT NULL,
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR,
    stock_code            VARCHAR,
    description           VARCHAR,
    quantity              VARCHAR,
    invoice_date          VARCHAR,
    unit_price            VARCHAR,
    customer_id           VARCHAR,
    country               VARCHAR,
    rejection_reasons     VARCHAR NOT NULL,
    ingested_at_utc       TIMESTAMP NOT NULL,
    PRIMARY KEY (run_id, source_record_number)
);

-- Completed sales only.
CREATE TABLE IF NOT EXISTS clean_transactions (
    transaction_key       VARCHAR PRIMARY KEY,
    run_id                VARCHAR NOT NULL,
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR NOT NULL,
    stock_code            VARCHAR NOT NULL,
    description           VARCHAR,
    quantity              INTEGER NOT NULL CHECK (quantity > 0),
    invoice_datetime      TIMESTAMP NOT NULL,
    unit_price            DECIMAL(38, 4) NOT NULL CHECK (unit_price > 0),
    customer_id           VARCHAR,
    country               VARCHAR,
    line_revenue          DECIMAL(38, 4) NOT NULL,
    quality_warnings      VARCHAR,
    ingested_at_utc       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS returns_transactions (
    transaction_key       VARCHAR PRIMARY KEY,
    run_id                VARCHAR NOT NULL,
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR NOT NULL,
    stock_code            VARCHAR NOT NULL,
    description           VARCHAR,
    quantity              INTEGER NOT NULL CHECK (quantity < 0),
    invoice_datetime      TIMESTAMP NOT NULL,
    unit_price            DECIMAL(38, 4) NOT NULL CHECK (unit_price > 0),
    customer_id           VARCHAR,
    country               VARCHAR,
    line_revenue          DECIMAL(38, 4) NOT NULL,
    quality_warnings      VARCHAR,
    ingested_at_utc       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS cancellation_transactions (
    transaction_key       VARCHAR PRIMARY KEY,
    run_id                VARCHAR NOT NULL,
    source_record_number  BIGINT NOT NULL,
    invoice_no            VARCHAR NOT NULL,
    stock_code            VARCHAR NOT NULL,
    description           VARCHAR,
    quantity              INTEGER NOT NULL CHECK (quantity < 0),
    invoice_datetime      TIMESTAMP NOT NULL,
    unit_price            DECIMAL(38, 4) NOT NULL CHECK (unit_price > 0),
    customer_id           VARCHAR,
    country               VARCHAR,
    line_revenue          DECIMAL(38, 4) NOT NULL,
    quality_warnings      VARCHAR,
    ingested_at_utc       TIMESTAMP NOT NULL
);

CREATE OR REPLACE VIEW accepted_transactions AS
SELECT *, 'sale' AS transaction_type FROM clean_transactions
UNION ALL
SELECT *, 'return' FROM returns_transactions
UNION ALL
SELECT *, 'cancellation' FROM cancellation_transactions;
