"""Pipeline tests. No network: sources are replaced by small made-up TEST data."""
from datetime import date, datetime

import pandas as pd
import pytest
from sqlalchemy import text

from pipeline.db import read_query
from pipeline.instruments import AMFI_HEADER, parse_amfi
from pipeline.prices import (IST, UPSERT_PRICE_SQL, choose_fetch_start, clean_prices,
                             drop_unfinished_day, update_series, upsert)

# A tiny file in AMFI's real layout (headings + 8-field rows), with made-up schemes.
SAMPLE_AMFI = f"""{AMFI_HEADER}

Open Ended Schemes(Equity Scheme - Large Cap Fund)

Test AMC One Mutual Fund

900001;INF000000001;-;Test Large Cap Fund;Direct Plan;Growth Option;101.2345;03-Dec-2026
900002;INF000000002;-;Test Large Cap Fund;Regular Plan;IDCW Option;N.A.;03-Dec-2026

Open Ended Schemes(Other Scheme - Index Funds)

Test AMC Two Mutual Fund

900003;INF000000003;-;Test Index Fund;Direct Plan;Growth;10.5000;02-Dec-2026
"""


def test_parse_amfi_attaches_amc_and_category():
    schemes = parse_amfi(SAMPLE_AMFI).set_index("scheme_code")
    assert len(schemes) == 3
    assert schemes.loc["900001", "amc"] == "Test AMC One Mutual Fund"
    assert schemes.loc["900001", "category"] == "Equity Scheme - Large Cap Fund"
    assert schemes.loc["900001", "name"] == "Test Large Cap Fund - Direct Plan - Growth Option"
    assert schemes.loc["900003", "amc"] == "Test AMC Two Mutual Fund"
    assert schemes.loc["900003", "category"] == "Other Scheme - Index Funds"
    assert pd.isna(schemes.loc["900002", "nav"])  # "N.A." becomes empty, not a crash


def test_parse_amfi_fails_loudly_on_format_change():
    with pytest.raises(ValueError, match="format has changed"):
        parse_amfi("Scheme Code;Scheme Name;NAV;Date\n1;X;10;03-Dec-2026")


def test_choose_fetch_start():
    first_needed = date(2026, 1, 1)
    # Nothing stored yet -> fetch everything needed.
    assert choose_fetch_start(first_needed, None, None) == first_needed
    # Stored 1 Jan..10 Mar -> only fetch from 11 Mar.
    assert choose_fetch_start(first_needed, date(2026, 1, 1), date(2026, 3, 10)) == date(2026, 3, 11)
    # An older trade was added, history starts too late -> backfill from first_needed.
    assert choose_fetch_start(first_needed, date(2026, 2, 1), date(2026, 3, 10)) == first_needed


def test_clean_prices_drops_bad_and_duplicate_rows():
    raw = pd.DataFrame({
        "price_date": [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 4), date(2026, 1, 4)],
        "close": [10.0, 0.0, None, 11.0, 12.0],
    })
    clean, issues = clean_prices(raw, "TEST")
    assert list(clean["close"]) == [10.0, 12.0]  # zero and empty dropped; duplicate keeps last
    assert len(issues) == 3


def test_drop_unfinished_day():
    prices = pd.DataFrame({"price_date": [date(2026, 12, 3), date(2026, 12, 4)], "close": [1.0, 2.0]})
    during_market = datetime(2026, 12, 4, 14, 0, tzinfo=IST)
    after_close = datetime(2026, 12, 4, 17, 0, tzinfo=IST)
    assert len(drop_unfinished_day(prices, during_market)) == 1
    assert len(drop_unfinished_day(prices, after_close)) == 2


def test_fetch_mf_navs_adds_newer_amfi_nav(monkeypatch):
    import pipeline.prices as prices

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"date": "02-12-2026", "nav": "100.0"}, {"date": "01-12-2026", "nav": "99.0"}]}

    monkeypatch.setattr(prices.session, "get", lambda *args, **kwargs: FakeResponse())
    monkeypatch.setattr(prices, "load_amfi_schemes", lambda: parse_amfi(SAMPLE_AMFI))
    navs = prices.fetch_mf_navs("900001", start=date(2026, 12, 2))
    # mfapi stops at 2 Dec, AMFI has 3 Dec -> both kept, 1 Dec filtered out by start.
    assert navs["price_date"].tolist() == [date(2026, 12, 2), date(2026, 12, 3)]
    assert navs["close"].tolist() == [100.0, 101.2345]


