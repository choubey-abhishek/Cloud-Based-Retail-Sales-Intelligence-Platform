"""Row-level validation rules for retail transactions.

Each rule yields a boolean mask, so one record can break several rules and every
reason is reported. The business meaning is documented in docs/data_dictionary.md.
"""

from datetime import datetime

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = (
    "invoice_no",
    "stock_code",
    "quantity",
    "invoice_date",
    "unit_price",
)
MAX_QUANTITY = 2**31 - 1
MAX_UNIT_PRICE = 1_000_000_000

DUPLICATE_RULE = "duplicate_record"


def is_cancellation(invoice_no: pd.Series) -> pd.Series:
    """Return True where the invoice number has the cancellation prefix ``C``."""
    return invoice_no.str.startswith("C").fillna(False).astype(bool)


def find_invalid(
    text: pd.DataFrame, typed: pd.DataFrame, as_of: datetime
) -> pd.DataFrame:
    """Return one boolean column per rule, True where a record breaks it.

    Args:
        text: Standardised source text, where missing values are NA.
        typed: The same records with ``quantity``, ``unit_price`` and
            ``invoice_datetime`` converted; unconvertible values are NaN or NaT.
        as_of: Naive local time; later transactions are treated as errors.
    """
    present = text.notna()
    quantity, price = typed["quantity"], typed["unit_price"]
    dates = typed["invoice_datetime"]
    cancelled = is_cancellation(typed["invoice_no"])

    whole_number = (
        np.isfinite(quantity) & (quantity % 1 == 0) & (quantity.abs() <= MAX_QUANTITY)
    )
    usable_price = np.isfinite(price) & (price.abs() <= MAX_UNIT_PRICE)

    rules = {f"missing_{column}": ~present[column] for column in REQUIRED_COLUMNS}
    rules |= {
        "invalid_quantity": present["quantity"] & ~whole_number,
        "zero_quantity": quantity == 0,
        "negative_quantity_on_sale": whole_number & (quantity < 0) & ~cancelled,
        "positive_quantity_on_cancellation": whole_number & (quantity > 0) & cancelled,
        "invalid_price": present["unit_price"] & ~usable_price,
        "non_positive_price": usable_price & (price <= 0),
        "invalid_date": present["invoice_date"] & dates.isna(),
        "future_date": dates > as_of,
    }
    return pd.DataFrame(rules, index=text.index).astype(bool)


def find_duplicates(records: pd.DataFrame) -> pd.Series:
    """Return True for each repeat of an identical record after the first.

    The source has no line number, and one invoice can list a product twice with
    different quantities. Only records equal in every column are duplicates.
    """
    return records.duplicated(keep="first")
