"""Find funds and stocks at their source, and add them to the instruments table.

- Mutual funds come from AMFI's NAVAll.txt (every scheme with its AMC and SEBI category).
- Stocks come from Yahoo Finance search, keeping only NSE listings.
Nothing is ever typed in by hand: an instrument can only be added if its source knows it.
"""
import logging
from datetime import date
from pathlib import Path

import pandas as pd
import yfinance as yf
from sqlalchemy import text

from pipeline.http_client import TIMEOUT_SECONDS, session

log = logging.getLogger(__name__)

AMFI_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
AMFI_HEADER = ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
               "Scheme Name;Plan;Option;Net Asset Value;Date")
AMFI_COLUMNS = ["scheme_code", "isin_growth", "isin_reinvest", "scheme_name",
                "plan", "option", "nav", "nav_date"]
CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "cache" / "NAVAll.txt"


def download_amfi_text():
    """Return the text of NAVAll.txt, reusing today's saved copy if there is one."""
    if CACHE_FILE.exists() and date.fromtimestamp(CACHE_FILE.stat().st_mtime) == date.today():
        return CACHE_FILE.read_text(encoding="utf-8")
    log.info("Downloading AMFI scheme list")
    response = session.get(AMFI_URL, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    # AMFI doesn't declare a charset, so requests would guess Latin-1 and garble names like ’.
    text_ = response.content.decode("utf-8")
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(text_, encoding="utf-8")
    return text_


def parse_amfi(amfi_text):
    """Turn NAVAll.txt into a table with one row per scheme, including its AMC and category.

    The file is a list of data rows (8 fields split by ';') grouped under heading lines:
      'Open Ended Schemes(Equity Scheme - Large Cap Fund)'  -> starts a new category
      'Axis Mutual Fund'                                    -> starts a new AMC
    Each data row gets the most recent heading of each kind.
    """
    lines = amfi_text.splitlines()
    if lines[0].strip() != AMFI_HEADER:
        raise ValueError(f"AMFI file format has changed. Header is now: {lines[0]!r}")

    category = amc = None
    rows = []
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        if ";" not in line:
            if "Scheme(" in line or "Schemes(" in line:
                category = line[line.index("(") + 1:-1]
            else:
                amc = line
            continue
        fields = line.split(";")
        if len(fields) != len(AMFI_COLUMNS):
            raise ValueError(f"AMFI row has {len(fields)} fields, expected 8: {line!r}")
        rows.append(fields + [amc, category])

    schemes = pd.DataFrame(rows, columns=AMFI_COLUMNS + ["amc", "category"])
    schemes["name"] = schemes["scheme_name"] + " - " + schemes["plan"] + " - " + schemes["option"]
    schemes["nav"] = pd.to_numeric(schemes["nav"], errors="coerce")  # some rows say "N.A."
    schemes["nav_date"] = pd.to_datetime(schemes["nav_date"], format="%d-%b-%Y", errors="coerce")
    return schemes


def load_amfi_schemes():
    """Download (or reuse today's copy of) the AMFI list and parse it."""
    return parse_amfi(download_amfi_text())


def search_funds(query, limit=20):
    """Mutual funds whose name, plan and option contain every word of the query.

    Example: search_funds("parag parikh flexi direct growth")
    """
    schemes = load_amfi_schemes()
    words = query.lower().split()
    names = schemes["name"].str.lower()
    matches = schemes[names.apply(lambda name: all(word in name for word in words))]
    return matches[["scheme_code", "name", "amc", "category", "nav", "nav_date"]].head(limit)


def search_stocks(query, limit=10):
    """NSE-listed stocks matching the query, from Yahoo Finance search.

    Returns the exact yfinance ticker (e.g. RELIANCE.NS), the company name and its sector.
    """
    quotes = yf.Search(query, max_results=20).quotes
    nse = [q for q in quotes if q.get("exchange") == "NSI" and q.get("quoteType") == "EQUITY"]
    rows = [{"symbol": q["symbol"],
             "name": q.get("longname") or q.get("shortname"),
             "sector": q.get("sector")} for q in nse]
    return pd.DataFrame(rows, columns=["symbol", "name", "sector"]).head(limit)


def lookup_instrument(instrument_type, symbol):
    """Fetch name, category and AMC for a symbol from its source. Raises if the source doesn't know it."""
    if instrument_type == "MF":
        schemes = load_amfi_schemes()
        found = schemes[schemes["scheme_code"] == str(symbol)]
        if found.empty:
            raise ValueError(f"Scheme code {symbol} is not in AMFI's current scheme list.")
        scheme = found.iloc[0]
        return {"type": "MF", "symbol": str(symbol), "name": scheme["name"],
                "category": scheme["category"], "amc": scheme["amc"]}
    if instrument_type == "STOCK":
        found = search_stocks(symbol)
        found = found[found["symbol"] == symbol]
        if found.empty:
            raise ValueError(f"{symbol} was not found as an NSE stock on Yahoo Finance.")
        stock = found.iloc[0]
        return {"type": "STOCK", "symbol": symbol, "name": stock["name"],
                "category": stock["sector"], "amc": None}
    raise ValueError(f"Unknown instrument type {instrument_type!r}; use 'MF' or 'STOCK'.")


def add_instrument(engine, instrument_type, symbol):
    """Look the instrument up at its source, save it (or refresh its details), return its id."""
    details = lookup_instrument(instrument_type, symbol)
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO instruments (type, symbol, name, category, amc)
            VALUES (:type, :symbol, :name, :category, :amc) AS new
            ON DUPLICATE KEY UPDATE name = new.name, category = new.category, amc = new.amc
        """), details)
        instrument_id = conn.execute(
            text("SELECT instrument_id FROM instruments WHERE type = :type AND symbol = :symbol"),
            details).scalar_one()
    log.info("Instrument %s saved: %s", instrument_id, details["name"])
    return instrument_id
