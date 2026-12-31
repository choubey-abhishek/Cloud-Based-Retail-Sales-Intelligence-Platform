"""Shared synthetic fixtures. No value here comes from a real dataset."""

import csv
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from ingestion.load import DuckDbWarehouse
from ingestion.pipeline import run_pipeline

HEADERS = [
    "InvoiceNo",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "CustomerID",
    "Country",
]


VALID_ROW = {
    "InvoiceNo": "900001",
    "StockCode": "10001",
    "Description": "Item 1",
    "Quantity": "2",
    "InvoiceDate": "1/31/2011 9:30",
    "UnitPrice": "1.50",
    "CustomerID": "12345",
    "Country": "Testland",
}


def make_row(**overrides: str) -> dict[str, str]:
    """Return one valid synthetic record, changed by ``overrides``."""
    return VALID_ROW | overrides


def make_raw(*rows: dict[str, str]) -> pd.DataFrame:
    """Return records as the extract step does: text, with empty cells missing."""
    data = pd.DataFrame(rows, columns=HEADERS, dtype=str)
    return data.mask(data == "")


# Seven accepted records: five sales (13.00), a cancellation (-1.50) and a return
# (-6.00). Two of the sales have warnings. Four records are rejected.
MIXED_ROWS = [
    make_row(),
    make_row(),  # duplicate_record
    make_row(InvoiceNo="900002", StockCode="10002a", Description="Café mug"),
    make_row(InvoiceNo="900003", CustomerID=""),  # warning
    make_row(InvoiceNo="C900004", Quantity="-1"),
    make_row(InvoiceNo="900005", Quantity="0"),  # zero_quantity
    make_row(InvoiceNo="900006", UnitPrice="-1"),  # negative_price
    make_row(InvoiceNo="900007", InvoiceDate="not a date"),  # invalid_date
    make_row(InvoiceNo="900008", InvoiceDate="2/2/2011 10:00", Description=""),
    make_row(InvoiceNo="900009", StockCode="10003", Quantity="10", UnitPrice="0.1"),
    make_row(InvoiceNo="900010", Quantity="-3", UnitPrice="2"),
]


@pytest.fixture
def write_csv(tmp_path: Path) -> Callable[..., Path]:
    """Return a function that writes records to a temporary CSV file."""

    def write(rows: list[dict[str, str]], encoding: str = "utf-8") -> Path:
        path = tmp_path / "source.csv"
        with path.open("w", encoding=encoding, newline="") as target:
            writer = csv.DictWriter(target, HEADERS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    return write


# With MIXED_ROWS this covers 31 January to 1 March 2011: gross 116.00, net 108.50.
KPI_ROWS = [
    *MIXED_ROWS,
    make_row(InvoiceNo="900011", StockCode="POST", UnitPrice="50", Country="Otherland"),
    make_row(InvoiceNo="900012", CustomerID="54321", InvoiceDate="3/1/2011 8:00"),
]


@pytest.fixture(scope="session")
def kpi_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return a warehouse loaded with KPI_ROWS. Tests must only read it."""
    directory = tmp_path_factory.mktemp("kpi")
    source = directory / "source.csv"
    make_raw(*KPI_ROWS).to_csv(source, index=False)
    database = directory / "test.duckdb"
    run_pipeline(source, DuckDbWarehouse(database), directory / "reports")
    return database
