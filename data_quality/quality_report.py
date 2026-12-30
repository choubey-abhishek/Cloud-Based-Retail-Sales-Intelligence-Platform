"""Summarise a pipeline run as a data quality report."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ingestion.extract import IngestionMetadata
from ingestion.transform import TransformResult


@dataclass(frozen=True, slots=True)
class QualityReport:
    """Data quality results for one ingestion run."""

    run_id: str
    source_name: str
    source_sha256: str
    encoding: str
    extracted_at: str
    date_format: str
    source_rows: int
    accepted_rows: int
    rejected_rows: int
    cancellation_rows: int
    first_transaction: str | None
    last_transaction: str | None
    missing_counts: dict[str, int]
    rule_counts: dict[str, int]

    @property
    def reconciled(self) -> bool:
        """Whether every source row was either accepted or rejected."""
        return self.source_rows == self.accepted_rows + self.rejected_rows

    def to_json(self) -> str:
        """Return the report as JSON."""
        return json.dumps(asdict(self) | {"reconciled": self.reconciled}, indent=2)

    def to_markdown(self) -> str:
        """Return the report as a readable Markdown document."""

        def share(count: int) -> str:
            return f"{count / self.source_rows:.2%}" if self.source_rows else "n/a"

        def table(header: str, counts: dict[str, int]) -> list[str]:
            rows = [f"| {k} | {n:,} | {share(n)} |" for k, n in counts.items()]
            return [f"| {header} | Records | Share |", "|---|---:|---:|", *rows]

        totals = {
            "Source": self.source_rows,
            "Accepted": self.accepted_rows,
            "Rejected": self.rejected_rows,
            "Accepted cancellations": self.cancellation_rows,
        }
        lines = [
            "# Data quality report",
            "",
            f"- Run: `{self.run_id}`",
            f"- Source: `{self.source_name}` ({self.encoding})",
            f"- SHA-256: `{self.source_sha256}`",
            f"- Extracted at: {self.extracted_at}",
            f"- Date format: `{self.date_format}`",
            f"- Accepted period: {self.first_transaction} to {self.last_transaction}",
            f"- Record counts reconcile: **{'yes' if self.reconciled else 'NO'}**",
            "",
            "## Record counts",
            "",
            *table("Records", totals),
            "",
            "## Missing source values",
            "",
            *table("Column", self.missing_counts),
            "",
            "## Rejection rules",
            "",
            "A record can break several rules, so these can add up to more than the",
            "number of rejected records.",
            "",
            *table("Rule", self.rule_counts),
        ]
        return "\n".join(lines) + "\n"


def build_quality_report(
    metadata: IngestionMetadata, result: TransformResult
) -> QualityReport:
    """Combine extraction metadata and transformation results into a report."""
    clean = result.clean
    dates = clean["invoice_datetime"]
    return QualityReport(
        run_id=metadata.run_id,
        source_name=metadata.source_name,
        source_sha256=metadata.source_sha256,
        encoding=metadata.encoding,
        extracted_at=metadata.extracted_at.isoformat(timespec="seconds"),
        date_format=result.date_format,
        source_rows=metadata.row_count,
        accepted_rows=len(clean),
        rejected_rows=len(result.rejected),
        cancellation_rows=int((clean["transaction_type"] == "cancellation").sum()),
        first_transaction=None if clean.empty else dates.min().isoformat(),
        last_transaction=None if clean.empty else dates.max().isoformat(),
        missing_counts=result.missing_counts,
        rule_counts=result.rule_counts,
    )


def write_quality_report(report: QualityReport, directory: Path) -> None:
    """Write the report to ``directory`` as Markdown and JSON."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "quality_report.md").write_text(report.to_markdown(), encoding="utf-8")
    (directory / "quality_report.json").write_text(report.to_json(), encoding="utf-8")
