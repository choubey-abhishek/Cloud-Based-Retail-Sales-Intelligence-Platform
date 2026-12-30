from pathlib import Path

import pytest

from retailpulse.config import ConfigError, load_settings


def test_defaults() -> None:
    settings = load_settings({})

    assert settings.log_level == "INFO"
    assert settings.data_dir == Path("data").resolve()


def test_reads_and_normalises_values(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "RETAILPULSE_LOG_LEVEL": " debug ",
            "RETAILPULSE_DATA_DIR": str(tmp_path),
        }
    )

    assert settings.log_level == "DEBUG"
    assert settings.data_dir == tmp_path.resolve()


def test_uses_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RETAILPULSE_LOG_LEVEL", "ERROR")

    assert load_settings().log_level == "ERROR"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RETAILPULSE_LOG_LEVEL", "LOUD"),
        ("RETAILPULSE_LOG_LEVEL", ""),
        ("RETAILPULSE_DATA_DIR", "  "),
    ],
)
def test_rejects_invalid_values(name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name):
        load_settings({name: value})
