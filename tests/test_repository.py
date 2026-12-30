"""Checks that keep data, secrets and large files out of the repository."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAX_FILE_BYTES = 500_000

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(
    GIT is None or not (ROOT / ".git").exists(), reason="needs a Git checkout"
)


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(GIT), *arguments], cwd=ROOT, capture_output=True, text=True, check=False
    )


@needs_git
@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        ".venv/pyvenv.cfg",
        "gcp-credentials.json",
        "data/raw/online_retail.csv",
        "data/raw/online_retail.xlsx",
        "data/processed/run/quality_report.md",
        "data/retailpulse.duckdb",
        "retailpulse.duckdb.wal",
        "export.parquet",
        "online_retail.xlsx",
        "tmp/scratch.csv",
        ".ipynb_checkpoints/a.ipynb",
        "ingestion/__pycache__/a.pyc",
    ],
)
def test_private_and_generated_files_are_ignored(path: str) -> None:
    assert git("check-ignore", "--no-index", "-q", path).returncode == 0


@needs_git
@pytest.mark.parametrize(
    "path", [".env.example", "data/README.md", "data/sample/synthetic.csv"]
)
def test_shared_files_are_not_ignored(path: str) -> None:
    assert git("check-ignore", "--no-index", "-q", path).returncode == 1


@needs_git
def test_committable_files_are_small() -> None:
    listed = git("ls-files", "--cached", "--others", "--exclude-standard", "-z").stdout
    files = [ROOT / name for name in listed.split("\0") if name]

    assert files
    large = [f.name for f in files if f.exists() and f.stat().st_size > MAX_FILE_BYTES]
    assert large == []


def test_devcontainer_is_minimal_and_installs_nothing_by_itself() -> None:
    path = ROOT / ".devcontainer" / "devcontainer.json"
    config = json.loads(path.read_text(encoding="utf-8"))

    assert config["image"].startswith("mcr.microsoft.com/devcontainers/python:3.13")
    automatic = {key for key in config if key.endswith("Command")}
    assert automatic | (config.keys() & {"features", "forwardPorts"}) == set()
