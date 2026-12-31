"""Response models. Money is in pounds sterling."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class Health(BaseModel):
    """Whether the API is running and has data to serve."""

    status: Literal["ok"] = "ok"
    warehouse: Literal["available", "missing"]


class SalesSummary(BaseModel):
    """Headline metrics for all stored data."""

    gross_sales_value: float
    return_value: float
    cancellation_value: float
    net_sales_value: float
    total_quantity: int
    invoice_count: int
    product_count: int
    customer_count: int = Field(description="Identified customers only")
    cancellation_count: int
    average_order_value: float | None


class SalesPeriod(BaseModel):
    """Sales totals that every period has."""

    invoices: int
    units_sold: int
    gross_sales: float
    net_sales: float = Field(description="After returns and cancellations")


class DailySales(SalesPeriod):
    """Sales on one calendar day."""

    date: date
    is_weekend: bool


class MonthlySales(SalesPeriod):
    """Sales in one month."""

    month: date = Field(description="First day of the month")
    is_complete: bool = Field(description="False if the data covers part of the month")


class ProductSales(BaseModel):
    """Sales of one product."""

    stock_code: str
    description: str | None
    units_sold: int
    gross_sales: float
    net_sales: float


class CustomerInsights(BaseModel):
    """Totals over all identified customers."""

    customers: int
    repeat_customers: int
    repeat_customer_share: float | None
    average_invoices_per_customer: float | None
    average_gross_sales_per_customer: float | None
    gross_sales_share_without_customer: float | None


class CountrySales(BaseModel):
    """Sales by the customer's country, which is not a store location."""

    country: str
    invoices: int
    gross_sales: float
    net_sales: float


class Problem(BaseModel):
    """Error response."""

    detail: str
