"""Fetch daily prices and NAVs for every traded instrument, plus the Nifty 50, and store them.

INCREMENTAL: each run only asks for days after the newest stored price.
IDEMPOTENT: rows are upserted on the (instrument, date) primary key, so running twice
changes nothing.
"""
import logging
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf
from sqlalchemy import text
from yfinance.exceptions import YFPricesMissingError

from pipeline.http_client import TIMEOUT_SECONDS, call_with_retries, polite_pause, session
from pipeline.instruments import load_amfi_schemes

log = logging.getLogger(__name__)

MFAPI_URL = "https://api.mfapi.in/mf/{scheme_code}"
NIFTY_50 = "^NSEI"
IST = timezone(timedelta(hours=5, minutes=30))
# NSE closes at 15:30 IST. Before 16:00, yfinance's "today" row is a live price, not the close.
CLOSE_IS_FINAL_HOUR_IST = 16
# Start a week before the first trade, so a trade made right after a holiday still has a price.
LOOKBACK_DAYS = 7

# Make yfinance raise errors instead of only printing them, so we can retry or report them.
yf.config.debug.hide_exceptions = False

UPSERT_PRICE_SQL = text("""
    INSERT INTO prices (instrument_id, price_date, close_price)
    VALUES (:key, :price_date, :close) AS new
    ON DUPLICATE KEY UPDATE close_price = new.close_price
""")
UPSERT_BENCHMARK_SQL = text("""
    INSERT INTO benchmark_prices (benchmark, price_date, close_value)
    VALUES (:key, :price_date, :close) AS new
    ON DUPLICATE KEY UPDATE close_value = new.close_value
""")
INSTRUMENTS_TO_UPDATE_SQL = text("""
    SELECT i.instrument_id, i.type, i.symbol, i.name,
           MIN(t.txn_date) AS first_txn_date,
           (SELECT MIN(p.price_date) FROM prices AS p WHERE p.instrument_id = i.instrument_id) AS oldest_price,
           (SELECT MAX(p.price_date) FROM prices AS p WHERE p.instrument_id = i.instrument_id) AS newest_price
    FROM instruments AS i
    JOIN transactions AS t ON t.instrument_id = i.instrument_id
    GROUP BY i.instrument_id, i.type, i.symbol, i.name
    ORDER BY i.instrument_id
""")
BENCHMARK_RANGE_SQL = text("""
    SELECT (SELECT MIN(txn_date) FROM transactions) AS first_txn_date,
           MIN(price_date) AS oldest_price,
           MAX(price_date) AS newest_price
    FROM benchmark_prices
    WHERE benchmark = :benchmark
""")


# ---------- Small pure functions (easy to test, no network or database) ----------

def choose_fetch_start(first_needed, oldest_stored, newest_stored):
    """Decide the first date to download.

    - Nothing stored yet, or the stored history starts too late (an older trade was
      added since): start from first_needed.
    - Otherwise: start the day after the newest stored price (the incremental case).
    """
    if oldest_stored is None or oldest_stored > first_needed:
        return first_needed
    return newest_stored + timedelta(days=1)


def clean_prices(prices, label):
    """Drop rows we must not store, and describe each problem found.

    prices: DataFrame with columns price_date and close.
    Returns (clean_prices, list_of_issue_strings).
    """
    issues = []
    bad = prices["close"].isna() | (prices["close"] <= 0)
    for row in prices[bad].itertuples():
        issues.append(f"{label}: missing, zero or negative price {row.close} on {row.price_date}, skipped")
    prices = prices[~bad]

    duplicated = prices["price_date"].duplicated(keep="last")
    for day in prices.loc[duplicated, "price_date"]:
        issues.append(f"{label}: date {day} appeared twice in the source, kept the last one")
    prices = prices[~duplicated]
    return prices.sort_values("price_date"), issues


def drop_unfinished_day(prices, now_ist):
    """Remove today's row if the market hasn't closed yet (its 'close' would be a live price)."""
    if now_ist.hour >= CLOSE_IS_FINAL_HOUR_IST:
        return prices
    return prices[prices["price_date"] < now_ist.date()]


# ---------- Fetching from the sources ----------

