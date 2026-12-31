"""API endpoints. They only select and return KPIs, which analytics/ defines."""

from collections.abc import Iterator
from datetime import date
from typing import Annotated, Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from analytics.kpi_calculations import MAX_PRODUCTS, SalesAnalytics
from api.schemas import (
    CountrySales,
    CustomerInsights,
    DailySales,
    Health,
    MonthlySales,
    Problem,
    ProductSales,
    SalesSummary,
)

health_router = APIRouter(tags=["health"])
kpi_router = APIRouter(
    responses={503: {"model": Problem, "description": "The warehouse is unavailable"}}
)


def open_analytics(request: Request) -> Iterator[SalesAnalytics]:
    """Open the warehouse for one request, so a new pipeline run is picked up."""
    with SalesAnalytics(request.app.state.database) as analytics:
        yield analytics


Analytics = Annotated[SalesAnalytics, Depends(open_analytics)]


def _records(table: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert a table to records with None for missing values, as JSON has no NaN."""
    values = table.astype(object)
    return values.where(table.notna(), None).to_dict("records")


@health_router.get("/health")
def health(request: Request) -> Health:
    """Report whether the API is running and a warehouse file exists."""
    exists = request.app.state.database.is_file()
    return Health(warehouse="available" if exists else "missing")


@kpi_router.get("/sales/summary", tags=["sales"], response_model=SalesSummary)
def sales_summary(analytics: Analytics) -> dict[str, Any]:
    """Return headline metrics for all stored data."""
    return _records(analytics.sales_summary())[0]


@kpi_router.get("/sales/daily", tags=["sales"], response_model=list[DailySales])
def sales_daily(
    analytics: Analytics,
    start: Annotated[date | None, Query(description="First day to include")] = None,
    end: Annotated[date | None, Query(description="Last day to include")] = None,
) -> list[dict[str, Any]]:
    """Return sales per calendar day, including days without trading."""
    if start and end and start > end:
        raise HTTPException(422, "start must not be after end")
    table = analytics.sales_daily()
    if start:
        table = table[table["date"] >= pd.Timestamp(start)]
    if end:
        table = table[table["date"] <= pd.Timestamp(end)]
    return _records(table)


@kpi_router.get("/sales/monthly", tags=["sales"], response_model=list[MonthlySales])
def sales_monthly(analytics: Analytics) -> list[dict[str, Any]]:
    """Return sales per month."""
    return _records(analytics.sales_monthly())


@kpi_router.get("/products/top", tags=["products"], response_model=list[ProductSales])
def top_products(
    analytics: Analytics,
    limit: Annotated[int, Query(ge=1, le=MAX_PRODUCTS)] = 20,
) -> list[dict[str, Any]]:
    """Return the products with the highest net sales."""
    return _records(analytics.top_products(limit))


@kpi_router.get(
    "/customers/insights", tags=["customers"], response_model=CustomerInsights
)
def customer_insights(analytics: Analytics) -> dict[str, Any]:
    """Return customer totals, never individual customers."""
    return _records(analytics.customer_insights())[0]


@kpi_router.get(
    "/regions/performance", tags=["regions"], response_model=list[CountrySales]
)
def regions_performance(analytics: Analytics) -> list[dict[str, Any]]:
    """Return sales by customer country."""
    return _records(analytics.country_performance())
