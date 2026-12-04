"""Checks that the schema's constraints and views behave as designed.

Uses made-up TEST instruments (not real tickers or scheme codes).
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def add_sample_data(conn):
    """One portfolio, one test fund held, one test stock bought and fully sold."""
    conn.execute(text("INSERT INTO portfolios (portfolio_id, name) VALUES (1, 'Test portfolio')"))
    conn.execute(text("""
        INSERT INTO instruments (instrument_id, type, symbol, name) VALUES
            (1, 'MF',    'TEST-MF', 'Test Fund'),
            (2, 'STOCK', 'TEST.NS', 'Test Stock')
    """))
    conn.execute(text("""
        INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount) VALUES
            (1, 1, '2026-01-05', 'SIP',  10, 100, 1000),
            (1, 1, '2026-02-05', 'SIP',  10, 110, 1100),
            (1, 1, '2026-03-05', 'SELL',  5, 120,  600),
            (1, 2, '2026-01-10', 'BUY',   4, 500, 2000),
            (1, 2, '2026-02-10', 'SELL',  4, 550, 2200)
    """))
    conn.execute(text("""
        INSERT INTO prices (instrument_id, price_date, close_price) VALUES
            (1, '2026-03-30', 118),
            (1, '2026-03-31', 120),
            (2, '2026-03-31', 560)
    """))


def test_views_compute_holdings_and_value(db):
    with db.begin() as conn:
        add_sample_data(conn)
        holdings = conn.execute(text("SELECT portfolio_id, instrument_id, net_units FROM v_holdings")).all()
        latest = conn.execute(text("SELECT price_date, close_price FROM v_latest_price WHERE instrument_id = 1")).one()
        value = conn.execute(text("SELECT * FROM v_portfolio_value")).mappings().one()

    # Fund: 10 + 10 - 5 = 15 units. The stock was fully sold, so it is not a holding.
    assert [(h.portfolio_id, h.instrument_id, float(h.net_units)) for h in holdings] == [(1, 1, 15.0)]
    assert str(latest.price_date) == "2026-03-31" and float(latest.close_price) == 120.0
    # 15 units x latest NAV 120 = 1800
    assert float(value["current_value"]) == 1800.0
    assert value["holdings_count"] == 1
    assert value["holdings_without_price"] == 0


def test_holding_without_price_is_flagged(db):
    with db.begin() as conn:
        add_sample_data(conn)
        conn.execute(text("DELETE FROM prices WHERE instrument_id = 1"))
        value = conn.execute(text("SELECT * FROM v_portfolio_value")).mappings().one()
    assert value["holdings_without_price"] == 1


@pytest.mark.parametrize("column, bad_sql, constraint", [
    ("units",  "0",  "chk_txn_units"),
    ("price",  "-1", "chk_txn_price"),
    ("amount", "0",  "chk_txn_amount"),
])
def test_check_constraints_reject_bad_transactions(db, column, bad_sql, constraint):
    values = {"units": "1", "price": "1", "amount": "1"}
    values[column] = bad_sql
    with db.begin() as conn:
        add_sample_data(conn)
        with pytest.raises(DBAPIError, match=constraint):
            conn.execute(text(
                "INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount) "
                f"VALUES (1, 1, '2026-04-01', 'BUY', {values['units']}, {values['price']}, {values['amount']})"
            ))


def test_duplicate_price_for_same_day_is_rejected(db):
    with db.begin() as conn:
        add_sample_data(conn)
        with pytest.raises(DBAPIError, match="Duplicate entry"):
            conn.execute(text("INSERT INTO prices VALUES (1, '2026-03-31', 121)"))


def test_cannot_delete_portfolio_that_has_transactions(db):
    with db.begin() as conn:
        add_sample_data(conn)
        with pytest.raises(DBAPIError, match="foreign key constraint fails"):
            conn.execute(text("DELETE FROM portfolios WHERE portfolio_id = 1"))


def test_stock_cannot_have_an_amc(db):
    with db.begin() as conn:
        with pytest.raises(DBAPIError, match="chk_instruments_amc_only_for_mf"):
            conn.execute(text("INSERT INTO instruments (type, symbol, name, amc) VALUES ('STOCK', 'X.NS', 'X', 'Some AMC')"))
