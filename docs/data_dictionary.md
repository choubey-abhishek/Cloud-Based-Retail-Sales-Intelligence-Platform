# Data dictionary

The source columns are described in [`data/README.md`](../data/README.md).

## Star schema

```mermaid
erDiagram
    dim_date ||--o{ fact_sales : date_key
    dim_product ||--o{ fact_sales : stock_code
    dim_customer ||--o{ fact_sales : customer_id
```

### `fact_sales`

**Grain:** one accepted invoice line: a sale, return or cancellation.

| Column | Key | Definition |
|---|---|---|
| `transaction_key` | PK | Hash of all business columns; the same in every load |
| `invoice_no` | | Invoice number, upper case |
| `date_key` | FK `dim_date` | Invoice date as `yyyymmdd` |
| `stock_code` | FK `dim_product` | Product code, upper case |
| `customer_id` | FK `dim_customer` | Customer number, or `UNKNOWN` if missing |
| `invoice_datetime` | | Invoice date and time; the source gives no time zone |
| `country` | | Customer's country on this transaction |
| `transaction_type` | | `sale`, `return` or `cancellation`; see below |
| `quantity` | | Units; negative for returns and cancellations |
| `unit_price` | | Pounds sterling, 4 decimals |
| `line_revenue` | | `quantity * unit_price`; negative for returns and cancellations |

Country is stored here because one customer can have transactions in several countries.

### `dim_date`

**Grain:** one calendar day, from the first to the last transaction without gaps.

| Column | Key | Definition |
|---|---|---|
| `date_key` | PK | `yyyymmdd` |
| `full_date`, `year`, `quarter`, `month`, `month_name`, `day_of_month` | | Calendar attributes |
| `iso_weekday` | | 1 = Monday, 7 = Sunday |
| `is_weekend` | | Saturday or Sunday |

### `dim_product`

**Grain:** one stock code.

| Column | Key | Definition |
|---|---|---|
| `stock_code` | PK | Product code |
| `description` | | Most frequent description, then the first alphabetically |

### `dim_customer`

**Grain:** one customer number, plus one `UNKNOWN` row.

| Column | Key | Definition |
|---|---|---|
| `customer_id` | PK | Customer number |
| `is_identified` | | False only for `UNKNOWN` |
| `first_transaction_date`, `last_transaction_date` | | Within the stored data, including returns and cancellations |

## Pipeline tables

| Table | Grain |
|---|---|
| `raw_transactions` | One source record, exactly as received |
| `clean_transactions` | One completed sale |
| `returns_transactions` | One return |
| `cancellation_transactions` | One cancelled invoice line |
| `rejected_transactions` | One rejected record, with its source text and reasons |
| `pipeline_runs` | One run: succeeded, skipped or failed; kept across loads |
| `data_quality_results` | One rule in one run, with severity and affected records |

`run_id` and `source_record_number` link every record to its file. The view
`accepted_transactions` combines sales, returns and cancellations. There are no extra
indexes: DuckDB stores data by column, and the queries scan whole tables.

## Transaction types

| Type | Rule |
|---|---|
| `cancellation` | Invoice number starts with `C`; quantity must be negative |
| `return` | Any other record with a negative quantity |
| `sale` | Everything else |

The source does not say whether cancelled goods had already been delivered, so goods sent
back may also appear as cancellations.

## Metrics

Defined once, in the view `sales_metrics`, for all stored data.

| Metric | Definition |
|---|---|
| `gross_sales_value` | Revenue of sales, before returns and cancellations |
| `return_value` | Value of returns, as a positive number |
| `cancellation_value` | Value of cancellations, as a positive number |
| `net_sales_value` | Gross sales minus returns minus cancellations |
| `total_quantity` | Units in sales |
| `invoice_count` | Different invoices with sales |
| `product_count` | Different stock codes sold |
| `customer_count` | Different identified customers with sales; `UNKNOWN` is not counted |
| `cancellation_count` | Different cancelled invoices |

A cancellation is not linked to its original sale, which may be outside the data. Net sales
can therefore subtract a cancellation without containing the matching sale.

## KPI exports

`gross_sales` counts sales only; `net_sales` also subtracts returns and cancellations.

| File | One row per | Notes |
|---|---|---|
| `sales_summary` | All data | The metrics above, plus `average_order_value`: gross sales per sales invoice |
| `sales_daily` | Calendar day | Days without transactions are included with zeros |
| `sales_monthly` | Month | `is_complete` is false if the data covers only part of the month |
| `top_products` | Product | Ranked by net sales; codes that are not products are left out |
| `customer_insights` | All data | A repeat customer has more than one sales invoice |
| `country_performance` | Customer country | Not a store location |

## Data quality rules

**CRITICAL** rejects the record. **WARNING** keeps it but lowers the score. **INFO** only
counts. A file without the required columns is refused as a whole.

| Rule | Severity | Applies when |
|---|---|---|
| `missing_invoice_no`, `missing_stock_code`, `missing_quantity`, `missing_invoice_date`, `missing_unit_price` | CRITICAL | The value is empty |
| `invalid_quantity` | CRITICAL | Not a whole number within the 32-bit integer range |
| `zero_quantity` | CRITICAL | Quantity is 0 |
| `positive_quantity_on_cancellation` | CRITICAL | A `C` invoice has a positive quantity |
| `invalid_price` | CRITICAL | Not a number, or above 1 billion |
| `negative_price`, `zero_price` | CRITICAL | Below zero, or zero after rounding to 4 decimals |
| `invalid_date` | CRITICAL | Does not match the file's date format |
| `future_date` | CRITICAL | Later than the time of the run |
| `duplicate_record` | CRITICAL | Every column equals an earlier valid record |
| `missing_customer_id`, `missing_description`, `missing_country` | WARNING | The value is empty |
| `unexpected_invoice_format` | WARNING | Not six digits, with or without `C` |
| `unexpected_customer_format` | WARNING | Not five digits |
| `non_product_stock_code` | INFO | Not five digits with optional letters, such as postage |
| `return_record`, `cancellation_record` | INFO | The record has that type, valid or not |

### Quality score

The average over all source records, times 100: a valid record counts 1, a valid record
with any warning 0.5, and a rejected record 0. The 0.5 is a chosen weight, not a standard,
so use the score to compare files, not as an absolute grade.

## To review with real data

- **Zero prices:** rejected for now. They may be free items or stock adjustments, also when
  the quantity is negative.
- **Exact duplicates:** the source has no line number, so a genuine repeated line cannot
  be told apart from an export error.
- **Non-product codes:** they currently count as products and revenue.
