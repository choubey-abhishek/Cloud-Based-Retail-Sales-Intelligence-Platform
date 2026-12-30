"""Tests for extraction, transformation, CSV loading and the command line."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from conftest import HEADERS, MIXED_ROWS, make_raw, make_row

from ingestion.errors import ExtractionError, PipelineError, TransformError
from ingestion.extract import extract_csv
from ingestion.pipeline import main, run_pipeline
from ingestion.transform import transform_sales

WriteCsv = Callable[..., Path]


@pytest.mark.parametrize(
    ("encoding", "detected"),
    [("utf-8", "utf-8-sig"), ("utf-8-sig", "utf-8-sig"), ("cp1252", "cp1252")],
)
def test_extract_reads_supported_encodings(
    write_csv: WriteCsv, encoding: str, detected: str
) -> None:
    result = extract_csv(write_csv([make_row(Description="Café £5")], encoding))

    assert result.data.loc[0, "Description"] == "Café £5"
    assert list(result.data.columns) == HEADERS
    assert result.metadata.encoding == detected
    assert result.metadata.row_count == 1
    assert len(result.metadata.source_sha256) == 64


def test_extract_only_treats_empty_cells_as_missing(write_csv: WriteCsv) -> None:
    data = extract_csv(write_csv([make_row(StockCode="NA", Description="")])).data

    assert data.loc[0, "StockCode"] == "NA"
    assert pd.isna(data.loc[0, "Description"])


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("a.csv", b"", "not a valid CSV"),
        ("a.csv", b"InvoiceNo,StockCode\n1,2\n", "Missing expected columns"),
        ("a.csv", ",".join(HEADERS).encode() + b"\n", "no data rows"),
        ("a.csv", ",".join(HEADERS).encode() + b"\n1,2,3,4,5,6,7,8,9\n", "more fields"),
        ("a.csv", b"\x81\x8d", "not encoded"),
        ("a.xlsx", b"PK", "export it as CSV"),
    ],
)
def test_extract_rejects_unusable_files(
    tmp_path: Path, name: str, content: bytes, message: str
) -> None:
    path = tmp_path / name
    path.write_bytes(content)

    with pytest.raises(ExtractionError, match=message):
        extract_csv(path)


def test_extract_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="not found"):
        extract_csv(tmp_path / "missing.csv")


def test_transform_standardises_types_and_revenue() -> None:
    raw = make_raw(
        make_row(
            StockCode=" test1a ", Quantity="3", UnitPrice="2.55", CustomerID="17.0"
        )
    ).rename(columns={"CustomerID": "Customer ID"})

    record = transform_sales(raw).clean.iloc[0]

    assert record["stock_code"] == "TEST1A"
    assert record["customer_id"] == "17"
    assert record["quantity"] == 3
    assert record["line_revenue"] == 7.65
    assert record["invoice_datetime"] == datetime(2011, 1, 31, 9, 30)
    assert record["transaction_type"] == "sale"
    assert record["source_record_number"] == 1


def test_transform_keeps_optional_missing_values() -> None:
    result = transform_sales(
        make_raw(make_row(CustomerID="", Description="  ", Country=""))
    )

    assert result.rejected.empty
    assert result.clean.loc[0, ["customer_id", "description", "country"]].isna().all()


def test_transform_accepts_cancellations_as_negative_revenue() -> None:
    clean = transform_sales(
        make_raw(make_row(InvoiceNo="c900001", Quantity="-2"))
    ).clean

    assert clean.loc[0, "transaction_type"] == "cancellation"
    assert clean.loc[0, "line_revenue"] == -3.0


def test_transform_only_removes_exact_duplicates() -> None:
    result = transform_sales(
        make_raw(make_row(), make_row(), make_row(Quantity="5"), make_row(Quantity="0"))
    )

    assert result.clean["source_record_number"].tolist() == [1, 3]
    assert result.rejected["source_record_number"].tolist() == [2, 4]
    assert result.rejected["rejection_reasons"].tolist() == [
        "duplicate_record",
        "zero_quantity",
    ]


def test_transform_preserves_rejected_source_text() -> None:
    rejected = transform_sales(
        make_raw(make_row(Quantity="two", UnitPrice="free"))
    ).rejected

    assert rejected.loc[0, "quantity"] == "two"
    assert rejected.loc[0, "unit_price"] == "free"
    assert rejected.loc[0, "rejection_reasons"] == "invalid_quantity;invalid_price"


def test_transform_refuses_day_first_dates_unless_told() -> None:
    raw = make_raw(
        *(make_row(InvoiceDate=f"{day:02}/02/2011 09:30") for day in range(1, 29))
    )

    with pytest.raises(TransformError, match="16 of 28 invoice dates"):
        transform_sales(raw)

    clean = transform_sales(raw, ["%d/%m/%Y %H:%M"]).clean
    assert set(clean["invoice_datetime"].dt.month) == {2}


def test_pipeline_writes_csv_and_report(write_csv: WriteCsv, tmp_path: Path) -> None:
    output = tmp_path / "out"

    report = run_pipeline(write_csv(MIXED_ROWS), output, use_duckdb=False)

    run_dir = output / report.run_id
    clean = pd.read_csv(run_dir / "sales_clean.csv")
    rejected = pd.read_csv(run_dir / "sales_rejected.csv")
    assert (len(clean), len(rejected)) == (6, 4)
    assert clean["line_revenue"].sum() == pytest.approx(11.5)
    assert json.loads((run_dir / "quality_report.json").read_text())["reconciled"]


def test_pipeline_fails_but_keeps_evidence_if_all_rejected(
    write_csv: WriteCsv, tmp_path: Path
) -> None:
    output = tmp_path / "out"

    with pytest.raises(PipelineError, match="Every record was rejected"):
        run_pipeline(write_csv([make_row(Quantity="0")]), output, use_duckdb=False)

    assert len(list(output.glob("*/sales_rejected.csv"))) == 1


def test_command_line_exit_codes(
    write_csv: WriteCsv,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("RETAILPULSE_DATA_DIR", str(tmp_path / "data"))

    assert main([str(write_csv(MIXED_ROWS)), "--csv-only"]) == 0
    assert "Accepted 6 of 10 records" in capsys.readouterr().out
    assert main([str(tmp_path / "missing.csv"), "--csv-only"]) == 1

    monkeypatch.setenv("RETAILPULSE_LOG_LEVEL", "LOUD")
    assert main(["any.csv"]) == 2
