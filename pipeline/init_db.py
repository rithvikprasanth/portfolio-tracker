"""Create (or recreate) all tables and views from sql/schema.sql and sql/views.sql.

Run:  python -m pipeline.init_db           refuses if any transactions already exist
      python -m pipeline.init_db --reset   deletes everything and starts again
"""
import sys
from pathlib import Path

from sqlalchemy import inspect, text

from pipeline.db import get_engine

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SQL_FILES = ["schema.sql", "views.sql"]


def read_statements(path):
    """Split a .sql file into single statements: drop comment lines, then split on ';'."""
    # shortcut: a plain ';' split breaks on semicolons inside strings, comments or triggers.
    # Switch to the mysql command-line client if we ever need those.
    lines = path.read_text(encoding="utf-8").splitlines()
    code = "\n".join(line for line in lines if not line.strip().startswith("--"))
    return [statement.strip() for statement in code.split(";") if statement.strip()]


def count_transactions(engine):
    """How many transactions would be lost by a rebuild (0 if the table doesn't exist yet)."""
    if not inspect(engine).has_table("transactions"):
        return 0
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()


def init_db(engine):
    """Run schema.sql then views.sql against the given database."""
    with engine.begin() as conn:
        for file_name in SQL_FILES:
            for statement in read_statements(SQL_DIR / file_name):
                # exec_driver_sql sends the SQL as-is (no ':name' parameter parsing).
                conn.exec_driver_sql(statement)


if __name__ == "__main__":
    engine = get_engine()
    existing = count_transactions(engine)
    if existing and "--reset" not in sys.argv:
        sys.exit(f"Stopped: rebuilding would delete {existing} transactions. "
                 "Run again with --reset if you really want that.")
    init_db(engine)
    inspector = inspect(engine)
    print("Tables:", ", ".join(inspector.get_table_names()))
    print("Views :", ", ".join(inspector.get_view_names()))
