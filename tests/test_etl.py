"""Tests for extraction, transformation, the pipeline and its command line."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from conftest import HEADERS, MIXED_ROWS, make_raw, make_row

from ingestion.errors import ExtractionError, TransformError
from ingestion.extract import extract_file
from ingestion.pipeline import main
from ingestion.transform import transform_sales

WriteCsv = Callable[..., Path]


@pytest.mark.parametrize(
    ("encoding", "detected"),
    [("utf-8", "utf-8-sig"), ("utf-8-sig", "utf-8-sig"), ("cp1252", "cp1252")],
)
def test_extract_reads_supported_encodings(
    write_csv: WriteCsv, encoding: str, detected: str
) -> None:
    result = extract_file(write_csv([make_row(Description="Café £5")], encoding))

    assert result.data.loc[0, "Description"] == "Café £5"
    assert list(result.data.columns) == HEADERS
    assert result.metadata.encoding == detected
    assert result.metadata.row_count == 1
    assert len(result.metadata.source_sha256) == 64


def test_extract_only_treats_empty_cells_as_missing(write_csv: WriteCsv) -> None:
    data = extract_file(write_csv([make_row(StockCode="NA", Description="")])).data

    assert data.loc[0, "StockCode"] == "NA"
    assert pd.isna(data.loc[0, "Description"])


def test_extract_reads_excel_like_csv(tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    path = tmp_path / "source.xlsx"
    pd.DataFrame(
        {
            "InvoiceNo": [900001, "C900002"],
            "StockCode": [10001, "10002A"],
            "Description": ["Café mug", None],
            "Quantity": [2, -1],
            "InvoiceDate": [datetime(2011, 1, 31, 9, 30), datetime(2011, 2, 1, 8, 26)],
            "UnitPrice": [2.55, 1],
            "CustomerID": [12345, None],
            "Country": ["Testland", "Testland"],
        }
    ).to_excel(path, index=False)

    extracted = extract_file(path)
    accepted = transform_sales(extracted.data).accepted

    assert extracted.metadata.encoding is None
    assert accepted["invoice_no"].tolist() == ["900001", "C900002"]
    assert accepted["stock_code"].tolist() == ["10001", "10002A"]
    assert accepted["line_revenue"].tolist() == [5.1, -1.0]
    assert accepted.loc[0, "customer_id"] == "12345"
    assert accepted.loc[1, ["description", "customer_id"]].isna().all()
    assert accepted.loc[0, "invoice_datetime"] == datetime(2011, 1, 31, 9, 30)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("a.csv", b"", "not a valid CSV"),
        ("a.csv", b"InvoiceNo,StockCode\n1,2\n", "Missing expected columns"),
        ("a.csv", ",".join(HEADERS).encode() + b"\n", "no data rows"),
        ("a.csv", ",".join(HEADERS).encode() + b"\n1,2,3,4,5,6,7,8,9\n", "more fields"),
        ("a.csv", b"\x81\x8d", "not encoded"),
        ("a.txt", b"x", "must be one of"),
        # The message depends on whether openpyxl is installed.
        ("a.xlsx", b"not a workbook", "not a valid Excel file|needs the openpyxl"),
    ],
)
def test_extract_rejects_unusable_files(
    tmp_path: Path, name: str, content: bytes, message: str
) -> None:
    path = tmp_path / name
    path.write_bytes(content)

    with pytest.raises(ExtractionError, match=message):
        extract_file(path)


def test_extract_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="not found"):
        extract_file(tmp_path / "missing.csv")


def test_transform_standardises_types_and_revenue() -> None:
    raw = make_raw(
        make_row(
            StockCode=" 10001a ", Quantity="3", UnitPrice="2.55", CustomerID="12345.0"
        )
    ).rename(columns={"CustomerID": "Customer ID"})

    result = transform_sales(raw)

    record = result.accepted.iloc[0]
    assert record["stock_code"] == "10001A"
    assert record["customer_id"] == "12345"
    assert record["quantity"] == 3
    assert record["line_revenue"] == 7.65
    assert record["invoice_datetime"] == datetime(2011, 1, 31, 9, 30)
    assert record["source_record_number"] == 1
    assert pd.isna(record["quality_warnings"])
    assert result.source.loc[0, "stock_code"] == " 10001a "


@pytest.mark.parametrize(
    ("invoice", "quantity", "expected", "revenue"),
    [
        ("900001", "2", "sale", 3.0),
        ("900001", "-2", "return", -3.0),
        ("c900001", "-2", "cancellation", -3.0),
    ],
)
def test_transform_classifies_transactions(
    invoice: str, quantity: str, expected: str, revenue: float
) -> None:
    accepted = transform_sales(
        make_raw(make_row(InvoiceNo=invoice, Quantity=quantity))
    ).accepted

    assert accepted.loc[0, "transaction_type"] == expected
    assert accepted.loc[0, "line_revenue"] == revenue


def test_transform_only_rejects_exact_duplicates() -> None:
    result = transform_sales(
        make_raw(make_row(), make_row(), make_row(Quantity="5"), make_row(Quantity="0"))
    )

    assert result.accepted["source_record_number"].tolist() == [1, 3]
    assert result.rejected["source_record_number"].tolist() == [2, 4]
    assert result.rejected["rejection_reasons"].tolist() == [
        "duplicate_record",
        "zero_quantity",
    ]


def test_transform_preserves_rejected_source_text() -> None:
    rejected = transform_sales(
        make_raw(make_row(Quantity=" two", UnitPrice="free"))
    ).rejected

    assert rejected.loc[0, "quantity"] == " two"
    assert rejected.loc[0, "unit_price"] == "free"
    assert rejected.loc[0, "rejection_reasons"] == "invalid_quantity;invalid_price"


def test_transform_refuses_day_first_dates_unless_told() -> None:
    raw = make_raw(
        *(make_row(InvoiceDate=f"{day:02}/02/2011 09:30") for day in range(1, 29))
    )

    with pytest.raises(TransformError, match="16 of 28 invoice dates"):
        transform_sales(raw)

    accepted = transform_sales(raw, ["%d/%m/%Y %H:%M"]).accepted
    assert set(accepted["invoice_datetime"].dt.month) == {2}


def test_command_line_loads_and_reports(
    write_csv: WriteCsv,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("RETAILPULSE_DATA_DIR", str(tmp_path / "data"))
    source = str(write_csv(MIXED_ROWS))
    database, reports = tmp_path / "db" / "x.duckdb", tmp_path / "reports"
    options = ["--input", source, "--database", str(database), "--mode", "incremental"]

    assert main([*options, "--report-dir", str(reports), "--export-csv"]) == 0
    assert "Accepted 7 of 11 records (0 already loaded)" in capsys.readouterr().out
    assert main(options) == 0
    assert "already loaded" in capsys.readouterr().out

    assert database.exists()
    assert not (tmp_path / "data").exists()
    assert len(list(reports.glob("*/quality_report.md"))) == 1
    assert len(pd.read_csv(next(reports.glob("*/sales_accepted.csv")))) == 7
    assert len(pd.read_csv(next(reports.glob("*/sales_rejected.csv")))) == 4
    saved = json.loads(next(reports.glob("*/quality_report.json")).read_text("utf-8"))
    assert saved["metrics"]["net_sales_value"] == "5.5000"


def test_command_line_errors(
    write_csv: WriteCsv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RETAILPULSE_DATA_DIR", str(tmp_path / "data"))

    assert main(["--input", str(tmp_path / "missing.csv")]) == 1
    with duckdb.connect(str(tmp_path / "data" / "retailpulse.duckdb")) as connection:
        run = connection.execute("SELECT status, error_message FROM pipeline_runs")
        status, message = run.fetchone() or ("", "")
    assert status == "failed"
    assert "ExtractionError" in message

    not_a_database = write_csv(MIXED_ROWS)
    assert main(["--input", str(not_a_database), "--database", str(tmp_path)]) == 1
    with pytest.raises(SystemExit, match="2"):
        main(["--input", "a.csv", "--mode", "sometimes"])
    with pytest.raises(SystemExit, match="2"):
        main([])
    monkeypatch.setenv("RETAILPULSE_LOG_LEVEL", "LOUD")
    assert main(["--input", "a.csv"]) == 2
