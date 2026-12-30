"""Standardise, type, validate and enrich raw retail transactions."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from data_quality.validation import (
    DUPLICATE_RULE,
    find_duplicates,
    find_invalid,
    is_cancellation,
)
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

CLEAN_COLUMNS = (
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
)


@dataclass(frozen=True, slots=True)
class TransformResult:
    """Accepted and rejected records, with the counts needed for reporting."""

    clean: pd.DataFrame
    rejected: pd.DataFrame
    missing_counts: dict[str, int]
    rule_counts: dict[str, int]
    date_format: str


def _standardise_text(raw: pd.DataFrame) -> pd.DataFrame:
    """Rename columns, trim whitespace and turn blank text into NA."""
    text = raw.rename(columns=map_columns(raw.columns))[list(STANDARD_COLUMNS)]
    text = text.astype("string").apply(lambda column: column.str.strip())
    return text.mask(text == "")


def _to_float(text: pd.Series) -> pd.Series:
    numbers = pd.to_numeric(text, errors="coerce")
    values = numbers.to_numpy(dtype="float64", na_value=float("nan"))
    return pd.Series(values, index=text.index)


def _parse_dates(text: pd.Series, formats: Sequence[str]) -> tuple[pd.Series, str]:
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


def _convert_types(
    text: pd.DataFrame, date_formats: Sequence[str]
) -> tuple[pd.DataFrame, str]:
    dates, date_format = _parse_dates(text["invoice_date"], date_formats)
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
    return typed, date_format


def _join_reasons(issues: pd.DataFrame) -> pd.Series:
    reasons = pd.Series("", index=issues.index, dtype="string")
    for rule in issues.columns:
        reasons = reasons.mask(issues[rule], reasons + rule + ";")
    return reasons.str.rstrip(";")


def transform_sales(
    raw: pd.DataFrame,
    date_formats: Sequence[str] = DEFAULT_DATE_FORMATS,
    as_of: datetime | None = None,
) -> TransformResult:
    """Split raw records into typed, enriched sales and rejected records.

    Rejected records keep their source text and list every rule they broke.

    Raises:
        TransformError: If the invoice dates cannot be interpreted reliably.
    """
    text = _standardise_text(raw)
    typed, date_format = _convert_types(text, date_formats)
    record_numbers = pd.Series(range(1, len(raw) + 1), index=raw.index, dtype="int64")

    issues = find_invalid(text, typed, as_of or datetime.now())
    valid = ~issues.any(axis=1)
    # Only valid records are compared, so the copy that is kept is always usable.
    duplicates = find_duplicates(typed[valid])
    issues[DUPLICATE_RULE] = duplicates.reindex(issues.index, fill_value=False)
    accepted = ~issues.any(axis=1)

    clean = typed[accepted].copy()
    clean["quantity"] = clean["quantity"].astype("int64")
    clean["source_record_number"] = record_numbers[accepted]
    clean["transaction_type"] = (
        is_cancellation(clean["invoice_no"])
        .map({True: "cancellation", False: "sale"})
        .astype("string")
    )
    clean["line_revenue"] = (clean["quantity"] * clean["unit_price"]).round(
        MONEY_DECIMALS
    )

    rejected = text[~accepted].copy()
    rejected.insert(0, "source_record_number", record_numbers[~accepted])
    rejected["rejection_reasons"] = _join_reasons(issues[~accepted])

    logger.info(
        "Transformed records",
        extra={
            "accepted": len(clean),
            "rejected": len(rejected),
            "date_format": date_format,
        },
    )
    return TransformResult(
        clean=clean[list(CLEAN_COLUMNS)].reset_index(drop=True),
        rejected=rejected.reset_index(drop=True),
        missing_counts={c: int(n) for c, n in text.isna().sum().items()},
        rule_counts={r: int(n) for r, n in issues.sum().items()},
        date_format=date_format,
    )
