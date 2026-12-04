"""Analytics tests. Each expected number is worked out by hand in the comment above it.
All instruments and prices are made-up TEST data."""
import pandas as pd
import pytest
from sqlalchemy import text

from analytics import metrics
from analytics.portfolio import analyse, run_query

D = pd.Timestamp  # short alias for dates


def make_txns(rows):
    """rows: (instrument_id, date, type, units, amount)."""
    df = pd.DataFrame(rows, columns=["instrument_id", "txn_date", "txn_type", "units", "amount"])
    df["txn_date"] = pd.to_datetime(df["txn_date"])
    df["name"], df["type"], df["category"] = "Test", "STOCK", None
    return df


# Buy 10 @ 100, buy 10 @ 120, sell 15 @ 130.
TRADES = make_txns([
    (1, "2026-01-01", "BUY", 10, 1000),
    (1, "2026-02-01", "BUY", 10, 1200),
    (1, "2026-03-01", "SELL", 15, 1950),
])


def test_fifo_sells_oldest_units_first():
    # Sold 15 = all 10 from the first buy (cost 1000) + 5 from the second (5 x 120 = 600).
    # Realised = 1950 - 1600 = 350. Left: 5 units costing 600.
    assert metrics.fifo(TRADES) == pytest.approx((5, 600, 350))


def test_fifo_rejects_selling_more_than_held():
    with pytest.raises(ValueError, match="more units than were held"):
        metrics.fifo(make_txns([(1, "2026-01-01", "BUY", 1, 100), (1, "2026-01-02", "SELL", 2, 200)]))


def test_xirr_one_year():
    # 10,000 in, 11,000 back exactly 365 days later -> 10% a year.
    assert metrics.xirr([D("2024-01-01"), D("2024-12-31")], [-10000, 11000]) == pytest.approx(0.10)


def test_xirr_two_investments():
    # 1,000 on 1 Jan 2021 and 1,000 on 1 Jan 2022. At 10%: 1000 x 1.1^2 + 1000 x 1.1 = 2,310 on 1 Jan 2023.
    dates = [D("2021-01-01"), D("2022-01-01"), D("2023-01-01")]
    assert metrics.xirr(dates, [-1000, -1000, 2310]) == pytest.approx(0.10)


def test_xirr_without_money_back_is_none():
    assert metrics.xirr([D("2024-01-01"), D("2024-06-01")], [-100, -100]) is None


def test_holdings_and_summary():
    latest = pd.DataFrame({"price_date": [D("2026-04-01")], "close_price": [140.0]}, index=[1])
    table = metrics.holdings(TRADES, latest)
    row = table.iloc[0]
    # 5 units left x 140 = 700. Cost of those units 600 -> unrealised 100 (16.67%), avg cost 120.
    assert row["value"] == pytest.approx(700)
    assert row["avg_cost"] == pytest.approx(120)
    assert row["unrealised_gain"] == pytest.approx(100)
    assert row["unrealised_pct"] == pytest.approx(100 / 600)
    assert row["realised_gain"] == pytest.approx(350)

    totals = metrics.summary(TRADES, table)
    assert totals["value"] == pytest.approx(700)
    assert totals["realised_gain"] == pytest.approx(350)
    # Money in 2,200, money out 1,950 + 700 = 2,650 within 3 months: a large positive XIRR.
    assert totals["xirr"] > 0.5


def test_summary_without_price_reports_it_instead_of_a_value():
    table = metrics.holdings(TRADES, pd.DataFrame(columns=["price_date", "close_price"]))
    totals = metrics.summary(TRADES, table)
    assert totals["value"] is None and totals["xirr"] is None
    assert totals["holdings_without_price"] == 1


def test_value_vs_nifty():
    # Day 1: buy 10 units for 1,000 (price 100), Nifty at 100 -> the Nifty twin buys 10 "units".
    # Day 2: price 105, Nifty 110 -> portfolio 1,050, Nifty twin 1,100.
    # Day 3: no price stored (fund NAV late) -> last price 105 is carried forward. Nifty 99 -> twin 990.
    txns = make_txns([(1, "2026-01-05", "BUY", 10, 1000)])
    prices = pd.DataFrame({"instrument_id": [1, 1], "price_date": [D("2026-01-05"), D("2026-01-06")],
                           "close_price": [100.0, 105.0]})
    nifty = pd.DataFrame({"price_date": [D("2026-01-05"), D("2026-01-06"), D("2026-01-07")],
                          "close_value": [100.0, 110.0, 99.0]})
    daily = metrics.value_vs_nifty(txns, prices, nifty)
    assert list(daily["portfolio_value"]) == pytest.approx([1000, 1050, 1050])
    assert list(daily["nifty_value"]) == pytest.approx([1000, 1100, 990])
    assert list(daily["invested"]) == [1000, 1000, 1000]


