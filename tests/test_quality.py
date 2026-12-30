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
from data_quality.validation import SEVERITIES, Severity
from ingestion.extract import extract_file
from ingestion.transform import TransformResult, transform_sales


def transform_with_valid_rows(**overrides: str) -> TransformResult:
    """Transform five valid records plus one changed by ``overrides``."""
    valid = [make_row(InvoiceNo=str(800000 + number)) for number in range(5)]
    return transform_sales(
        make_raw(*valid, make_row(**overrides)), as_of=datetime(2011, 12, 31)
    )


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
        ({"InvoiceNo": "C900001"}, "positive_quantity_on_cancellation"),
        ({"UnitPrice": "abc"}, "invalid_price"),
        ({"UnitPrice": "1e300"}, "invalid_price"),
        ({"UnitPrice": "0"}, "zero_price"),
        ({"UnitPrice": "0.00001"}, "zero_price"),
        ({"UnitPrice": "-2"}, "negative_price"),
        ({"InvoiceDate": "2/30/2011 9:00"}, "invalid_date"),
        ({"InvoiceDate": "1/1/2012 9:00"}, "future_date"),
    ],
)
def test_critical_rules_reject_only_the_bad_record(
    overrides: dict[str, str], rule: str
) -> None:
    result = transform_with_valid_rows(**overrides)

    assert SEVERITIES[rule] is Severity.CRITICAL
    assert len(result.accepted) == 5
    assert result.rejected["rejection_reasons"].tolist() == [rule]
    assert result.rule_counts[rule] == 1


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"CustomerID": ""}, "missing_customer_id"),
        ({"Description": "  "}, "missing_description"),
        ({"Country": ""}, "missing_country"),
        ({"InvoiceNo": "A900001"}, "unexpected_invoice_format"),
        ({"CustomerID": "12"}, "unexpected_customer_format"),
    ],
)
def test_warning_rules_keep_the_record(overrides: dict[str, str], rule: str) -> None:
    result = transform_with_valid_rows(**overrides)

    assert SEVERITIES[rule] is Severity.WARNING
    assert result.rejected.empty
    assert result.accepted["quality_warnings"].dropna().tolist() == [rule]
    assert result.rule_counts[rule] == 1


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"StockCode": "POST"}, "non_product_stock_code"),
        ({"Quantity": "-1"}, "return_record"),
        ({"InvoiceNo": "C900001", "Quantity": "-1"}, "cancellation_record"),
    ],
)
def test_info_rules_only_count(overrides: dict[str, str], rule: str) -> None:
    result = transform_with_valid_rows(**overrides)

    assert SEVERITIES[rule] is Severity.INFO
    assert result.rejected.empty
    assert result.accepted["quality_warnings"].isna().all()
    assert result.rule_counts[rule] == 1


@pytest.fixture
def report(write_csv: Callable[..., Path]) -> QualityReport:
    extracted = extract_file(write_csv(MIXED_ROWS))
    result = transform_sales(extracted.data)
    return build_quality_report("test-run", extracted.metadata, result)


def test_report_counts(report: QualityReport) -> None:
    assert (report.source_rows, report.accepted_rows, report.rejected_rows) == (
        11,
        7,
        4,
    )
    assert (report.sale_rows, report.return_rows, report.cancellation_rows) == (5, 1, 1)
    assert (report.warning_rows, report.duplicate_rows) == (2, 1)
    assert report.reconciled
    assert report.first_transaction == "2011-01-31T09:30:00"
    assert report.last_transaction == "2011-02-02T10:00:00"


def test_score_follows_its_definition(report: QualityReport) -> None:
    # 5 records without warnings, 2 with warnings and 4 rejected.
    assert report.score == round(100 * (5 + 0.5 * 2) / 11, 2)


def test_report_flags_lost_records(report: QualityReport) -> None:
    broken = replace(report, accepted_rows=6)

    assert not broken.reconciled
    assert "reconcile: **NO**" in broken.to_markdown()


def test_report_files_are_readable(report: QualityReport, tmp_path: Path) -> None:
    write_quality_report(report, tmp_path, {"invoice_count": 5})

    markdown = (tmp_path / "quality_report.md").read_text(encoding="utf-8")
    assert "Quality score: 54.55 / 100" in markdown
    assert "| Rejected | 4 | 36.36% |" in markdown
    assert "| duplicate_record | CRITICAL | 1 | 9.09% |" in markdown
    assert "| missing_customer_id | WARNING | 1 | 9.09% |" in markdown
    assert "| invoice_count | 5 |" in markdown
    saved = json.loads((tmp_path / "quality_report.json").read_text(encoding="utf-8"))
    assert saved["score"] == 54.55
    assert saved["metrics"] == {"invoice_count": 5}
