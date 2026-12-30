"""Tests for validation rules and data quality reports."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from conftest import MIXED_ROWS, make_raw, make_row

from data_quality.quality_report import (
    QualityReport,
    build_quality_report,
    write_quality_report,
)
from ingestion.extract import extract_csv
from ingestion.transform import transform_sales


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"InvoiceNo": ""}, "missing_invoice_no"),
        ({"StockCode": " "}, "missing_stock_code"),
        ({"Quantity": ""}, "missing_quantity"),
        ({"InvoiceDate": ""}, "missing_invoice_date"),
        ({"UnitPrice": ""}, "missing_unit_price"),
        ({"Quantity": "1.5"}, "invalid_quantity"),
        ({"Quantity": "inf"}, "invalid_quantity"),
        ({"Quantity": "99999999999"}, "invalid_quantity"),
        ({"Quantity": "0"}, "zero_quantity"),
        ({"Quantity": "-1"}, "negative_quantity_on_sale"),
        ({"InvoiceNo": "C1"}, "positive_quantity_on_cancellation"),
        ({"UnitPrice": "abc"}, "invalid_price"),
        ({"UnitPrice": "1e300"}, "invalid_price"),
        ({"UnitPrice": "0"}, "non_positive_price"),
        ({"UnitPrice": "-2"}, "non_positive_price"),
        ({"UnitPrice": "0.00001"}, "non_positive_price"),
        ({"InvoiceDate": "2/30/2011 9:00"}, "invalid_date"),
        ({"InvoiceDate": "1/1/2012 9:00"}, "future_date"),
    ],
)
def test_each_rule_rejects_only_the_bad_record(
    overrides: dict[str, str], rule: str
) -> None:
    valid = [make_row(InvoiceNo=str(number)) for number in range(5)]

    result = transform_sales(
        make_raw(*valid, make_row(**overrides)), as_of=datetime(2011, 12, 31)
    )

    assert len(result.clean) == 5
    assert result.rejected["rejection_reasons"].tolist() == [rule]
    assert result.rule_counts[rule] == 1


@pytest.fixture
def report(write_csv: Callable[..., Path]) -> QualityReport:
    extracted = extract_csv(write_csv(MIXED_ROWS))
    return build_quality_report(extracted.metadata, transform_sales(extracted.data))


def test_report_counts_and_reconciles(report: QualityReport) -> None:
    assert (report.source_rows, report.accepted_rows, report.rejected_rows) == (
        10,
        6,
        4,
    )
    assert report.reconciled
    assert report.cancellation_rows == 1
    assert report.missing_counts["customer_id"] == 1
    assert {rule for rule, count in report.rule_counts.items() if count} == {
        "duplicate_record",
        "zero_quantity",
        "non_positive_price",
        "invalid_date",
    }
    assert report.first_transaction == "2011-01-31T09:30:00"
    assert report.last_transaction == "2011-02-02T10:00:00"


def test_report_flags_lost_records(report: QualityReport) -> None:
    broken = replace(report, accepted_rows=5)

    assert not broken.reconciled
    assert "reconcile: **NO**" in broken.to_markdown()


def test_report_files_are_readable(report: QualityReport, tmp_path: Path) -> None:
    write_quality_report(report, tmp_path)

    markdown = (tmp_path / "quality_report.md").read_text(encoding="utf-8")
    assert "| Rejected | 4 | 40.00% |" in markdown
    assert "| duplicate_record | 1 | 10.00% |" in markdown
    saved = json.loads((tmp_path / "quality_report.json").read_text(encoding="utf-8"))
    assert saved["run_id"] == report.run_id
