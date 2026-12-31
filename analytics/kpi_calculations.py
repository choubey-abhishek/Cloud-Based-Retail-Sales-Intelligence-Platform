"""Run the KPI queries in ``analytics/sql`` against the local warehouse.

The definitions live in SQL, so exports, the dashboard and a future API all share them.
"""

from pathlib import Path
from typing import Self

import duckdb
import pandas as pd

SQL_DIR = Path(__file__).resolve().parent / "sql"

MAX_PRODUCTS = 1000


class AnalyticsError(Exception):
    """The KPIs could not be calculated."""


class SalesAnalytics:
    """Read-only access to the KPIs. Use it as a context manager."""

    def __init__(self, database: Path) -> None:
        if not database.is_file():
            raise AnalyticsError(f"Warehouse not found: {database}. Run the pipeline.")
        try:
            self._connection = duckdb.connect(
                str(database),
                read_only=True,
                config={"autoinstall_known_extensions": "false"},
            )
        except duckdb.Error as error:
            raise AnalyticsError(f"Cannot open {database}: {error}") from error

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._connection.close()

    def _query(self, name: str, **parameters: object) -> pd.DataFrame:
        sql = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
        try:
            return self._connection.execute(sql, parameters or None).df()
        except duckdb.Error as error:
            raise AnalyticsError(f"Query {name} failed: {error}") from error

    def sales_summary(self) -> pd.DataFrame:
        """Return the headline metrics and average order value as one row."""
        return self._query("sales_summary")

    def sales_daily(self) -> pd.DataFrame:
        """Return sales for every calendar day in the data."""
        return self._query("sales_daily")

    def sales_monthly(self) -> pd.DataFrame:
        """Return sales per month, marking months that are only partly covered."""
        return self._query("sales_monthly")

    def top_products(self, limit: int = 20) -> pd.DataFrame:
        """Return the products with the highest net sales.

        Raises:
            ValueError: If ``limit`` is not between 1 and ``MAX_PRODUCTS``.
        """
        if not 1 <= limit <= MAX_PRODUCTS:
            raise ValueError(f"limit must be between 1 and {MAX_PRODUCTS}")
        return self._query("top_products", limit=limit)

    def customer_insights(self) -> pd.DataFrame:
        """Return customer totals as one row, without individual customers."""
        return self._query("customer_insights")

    def country_performance(self) -> pd.DataFrame:
        """Return sales per customer country."""
        return self._query("country_performance")
