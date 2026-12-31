"""Tests for the REST API, using a synthetic warehouse with known totals."""

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from api.main import create_app  # noqa: E402

if TYPE_CHECKING:
    from httpx import Response

KPI_PATHS = [
    "/sales/summary",
    "/sales/daily",
    "/sales/monthly",
    "/products/top",
    "/customers/insights",
    "/regions/performance",
]


@pytest.fixture
def client(kpi_database: Path) -> Iterator[TestClient]:
    with TestClient(create_app(kpi_database)) as opened:
        yield opened


def get(client: TestClient, path: str, **parameters: object) -> "Response":
    response = client.get(path, params=parameters)
    assert response.status_code == 200, response.text
    return response


def test_health(client: TestClient) -> None:
    assert get(client, "/health").json() == {"status": "ok", "warehouse": "available"}


def test_summary(client: TestClient) -> None:
    summary = get(client, "/sales/summary").json()

    assert summary["gross_sales_value"] == 116
    assert summary["net_sales_value"] == 108.5
    assert summary["invoice_count"] == 7
    assert summary["average_order_value"] == 16.57


def test_daily_sales_can_be_limited_to_a_period(client: TestClient) -> None:
    assert len(get(client, "/sales/daily").json()) == 30

    days = get(client, "/sales/daily", start="2011-02-01", end="2011-02-02").json()

    assert days == [
        {
            "date": "2011-02-01",
            "is_weekend": False,
            "invoices": 0,
            "units_sold": 0,
            "gross_sales": 0,
            "net_sales": 0,
        },
        {
            "date": "2011-02-02",
            "is_weekend": False,
            "invoices": 1,
            "units_sold": 2,
            "gross_sales": 3,
            "net_sales": 3,
        },
    ]


def test_monthly_sales(client: TestClient) -> None:
    months = get(client, "/sales/monthly").json()

    assert [(m["month"], m["is_complete"], m["net_sales"]) for m in months] == [
        ("2011-01-01", False, 102.5),
        ("2011-02-01", True, 3),
        ("2011-03-01", False, 3),
    ]


def test_top_products(client: TestClient) -> None:
    products = get(client, "/products/top", limit=2).json()

    assert [p["stock_code"] for p in products] == ["10001", "10002A"]


def test_customers_and_regions(client: TestClient) -> None:
    assert get(client, "/customers/insights").json()["repeat_customers"] == 1
    regions = get(client, "/regions/performance").json()
    assert [(r["country"], r["net_sales"]) for r in regions] == [
        ("Otherland", 100),
        ("Testland", 8.5),
    ]


@pytest.mark.parametrize(
    ("path", "parameters"),
    [
        ("/products/top", {"limit": 0}),
        ("/products/top", {"limit": 1001}),
        ("/sales/daily", {"start": "yesterday"}),
        ("/sales/daily", {"start": "2011-02-02", "end": "2011-02-01"}),
    ],
)
def test_invalid_input_is_refused(
    client: TestClient, path: str, parameters: dict[str, object]
) -> None:
    assert client.get(path, params=parameters).status_code == 422


@pytest.mark.parametrize("path", KPI_PATHS)
def test_no_customer_or_invoice_numbers(client: TestClient, path: str) -> None:
    body = get(client, path).text

    assert "12345" not in body
    assert "900001" not in body


@pytest.mark.parametrize("path", KPI_PATHS)
def test_missing_warehouse_gives_503_without_details(tmp_path: Path, path: str) -> None:
    with TestClient(create_app(tmp_path / "missing.duckdb")) as client:
        assert client.get("/health").json()["warehouse"] == "missing"
        response = client.get(path)

    assert response.status_code == 503
    assert "missing.duckdb" not in response.text


def test_openapi_lists_every_endpoint(client: TestClient) -> None:
    paths = get(client, "/openapi.json").json()["paths"]

    assert set(paths) == {"/health", *KPI_PATHS}
