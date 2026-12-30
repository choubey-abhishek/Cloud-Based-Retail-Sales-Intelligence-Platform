"""Summarise a pipeline run as a data quality report."""

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

from data_quality.validation import DUPLICATE_RULE, SEVERITIES, Severity
from ingestion.extract import IngestionMetadata
from ingestion.transform import TransformResult

# A record with only warnings is usable but incomplete, so it counts half.
WARNING_WEIGHT = 0.5


@dataclass(frozen=True, slots=True)
class RuleResult:
    """How many source records one validation rule applies to."""

    rule: str
    severity: Severity
    records: int


@dataclass(frozen=True, slots=True)
class QualityReport:
    """Data quality results for one source file."""

    run_id: str
    source_name: str
    source_sha256: str
    encoding: str | None
    extracted_at: str
    date_format: str
    source_rows: int
    accepted_rows: int
    warning_rows: int
    rejected_rows: int
    duplicate_rows: int
    sale_rows: int
    return_rows: int
    cancellation_rows: int
    first_transaction: str | None
    last_transaction: str | None
    rules: tuple[RuleResult, ...]

    @property
    def reconciled(self) -> bool:
        """Whether every source record was either accepted or rejected."""
        return self.source_rows == self.accepted_rows + self.rejected_rows

    @property
    def score(self) -> float:
        """Quality score from 0 to 100.

        The average over all source records, where an accepted record without warnings
        counts 1, one with warnings counts 0.5 and a rejected record counts 0.
        """
        without_warnings = self.accepted_rows - self.warning_rows
        points = without_warnings + WARNING_WEIGHT * self.warning_rows
        return round(100 * self.share(points), 2)

    def share(self, records: float) -> float:
        """Return ``records`` as a fraction of all source records."""
        return records / self.source_rows if self.source_rows else 0.0

    def to_markdown(self, metrics: Mapping[str, object] | None = None) -> str:
        """Return a readable report, with warehouse metrics if they are given."""

        def rule_table(include: Callable[[RuleResult], bool]) -> list[str]:
            return [
                "| Rule | Severity | Records | Share |",
                "|---|---|---:|---:|",
                *(
                    f"| {r.rule} | {r.severity} | {r.records:,} "
                    f"| {self.share(r.records):.2%} |"
                    for r in self.rules
                    if include(r)
                ),
            ]

        counts = {
            "Source records": self.source_rows,
            "Valid": self.accepted_rows,
            "Valid with warnings": self.warning_rows,
            "Rejected": self.rejected_rows,
            "Duplicates (part of rejected)": self.duplicate_rows,
            "Sales (part of valid)": self.sale_rows,
            "Returns (part of valid)": self.return_rows,
            "Cancellations (part of valid)": self.cancellation_rows,
        }
        lines = [
            "# Data quality report",
            "",
            f"**Quality score: {self.score:.2f} / 100**",
            "",
            "Average over all source records: 1 for valid, 0.5 for valid with",
            "warnings, 0 for rejected.",
            "",
            f"- Run: `{self.run_id}`",
            f"- Source: `{self.source_name}`",
            f"- SHA-256: `{self.source_sha256}`",
            f"- Extracted at: {self.extracted_at}",
            f"- Date format: `{self.date_format}`",
            f"- Valid period: {self.first_transaction} to {self.last_transaction}",
            f"- Record counts reconcile: **{'yes' if self.reconciled else 'NO'}**",
            "",
            "## Record counts",
            "",
            "| | Records | Share |",
            "|---|---:|---:|",
            *(f"| {k} | {n:,} | {self.share(n):.2%} |" for k, n in counts.items()),
            "",
            "## Missing values",
            "",
            *rule_table(lambda r: r.rule.startswith("missing_")),
            "",
            "## Invalid and unexpected values",
            "",
            "CRITICAL rejects the record, WARNING lowers the score, INFO only counts.",
            "One record can match several rules.",
            "",
            *rule_table(lambda r: not r.rule.startswith("missing_")),
        ]
        if metrics is not None:
            lines += [
                "",
                "## Sales metrics",
                "",
                "Totals for the whole warehouse after this load, in pounds sterling.",
                "",
                "| Metric | Value |",
                "|---|---:|",
                *(f"| {name} | {value:,} |" for name, value in metrics.items()),
            ]
        return "\n".join(lines) + "\n"


def build_quality_report(
    run_id: str, metadata: IngestionMetadata, result: TransformResult
) -> QualityReport:
    """Combine extraction metadata and transformation results into a report."""
    accepted = result.accepted
    dates = accepted["invoice_datetime"]
    types = accepted["transaction_type"].value_counts()
    return QualityReport(
        run_id=run_id,
        source_name=metadata.source_name,
        source_sha256=metadata.source_sha256,
        encoding=metadata.encoding,
        extracted_at=metadata.extracted_at.isoformat(timespec="seconds"),
        date_format=result.date_format,
        source_rows=metadata.row_count,
        accepted_rows=len(accepted),
        warning_rows=int(accepted["quality_warnings"].notna().sum()),
        rejected_rows=len(result.rejected),
        duplicate_rows=result.rule_counts[DUPLICATE_RULE],
        sale_rows=int(types.get("sale", 0)),
        return_rows=int(types.get("return", 0)),
        cancellation_rows=int(types.get("cancellation", 0)),
        first_transaction=None if accepted.empty else dates.min().isoformat(),
        last_transaction=None if accepted.empty else dates.max().isoformat(),
        rules=tuple(
            RuleResult(rule, SEVERITIES[rule], count)
            for rule, count in result.rule_counts.items()
        ),
    )


def write_quality_report(
    report: QualityReport,
    directory: Path,
    metrics: Mapping[str, object] | None = None,
) -> None:
    """Write the report to ``directory`` as Markdown and JSON."""
    directory.mkdir(parents=True, exist_ok=True)
    content = asdict(report) | {
        "score": report.score,
        "reconciled": report.reconciled,
        "metrics": metrics,
    }
    (directory / "quality_report.md").write_text(
        report.to_markdown(metrics), encoding="utf-8"
    )
    (directory / "quality_report.json").write_text(
        json.dumps(content, indent=2, default=str), encoding="utf-8"
    )
