"""Column contract for the UCI Online Retail dataset."""

import re
from collections.abc import Iterable

from ingestion.errors import ExtractionError

SOURCE_TO_STANDARD = {
    "InvoiceNo": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "UnitPrice": "unit_price",
    "CustomerID": "customer_id",
    "Country": "country",
}
STANDARD_COLUMNS = tuple(SOURCE_TO_STANDARD.values())


def _normalise(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def map_columns(columns: Iterable[str]) -> dict[str, str]:
    """Map source headers to standard names, ignoring case and punctuation.

    Unexpected columns are left out of the mapping.

    Raises:
        ExtractionError: If an expected column is missing or appears twice.
    """
    expected = {_normalise(k): v for k, v in SOURCE_TO_STANDARD.items()}
    mapping = {c: expected[_normalise(c)] for c in columns if _normalise(c) in expected}

    found = list(mapping.values())
    missing = [s for s, name in SOURCE_TO_STANDARD.items() if name not in found]
    if missing:
        raise ExtractionError(f"Missing expected columns: {', '.join(missing)}")
    if len(found) != len(set(found)):
        raise ExtractionError("Two or more headers refer to the same expected column")
    return mapping
