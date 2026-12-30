# Architecture

## Current flow (local only)

```mermaid
flowchart LR
    raw[CSV in data/raw] --> extract --> transform --> report[Quality report]
    transform --> csv[Clean and rejected CSV]
    transform --> staging[DuckDB staging] --> star[Star schema]
```

| Component | Responsibility |
|---|---|
| `ingestion/extract.py` | Read the CSV as text, check its structure, record lineage |
| `ingestion/transform.py` | Standardise, convert types, split accepted from rejected |
| `data_quality/validation.py` | Row-level rules |
| `data_quality/quality_report.py` | Counts, reconciliation, Markdown and JSON output |
| `ingestion/load.py` | CSV and DuckDB storage behind the `SalesLoader` interface |
| `ingestion/pipeline.py` | Order of steps and the command line |
| `warehouse/` | Table definitions and star schema SQL |
| `src/retailpulse/` | Shared settings and logging |

## Decisions

**Values are read as text first.** Letting pandas guess types would turn bad values into
blanks before they could be reported.

**Rejected records are kept.** Each one keeps its source text and every rule it broke.
Accepted plus rejected must equal the source count, or the run stops before the warehouse.

**Date formats are explicit.** `01/02/2011` is ambiguous, so day-first formats must be
requested. If more than 20% of dates do not match, the run fails. A day-first file that
only covers the first 12 days of months could still be misread, so check the period in
the quality report.

**Each load is a full refresh.** A source file is a complete snapshot. The rebuild runs in
one transaction with integrity checks, so a failed load keeps the previous data. Loading
several files incrementally would need a different fact key.

**Natural keys instead of surrogate keys.** Stock codes and customer IDs are stable, and
no history is tracked in the dimensions. Surrogate keys become worthwhile with a second
source system or slowly changing dimensions.

**No `dim_store`.** The source has no store information. `Country` is the customer's
country, not a store location.

## BigQuery (planned, not connected)

`warehouse/*/bigquery*.sql` holds a version for BigQuery Sandbox that has not been run
there. It checks staging, builds temporary tables, checks them and only then replaces the
warehouse. Local tests cover its logic, not its BigQuery syntax. See
[BigQuery Sandbox](bigquery_sandbox.md) for the limits and open questions.

Connecting needs a loader with the same `load` method that replaces staging, the
`google-cloud-bigquery` package, and credentials supplied outside the repository.

## Later phases

`analytics/`, `ml/`, `api/`, `dashboards/` and `orchestration/` will be created with
their first working code.

- **API:** FastAPI routes call query functions in `analytics/`, so business logic is not
  repeated in the API. Swagger documentation comes with FastAPI.
- **Dashboard:** reads small aggregated exports without customer IDs.

See [cloud development](cloud_development.md) and
[deployment options](deployment_options.md).
