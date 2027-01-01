# RETAILPULSE
Build by Abhishek Choubey

Retail sales intelligence platform: raw transactions to validated warehouse tables,
forecasts and dashboards. Developed locally first.

## Status

| Part | State |
|---|---|
| CSV extraction, validation, transformation | Working, tested with synthetic data |
| Excel extraction | Working only where `openpyxl` is installed; tested by the GitHub workflow |
| Data quality report and score | Working, tested with synthetic data |
| DuckDB warehouse, full and incremental loads | Working, tested with synthetic data |
| KPI queries and CSV export | Working, tested with synthetic data |
| BigQuery SQL | Logic tested locally, not run in BigQuery; no cloud connection exists |
| GitHub Codespaces configuration | Prepared, not yet tested in Codespaces |
| REST API | Tested with synthetic data by the GitHub workflow; not deployed |
| Forecasting, dashboards, scheduling | Not started |

No real sales data has been processed yet.

## Setup (Windows PowerShell)

Requires Python 3.13. Installing downloads packages from PyPI.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

To work in the browser instead, see [cloud development](docs/cloud_development.md).

## Run the pipeline

Add the dataset as described in [data/README.md](data/README.md), then run this from the
project folder:

```powershell
python -m ingestion.pipeline --input data/raw/online_retail.xlsx
```

| Option | Use |
|---|---|
| `--input` | Required; a `.csv` or `.xlsx` file |
| `--mode full` | Default. **Replaces** all stored transactions with this file |
| `--mode incremental` | Adds only transactions that are not stored yet; skips a known file |
| `--database` | DuckDB file; default `data/retailpulse.duckdb` |
| `--report-dir` | Report folder; default `data/processed` |
| `--export-csv` | Also writes accepted and rejected records as CSV |
| `--date-format "%d-%m-%Y %H:%M"` | Sets the date format, for example for day-first dates |

Each run writes `quality_report.md` and `quality_report.json` to its own folder. The exit
code is 0 for success or a skipped file, 1 for a failed run and 2 for wrong options.

## Export KPIs

After a pipeline run, this writes six small CSV files to `data/exports/`, ready for a
dashboard. They hold totals only, without customer or invoice numbers.

```powershell
python -m analytics.export
```

## Run the API

```bash
uvicorn api.main:create_app --factory
```

It listens on port 8000 of the same machine only. In a codespace, open the forwarded port
and keep it **private**: the API has no login.

| Endpoint | Returns |
|---|---|
| `/health` | Whether the API runs and has a warehouse |
| `/sales/summary` | Headline metrics |
| `/sales/daily?start=2011-01-01&end=2011-01-31` | Sales per day; both dates are optional |
| `/sales/monthly` | Sales per month |
| `/products/top?limit=20` | Best products by net sales, up to 1000 |
| `/customers/insights` | Customer totals, no individual customers |
| `/regions/performance` | Sales per customer country |
| `/docs` | Swagger documentation; the browser loads its scripts from a public CDN |

`/forecast` will be added with the first evaluated model.

## Checks

```powershell
pytest
ruff check .
ruff format --check .
```

## Configuration

Settings come from environment variables, and `.env.example` lists them all.
`.env` files are not loaded automatically. To change a setting for one session:

```powershell
$env:RETAILPULSE_LOG_LEVEL = "DEBUG"
```

## Layout

- `ingestion/`: extract, transform, load and the pipeline command
- `data_quality/`: validation rules and reports
- `warehouse/`: table definitions and star schema SQL
- `analytics/`: KPI queries and their CSV export
- `api/`: REST API for the KPIs
- `src/retailpulse/`: shared settings and logging
- `tests/`: automated tests
- `data/`: local data and its [documentation](data/README.md)
- `.devcontainer/`: GitHub Codespaces configuration
- `.github/workflows/`: runs the checks on GitHub after each push
- `docs/`: [architecture](docs/architecture.md),
  [data dictionary](docs/data_dictionary.md),
  [cloud development](docs/cloud_development.md),
  [BigQuery Sandbox](docs/bigquery_sandbox.md) and
  [deployment options](docs/deployment_options.md)

## Data and secrets

Git ignores everything in `data/` except `data/README.md` and `data/sample/`, which is
for small synthetic datasets only. Never commit credentials or real sales data.
