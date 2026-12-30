"""Shared synthetic fixtures. No value here comes from a real dataset."""

import csv
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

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


def make_row(**overrides: str) -> dict[str, str]:
    """Return one valid synthetic record, changed by ``overrides``."""
    row = dict(
        zip(
            HEADERS,
            [
                "900001",
                "TEST1",
                "Item 1",
                "2",
                "1/31/2011 9:30",
                "1.50",
                "1",
                "Testland",
            ],
            strict=True,
        )
    )
    return row | overrides


def make_raw(*rows: dict[str, str]) -> pd.DataFrame:
    """Return records as the extract step does: text, with empty cells missing."""
    data = pd.DataFrame(rows, columns=HEADERS, dtype=str)
    return data.mask(data == "")


# Six accepted records (one a cancellation) and four rejected ones.
MIXED_ROWS = [
    make_row(),
    make_row(),  # duplicate_record
    make_row(InvoiceNo="900002", StockCode="test2", Description="Café mug"),
    make_row(InvoiceNo="900003", CustomerID=""),
    make_row(InvoiceNo="C900004", Quantity="-1"),
    make_row(InvoiceNo="900005", Quantity="0"),  # zero_quantity
    make_row(InvoiceNo="900006", UnitPrice="-1"),  # non_positive_price
    make_row(InvoiceNo="900007", InvoiceDate="not a date"),  # invalid_date
    make_row(InvoiceNo="900008", InvoiceDate="2/2/2011 10:00", Description=""),
    make_row(InvoiceNo="900009", StockCode="TEST3", Quantity="10", UnitPrice="0.1"),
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
