"""Local safety tests for the BigQuery SQL. Nothing here contacts BigQuery.

The behaviour tests run the script in DuckDB after translating the few BigQuery-only
constructs. They check its logic, not whether BigQuery accepts its syntax.
"""

import re
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from ingestion.load import WAREHOUSE_DIR

SCHEMA = WAREHOUSE_DIR / "schema" / "bigquery.sql"
STAR_SCHEMA = WAREHOUSE_DIR / "transformations" / "bigquery_star_schema.sql"
WAREHOUSE_TABLES = ("dim_date", "dim_product", "dim_customer", "fact_sales")

FIRST = (
    "('k1', '1', 'A', 'x', 2, TIMESTAMP '2011-01-31 09:30:00', 1.5, '7', 'T', "
    "'sale', 3)"
)
SECOND = (
    "('k2', '2', 'B', NULL, 1, TIMESTAMP '2011-02-02 10:00:00', 4, NULL, 'T', "
    "'sale', 4)"
)


def statements(sql: str) -> list[str]:
    """Split a script into statements without comments."""
    without_comments = re.sub(r"--[^\n]*", "", sql)
    return [part.strip() for part in without_comments.split(";") if part.strip()]


def run_script(connection: duckdb.DuckDBPyConnection) -> None:
    """Run the star schema script, stopping at the first failed ASSERT."""
    for statement in statements(STAR_SCHEMA.read_text(encoding="utf-8")):
        assertion = re.fullmatch(r"ASSERT (.*) AS '([^']*)'", statement, re.DOTALL)
        if assertion:
            row = connection.execute(f"SELECT {assertion[1]}").fetchone()
            if row != (True,):
                raise AssertionError(assertion[2])
            continue
        translated = statement.replace(
            "FROM bounds, UNNEST(GENERATE_DATE_ARRAY(first_day, last_day)) AS d",
            "FROM (SELECT CAST(unnest(generate_series(CAST(first_day AS TIMESTAMP), "
            "CAST(last_day AS TIMESTAMP), INTERVAL 1 DAY)) AS DATE) AS d FROM bounds)",
        )
        translated = re.sub(r"CLUSTER BY [\w, ]+ AS\s", "AS ", translated)
        connection.execute(translated)


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect(":memory:") as database:
        database.execute("CREATE SCHEMA retailpulse")
        database.execute("CREATE MACRO format_date(f, d) AS strftime(d, f)")
        database.execute("CREATE MACRO format_datetime(f, d) AS strftime(d, f)")
        for statement in statements(SCHEMA.read_text(encoding="utf-8")):
            database.execute(statement)
        yield database


def load(connection: duckdb.DuckDBPyConnection, *rows: str) -> None:
    connection.execute("DELETE FROM retailpulse.stg_sales")
    for row in rows:
        connection.execute(f"INSERT INTO retailpulse.stg_sales VALUES {row}")  # noqa: S608


def snapshot(connection: duckdb.DuckDBPyConnection) -> list[list[tuple[object, ...]]]:
    return [
        connection.execute(f"SELECT * FROM retailpulse.{table} ORDER BY 1").fetchall()  # noqa: S608
        for table in WAREHOUSE_TABLES
    ]


def drop_temporary_tables(connection: duckdb.DuckDBPyConnection) -> None:
    """Mimic BigQuery, where temporary tables only live as long as their script."""
    for table in WAREHOUSE_TABLES:
        connection.execute(f"DROP TABLE IF EXISTS new_{table}")


@pytest.mark.parametrize("path", [SCHEMA, STAR_SCHEMA], ids=lambda path: path.name)
def test_uses_only_allowed_statements(path: Path) -> None:
    sql = path.read_text(encoding="utf-8")

    for statement in statements(sql):
        assert re.match(
            r"ASSERT|CREATE (TEMP TABLE|TABLE IF NOT EXISTS|OR REPLACE TABLE)",
            statement,
        ), f"Statement type not allowed in Sandbox SQL: {statement[:60]}"
        assert not re.search(r"\bPARTITION BY (?!stock_code\b)", statement)


def test_replaces_tables_only_after_every_check() -> None:
    kinds = [
        s.split()[0] if s.startswith("ASSERT") else " ".join(s.split()[:4])
        for s in statements(STAR_SCHEMA.read_text(encoding="utf-8"))
    ]

    assert kinds[-4:] == ["CREATE OR REPLACE TABLE"] * 4
    assert "CREATE OR REPLACE TABLE" not in kinds[:-4]


def test_builds_expected_warehouse(connection: duckdb.DuckDBPyConnection) -> None:
    load(connection, FIRST, SECOND)

    run_script(connection)

    dates, products, customers, sales = snapshot(connection)
    assert [row[0] for row in dates] == [20110131, 20110201, 20110202]
    assert products == [("A", "x"), ("B", None)]
    assert [row[0] for row in customers] == ["7", "UNKNOWN"]
    assert [(row[0], row[2], row[4]) for row in sales] == [
        ("k1", 20110131, "7"),
        ("k2", 20110202, "UNKNOWN"),
    ]


def test_rerun_gives_the_same_result(connection: duckdb.DuckDBPyConnection) -> None:
    load(connection, FIRST, SECOND)
    run_script(connection)
    before = snapshot(connection)
    drop_temporary_tables(connection)

    run_script(connection)

    assert snapshot(connection) == before


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "is empty"),
        ([FIRST, FIRST], "transaction key more than once"),
        ([FIRST, FIRST.replace("k1", "k9")], "identical transactions"),
        (
            [FIRST, SECOND.replace("NULL, 'T'", "'UNKNOWN', 'T'"), SECOND],
            "more than once",
        ),
        ([FIRST, SECOND.replace("NULL, 'T'", "'UNKNOWN', 'T'")], "dim_customer"),
    ],
)
def test_bad_staging_leaves_warehouse_unchanged(
    connection: duckdb.DuckDBPyConnection, rows: list[str], message: str
) -> None:
    load(connection, FIRST, SECOND)
    run_script(connection)
    before = snapshot(connection)
    drop_temporary_tables(connection)

    load(connection, *rows)
    with pytest.raises(AssertionError, match=message):
        run_script(connection)

    assert snapshot(connection) == before
