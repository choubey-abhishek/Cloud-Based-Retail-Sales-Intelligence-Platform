"""Read source CSV and Excel files without interpreting their values."""

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd

from ingestion.errors import ExtractionError
from ingestion.schema import map_columns

logger = logging.getLogger("retailpulse.ingestion.extract")

# cp1252 is the usual encoding of Excel CSV exports on Windows. latin-1 is left out
# on purpose: it accepts any bytes, so it would hide a corrupt file.
ENCODINGS = ("utf-8-sig", "cp1252")


@dataclass(frozen=True, slots=True)
class IngestionMetadata:
    """Facts about one extraction, used for lineage and reconciliation."""

    source_name: str
    source_bytes: int
    source_sha256: str
    encoding: str | None  # None for Excel files
    row_count: int
    extracted_at: datetime


@dataclass(frozen=True, slots=True)
class ExtractResult:
    """Raw text values plus their ingestion metadata."""

    data: pd.DataFrame
    metadata: IngestionMetadata


def _read_csv(path: Path) -> tuple[pd.DataFrame, str]:
    for encoding in ENCODINGS:
        try:
            # Everything stays text so that bad values can be reported, not lost.
            # Only empty cells count as missing: "NA" could be a real value.
            data = pd.read_csv(
                path,
                dtype=str,
                encoding=encoding,
                keep_default_na=False,
                na_values=[""],
            )
        except UnicodeDecodeError:
            logger.info("Encoding did not match", extra={"encoding": encoding})
        except (pd.errors.EmptyDataError, pd.errors.ParserError) as error:
            raise ExtractionError(f"{path.name} is not a valid CSV: {error}") from error
        else:
            return data, encoding
    raise ExtractionError(f"{path.name} is not encoded as {' or '.join(ENCODINGS)}")


def _read_excel(path: Path) -> tuple[pd.DataFrame, None]:
    """Read the first worksheet. Dates become ISO text, such as 2011-01-31 09:30:00."""
    try:
        data = pd.read_excel(
            path, dtype=str, engine="openpyxl", keep_default_na=False, na_values=[""]
        )
    except ImportError as error:
        raise ExtractionError(
            "Reading Excel files needs the openpyxl package; "
            "install requirements.txt or save the file as CSV"
        ) from error
    except (BadZipFile, KeyError, ValueError) as error:
        raise ExtractionError(f"{path.name} is not a valid Excel file") from error
    return data, None


READERS = {".csv": _read_csv, ".xlsx": _read_excel}


def extract_file(path: Path) -> ExtractResult:
    """Read a CSV or Excel file as text, check its columns and describe it.

    Raises:
        ExtractionError: If the file is missing, unreadable, empty or malformed.
    """
    if not path.is_file():
        raise ExtractionError(f"Source file not found: {path}")
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ExtractionError(f"{path.name} must be one of: {', '.join(READERS)}")

    try:
        with path.open("rb") as source:
            sha256 = hashlib.file_digest(source, "sha256").hexdigest()
        data, encoding = reader(path)
        source_bytes = path.stat().st_size
    except OSError as error:
        raise ExtractionError(f"Cannot read {path}: {error}") from error

    data.columns = data.columns.astype(str)
    mapping = map_columns(data.columns)
    if data.empty:
        raise ExtractionError(f"{path.name} has no data rows")
    # pandas turns surplus leading fields into an index, which would shift columns.
    if not isinstance(data.index, pd.RangeIndex):
        raise ExtractionError(f"{path.name} has more fields per row than headers")

    ignored = len(data.columns) - len(mapping)
    if ignored:
        logger.warning("Ignoring unexpected columns", extra={"ignored": ignored})

    metadata = IngestionMetadata(
        source_name=path.name,
        source_bytes=source_bytes,
        source_sha256=sha256,
        encoding=encoding,
        row_count=len(data),
        extracted_at=datetime.now(UTC),
    )
    logger.info("Extracted source file", extra={"rows": len(data)})
    return ExtractResult(data=data, metadata=metadata)
