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

**Grain:** one accepted invoice line from the source file, either a sale or a cancellation.

| Column | Key | Definition |
|---|---|---|
| `sales_line_id` | PK | Record number in the source file; only unique within one load |
| `invoice_no` | | Invoice number, upper case |
| `date_key` | FK `dim_date` | Invoice date as `yyyymmdd` |
| `stock_code` | FK `dim_product` | Product code, upper case |
| `customer_id` | FK `dim_customer` | Customer number, or `UNKNOWN` if missing |
| `invoice_datetime` | | Invoice date and time; the source gives no time zone |
| `country` | | Customer's country on this transaction |
| `transaction_type` | | `cancellation` if the invoice number starts with `C`, else `sale` |
| `quantity` | | Units; negative for cancellations |
| `unit_price` | | Pounds sterling, 4 decimals |
| `line_revenue` | | `quantity * unit_price`; negative for cancellations |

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
| `first_transaction_date`, `last_transaction_date` | | Within the loaded file, including cancellations |

## Supporting tables

| Table | Grain |
|---|---|
| `stg_sales` | One accepted record; the input for the star schema |
| `rejected_records` | One rejected record, with its source text and reasons |
| `ingestion_runs` | One successful warehouse load; kept across loads |

## Business definitions

- **Net revenue:** sum of `line_revenue`.
- **Gross revenue:** sum of `line_revenue` where `transaction_type = 'sale'`.
- **Customer counts** must exclude `UNKNOWN`, which stands for many customers.

## Rejection rules

| Rule | A record is rejected when |
|---|---|
| `missing_<column>` | A required value is empty |
| `invalid_quantity` | Quantity is not a whole number within the 32-bit integer range |
| `zero_quantity` | Quantity is 0 |
| `negative_quantity_on_sale` | Quantity is negative without a `C` invoice |
| `positive_quantity_on_cancellation` | Quantity is positive on a `C` invoice |
| `invalid_price` | Price is not a number, or is above 1 billion |
| `non_positive_price` | Price is zero or negative after rounding to 4 decimals |
| `invalid_date` | The date does not match the file's format |
| `future_date` | The date is later than the time of the run |
| `duplicate_record` | Every column equals an earlier valid record |

## To review with real data

- **Zero prices:** rejected for now. They may be free items or stock adjustments.
- **Exact duplicates:** the source has no line number, so a genuine repeated line cannot
  be told apart from an export error.
- **Non-product codes:** postage, fees and manual adjustments may appear as stock codes.
  They currently count as products and revenue.
