# Data

| Folder | Contents | In Git |
|---|---|---|
| `raw/` | Source files, never edited | No |
| `processed/` | One folder per pipeline run, plus `retailpulse.duckdb` | No |
| `sample/` | Small synthetic files only | Yes |

`processed/` holds customer IDs and purchase history. Delete old run folders when they
are no longer needed.

## Source: UCI Online Retail

- Page: <https://archive.ics.uci.edu/dataset/352/online+retail>
- Citation: Chen, D. (2015). *Online Retail* [Dataset]. UCI Machine Learning
  Repository. <https://doi.org/10.24432/C5BW33>
- Content, as described by UCI: transactions of a UK-based online retailer from
  1 December 2010 to 9 December 2011, 541,909 rows.
- Licence: listed by UCI as CC BY 4.0. Check the page before redistributing the data.

**Status:** not downloaded. No real transactions have been processed yet.

## Adding the dataset

1. Download it from the page above.
2. If it is an `.xlsx` file, open it and save it as **CSV UTF-8**.
3. Save it as `data/raw/online_retail.csv`.
4. Open the CSV in a text editor and check the date format. Excel writes dates in the
   Windows regional format, which may put the day first. In that case, use
   `--date-format`, as shown in the main README.

### In a codespace

This avoids storing the dataset on a small laptop. Do it only after approval to place the
data there, and do it by hand; nothing in this project downloads or uploads data.

1. Upload the CSV by dragging it into `data/raw/` in the file explorer.
2. Run `git status` and confirm that the file is not listed.
3. Delete the codespace to remove the data when it is no longer needed.

The pipeline reads CSV only. An `.xlsx` file must be converted first, because Excel
support would need the `openpyxl` package.

## Expected columns

Order, letter case, spaces and underscores in headers do not matter. Extra columns are
ignored with a warning.

| Column | Type | Required value | Meaning |
|---|---|---|---|
| `InvoiceNo` | text | Yes | Invoice number; a `C` prefix marks a cancellation |
| `StockCode` | text | Yes | Product code |
| `Description` | text | No | Product name |
| `Quantity` | whole number | Yes | Units; negative on cancellations |
| `InvoiceDate` | date and time | Yes | When the invoice was created |
| `UnitPrice` | decimal | Yes | Price per unit in pounds sterling |
| `CustomerID` | text | No | Customer number |
| `Country` | text | No | Customer's country |

## Sample file specification

A file in `sample/` must:

- use the columns above, UTF-8 encoding and at most 1,000 rows;
- be fully synthetic, never copied or altered from real transactions;
- have `synthetic` in its name;
- include at least one cancellation, one missing customer and one rejected record.

No sample file exists yet. Tests generate their own synthetic records.
