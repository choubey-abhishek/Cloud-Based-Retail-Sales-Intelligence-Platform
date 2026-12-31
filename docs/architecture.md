# Architecture

## Current flow

```mermaid
flowchart LR
    file[CSV or Excel] --> extract --> validate[Validate and transform]
    validate --> load[Load DuckDB] --> star[Star schema and metrics] --> report[Report]
```

| Component | Responsibility |
|---|---|
| `ingestion/extract.py` | Read the file as text, check its structure, record lineage |
| `ingestion/transform.py` | Standardise, convert types, classify, split accepted from rejected |
| `data_quality/validation.py` | Validation rules with severities |
| `data_quality/quality_report.py` | Counts, score, reconciliation, Markdown and JSON output |
| `ingestion/load.py` | DuckDB storage behind the `SalesWarehouse` interface |
| `ingestion/pipeline.py` | Order of stages, run history and the command line |
| `warehouse/` | Table definitions and star schema SQL |
| `analytics/` | KPI queries in SQL, read-only access to them, CSV export |
| `api/` | Read-only REST endpoints, response schemas, error handling |
| `src/retailpulse/` | Shared settings and logging |

## Decisions

**Values are read as text first.** Letting pandas guess types would turn bad values into
blanks before they could be reported.

**Rejected records are kept.** Each one keeps its source text and every rule it broke.
Accepted plus rejected must equal the source count, or the load is rolled back.

**Date formats are explicit.** `01/02/2011` is ambiguous, so day-first formats must be
requested. If more than 20% of dates do not match, the run fails. A day-first file that
only covers the first 12 days of months could still be misread, so check the period in
the quality report.

**Loads are repeatable.** Each transaction gets a key: a hash of all its business columns.
A full load replaces everything; an incremental load adds only unknown keys and lists the
rest in `rejected_transactions` as `already_loaded`. Each load is one transaction with
integrity checks, so a failed load keeps the previous data. A corrected record in a later
file counts as a new transaction, so corrections need a full load.

**The star schema is rebuilt after every load.** At this size it takes seconds and cannot
drift from the transaction tables.

**Failed and skipped runs are recorded** in `pipeline_runs`, with the error message.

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

Connecting needs a class with the `SalesWarehouse` methods that replaces staging, the
`google-cloud-bigquery` package, and credentials supplied outside the repository.

**The API opens the warehouse for each request.** It then always serves the latest load and
never keeps the file open. While the pipeline is writing, requests can get a 503 response.

## Later phases

`ml/`, `dashboards/` and `orchestration/` will be created with their first working code.

- **Dashboard:** reads small aggregated exports without customer IDs.

See [cloud development](cloud_development.md) and
[deployment options](deployment_options.md).
