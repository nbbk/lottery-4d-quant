from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base
from app.models import entities  # noqa: F401


def test_all_tables_compile_for_postgresql() -> None:
    dialect = postgresql.dialect()
    table_names = {table.name for table in Base.metadata.sorted_tables}
    assert table_names == {
        "draws",
        "source_snapshots",
        "collector_runs",
        "model_runs",
        "ranking_entries",
        "backtest_jobs",
        "backtest_results",
        "source_health",
        "app_preferences",
    }

    statements: list[str] = []
    for table in Base.metadata.sorted_tables:
        statements.append(str(CreateTable(table).compile(dialect=dialect)))
        statements.extend(
            str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes
        )

    ddl = "\n".join(statements)
    assert "JSONB" in ddl
    assert "UUID" in ddl
    assert "INTEGER[]" in ddl
    assert "FOR UPDATE" not in ddl


def test_initial_migration_does_not_import_live_metadata() -> None:
    migration = (
        __import__("pathlib")
        .Path(__file__)
        .parents[1]
        .joinpath("alembic/versions/20260903_0001_initial.py")
        .read_text(encoding="utf-8")
    )
    assert "Base.metadata.create_all" not in migration
    assert "op.create_table" in migration
