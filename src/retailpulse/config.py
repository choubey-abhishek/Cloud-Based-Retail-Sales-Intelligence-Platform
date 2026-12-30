"""Application settings read from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Validated, immutable application settings."""

    log_level: str
    data_dir: Path


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build settings from ``env``, or from the process environment if omitted.

    A relative data directory is resolved against the current working directory.

    Raises:
        ConfigError: If a value is present but invalid.
    """
    source = os.environ if env is None else env

    log_level = source.get("RETAILPULSE_LOG_LEVEL", "INFO").strip().upper()
    if log_level not in VALID_LOG_LEVELS:
        allowed = ", ".join(sorted(VALID_LOG_LEVELS))
        raise ConfigError(f"RETAILPULSE_LOG_LEVEL must be one of: {allowed}")

    data_dir = source.get("RETAILPULSE_DATA_DIR", "data").strip()
    if not data_dir:
        raise ConfigError("RETAILPULSE_DATA_DIR must not be empty")

    return Settings(log_level=log_level, data_dir=Path(data_dir).resolve())
