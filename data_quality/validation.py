"""Rule-based validation of retail transactions.

Each rule is a named check with a severity, evaluated for every record. The business
meaning of the rules is documented in docs/data_dictionary.md.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import numpy as np
import pandas as pd

MAX_QUANTITY = 2**31 - 1
MAX_UNIT_PRICE = 1_000_000_000


class Severity(StrEnum):
    """What happens to a record that matches a rule."""

    CRITICAL = "CRITICAL"  # rejected
    WARNING = "WARNING"  # accepted, but lowers the quality score
    INFO = "INFO"  # counted only


@dataclass(frozen=True, slots=True)
class Records:
    """The same records as source text and as converted values.

    ``text`` has NA for empty values. ``typed`` has NaN or NaT where a value could not
    be converted. ``as_of`` is naive local time; later transactions are errors.
    """

    text: pd.DataFrame
    typed: pd.DataFrame
    as_of: datetime


@dataclass(frozen=True, slots=True)
class Rule:
    """A check that returns True for every record it applies to."""

    name: str
    severity: Severity
    check: Callable[[Records], pd.Series]


def _missing(column: str, severity: Severity) -> Rule:
    return Rule(f"missing_{column}", severity, lambda r: r.text[column].isna())


def _whole_number(records: Records) -> pd.Series:
    quantity = records.typed["quantity"]
    return (
        np.isfinite(quantity) & (quantity % 1 == 0) & (quantity.abs() <= MAX_QUANTITY)
    )


def _usable_price(records: Records) -> pd.Series:
    price = records.typed["unit_price"]
    return np.isfinite(price) & (price.abs() <= MAX_UNIT_PRICE)


def _has_type(records: Records, transaction_type: str) -> pd.Series:
    return records.typed["transaction_type"] == transaction_type


def _unlike(values: pd.Series, pattern: str) -> pd.Series:
    """Return True for present values that do not fully match ``pattern``."""
    return ~values.str.fullmatch(pattern).fillna(True).astype(bool)


DUPLICATE_RULE = "duplicate_record"

RULES = (
    _missing("invoice_no", Severity.CRITICAL),
    _missing("stock_code", Severity.CRITICAL),
    _missing("quantity", Severity.CRITICAL),
    _missing("invoice_date", Severity.CRITICAL),
    _missing("unit_price", Severity.CRITICAL),
    _missing("customer_id", Severity.WARNING),
    _missing("description", Severity.WARNING),
    _missing("country", Severity.WARNING),
    Rule(
        "invalid_quantity",
        Severity.CRITICAL,
        lambda r: r.text["quantity"].notna() & ~_whole_number(r),
    ),
    Rule("zero_quantity", Severity.CRITICAL, lambda r: r.typed["quantity"] == 0),
    Rule(
        "positive_quantity_on_cancellation",
        Severity.CRITICAL,
        lambda r: _has_type(r, "cancellation") & (r.typed["quantity"] > 0),
    ),
    Rule(
        "invalid_price",
        Severity.CRITICAL,
        lambda r: r.text["unit_price"].notna() & ~_usable_price(r),
    ),
    Rule(
        "negative_price",
        Severity.CRITICAL,
        lambda r: _usable_price(r) & (r.typed["unit_price"] < 0),
    ),
    Rule("zero_price", Severity.CRITICAL, lambda r: r.typed["unit_price"] == 0),
    Rule(
        "invalid_date",
        Severity.CRITICAL,
        lambda r: r.text["invoice_date"].notna() & r.typed["invoice_datetime"].isna(),
    ),
    Rule(
        "future_date",
        Severity.CRITICAL,
        lambda r: r.typed["invoice_datetime"] > r.as_of,
    ),
    Rule(
        "unexpected_invoice_format",
        Severity.WARNING,
        lambda r: _unlike(r.typed["invoice_no"], r"C?\d{6}"),
    ),
    Rule(
        "unexpected_customer_format",
        Severity.WARNING,
        lambda r: _unlike(r.typed["customer_id"], r"\d{5}"),
    ),
    Rule(
        "non_product_stock_code",
        Severity.INFO,
        lambda r: _unlike(r.typed["stock_code"], r"\d{5}[A-Z]*"),
    ),
    Rule("return_record", Severity.INFO, lambda r: _has_type(r, "return")),
    Rule("cancellation_record", Severity.INFO, lambda r: _has_type(r, "cancellation")),
)

SEVERITIES = {rule.name: rule.severity for rule in RULES} | {
    DUPLICATE_RULE: Severity.CRITICAL
}


def rules_with(severity: Severity) -> list[str]:
    """Return the names of all rules that have ``severity``."""
    return [name for name, value in SEVERITIES.items() if value == severity]


def evaluate(records: Records) -> pd.DataFrame:
    """Return one boolean column per rule, True where the rule applies.

    The source has no line number, and an invoice can list a product twice, so only
    records equal in every column are duplicates. They are searched among otherwise
    valid records, so the copy that is kept is always usable.
    """
    results = pd.DataFrame(
        {rule.name: rule.check(records) for rule in RULES}, index=records.text.index
    ).astype(bool)

    critical = [name for name in rules_with(Severity.CRITICAL) if name in results]
    valid = records.typed[~results[critical].any(axis=1)]
    results[DUPLICATE_RULE] = valid.duplicated(keep="first").reindex(
        results.index, fill_value=False
    )
    return results
