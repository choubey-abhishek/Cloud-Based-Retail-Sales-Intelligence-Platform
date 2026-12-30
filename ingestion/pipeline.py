"""Run the local pipeline: extract, transform, report and load.

Usage: python -m ingestion.pipeline data/raw/online_retail.csv
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from data_quality.quality_report import (
    QualityReport,
    build_quality_report,
    write_quality_report,
)
from ingestion.errors import PipelineError
from ingestion.extract import extract_csv
from ingestion.load import CsvLoader, DuckDbLoader, SalesBatch
from ingestion.transform import DEFAULT_DATE_FORMATS, transform_sales
from retailpulse.config import ConfigError, load_settings
from retailpulse.logging_config import configure_logging

logger = logging.getLogger("retailpulse.ingestion.pipeline")

DATABASE_NAME = "retailpulse.duckdb"


def run_pipeline(
    source: Path,
    processed_dir: Path,
    *,
    use_duckdb: bool = True,
    date_formats: Sequence[str] = DEFAULT_DATE_FORMATS,
) -> QualityReport:
    """Process one source file and return its data quality report.

    CSV output and the report go to a new folder per run. The DuckDB warehouse is
    only replaced once the record counts reconcile and some records were accepted.

    Raises:
        PipelineError: If any step fails.
    """
    # Created first so that a missing DuckDB install fails before any processing.
    warehouse = DuckDbLoader(processed_dir / DATABASE_NAME) if use_duckdb else None

    extracted = extract_csv(source)
    result = transform_sales(extracted.data, date_formats)
    report = build_quality_report(extracted.metadata, result)
    batch = SalesBatch(extracted.metadata, result.clean, result.rejected)

    run_dir = processed_dir / report.run_id
    CsvLoader(run_dir).load(batch)
    write_quality_report(report, run_dir)

    if not report.reconciled:
        raise PipelineError(f"Record counts do not reconcile; see {run_dir}")
    if not report.accepted_rows:
        raise PipelineError(f"Every record was rejected; see {run_dir}")
    if warehouse:
        warehouse.load(batch)
    return report


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command line interface and return a process exit code."""
    parser = argparse.ArgumentParser(description="Run the local RETAILPULSE pipeline.")
    parser.add_argument("source", type=Path, help="CSV file to process")
    parser.add_argument(
        "--csv-only", action="store_true", help="skip loading the DuckDB warehouse"
    )
    parser.add_argument(
        "--date-format", help='exact invoice date format, such as "%%d-%%m-%%Y %%H:%%M"'
    )
    options = parser.parse_args(arguments)

    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)

    formats = (options.date_format,) if options.date_format else DEFAULT_DATE_FORMATS
    processed_dir = settings.data_dir / "processed"
    try:
        report = run_pipeline(
            options.source,
            processed_dir,
            use_duckdb=not options.csv_only,
            date_formats=formats,
        )
    except PipelineError as error:
        logger.error("Pipeline failed", extra={"reason": str(error)})
        return 1

    print(
        f"Accepted {report.accepted_rows:,} of {report.source_rows:,} records. "
        f"Report: {processed_dir / report.run_id / 'quality_report.md'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
