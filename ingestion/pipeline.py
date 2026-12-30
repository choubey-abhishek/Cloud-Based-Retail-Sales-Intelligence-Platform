"""Run the pipeline: extract, validate and transform, load, report.

Usage: python -m ingestion.pipeline --input data/raw/online_retail.xlsx
"""

import argparse
import logging
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from data_quality.quality_report import build_quality_report, write_quality_report
from ingestion.errors import PipelineError
from ingestion.extract import extract_file
from ingestion.load import (
    DuckDbWarehouse,
    LoadMode,
    Metrics,
    PipelineRun,
    SalesWarehouse,
)
from ingestion.transform import DEFAULT_DATE_FORMATS, TransformResult, transform_sales
from retailpulse.config import ConfigError, load_settings
from retailpulse.logging_config import configure_logging

logger = logging.getLogger("retailpulse.ingestion.pipeline")


@dataclass(frozen=True, slots=True)
class PipelineSummary:
    """Outcome of a run. A skipped run has no metrics and no report."""

    run: PipelineRun
    metrics: Metrics | None = None
    report_dir: Path | None = None


def _export_csv(result: TransformResult, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    result.accepted.to_csv(directory / "sales_accepted.csv", index=False)
    result.rejected.to_csv(directory / "sales_rejected.csv", index=False)


def _record_failure(
    warehouse: SalesWarehouse, run: PipelineRun, error: Exception
) -> None:
    """Store a failed run without hiding the error that caused it."""
    failed = run.finish("failed", error_message=f"{type(error).__name__}: {error}")
    try:
        warehouse.record_run(failed)
    except PipelineError:
        logger.warning("Could not record the failed run", extra={"run_id": run.run_id})


def run_pipeline(
    source: Path,
    warehouse: SalesWarehouse,
    report_root: Path,
    *,
    mode: LoadMode = LoadMode.FULL,
    date_formats: Sequence[str] = DEFAULT_DATE_FORMATS,
    export_csv: bool = False,
) -> PipelineSummary:
    """Process one source file and return a summary of the run.

    In incremental mode, a file that is already stored is skipped. Failed runs are
    recorded in the warehouse, and the stored transactions stay as they were.

    Raises:
        PipelineError: If a stage fails for an expected reason.
    """
    started_at = datetime.now(UTC)
    run = PipelineRun(
        run_id=f"{started_at:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}",
        load_mode=mode,
        source_name=source.name,
        started_at=started_at,
    )
    report_dir = report_root / run.run_id
    logger.info("Pipeline started", extra={"run_id": run.run_id, "mode": mode})

    try:
        extracted = extract_file(source)
        metadata = extracted.metadata
        run = replace(
            run, source_sha256=metadata.source_sha256, source_rows=metadata.row_count
        )
        if mode is LoadMode.INCREMENTAL and warehouse.has_source(
            metadata.source_sha256
        ):
            run = run.finish("skipped")
            warehouse.record_run(run)
            logger.info("File already loaded", extra={"run_id": run.run_id})
            return PipelineSummary(run)

        result = transform_sales(extracted.data, date_formats)
        report = build_quality_report(run.run_id, metadata, result)
        run = replace(
            run,
            accepted_rows=report.accepted_rows,
            rejected_rows=report.rejected_rows,
            quality_score=report.score,
        )
        logger.info(
            "Checked data quality",
            extra={"run_id": run.run_id, "score": report.score},
        )
        if not report.reconciled:
            raise PipelineError("Accepted and rejected records do not match the source")
        if not report.accepted_rows:
            write_quality_report(report, report_dir)
            _export_csv(result, report_dir)
            raise PipelineError(f"Every record was rejected; see {report_dir}")

        run, metrics = warehouse.load(run, result, report)
    except Exception as error:
        _record_failure(warehouse, run, error)
        raise

    try:
        write_quality_report(report, report_dir, metrics)
        if export_csv:
            _export_csv(result, report_dir)
    except OSError as error:
        raise PipelineError(
            f"The data was loaded, but the report could not be written: {error}"
        ) from error
    logger.info(
        "Pipeline finished",
        extra={
            "run_id": run.run_id,
            "source_rows": run.source_rows,
            "accepted_rows": run.accepted_rows,
            "rejected_rows": run.rejected_rows,
            "duration_seconds": round(run.duration_seconds, 2),
        },
    )
    return PipelineSummary(run, metrics, report_dir)


def _parse_arguments(arguments: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.pipeline",
        description="Load retail transactions into the local DuckDB warehouse.",
    )
    parser.add_argument("--input", type=Path, required=True, help=".csv or .xlsx file")
    parser.add_argument(
        "--database", type=Path, help="DuckDB file (default: data/retailpulse.duckdb)"
    )
    parser.add_argument(
        "--mode",
        type=LoadMode,
        choices=list(LoadMode),
        default=LoadMode.FULL,
        help="full replaces all stored transactions; incremental adds new ones "
        "(default: full)",
    )
    parser.add_argument(
        "--report-dir", type=Path, help="folder for reports (default: data/processed)"
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="also write accepted and rejected records as CSV",
    )
    parser.add_argument(
        "--date-format", help='exact invoice date format, such as "%%d-%%m-%%Y %%H:%%M"'
    )
    return parser.parse_args(arguments)


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command line interface and return a process exit code."""
    options = _parse_arguments(arguments)
    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)

    database = options.database or settings.data_dir / "retailpulse.duckdb"
    formats = (options.date_format,) if options.date_format else DEFAULT_DATE_FORMATS
    try:
        summary = run_pipeline(
            options.input,
            DuckDbWarehouse(database),
            options.report_dir or settings.data_dir / "processed",
            mode=options.mode,
            date_formats=formats,
            export_csv=options.export_csv,
        )
    except PipelineError as error:
        logger.error("Pipeline failed", extra={"reason": str(error)})
        return 1
    except Exception:
        logger.exception("Pipeline failed unexpectedly")
        return 1

    run = summary.run
    if run.status == "skipped":
        print("Skipped: this file is already loaded.")
        return 0
    print(
        f"Accepted {run.accepted_rows:,} of {run.source_rows:,} records "
        f"({run.already_loaded_rows:,} already loaded). "
        f"Quality score: {run.quality_score:.2f}. "
        f"Report: {summary.report_dir / 'quality_report.md'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
