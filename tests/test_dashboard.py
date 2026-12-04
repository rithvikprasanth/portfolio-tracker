"""Dashboard tests: the write layer (app/crud.py) and a smoke test that every page loads.
All instruments and trades are made-up TEST data."""
import io
import os

import pandas as pd
import pytest
import streamlit as st
from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from app import crud


def count_txns(db):
    with db.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar_one()


@pytest.fixture
def setup(db):
    """A portfolio with one TEST stock (id 1) holding 10 units."""
    with db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, type, symbol, name) "
                          "VALUES (1, 'STOCK', 'TEST.NS', 'Test Stock')"))
    pid = crud.create_portfolio(db, "Test portfolio")
    buy_id = crud.add_transaction(db, pid, 1, txn_date="2026-01-05", txn_type="BUY", units=10, price=50,
                                  amount=None, notes="")
    return db, pid, buy_id


def test_blank_amount_is_units_times_price(setup):
    db, _, buy_id = setup
    with db.connect() as conn:
        amount, notes = conn.execute(text("SELECT amount, notes FROM transactions WHERE txn_id = :t"),
                                     {"t": buy_id}).one()
    assert float(amount) == 500 and notes is None


def test_oversell_is_rolled_back(setup):
    db, pid, _ = setup
    with pytest.raises(ValueError, match="more units than were held"):
        crud.add_transaction(db, pid, 1, txn_date="2026-02-01", txn_type="SELL", units=15, price=60, amount=900)
    assert count_txns(db) == 1


def test_deleting_a_buy_that_a_sell_needs_is_refused(setup):
    db, pid, buy_id = setup
    crud.add_transaction(db, pid, 1, txn_date="2026-02-01", txn_type="SELL", units=5, price=60, amount=300)
    with pytest.raises(ValueError, match="more units than were held"):
        crud.delete_transaction(db, buy_id)
    assert count_txns(db) == 2


def test_update_transaction(setup):
    db, _, buy_id = setup
    crud.update_transaction(db, buy_id, txn_date="2026-01-06", txn_type="BUY", units=20, price=50,
                            amount=1005.5, notes="with brokerage")
    with db.connect() as conn:
        units, amount = conn.execute(text("SELECT units, amount FROM transactions WHERE txn_id = :t"),
                                     {"t": buy_id}).one()
    assert (float(units), float(amount)) == (20, 1005.5)


@pytest.mark.parametrize("bad, message", [
    ({"txn_type": "GIFT"}, "BUY, SELL or SIP"),
    ({"units": 0}, "more than 0"),
    ({"txn_date": "05/01/2026"}, "YYYY-MM-DD"),
    ({"txn_date": "2999-01-01"}, "future"),
])
def test_bad_transactions_are_rejected(bad, message):
    txn = {"txn_date": "2026-01-05", "txn_type": "BUY", "units": 1, "price": 1} | bad
    with pytest.raises(ValueError, match=message):
        crud.clean_txn(txn)


def fake_lookup(engine, instrument_type, symbol):
    """Stands in for add_instrument so tests don't call AMFI / Yahoo. Only TEST.NS exists."""
    if symbol != "TEST.NS":
        raise ValueError(f"{symbol} was not found")
    return 1


def test_csv_import_all_rows(setup):
    db, pid, _ = setup
    csv = io.StringIO("txn_date,txn_type,instrument_type,symbol,units,price\n"
                      "2026-02-01,SELL,STOCK,TEST.NS,4,60\n"
                      "2026-03-01,BUY,STOCK,TEST.NS,1,70\n")
    assert crud.import_csv(db, pid, crud.read_csv(csv), lookup=fake_lookup) == 2
    assert count_txns(db) == 3


@pytest.mark.parametrize("second_row, message", [
    ("2026-03-01,BUY,STOCK,NOPE.NS,1,70", "CSV row 3: NOPE.NS was not found"),
    ("2026-03-01,SELL,STOCK,TEST.NS,100,70", "more units than were held"),
])
def test_csv_import_is_all_or_nothing(setup, second_row, message):
    db, pid, _ = setup
    csv = io.StringIO("txn_date,txn_type,instrument_type,symbol,units,price\n"
                      f"2026-02-01,BUY,STOCK,TEST.NS,4,60\n{second_row}\n")
    with pytest.raises(ValueError, match=message):
        crud.import_csv(db, pid, crud.read_csv(csv), lookup=fake_lookup)
    assert count_txns(db) == 1


def test_csv_missing_column():
    with pytest.raises(ValueError, match="missing column"):
        crud.read_csv(io.StringIO("txn_date,txn_type\n2026-01-01,BUY\n"))


@pytest.mark.parametrize("page", ["overview", "holdings", "transactions", "data_quality"])
def test_every_page_loads(setup, monkeypatch, page):
    db, _, _ = setup
    with db.begin() as conn:
        conn.execute(text("INSERT INTO prices VALUES (1, '2026-03-02', 60)"))
        conn.execute(text("INSERT INTO benchmark_prices VALUES ('^NSEI', '2026-01-05', 100), ('^NSEI', '2026-03-02', 110)"))
    monkeypatch.setenv("DB_NAME", os.getenv("DB_NAME_TEST", "portfolio_tracker_test"))
    st.cache_resource.clear()
    st.cache_data.clear()
    at = AppTest.from_file("../streamlit_app.py", default_timeout=30).run()
    at.switch_page(f"app/app_pages/{page}.py").run()
    assert not at.exception, at.exception
    assert not at.error
    if page == "overview":
        assert at.metric[0].value == "₹600"  # 10 units x 60


def test_demo_csv_is_valid_and_labelled():
    """The shipped demo file passes the same checks as an upload, every row says DEMO, and no sell is too big."""
    from analytics import metrics
    from pipeline.demo import CSV_FILE

    rows = pd.DataFrame([crud.clean_txn(r) | {"symbol": r["symbol"]}
                         for r in crud.read_csv(CSV_FILE).to_dict("records")])
    assert rows["notes"].str.startswith("DEMO").all()
    for _, txns in rows.sort_values("txn_date", kind="stable").groupby("symbol"):
        metrics.fifo(txns)  # raises on an oversell
