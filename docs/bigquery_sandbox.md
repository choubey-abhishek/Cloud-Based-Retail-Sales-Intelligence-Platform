# BigQuery Sandbox

**Status:** not connected. The SQL has never been run in BigQuery. DuckDB is the working
warehouse and stays the fallback.

Official documentation was checked on 2026-12-30. Check it again before connecting.

## Verified in the documentation

| Topic | What it says | Source |
|---|---|---|
| Cost | No credit card or billing account needed | [Sandbox] |
| Data changes | DML statements are not supported | [Sandbox] |
| Also unsupported | Streaming, continuous queries, Data Transfer Service, edition-only features; the list is not complete | [Sandbox] |
| Expiration | Tables, views and partitions expire after 60 days | [Sandbox] |
| Storage | 10 GiB **lifetime** limit; deleting data does not give it back | [Sandbox] |
| Queries | 1 TiB processed per month | [Sandbox] |
| Partitions | Expiry counts from the partition's own date, so old partitions expire at once | [Partitions] |
| `CREATE OR REPLACE TABLE ... CLUSTER BY ... AS SELECT` | Valid BigQuery syntax | [DDL] |
| `ASSERT` | `FALSE` or `NULL` raises an error; the message must be a string literal | [ASSERT] |
| Transactions | Cannot create or replace permanent tables | [Transactions] |
| Keys | Not enforced; violated keys can give incorrect query results | [Keys] |

[Sandbox]: https://docs.cloud.google.com/bigquery/docs/sandbox
[Partitions]: https://docs.cloud.google.com/bigquery/docs/managing-partitioned-tables
[DDL]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language
[ASSERT]: https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/debugging-statements
[Transactions]: https://docs.cloud.google.com/bigquery/docs/transactions
[Keys]: https://docs.cloud.google.com/bigquery/docs/primary-foreign-keys

## Not verified

The documentation read did not settle these points:

- whether Sandbox allows `CREATE TABLE AS SELECT`, temporary tables, `ASSERT` and
  multi-statement scripts (it lists none of them as supported or unsupported);
- whether a failed statement always stops the script, and whether earlier replacements
  are kept;
- whether replacing a table restarts its 60-day expiration;
- whether temporary tables count towards the 10 GiB lifetime limit;
- whether BigQuery accepts every statement in this repository.

If Sandbox rejects scripts, each statement can be run on its own, with `new_*` changed to
regular tables. In that case, stop by hand when a check fails.

## How the SQL is designed

1. **No DML, transactions or partitions.** Only `ASSERT` and `CREATE` statements.
2. **Staging is checked first.** Empty staging, repeated source records and identical
   transactions stop the script.
3. **New tables are built and checked separately** as temporary tables.
4. **Warehouse tables are replaced last**, only after every check has passed.

The four replacements are not one atomic step. If one fails, rerun the script; the result
is the same each time. Anything added to those tables by hand is lost.

Staging must be **replaced** on every load, never appended to.

## Storage and expiration

- Treat BigQuery as a disposable copy. Keep the source file and be ready to reload it at
  least every 60 days.
- Because the storage limit is a lifetime limit, avoid needless refreshes.

## First run checklist (needs approval)

1. Confirm that the project has no billing account.
2. In an empty test dataset, run one `CREATE TABLE AS SELECT`, one `CREATE TEMP TABLE` and
   one failing `ASSERT` followed by another statement.
3. Update the "Not verified" list with the results.
4. Load a small synthetic file before any real data.