def test_drawdown_is_not_hidden_by_new_money():
    # Day 1: 100 invested. Day 2: market falls 10% (100 -> 90) and 100 more is added -> value 190.
    # Day 3: falls another 10% -> 171. The raw value never drops below day 1,
    # but each day lost 10%: index 1 -> 0.9 -> 0.81, so the real drawdown is -19%.
    values = pd.Series([100.0, 190.0, 171.0])
    cash_in = pd.Series([100.0, 100.0, 0.0])
    assert list(metrics.drawdown(values, cash_in)) == pytest.approx([0, -0.10, -0.19])


def add_portfolio(conn):
    conn.execute(text("INSERT INTO portfolios (portfolio_id, name) VALUES (1, 'Test portfolio')"))
    conn.execute(text("""
        INSERT INTO instruments (instrument_id, type, symbol, name, category) VALUES
            (1, 'STOCK', 'TEST.NS', 'Test Stock', 'Technology'),
            (2, 'MF',    'TEST-MF', 'Test Fund',  'Equity Scheme - Flexi Cap Fund')
    """))
    conn.execute(text("""
        INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount) VALUES
            (1, 1, '2026-01-05', 'BUY',  10,  50, 500),
            (1, 2, '2026-01-05', 'SIP', 100,  10, 1000),
            (1, 2, '2026-02-05', 'SIP',  50,  20, 1000),
            (1, 2, '2026-02-06', 'BUY',  10,  20, 200)
    """))
    conn.execute(text("""
        INSERT INTO prices (instrument_id, price_date, close_price) VALUES
            (1, '2026-03-02', 60),
            (2, '2026-03-02', 25)
    """))


def test_allocation_query(db):
    # Stock: 10 x 60 = 600. Fund: 160 x 25 = 4,000. Total 4,600 -> 13.04% and 86.96%.
    with db.begin() as conn:
        add_portfolio(conn)
    allocation = run_query(db, "allocation", portfolio_id=1).set_index("asset_type")
    assert allocation.loc["MF", "current_value"] == pytest.approx(4000)
    assert allocation.loc["STOCK", "pct_of_portfolio"] == pytest.approx(13.04)
    assert allocation["pct_of_portfolio"].sum() == pytest.approx(100)


def test_sip_summary_query(db):
    # SIPs only (the BUY is ignored): 1,000 at NAV 10 = 100 units, 1,000 at NAV 20 = 50 units.
    # 2,000 for 150 units -> avg cost 13.3333 (below the simple average NAV of 15).
    # Value at NAV 25: 150 x 25 = 3,750.
    with db.begin() as conn:
        add_portfolio(conn)
    sip = run_query(db, "sip_summary", portfolio_id=1).iloc[0]
    assert sip["instalments"] == 2
    assert sip["total_invested"] == pytest.approx(2000)
    assert sip["avg_cost"] == pytest.approx(13.3333)
    assert sip["current_value"] == pytest.approx(3750)


def test_analyse_runs_end_to_end(db):
    with db.begin() as conn:
        add_portfolio(conn)
        conn.execute(text("""
            INSERT INTO benchmark_prices (benchmark, price_date, close_value) VALUES
                ('^NSEI', '2026-01-05', 100), ('^NSEI', '2026-03-02', 110)
        """))
    result = analyse(db, 1)
    # 500 + 1,000 + 1,000 + 200 in, worth 600 + 4,000 = 4,600.
    assert result["summary"]["value"] == pytest.approx(4600)
    assert result["summary"]["invested"] == pytest.approx(2700)
    assert result["daily"]["portfolio_value"].iloc[-1] == pytest.approx(4600)
    # On 5 Feb only the fund trades, but the stock must still count: 10 x 60 + 150 x 25 = 4,350.
    assert result["daily"].loc["2026-02-05", "portfolio_value"] == pytest.approx(4350)
    assert result["sips"]["xirr"].iloc[0] > 0