def fetch_mf_navs(scheme_code, start):
    """Daily NAVs for one scheme, from `start` onwards.

    History comes from api.mfapi.in (it always returns everything, so we filter here).
    mfapi can be a day behind AMFI, so AMFI's latest NAV is added when it is newer.
    """
    response = session.get(MFAPI_URL.format(scheme_code=scheme_code), timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    data = response.json().get("data") or []
    navs = pd.DataFrame(data, columns=["date", "nav"])
    navs["price_date"] = pd.to_datetime(navs["date"], format="%d-%m-%Y").dt.date
    navs["close"] = pd.to_numeric(navs["nav"], errors="coerce")
    navs = navs[["price_date", "close"]]

    latest = latest_amfi_nav(scheme_code)
    if latest is not None and (navs.empty or latest["price_date"] > navs["price_date"].max()):
        navs = pd.concat([navs, pd.DataFrame([latest])], ignore_index=True)
    return navs[navs["price_date"] >= start]


def latest_amfi_nav(scheme_code):
    """AMFI's latest NAV for a scheme as {'price_date', 'close'}, or None if AMFI has none."""
    schemes = load_amfi_schemes()
    found = schemes[(schemes["scheme_code"] == str(scheme_code)) & schemes["nav"].notna()]
    if found.empty:
        return None
    return {"price_date": found.iloc[0]["nav_date"].date(), "close": float(found.iloc[0]["nav"])}


def fetch_yahoo_closes(ticker, start):
    """Daily closing prices for one Yahoo Finance ticker, from `start` onwards.

    Uses the unadjusted close so stored prices match the prices you actually paid.
    A date range with no trading days (e.g. only a weekend) returns an empty table.
    """
    def download():
        return yf.Ticker(ticker).history(start=start, auto_adjust=False)

    try:
        history = call_with_retries(download, f"yfinance {ticker}", give_up_on=YFPricesMissingError)
    except YFPricesMissingError:
        return pd.DataFrame(columns=["price_date", "close"])
    closes = pd.DataFrame({"price_date": history.index.date, "close": history["Close"].to_numpy()})
    return drop_unfinished_day(closes, datetime.now(IST))


# ---------- Saving ----------

def upsert(engine, sql, key, prices):
    """Insert new rows and overwrite changed ones, all in one database transaction."""
    rows = [{"key": key, "price_date": row.price_date, "close": round(float(row.close), 4)}
            for row in prices.itertuples()]
    if rows:
        with engine.begin() as conn:
            conn.execute(sql, rows)
    return len(rows)


# ---------- Orchestration ----------

def update_series(engine, label, fetch, sql, key, first_needed, oldest, newest, today):
    """Fetch, clean and store one price series. Returns a summary dict for the report."""
    start = choose_fetch_start(first_needed, oldest, newest)
    summary = {"series": label, "fetched_from": start, "rows_saved": 0, "issues": [], "status": "ok"}
    if start > today:
        summary["status"] = "up to date"
        return summary
    prices, issues = clean_prices(fetch(start), label)
    summary["issues"] = issues
    summary["rows_saved"] = upsert(engine, sql, key, prices)
    log.info("%s: saved %d rows from %s", label, summary["rows_saved"], start)
    for issue in issues:
        log.warning(issue)
    return summary


def update_all_prices(engine):
    """Update every instrument that has transactions, then the Nifty 50.

    One failing instrument is logged and reported; the others still update.
    """
    today = datetime.now(IST).date()
    lookback = timedelta(days=LOOKBACK_DAYS)
    with engine.connect() as conn:
        instruments = conn.execute(INSTRUMENTS_TO_UPDATE_SQL).mappings().all()
        bench = conn.execute(BENCHMARK_RANGE_SQL, {"benchmark": NIFTY_50}).mappings().one()

    summaries = []
    for inst in instruments:
        label = f"{inst['symbol']} ({inst['name']})"
        if inst["type"] == "MF":
            fetch = lambda start, code=inst["symbol"]: fetch_mf_navs(code, start)
        else:
            fetch = lambda start, ticker=inst["symbol"]: fetch_yahoo_closes(ticker, start)
        try:
            summaries.append(update_series(
                engine, label, fetch, UPSERT_PRICE_SQL, inst["instrument_id"],
                inst["first_txn_date"] - lookback, inst["oldest_price"], inst["newest_price"], today))
        except Exception as error:
            log.exception("%s: update failed", label)
            summaries.append({"series": label, "status": "FAILED", "error": str(error),
                              "rows_saved": 0, "issues": []})
        polite_pause()

    if bench["first_txn_date"] is None:
        log.info("No transactions yet, so no Nifty 50 history is needed.")
        return summaries
    try:
        summaries.append(update_series(
            engine, f"{NIFTY_50} (Nifty 50)", lambda start: fetch_yahoo_closes(NIFTY_50, start),
            UPSERT_BENCHMARK_SQL, NIFTY_50,
            bench["first_txn_date"] - lookback, bench["oldest_price"], bench["newest_price"], today))
    except Exception as error:
        log.exception("Nifty 50 update failed")
        summaries.append({"series": NIFTY_50, "status": "FAILED", "error": str(error),
                          "rows_saved": 0, "issues": []})
    return summaries
