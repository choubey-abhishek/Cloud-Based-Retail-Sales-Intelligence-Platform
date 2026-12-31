"""Tests for the KPI queries, using synthetic records with known totals."""

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from conftest import MIXED_ROWS, make_raw, make_row

from analytics.export import main
from analytics.kpi_calculations import AnalyticsError, SalesAnalytics
from ingestion.load import DuckDbWarehouse
from ingestion.pipeline import run_pipeline

# MIXED_ROWS covers 31 January to 2 February 2011: gross 13.00, net 5.50.
ROWS = [
    *MIXED_ROWS,
    make_row(InvoiceNo="900011", StockCode="POST", UnitPrice="50", Country="Otherland"),
    make_row(InvoiceNo="900012", CustomerID="54321", InvoiceDate="3/1/2011 8:00"),
]


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("analytics")
    source = directory / "source.csv"
    make_raw(*ROWS).to_csv(source, index=False)
    path = directory / "test.duckdb"
    run_pipeline(source, DuckDbWarehouse(path), directory / "reports")
    return path


@pytest.fixture
def analytics(database: Path) -> Iterator[SalesAnalytics]:
    with SalesAnalytics(database) as opened:
        yield opened


def test_summary(analytics: SalesAnalytics) -> None:
    summary = analytics.sales_summary().iloc[0]

    assert summary["gross_sales_value"] == 116
    assert summary["net_sales_value"] == 108.5
    assert summary["invoice_count"] == 7
    assert summary["average_order_value"] == 16.57


def test_daily_sales_include_days_without_trading(analytics: SalesAnalytics) -> None:
    daily = analytics.sales_daily().set_index("date")

    assert len(daily) == 30
    assert daily.loc["2011-02-01", ["invoices", "gross_sales", "net_sales"]].eq(0).all()
    assert daily.loc["2011-02-02", "gross_sales"] == 3
    assert daily.loc["2011-02-05", "is_weekend"]


def test_monthly_sales_mark_partial_months(analytics: SalesAnalytics) -> None:
    monthly = analytics.sales_monthly()

    assert monthly["month"].tolist() == [datetime(2011, m, 1) for m in (1, 2, 3)]
    assert monthly["is_complete"].tolist() == [False, True, False]
    assert monthly["net_sales"].tolist() == [102.5, 3, 3]


@pytest.mark.parametrize("kpi", ["sales_daily", "sales_monthly", "country_performance"])
def test_breakdowns_add_up_to_the_summary(analytics: SalesAnalytics, kpi: str) -> None:
    breakdown = getattr(analytics, kpi)()

    assert breakdown["gross_sales"].sum() == 116
    assert breakdown["net_sales"].sum() == 108.5


def test_top_products_leave_out_postage(analytics: SalesAnalytics) -> None:
    products = analytics.top_products()

    # 10001 sold 12.00, less 1.50 cancelled and 6.00 returned.
    assert products["stock_code"].tolist() == ["10001", "10002A", "10003"]
    assert products["gross_sales"].tolist() == [12, 3, 1]
    assert products["net_sales"].tolist() == [4.5, 3, 1]
    assert len(analytics.top_products(1)) == 1


@pytest.mark.parametrize("limit", [0, 1001])
def test_top_products_checks_its_limit(analytics: SalesAnalytics, limit: int) -> None:
    with pytest.raises(ValueError, match="limit must be"):
        analytics.top_products(limit)


def test_customer_insights(analytics: SalesAnalytics) -> None:
    insights = analytics.customer_insights().iloc[0]

    assert insights["customers"] == 2
    assert insights["repeat_customers"] == 1
    assert insights["repeat_customer_share"] == 0.5
    assert insights["average_gross_sales_per_customer"] == 56.5
    assert insights["gross_sales_share_without_customer"] == round(3 / 116, 4)


def test_export_contains_no_customer_or_invoice_numbers(
    database: Path, tmp_path: Path
) -> None:
    assert main(["--database", str(database), "--output", str(tmp_path)]) == 0

    files = sorted(tmp_path.glob("*.csv"))
    assert len(files) == 6
    for path in files:
        assert not {"customer_id", "invoice_no"} & set(pd.read_csv(path).columns)
        content = path.read_text(encoding="utf-8")
        assert "12345" not in content
        assert "900001" not in content


def test_missing_warehouse_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(AnalyticsError, match="Run the pipeline"):
        SalesAnalytics(tmp_path / "missing.duckdb")
    assert main(["--database", str(tmp_path / "missing.duckdb")]) == 1
    assert "Export failed" in capsys.readouterr().err
