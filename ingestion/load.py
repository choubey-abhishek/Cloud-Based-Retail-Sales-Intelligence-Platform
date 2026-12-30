"""Store pipeline results in a local DuckDB database."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import duckdb

from data_quality.quality_report import QualityReport
from ingestion.errors import LoadError
from ingestion.transform import TransformResult

logger = logging.getLogger("retailpulse.ingestion.load")

WAREHOUSE_DIR = Path(__file__).resolve().parent.parent / "warehouse"

TABLES_BY_TYPE = {
    "sale": "clean_transactions",
    "return": "returns_transactions",
    "cancellation": "cancellation_transactions",
}
TRANSACTION_TABLES = (
    "raw_transactions",
    "rejected_transactions",
    *TABLES_BY_TYPE.values(),
)

# chr(31) separates the values and chr(30) stands for a missing one, so different
# records cannot produce the same text.
_CREATE_INCOMING = """
CREATE TEMP TABLE incoming AS
WITH typed AS (
    SELECT
        CAST(source_record_number AS BIGINT) AS source_record_number,
        CAST(invoice_no AS VARCHAR) AS invoice_no,
        CAST(stock_code AS VARCHAR) AS stock_code,
        CAST(description AS VARCHAR) AS description,
        CAST(quantity AS INTEGER) AS quantity,
        CAST(invoice_datetime AS TIMESTAMP) AS invoice_datetime,
        CAST(unit_price AS DECIMAL(38, 4)) AS unit_price,
        CAST(customer_id AS VARCHAR) AS customer_id,
        CAST(country AS VARCHAR) AS country,
        CAST(line_revenue AS DECIMAL(38, 4)) AS line_revenue,
        CAST(quality_warnings AS VARCHAR) AS quality_warnings,
        CAST(transaction_type AS VARCHAR) AS transaction_type
    FROM accepted_frame
)
SELECT
    md5(concat_ws(
        chr(31),
        invoice_no,
        stock_code,
        coalesce(description, chr(30)),
        CAST(quantity AS VARCHAR),
        strftime(invoice_datetime, '%Y-%m-%dT%H:%M:%S.%f'),
        CAST(unit_price AS VARCHAR),
        coalesce(customer_id, chr(30)),
        coalesce(country, chr(30))
    )) AS transaction_key,
    *
FROM typed
"""

_CREATE_ALREADY_LOADED = """
CREATE TEMP TABLE already_loaded AS
SELECT transaction_key, source_record_number
FROM incoming
SEMI JOIN accepted_transactions USING (transaction_key)
"""

_SOURCE_COLUMNS = """
    CAST(source_record_number AS BIGINT),
    CAST(invoice_no AS VARCHAR),
    CAST(stock_code AS VARCHAR),
    CAST(description AS VARCHAR),
    CAST(quantity AS VARCHAR),
    CAST(invoice_date AS VARCHAR),
    CAST(unit_price AS VARCHAR),
    CAST(customer_id AS VARCHAR),
    CAST(country AS VARCHAR)
"""

# The inserted names are constants from this module; all values are parameters.
_INSERT_RAW = f"""
INSERT INTO raw_transactions SELECT ?, {_SOURCE_COLUMNS}, ? FROM source_frame
"""  # noqa: S608

_INSERT_REJECTED = f"""
INSERT INTO rejected_transactions
SELECT ?, {_SOURCE_COLUMNS}, CAST(rejection_reasons AS VARCHAR), ? FROM rejected_frame
"""  # noqa: S608

_INSERT_ALREADY_LOADED = f"""
INSERT INTO rejected_transactions
SELECT ?, {_SOURCE_COLUMNS}, 'already_loaded', ?
FROM source_frame
SEMI JOIN already_loaded USING (source_record_number)
"""  # noqa: S608

_INSERT_TRANSACTIONS = """
INSERT INTO {table}
SELECT
    transaction_key, ?, source_record_number, invoice_no, stock_code, description,
    quantity, invoice_datetime, unit_price, customer_id, country, line_revenue,
    quality_warnings, ?
