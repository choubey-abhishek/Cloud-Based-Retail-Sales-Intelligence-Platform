import io
import json
import logging
from collections.abc import Iterator

import pytest

from retailpulse.logging_config import LOGGER_NAME, configure_logging


@pytest.fixture(autouse=True)
def restore_logger() -> Iterator[None]:
    logger = logging.getLogger(LOGGER_NAME)
    handlers, level, propagate = logger.handlers, logger.level, logger.propagate
    yield
    logger.handlers, logger.propagate = handlers, propagate
    logger.setLevel(level)


def test_writes_json_with_extra_fields() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream)

    logging.getLogger("retailpulse.ingestion").info(
        "Loaded %d rows", 3, extra={"source": "sales.csv", "level": "spoofed"}
    )

    entry = json.loads(stream.getvalue())
    assert entry["message"] == "Loaded 3 rows"
    assert entry["level"] == "INFO"
    assert entry["logger"] == "retailpulse.ingestion"
    assert entry["source"] == "sales.csv"
    assert entry["timestamp"].endswith("+00:00")


def test_includes_exception_details() -> None:
    stream = io.StringIO()
    logger = configure_logging("INFO", stream)

    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logger.exception("Load failed")

    assert "RuntimeError: boom" in json.loads(stream.getvalue())["exception"]


def test_respects_level_and_does_not_duplicate_output() -> None:
    stream = io.StringIO()
    configure_logging("WARNING", stream)
    logger = configure_logging("WARNING", stream)

    logger.info("hidden")
    logger.warning("shown")

    assert len(stream.getvalue().splitlines()) == 1
