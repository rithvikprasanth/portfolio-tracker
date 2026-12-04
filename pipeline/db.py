"""Database connection helper. Every module gets its engine from get_engine().

Run  python -m pipeline.db  to check that the .env settings can log in to MySQL.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text

load_dotenv()

QUERY_DIR = Path(__file__).resolve().parent.parent / "sql" / "queries"


def read_query(name):
    """Return the SQL of sql/queries/<name>.sql, ready for text() or pandas.read_sql."""
    return text((QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8"))


def get_engine(database=None):
    """Build a SQLAlchemy engine for MySQL from the DB_* values in .env.

    database: optional database name. Tests pass the test database here;
    everything else uses DB_NAME from .env.
    """
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise RuntimeError("DB_PASSWORD is empty. Copy .env.example to .env and fill it in.")
    # URL.create escapes special characters in the password (e.g. @ or #) for us.
    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER", "portfolio_app"),
        password=password,
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=database or os.getenv("DB_NAME", "portfolio_tracker"),
        query={"charset": "utf8mb4"},
    )
    # pool_pre_ping re-opens connections that MySQL closed after being idle.
    return create_engine(url, pool_pre_ping=True)


if __name__ == "__main__":
    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT VERSION(), DATABASE(), CURRENT_USER()")).one()
    print(f"Connected. MySQL {row[0]} | database: {row[1]} | user: {row[2]}")
