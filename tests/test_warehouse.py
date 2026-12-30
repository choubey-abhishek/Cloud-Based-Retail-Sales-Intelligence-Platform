"""Tests for the local DuckDB warehouse."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
from conftest import MIXED_ROWS, make_row

from ingestion import load
from ingestion.errors import LoadError, PipelineError
from ingestion.load import DuckDbWarehouse, LoadMode
from ingestion.pipeline import PipelineSummary, run_pipeline

WriteCsv = Callable[..., Path]


class Harness:
    """Runs the pipeline on synthetic records and queries the result."""

    def __init__(self, write_csv: WriteCsv, directory: Path) -> None:
        self._write_csv = write_csv
        self._database = directory / "test.duckdb"
        self.reports = directory / "reports"

    def run(
        self, rows: list[dict[str, str]], mode: LoadMode = LoadMode.FULL
    ) -> PipelineSummary:
        return run_pipeline(
            self._write_csv(rows),
            DuckDbWarehouse(self._database),
            self.reports,
            mode=mode,
        )

    def query(self, sql: str) -> list[tuple[object, ...]]:
        with duckdb.connect(str(self._database), read_only=True) as connection:
            return connection.execute(sql).fetchall()

    def counts(self) -> dict[str, object]:
        """Return the number of rows in every transaction table and fact_sales."""
        return {
            table: self.query(f"SELECT count(*) FROM {table}")[0][0]  # noqa: S608
            for table in (*load.TRANSACTION_TABLES, "fact_sales")
        }


@pytest.fixture
def warehouse(write_csv: WriteCsv, tmp_path: Path) -> Harness:
    return Harness(write_csv, tmp_path)


MIXED_COUNTS = {
    "raw_transactions": 11,
    "rejected_transactions": 4,
    "clean_transactions": 5,
    "returns_transactions": 1,
    "cancellation_transactions": 1,
    "fact_sales": 7,
}


def test_full_load_fills_every_table(warehouse: Harness) -> None:
    summary = warehouse.run(MIXED_ROWS)

    assert warehouse.counts() == MIXED_COUNTS
    assert warehouse.query("SELECT quantity, invoice_no FROM returns_transactions") == [
        (-3, "900010")
    ]
    assert warehouse.query(
        "SELECT invoice_date FROM rejected_transactions "
        "WHERE rejection_reasons = 'invalid_date'"
    ) == [("not a date",)]
    assert warehouse.query(
        "SELECT severity, affected_records FROM data_quality_results "
        "WHERE rule = 'missing_customer_id'"
    ) == [("WARNING", 1)]
    assert warehouse.query(
        "SELECT status, source_rows, accepted_rows, rejected_rows, quality_score, "
        "duration_seconds > 0 FROM pipeline_runs"
    ) == [("succeeded", 11, 7, 4, 54.55, True)]
    assert summary.run.status == "succeeded"


def test_metrics_keep_transaction_types_apart(warehouse: Harness) -> None:
    metrics = warehouse.run(MIXED_ROWS).metrics

    assert metrics == {
        "gross_sales_value": Decimal(13),
        "return_value": Decimal(6),
        "cancellation_value": Decimal("1.5"),
        "net_sales_value": Decimal("5.5"),
        "total_quantity": 18,
        "invoice_count": 5,
        "product_count": 3,
        "customer_count": 1,
        "cancellation_count": 1,
    }


def test_star_schema_contents(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS)

    assert warehouse.query("SELECT * FROM dim_product ORDER BY stock_code") == [
        ("10001", "Item 1"),
        ("10002A", "Café mug"),
        ("10003", "Item 1"),
    ]
    assert warehouse.query(
        "SELECT customer_id, is_identified FROM dim_customer ORDER BY 1"
    ) == [("12345", True), ("UNKNOWN", False)]
    assert warehouse.query(
        "SELECT date_key, month_name, iso_weekday, is_weekend FROM dim_date ORDER BY 1"
    ) == [
        (20110131, "January", 1, False),
        (20110201, "February", 2, False),
        (20110202, "February", 3, False),
    ]


def test_repeated_full_load_gives_the_same_data(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS)
    before = warehouse.query("SELECT * FROM fact_sales ORDER BY ALL")

    warehouse.run(MIXED_ROWS)

    assert warehouse.counts() == MIXED_COUNTS
    assert warehouse.query("SELECT * FROM fact_sales ORDER BY ALL") == before
    assert warehouse.query("SELECT count(*) FROM pipeline_runs") == [(2,)]


def test_full_load_replaces_other_data(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS)

    warehouse.run([make_row(InvoiceNo="900099")])

    assert warehouse.query("SELECT invoice_no FROM fact_sales") == [("900099",)]


def test_incremental_load_skips_a_known_file(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS)

    summary = warehouse.run(MIXED_ROWS, LoadMode.INCREMENTAL)

    assert summary.run.status == "skipped"
    assert summary.metrics is None
    assert warehouse.counts() == MIXED_COUNTS


def test_incremental_load_only_adds_new_transactions(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS, LoadMode.INCREMENTAL)
    new = make_row(InvoiceNo="900099", Quantity="4")

    summary = warehouse.run([*MIXED_ROWS, new], LoadMode.INCREMENTAL)

    assert summary.run.already_loaded_rows == 7
    counts = warehouse.counts()
    assert counts["fact_sales"] == 8
    assert counts["raw_transactions"] == 23
    assert counts["rejected_transactions"] == 15
    assert warehouse.query(
        "SELECT count(*) FROM rejected_transactions "
        "WHERE rejection_reasons = 'already_loaded'"
    ) == [(7,)]


def test_failed_load_keeps_previous_data_and_is_recorded(
    warehouse: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    warehouse.run(MIXED_ROWS)
    monkeypatch.setitem(load._INTEGRITY_CHECKS, "forced failure", "SELECT 1")

    with pytest.raises(LoadError, match="forced failure"):
        warehouse.run([make_row()])

    assert warehouse.counts() == MIXED_COUNTS
    assert warehouse.query(
        "SELECT status, source_rows FROM pipeline_runs ORDER BY started_at_utc"
    ) == [("succeeded", 11), ("failed", 1)]


def test_fully_rejected_file_keeps_data_and_evidence(warehouse: Harness) -> None:
    warehouse.run(MIXED_ROWS)

    with pytest.raises(PipelineError, match="Every record was rejected"):
        warehouse.run([make_row(Quantity="0")])

    assert warehouse.counts() == MIXED_COUNTS
    assert len(list(warehouse.reports.glob("*/sales_rejected.csv"))) == 1
