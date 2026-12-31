"""Write the KPIs as small CSV files for a dashboard.

Usage: python -m analytics.export
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from analytics.kpi_calculations import AnalyticsError, SalesAnalytics
from retailpulse.config import ConfigError, load_settings


def export_kpis(database: Path, directory: Path) -> list[Path]:
    """Write one CSV file per KPI and return their paths.

    The files hold totals only. They never contain customer or invoice numbers.
    """
    with SalesAnalytics(database) as analytics:
        tables = {
            "sales_summary": analytics.sales_summary(),
            "sales_daily": analytics.sales_daily(),
            "sales_monthly": analytics.sales_monthly(),
            "top_products": analytics.top_products(100),
            "customer_insights": analytics.customer_insights(),
            "country_performance": analytics.country_performance(),
        }
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, table in tables.items():
        path = directory / f"{name}.csv"
        table.to_csv(path, index=False)
        paths.append(path)
    return paths


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command line interface and return a process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m analytics.export", description="Export KPIs as CSV files."
    )
    parser.add_argument(
        "--database", type=Path, help="DuckDB file (default: data/retailpulse.duckdb)"
    )
    parser.add_argument(
        "--output", type=Path, help="target folder (default: data/exports)"
    )
    options = parser.parse_args(arguments)
    try:
        settings = load_settings()
        paths = export_kpis(
            options.database or settings.data_dir / "retailpulse.duckdb",
            options.output or settings.data_dir / "exports",
        )
    except (AnalyticsError, ConfigError, OSError) as error:
        print(f"Export failed: {error}", file=sys.stderr)
        return 1
    print("\n".join(str(path) for path in paths))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
