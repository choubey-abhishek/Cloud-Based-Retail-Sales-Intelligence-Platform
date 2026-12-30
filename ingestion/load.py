"""Store transformed records in local CSV files or a local DuckDB database."""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import pandas as pd

from ingestion.errors import LoadError
from ingestion.extract import IngestionMetadata

if TYPE_CHECKING:
    import duckdb

logger = logging.getLogger("retailpulse.ingestion.load")

WAREHOUSE_DIR = Path(__file__).resolve().parent.parent / "warehouse"

_INSERT_STAGING = """
INSERT INTO stg_sales
SELECT
    CAST(source_record_number AS BIGINT),
    CAST(invoice_no AS VARCHAR),
    CAST(stock_code AS VARCHAR),
    CAST(description AS VARCHAR),
    CAST(quantity AS INTEGER),
    CAST(invoice_datetime AS TIMESTAMP),
    CAST(unit_price AS DECIMAL(38, 4)),
    CAST(customer_id AS VARCHAR),
    CAST(country AS VARCHAR),
    CAST(transaction_type AS VARCHAR),
    CAST(line_revenue AS DECIMAL(38, 4))
FROM incoming_sales
"""

_INSERT_REJECTED = """
INSERT INTO rejected_records
SELECT
    CAST(source_record_number AS BIGINT),
    CAST(invoice_no AS VARCHAR),
    CAST(stock_code AS VARCHAR),
    CAST(description AS VARCHAR),
    CAST(quantity AS VARCHAR),
    CAST(invoice_date AS VARCHAR),
    CAST(unit_price AS VARCHAR),
    CAST(customer_id AS VARCHAR),
    CAST(country AS VARCHAR),
    CAST(rejection_reasons AS VARCHAR)
FROM incoming_rejected
"""

# Each query counts problems, so every result must be zero.
_INTEGRITY_CHECKS = {
    "fact rows differ from staging": """
        SELECT abs((SELECT count(*) FROM fact_sales) - (SELECT count(*) FROM stg_sales))
    """,
    "revenue differs from staging": """
        SELECT count(*) FROM (SELECT 1) AS one
        WHERE (SELECT sum(line_revenue) FROM fact_sales)
            IS DISTINCT FROM (SELECT sum(line_revenue) FROM stg_sales)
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


@dataclass(frozen=True, slots=True)
class SalesBatch:
    """Everything a loader needs to store one ingestion run."""

    metadata: IngestionMetadata
    clean: pd.DataFrame
    rejected: pd.DataFrame


class SalesLoader(Protocol):
    """Storage target. A future BigQuery loader only has to provide ``load``."""

    def load(self, batch: SalesBatch) -> None:
        """Store the batch, or raise LoadError."""


class CsvLoader:
    """Write accepted and rejected records to CSV files in one directory."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def load(self, batch: SalesBatch) -> None:
        """Write ``sales_clean.csv`` and ``sales_rejected.csv``."""
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            batch.clean.to_csv(self._directory / "sales_clean.csv", index=False)
            batch.rejected.to_csv(self._directory / "sales_rejected.csv", index=False)
        except OSError as error:
            raise LoadError(f"Cannot write to {self._directory}: {error}") from error
        logger.info("Wrote CSV files", extra={"run_id": batch.metadata.run_id})


class DuckDbLoader:
    """Replace the local warehouse with the contents of one batch.

    A source file is treated as a complete snapshot, so loading it again gives the
    same tables. A failed load is rolled back and leaves the previous data in place.
    """

    def __init__(self, database: Path) -> None:
        try:
            import duckdb
        except ImportError as error:
            raise LoadError("DuckDB is not installed; see README.md") from error
        self._duckdb = duckdb
        self._database = database

    def load(self, batch: SalesBatch) -> None:
        """Load staging tables and rebuild the star schema in one transaction."""
        try:
            self._database.parent.mkdir(parents=True, exist_ok=True)
            with self._duckdb.connect(str(self._database)) as connection:
                connection.begin()
                try:
                    self._load_batch(connection, batch)
                except Exception:
                    connection.rollback()
                    raise
                connection.commit()
        except (self._duckdb.Error, OSError) as error:
            raise LoadError(f"DuckDB load failed: {error}") from error
        logger.info("Loaded DuckDB", extra={"run_id": batch.metadata.run_id})

    @staticmethod
    def _load_batch(connection: "duckdb.DuckDBPyConnection", batch: SalesBatch) -> None:
        connection.execute(_read_sql("schema/duckdb.sql"))
        connection.register("incoming_sales", batch.clean)
        connection.register("incoming_rejected", batch.rejected)
        connection.execute(_INSERT_STAGING)
        connection.execute(_INSERT_REJECTED)

        metadata = batch.metadata
        connection.execute(
            "INSERT INTO ingestion_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                metadata.run_id,
                metadata.source_name,
                metadata.source_sha256,
                metadata.encoding,
                metadata.extracted_at.replace(tzinfo=None),
                metadata.row_count,
                len(batch.clean),
                len(batch.rejected),
            ],
        )
        connection.execute(_read_sql("transformations/duckdb_star_schema.sql"))

        for problem, query in _INTEGRITY_CHECKS.items():
            row = connection.execute(query).fetchone()
            if row is None or row[0] != 0:
                raise LoadError(f"Warehouse integrity check failed: {problem}")


def _read_sql(relative_path: str) -> str:
    return (WAREHOUSE_DIR / relative_path).read_text(encoding="utf-8")
