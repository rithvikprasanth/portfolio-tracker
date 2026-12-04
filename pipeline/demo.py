"""DEMO data: a made-up portfolio so the dashboard and notebook have something to show.

The TRADES are invented (nobody really made them). The PRICES are real: each trade uses the actual
NAV (mfapi.in) or NSE closing price (Yahoo Finance) on its date, and the fund codes and tickers
were checked against AMFI and Yahoo on 2026-12-04. Every row is labelled DEMO in its notes.

    python -m pipeline.demo              load data/sample/demo_transactions.csv, then fetch prices
    python -m pipeline.demo --make-csv   rebuild the CSV from the plan below (needs internet)
"""
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from app import crud
from pipeline.db import get_engine
from pipeline.prices import fetch_mf_navs, fetch_yahoo_closes
from pipeline.update import run_update, setup_logging

CSV_FILE = Path(__file__).resolve().parent.parent / "data" / "sample" / "demo_transactions.csv"
PORTFOLIO_NAME = "DEMO portfolio (made-up trades)"
NOTE = "DEMO: made-up trade at the real price on this date"

# Monthly SIPs of Rs 5,000 on the 5th, Jan 2024 to Nov 2026.
SIPS = [("122639", 5000),   # Parag Parikh Flexi Cap Fund - Direct Plan - Growth
        ("120716", 5000)]   # UTI Nifty 50 Index Fund - Direct Plan - Growth
SIP_MONTHS = pd.date_range("2024-01-01", "2026-11-01", freq="MS") + pd.Timedelta(days=4)

# (date, type, instrument_type, symbol, units for stocks / rupees for funds)
LUMP_SUMS = [
    ("2024-01-15", "BUY", "STOCK", "INFY.NS", 20),
    ("2024-02-12", "BUY", "MF", "118987", 50000),  # HDFC Corporate Bond Fund - Direct Plan - Growth
    ("2024-03-11", "BUY", "STOCK", "HDFCBANK.NS", 15),
    ("2024-05-06", "BUY", "STOCK", "ITC.NS", 100),
    ("2024-06-03", "BUY", "MF", "119788", 25000),  # SBI Gold Fund - Direct Plan - Growth
    ("2024-08-12", "BUY", "STOCK", "TCS.NS", 10),
    ("2025-03-03", "BUY", "MF", "119788", 15000),
    ("2025-06-16", "SELL", "STOCK", "INFY.NS", 8),
    ("2025-10-13", "SELL", "STOCK", "ITC.NS", 40),
]


def price_on_or_after(prices, day):
    """The first real price on or after `day`: like a real order placed on a holiday."""
    later = prices[prices["price_date"] >= day].sort_values("price_date")
    if later.empty:
        raise ValueError(f"No price on or after {day}.")
    return later.iloc[0]["price_date"], float(later.iloc[0]["close"])


def make_csv():
    plan = [(d.date(), "SIP", "MF", code, rupees) for code, rupees in SIPS for d in SIP_MONTHS]
    plan += [(date.fromisoformat(d), t, kind, symbol, size) for d, t, kind, symbol, size in LUMP_SUMS]
    start = min(p[0] for p in plan)
    history = {}
    rows = []
    for day, txn_type, kind, symbol, size in plan:
        if symbol not in history:
            history[symbol] = fetch_mf_navs(symbol, start) if kind == "MF" else fetch_yahoo_closes(symbol, start)
        txn_date, price = price_on_or_after(history[symbol], day)
        if kind == "MF":  # funds are bought in rupees; units to 3 decimals, as AMCs allot them
            units, amount = round(size / price, 3), size
        else:  # shares are bought in whole units; amount blank = units x price (no brokerage)
            units, amount = size, None
        rows.append([txn_date, txn_type, kind, symbol, units, round(price, 4), amount, NOTE])
    csv = pd.DataFrame(rows, columns=crud.CSV_COLUMNS).sort_values(["txn_date", "symbol"])
    csv.to_csv(CSV_FILE, index=False)
    print(f"Wrote {len(csv)} DEMO transactions to {CSV_FILE}")


def load():
    engine = get_engine()
    with engine.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM portfolios WHERE name = :n"), {"n": PORTFOLIO_NAME}).first()
    if exists:
        sys.exit(f"'{PORTFOLIO_NAME}' already exists. Delete it first if you want to reload it.")
    portfolio_id = crud.create_portfolio(engine, PORTFOLIO_NAME)
    try:
        count = crud.import_csv(engine, portfolio_id, crud.read_csv(CSV_FILE))
    except Exception:
        with engine.begin() as conn:  # don't leave an empty demo portfolio behind
            conn.execute(text("DELETE FROM portfolios WHERE portfolio_id = :p"), {"p": portfolio_id})
        raise
    print(f"Loaded {count} DEMO transactions into '{PORTFOLIO_NAME}'. Fetching prices...")
    run_update(engine)
    print("Done. Open the dashboard: streamlit run streamlit_app.py")


if __name__ == "__main__":
    setup_logging()
    make_csv() if "--make-csv" in sys.argv else load()
