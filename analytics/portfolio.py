"""Load one portfolio from MySQL and run every metric on it.

The dashboard (Phase 4) calls these functions. From the terminal:
    python -m analytics.portfolio                  (first portfolio)
    python -m analytics.portfolio "My portfolio"
"""
import sys

import pandas as pd
from sqlalchemy import text

from analytics import metrics
from pipeline.db import get_engine, read_query

MONEY_COLUMNS = ["units", "price", "amount", "close_price", "close_value", "total_invested",
                 "units_bought", "avg_cost", "latest_price", "current_value", "pct_of_portfolio"]
DATE_COLUMNS = ["txn_date", "price_date", "first_sip", "last_sip", "latest_price_date"]


def run_query(engine, name, **params):
    """Run sql/queries/<name>.sql. MySQL DECIMALs become floats and DATEs become Timestamps.

    Floats are fine here: these numbers are only reported, never stored back,
    and the rounding error (about 1e-12) is far below one paisa.
    """
    with engine.connect() as conn:
        df = pd.read_sql(read_query(name), conn, params=params)
    for column in df.columns:
        if column in MONEY_COLUMNS:
            df[column] = df[column].astype(float)
        elif column in DATE_COLUMNS:
            df[column] = pd.to_datetime(df[column])
    return df


def list_portfolios(engine):
    with engine.connect() as conn:
        return pd.read_sql(text("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id"), conn)


def analyse(engine, portfolio_id):
    """Every Phase 3 metric for one portfolio, as a dict of DataFrames / values."""
    txns = run_query(engine, "portfolio_transactions", portfolio_id=portfolio_id)
    if txns.empty:
        return None
    prices = run_query(engine, "price_history", portfolio_id=portfolio_id)
    nifty = run_query(engine, "benchmark_history")
    latest = prices.groupby("instrument_id").last()  # rows are sorted by date

    holdings = metrics.holdings(txns, latest)
    daily = metrics.value_vs_nifty(txns, prices, nifty) if not nifty.empty else None
    if daily is not None:
        daily["portfolio_drawdown"] = metrics.drawdown(daily["portfolio_value"], daily["cash_in"])
        daily["nifty_drawdown"] = metrics.drawdown(daily["nifty_value"], daily["cash_in"])

    sips = run_query(engine, "sip_summary", portfolio_id=portfolio_id)
    # shortcut: SIP XIRR values all SIP units at today's price and ignores later sells of them;
    # upgrade by running FIFO on SIP lots only if partial redemptions become common.
    sips["xirr"] = [
        sip_xirr(txns[(txns["instrument_id"] == row.instrument_id) & (txns["txn_type"] == "SIP")], row)
        for row in sips.itertuples()
    ]
    return {
        "transactions": txns,
        "holdings": holdings,
        "summary": metrics.summary(txns, holdings),
        "allocation": run_query(engine, "allocation", portfolio_id=portfolio_id),
        "sips": sips,
        "daily": daily,
    }


def sip_xirr(sip_txns, row):
    if pd.isna(row.current_value):
        return None
    dates = list(sip_txns["txn_date"]) + [row.latest_price_date]
    flows = list(metrics.cash_flows(sip_txns)) + [row.current_value]
    return metrics.xirr(dates, flows)


def pct(value):
    return "n/a" if value is None or pd.isna(value) else f"{value:.2%}"


def print_report(name, result):
    s = result["summary"]
    print(f"\n=== {name}  (prices as of {s['as_of']:%d %b %Y}) ===")
    if s["holdings_without_price"]:
        print(f"WARNING: {s['holdings_without_price']} holding(s) have no price yet: run python -m pipeline.update")
    print(f"Invested (FIFO cost of units held): {s['invested']:,.2f}")
    print(f"Current value:                      {s['value'] or 0:,.2f}")
    print(f"Unrealised gain:                    {s['unrealised_gain'] or 0:,.2f}")
    print(f"Realised gain:                      {s['realised_gain']:,.2f}")
    print(f"XIRR:                               {pct(s['xirr'])}")

    columns = ["name", "units", "avg_cost", "price", "value", "unrealised_gain", "realised_gain", "xirr"]
    print("\nHoldings\n" + result["holdings"][columns].round(2).to_string(index=False))
    print("\nAllocation\n" + result["allocation"].to_string(index=False))
    if not result["sips"].empty:
        print("\nSIPs\n" + result["sips"].drop(columns=["instrument_id"]).to_string(index=False))

    daily = result["daily"]
    if daily is not None:
        last = daily.iloc[-1]
        print(f"\nSame cash in the Nifty 50 would be worth {last['nifty_value']:,.2f} "
              f"(portfolio {last['portfolio_value']:,.2f}).")
        print(f"Worst drawdown: portfolio {pct(daily['portfolio_drawdown'].min())}, "
              f"Nifty 50 {pct(daily['nifty_drawdown'].min())}")


if __name__ == "__main__":
    engine = get_engine()
    portfolios = list_portfolios(engine)
    if len(sys.argv) > 1:
        portfolios = portfolios[portfolios["name"] == sys.argv[1]]
    if portfolios.empty:
        sys.exit("No such portfolio. Add transactions first (dashboard in Phase 4, demo data in Phase 5).")
    row = portfolios.iloc[0]
    result = analyse(engine, int(row["portfolio_id"]))
    if result is None:
        sys.exit(f"Portfolio '{row['name']}' has no transactions yet.")
    print_report(row["name"], result)
