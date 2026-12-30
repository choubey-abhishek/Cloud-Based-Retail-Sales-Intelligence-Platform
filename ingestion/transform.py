"""Standardise, type, validate and enrich raw retail transactions."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from data_quality.validation import Records, Severity, evaluate, rules_with
from ingestion.errors import TransformError
from ingestion.schema import STANDARD_COLUMNS, map_columns

logger = logging.getLogger("retailpulse.ingestion.transform")

# Day-first formats are left out because 01/02/2011 would be ambiguous. Files that
# use them need an explicit format.
DEFAULT_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%y %H:%M",
)
# A day-first file read as month-first fails on every day after the 12th. Failing
# the run is safer than accepting the remaining rows with swapped dates.
MAX_UNPARSED_DATE_SHARE = 0.2

MONEY_DECIMALS = 4

ACCEPTED_COLUMNS = (
    "source_record_number",
    "invoice_no",
    "stock_code",
    "description",
    "quantity",
    "invoice_datetime",
    "unit_price",
    "customer_id",
    "country",
    "transaction_type",
    "line_revenue",
    "quality_warnings",
)


@dataclass(frozen=True, slots=True)
class TransformResult:
    """The outcome for every source record.

    Attributes:
        source: All records with standard column names and otherwise unchanged text.
        accepted: Typed sales, returns and cancellations, told apart by
            ``transaction_type``.
        rejected: Source text of invalid records, with every reason.
        rule_counts: Number of source records each validation rule applies to.
        date_format: The format used to read invoice dates.
    """

    source: pd.DataFrame
    accepted: pd.DataFrame
    rejected: pd.DataFrame
    rule_counts: dict[str, int]
    date_format: str


def standardise_columns(raw: pd.DataFrame) -> pd.DataFrame:
    """Select the expected columns and give them their standard names."""
    renamed = raw.rename(columns=map_columns(raw.columns))
    return renamed[list(STANDARD_COLUMNS)].astype("string")


def clean_text(text: pd.DataFrame) -> pd.DataFrame:
    """Trim whitespace and turn blank text into NA."""
    trimmed = text.apply(lambda column: column.str.strip())
    return trimmed.mask(trimmed == "")


def classify_transactions(invoice_no: pd.Series, quantity: pd.Series) -> pd.Series:
    """Label each record as a sale, return or cancellation.

    A ``C`` invoice number marks a cancellation. Any other negative quantity is a
    return. The source does not say whether cancelled goods had been delivered.
    """
    cancelled = invoice_no.str.startswith("C").fillna(False).astype(bool)
    labels = np.select([cancelled, quantity < 0], ["cancellation", "return"], "sale")
    return pd.Series(labels, index=invoice_no.index, dtype="string")


def _to_float(text: pd.Series) -> pd.Series:
    numbers = pd.to_numeric(text, errors="coerce")
    values = numbers.to_numpy(dtype="float64", na_value=float("nan"))
    return pd.Series(values, index=text.index)


def parse_dates(text: pd.Series, formats: Sequence[str]) -> tuple[pd.Series, str]:
    """Parse dates with the single format that fits the most values.

    Raises:
        TransformError: If too many values do not match that format.
    """
    candidates = {
        date_format: pd.to_datetime(text, format=date_format, errors="coerce")
        for date_format in formats
    }
    best = max(candidates, key=lambda name: candidates[name].notna().sum())
    parsed = candidates[best]

    present = int(text.notna().sum())
    unparsed = present - int(parsed.notna().sum())
    if present and unparsed / present > MAX_UNPARSED_DATE_SHARE:
        raise TransformError(
            f"{unparsed} of {present} invoice dates do not match {best!r}. "
            "Check the file's date format and pass it explicitly."
        )
    return parsed.astype("datetime64[us]"), best


def convert_types(
    text: pd.DataFrame, date_formats: Sequence[str]
) -> tuple[pd.DataFrame, str]:
    """Convert text to its business types and classify each transaction."""
    dates, date_format = parse_dates(text["invoice_date"], date_formats)
    typed = pd.DataFrame(
        {
            "invoice_no": text["invoice_no"].str.upper(),
            "stock_code": text["stock_code"].str.upper(),
            "description": text["description"],
            "quantity": _to_float(text["quantity"]),
            "invoice_datetime": dates,
            "unit_price": _to_float(text["unit_price"]).round(MONEY_DECIMALS),
            # Spreadsheets often export identifiers as decimals: 17850.0
            "customer_id": text["customer_id"].str.replace(r"\.0+$", "", regex=True),
            "country": text["country"],
        }
    )
    typed["transaction_type"] = classify_transactions(
        typed["invoice_no"], typed["quantity"]
    )
    return typed, date_format


def _join_rules(results: pd.DataFrame, severity: Severity) -> pd.Series:
    """Join the names of the rules that apply to each record; NA if there are none."""
    joined = pd.Series("", index=results.index, dtype="string")
    for rule in rules_with(severity):
        joined = joined.mask(results[rule], joined + rule + ";")
    return joined.str.rstrip(";").mask(joined == "")


def transform_sales(
    raw: pd.DataFrame,
    date_formats: Sequence[str] = DEFAULT_DATE_FORMATS,
    as_of: datetime | None = None,
) -> TransformResult:
    """Split raw records into accepted transactions and rejected records.

    Raises:
        TransformError: If the invoice dates cannot be interpreted reliably.
    """
    source = standardise_columns(raw).reset_index(drop=True)
    text = clean_text(source)
    typed, date_format = convert_types(text, date_formats)
    results = evaluate(Records(text, typed, as_of or datetime.now()))

    record_numbers = source.index.to_series() + 1
    source.insert(0, "source_record_number", record_numbers)
    reasons = _join_rules(results, Severity.CRITICAL)
    valid = reasons.isna()

    accepted = typed[valid].copy()
    accepted["quantity"] = accepted["quantity"].astype("int64")
    accepted["source_record_number"] = record_numbers[valid]
    accepted["line_revenue"] = (accepted["quantity"] * accepted["unit_price"]).round(
        MONEY_DECIMALS
    )
    accepted["quality_warnings"] = _join_rules(results[valid], Severity.WARNING)
    rejected = source[~valid].assign(rejection_reasons=reasons[~valid])

    logger.info(
        "Transformed records",
        extra={
            "accepted": len(accepted),
            "rejected": len(rejected),
            "date_format": date_format,
        },
    )
    return TransformResult(
        source=source,
        accepted=accepted[list(ACCEPTED_COLUMNS)].reset_index(drop=True),
        rejected=rejected.reset_index(drop=True),
        rule_counts={rule: int(count) for rule, count in results.sum().items()},
        date_format=date_format,
    )
