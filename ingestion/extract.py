"""Read source CSV files without interpreting their values."""

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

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

    run_id: str
    source_name: str
    source_bytes: int
    source_sha256: str
    encoding: str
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


def extract_csv(path: Path) -> ExtractResult:
    """Read a CSV file as text, check its columns and describe it.

    Raises:
        ExtractionError: If the file is missing, unreadable, empty or malformed.
    """
    if not path.is_file():
        raise ExtractionError(f"Source file not found: {path}")
    if path.suffix.lower() != ".csv":
        raise ExtractionError(f"{path.name} is not a .csv file; export it as CSV first")

    try:
        with path.open("rb") as source:
            sha256 = hashlib.file_digest(source, "sha256").hexdigest()
        data, encoding = _read_csv(path)
        source_bytes = path.stat().st_size
    except OSError as error:
        raise ExtractionError(f"Cannot read {path}: {error}") from error

    mapping = map_columns(data.columns)
    if data.empty:
        raise ExtractionError(f"{path.name} has no data rows")
    # pandas turns surplus leading fields into an index, which would shift columns.
    if not isinstance(data.index, pd.RangeIndex):
        raise ExtractionError(f"{path.name} has more fields per row than headers")

    ignored = len(data.columns) - len(mapping)
    if ignored:
        logger.warning("Ignoring unexpected columns", extra={"ignored": ignored})

    extracted_at = datetime.now(UTC)
    metadata = IngestionMetadata(
        run_id=f"{extracted_at:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}",
        source_name=path.name,
        source_bytes=source_bytes,
        source_sha256=sha256,
        encoding=encoding,
        row_count=len(data),
        extracted_at=extracted_at,
    )
    logger.info(
        "Extracted source file",
        extra={"run_id": metadata.run_id, "rows": len(data), "encoding": encoding},
    )
    return ExtractResult(data=data, metadata=metadata)