FROM incoming
ANTI JOIN already_loaded USING (transaction_key)
WHERE transaction_type = ?
"""

# Each query counts problems, so every result must be zero.
_INTEGRITY_CHECKS = {
    "source records are not all accounted for": """
        SELECT abs(
            (SELECT count(*) FROM raw_transactions)
            - (SELECT count(*) FROM accepted_transactions)
            - (SELECT count(*) FROM rejected_transactions)
        )
    """,
    "fact_sales differs from the accepted transactions": """
        SELECT count(*) FROM (SELECT 1) AS one
        WHERE (SELECT (count(*), sum(line_revenue)) FROM fact_sales)
            IS DISTINCT FROM
            (SELECT (count(*), sum(line_revenue)) FROM accepted_transactions)
    """,
    "sales without a product": """
        SELECT count(*) FROM fact_sales ANTI JOIN dim_product USING (stock_code)
    """,
    "sales without a customer": """
        SELECT count(*) FROM fact_sales ANTI JOIN dim_customer USING (customer_id)
    """,
    "sales without a date": """
        SELECT count(*) FROM fact_sales ANTI JOIN dim_date USING (date_key)
    """,
}

Metrics = dict[str, Decimal | int]


class LoadMode(StrEnum):
    """How a batch is combined with data that is already stored."""

    FULL = "full"  # replace all stored transactions
    INCREMENTAL = "incremental"  # add transactions that are not stored yet


@dataclass(frozen=True, slots=True)
class PipelineRun:
    """One row of ``pipeline_runs``. Counts are None until their stage is reached."""

    run_id: str
    load_mode: LoadMode
    source_name: str
    started_at: datetime
    status: str = "running"
    source_sha256: str | None = None
    finished_at: datetime | None = None
    source_rows: int | None = None
    accepted_rows: int | None = None
    rejected_rows: int | None = None
    already_loaded_rows: int | None = None
    quality_score: float | None = None
    error_message: str | None = None

    @property
    def duration_seconds(self) -> float:
        """Elapsed time, up to now if the run has not finished."""
        return (
            (self.finished_at or datetime.now(UTC)) - self.started_at
        ).total_seconds()

    def finish(self, status: str, **changes: object) -> "PipelineRun":
        """Return a finished copy of this run."""
        return replace(self, status=status, finished_at=datetime.now(UTC), **changes)


class SalesWarehouse(Protocol):
    """What the pipeline needs from storage, so BigQuery can be added later."""

    def has_source(self, sha256: str) -> bool:
        """Return whether this exact file is part of the stored data."""

    def load(
        self, run: PipelineRun, result: TransformResult, quality: QualityReport
    ) -> tuple[PipelineRun, Metrics]:
        """Store a batch and return the finished run and the warehouse metrics."""

    def record_run(self, run: PipelineRun) -> None:
        """Store a run that did not load any data."""


class DuckDbWarehouse:
    """A local DuckDB file. Every operation is one transaction."""

    def __init__(self, database: Path) -> None:
        self._database = database

    @contextmanager
    def _transaction(self) -> Iterator[duckdb.DuckDBPyConnection]:
        try:
            self._database.parent.mkdir(parents=True, exist_ok=True)
            with duckdb.connect(
                str(self._database),
                # Never download extensions: the pipeline must work offline.
                config={"autoinstall_known_extensions": "false"},
            ) as connection:
                connection.begin()
                try:
                    yield connection
                except BaseException:
                    connection.rollback()
                    raise
                connection.commit()
        except (duckdb.Error, OSError) as error:
            raise LoadError(f"DuckDB operation failed: {error}") from error

    def has_source(self, sha256: str) -> bool:
        """Return whether this exact file is part of the stored data."""
        if not self._database.exists():
            return False
        with self._transaction() as connection:
            connection.execute(_read_sql("schema/duckdb.sql"))
            row = connection.execute(
                """
                SELECT count(*) FROM pipeline_runs
                WHERE source_sha256 = ?
                    AND run_id IN (SELECT DISTINCT run_id FROM raw_transactions)
                """,
                [sha256],
            ).fetchone()
        return row is not None and row[0] > 0

    def load(
        self, run: PipelineRun, result: TransformResult, quality: QualityReport
    ) -> tuple[PipelineRun, Metrics]:
        """Store a batch, rebuild the star schema and check the result.

        If anything fails, the database keeps its previous contents.
        """
        with self._transaction() as connection:
            if run.load_mode is LoadMode.FULL:
                for table in TRANSACTION_TABLES:
                    connection.execute(f"DROP TABLE IF EXISTS {table}")
            connection.execute(_read_sql("schema/duckdb.sql"))

            already_loaded = _insert_transactions(connection, run, result)
            _insert_quality_results(connection, quality)
            connection.execute(_read_sql("schema/duckdb_star_schema.sql"))
            connection.execute(_read_sql("transformations/duckdb_star_schema.sql"))
            _check_integrity(connection)

            metrics = _read_metrics(connection)
            finished = run.finish("succeeded", already_loaded_rows=already_loaded)
            _insert_run(connection, finished)
        logger.info(
            "Loaded DuckDB",
            extra={"run_id": run.run_id, "already_loaded": already_loaded},
        )
        return finished, metrics

    def record_run(self, run: PipelineRun) -> None:
        """Store a skipped or failed run."""
        with self._transaction() as connection:
            connection.execute(_read_sql("schema/duckdb.sql"))
            _insert_run(connection, run)


def _insert_transactions(
    connection: duckdb.DuckDBPyConnection, run: PipelineRun, result: TransformResult
) -> int:
    """Insert all records of a batch; return how many were already stored."""
    connection.register("source_frame", result.source)
    connection.register("accepted_frame", result.accepted)
    connection.register("rejected_frame", result.rejected)
    connection.execute(_CREATE_INCOMING)
    connection.execute(_CREATE_ALREADY_LOADED)

    lineage = [run.run_id, _naive_utc(run.started_at)]
    connection.execute(_INSERT_RAW, lineage)
    connection.execute(_INSERT_REJECTED, lineage)
    connection.execute(_INSERT_ALREADY_LOADED, lineage)
    for transaction_type, table in TABLES_BY_TYPE.items():
        connection.execute(
            _INSERT_TRANSACTIONS.format(table=table), [*lineage, transaction_type]
        )
    row = connection.execute("SELECT count(*) FROM already_loaded").fetchone()
    return int(row[0]) if row else 0


def _insert_quality_results(
    connection: duckdb.DuckDBPyConnection, quality: QualityReport
) -> None:
    connection.executemany(
        "INSERT INTO data_quality_results VALUES (?, ?, ?, ?, ?)",
        [
            [quality.run_id, r.rule, r.severity, r.records, quality.share(r.records)]
            for r in quality.rules
        ],
    )


def _insert_run(connection: duckdb.DuckDBPyConnection, run: PipelineRun) -> None:
    connection.execute(
        "INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            run.run_id,
            run.status,
            run.load_mode,
            run.source_name,
            run.source_sha256,
            _naive_utc(run.started_at),
            _naive_utc(run.finished_at or datetime.now(UTC)),
            run.duration_seconds,
            run.source_rows,
            run.accepted_rows,
            run.rejected_rows,
            run.already_loaded_rows,
            run.quality_score,
            run.error_message,
        ],
    )


def _check_integrity(connection: duckdb.DuckDBPyConnection) -> None:
    for problem, query in _INTEGRITY_CHECKS.items():
        row = connection.execute(query).fetchone()
        if row is None or row[0] != 0:
            raise LoadError(f"Warehouse integrity check failed: {problem}")


def _read_metrics(connection: duckdb.DuckDBPyConnection) -> Metrics:
    cursor = connection.execute("SELECT * FROM sales_metrics")
    names = [column[0] for column in cursor.description or []]
    return dict(zip(names, cursor.fetchone() or (), strict=True))


def _naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None)


def _read_sql(relative_path: str) -> str:
    return (WAREHOUSE_DIR / relative_path).read_text(encoding="utf-8")