def test_call_with_retries(monkeypatch):
    import pipeline.http_client as http_client
    monkeypatch.setattr(http_client.time, "sleep", lambda seconds: None)
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionError("network blip")
        return "ok"

    assert http_client.call_with_retries(flaky, "flaky") == "ok" and len(attempts) == 3

    def always_fails():
        raise ConnectionError("down")

    with pytest.raises(ConnectionError):
        http_client.call_with_retries(always_fails, "down")


# ---------- Database tests (use the test database) ----------

def add_test_instrument(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO portfolios (portfolio_id, name) VALUES (1, 'Test')"))
        conn.execute(text("INSERT INTO instruments (instrument_id, type, symbol, name) VALUES (1, 'MF', 'TEST', 'Test Fund')"))
        conn.execute(text("""INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount)
                             VALUES (1, 1, '2026-01-05', 'SIP', 10, 100, 1000)"""))


def count_prices(db):
    with db.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM prices")).scalar()


def test_upsert_twice_creates_no_duplicates(db):
    add_test_instrument(db)
    prices = pd.DataFrame({"price_date": [date(2026, 1, 5), date(2026, 1, 6)], "close": [100.0, 101.0]})
    upsert(db, UPSERT_PRICE_SQL, 1, prices)
    upsert(db, UPSERT_PRICE_SQL, 1, prices)
    assert count_prices(db) == 2

    corrected = pd.DataFrame({"price_date": [date(2026, 1, 6)], "close": [101.5]})
    upsert(db, UPSERT_PRICE_SQL, 1, corrected)
    with db.connect() as conn:
        value = conn.execute(text("SELECT close_price FROM prices WHERE price_date = '2026-01-06'")).scalar()
    assert count_prices(db) == 2 and float(value) == 101.5


def test_update_series_only_asks_for_new_days(db):
    add_test_instrument(db)
    asked_from = []

    def fake_fetch(start):
        asked_from.append(start)
        return pd.DataFrame({"price_date": [date(2026, 1, 7)], "close": [102.0]})

    update_series(db, "TEST", fake_fetch, UPSERT_PRICE_SQL, 1,
                  first_needed=date(2026, 1, 1), oldest=date(2026, 1, 1), newest=date(2026, 1, 6),
                  today=date(2026, 1, 8))
    assert asked_from == [date(2026, 1, 7)]

    summary = update_series(db, "TEST", fake_fetch, UPSERT_PRICE_SQL, 1,
                            first_needed=date(2026, 1, 1), oldest=date(2026, 1, 1), newest=date(2026, 1, 8),
                            today=date(2026, 1, 8))
    assert summary["status"] == "up to date" and len(asked_from) == 1  # no call at all


def test_dq_queries_find_planted_problems(db):
    add_test_instrument(db)
    with db.begin() as conn:
        # Trading days 5, 6, 7, 8 Jan. The fund has no price on the 7th, and jumps 50% on the 8th.
        conn.execute(text("""INSERT INTO benchmark_prices VALUES
            ('^NSEI', '2026-01-05', 100), ('^NSEI', '2026-01-06', 100),
            ('^NSEI', '2026-01-07', 100), ('^NSEI', '2026-01-08', 100)"""))
        conn.execute(text("""INSERT INTO prices VALUES
            (1, '2026-01-05', 100), (1, '2026-01-06', 100), (1, '2026-01-08', 150)"""))
        missing = pd.read_sql(read_query("dq_missing_dates"), conn)
        jumps = pd.read_sql(read_query("dq_price_jumps"), conn)
        stale = pd.read_sql(read_query("dq_stale_prices"), conn)

    assert missing["missing_days"].tolist() == [1]
    assert str(missing["first_missing"].iloc[0]) == "2026-01-07"
    assert jumps["change_pct"].tolist() == [50.0]
    assert stale.empty
