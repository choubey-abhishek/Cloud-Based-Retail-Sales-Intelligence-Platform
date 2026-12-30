# RETAILPULSE

Retail sales intelligence platform: raw transactions to validated warehouse tables,
forecasts and dashboards. Developed locally first.

## Status

| Part | State |
|---|---|
| CSV extraction, transformation and validation | Working, tested with synthetic data |
| Data quality report | Working, tested with synthetic data |
| DuckDB warehouse and star schema | Working, tested with synthetic data |
| BigQuery SQL | Logic tested locally, not run in BigQuery; no cloud connection exists |
| GitHub Codespaces configuration | Prepared, not yet tested in Codespaces |
| Analytics, forecasting, API, dashboards, scheduling | Not started |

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
python -m ingestion.pipeline data/raw/online_retail.csv
```

| Option | Use |
|---|---|
| `--csv-only` | Skip the DuckDB warehouse |
| `--date-format "%d-%m-%Y %H:%M"` | Set the date format, for example for day-first dates |

Each run creates `data/processed/<run id>/` with `sales_clean.csv`, `sales_rejected.csv`
and `quality_report.md` and `.json`. The warehouse is `data/processed/retailpulse.duckdb`.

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
- `src/retailpulse/`: shared settings and logging
- `tests/`: automated tests
- `data/`: local data and its [documentation](data/README.md)
- `.devcontainer/`: GitHub Codespaces configuration
- `docs/`: [architecture](docs/architecture.md),
  [data dictionary](docs/data_dictionary.md),
  [cloud development](docs/cloud_development.md),
  [BigQuery Sandbox](docs/bigquery_sandbox.md) and
  [deployment options](docs/deployment_options.md)

## Data and secrets

Git ignores everything in `data/` except `data/README.md` and `data/sample/`, which is
for small synthetic datasets only. Never commit credentials or real sales data.
