"""Tests for the local DuckDB warehouse. Skipped if DuckDB is not installed."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import MIXED_ROWS, make_row

from ingestion import load
from ingestion.errors import LoadError
from ingestion.pipeline import DATABASE_NAME, run_pipeline

duckdb = pytest.importorskip("duckdb")

WriteCsv = Callable[..., Path]


def query(output: Path, sql: str) -> list[tuple[object, ...]]:
    with duckdb.connect(str(output / DATABASE_NAME), read_only=True) as connection:
        return connection.execute(sql).fetchall()


@pytest.fixture
def output(write_csv: WriteCsv, tmp_path: Path) -> Path:
    directory = tmp_path / "out"
    run_pipeline(write_csv(MIXED_ROWS), directory)
    return directory


def test_star_schema_contents(output: Path) -> None:
    assert query(output, "SELECT count(*), sum(line_revenue) FROM fact_sales") == [
        (6, Decimal("11.5000"))
    ]
    assert query(output, "SELECT * FROM dim_product ORDER BY stock_code") == [
        ("TEST1", "Item 1"),
        ("TEST2", "Café mug"),
        ("TEST3", "Item 1"),
    ]
    assert query(
        output, "SELECT customer_id, is_identified FROM dim_customer ORDER BY 1"
    ) == [("1", True), ("UNKNOWN", False)]
    assert query(
        output, "SELECT count(*) FROM fact_sales WHERE customer_id = 'UNKNOWN'"
    ) == [(1,)]


def test_date_dimension_has_no_gaps(output: Path) -> None:
    rows = query(
        output,
        "SELECT date_key, month_name, iso_weekday, is_weekend FROM dim_date ORDER BY 1",
    )

    assert rows == [
        (20110131, "January", 1, False),
        (20110201, "February", 2, False),
        (20110202, "February", 3, False),
    ]


def test_rejected_records_are_kept(output: Path) -> None:
    assert query(
        output,
        "SELECT invoice_date FROM rejected_records "
        "WHERE rejection_reasons = 'invalid_date'",
    ) == [("not a date",)]


def test_reload_replaces_data_and_keeps_run_history(
    output: Path, write_csv: WriteCsv
) -> None:
    run_pipeline(write_csv([make_row()]), output)

    assert query(output, "SELECT count(*) FROM fact_sales") == [(1,)]
    assert query(output, "SELECT count(*) FROM rejected_records") == [(0,)]
    assert query(
        output, "SELECT accepted_rows FROM ingestion_runs ORDER BY source_rows"
    ) == [(1,), (6,)]


def test_failed_load_leaves_previous_data(
    output: Path, write_csv: WriteCsv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(load._INTEGRITY_CHECKS, "forced failure", "SELECT 1")

    with pytest.raises(LoadError, match="forced failure"):
        run_pipeline(write_csv([make_row()]), output)

    assert query(output, "SELECT count(*) FROM fact_sales") == [(6,)]
    assert query(output, "SELECT count(*) FROM ingestion_runs") == [(1,)]
