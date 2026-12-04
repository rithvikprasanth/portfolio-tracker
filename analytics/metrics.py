"""Portfolio maths. Pure functions on pandas data, no database, so each one can be
tested with numbers worked out by hand (tests/test_analytics.py).

Conventions used everywhere:
- Transactions are a DataFrame with txn_date, txn_type (BUY/SIP/SELL), units, amount, instrument_id,
  sorted oldest first.
- Cash flows are from the investor's side: money paid in is negative, money received is positive.
"""
import numpy as np
import pandas as pd
from scipy.optimize import brentq

TOLERANCE = 1e-9  # units below this count as zero (float rounding after many sells)


def cash_flows(txns):
    """Investor-side cash flow of each transaction: buys and SIPs negative, sells positive."""
    return txns["amount"].where(txns["txn_type"] == "SELL", -txns["amount"])


def fifo(txns):
    """Match each sell against the oldest units bought first (FIFO, as Indian tax rules do).

    txns: one instrument's transactions, oldest first.
    Returns (units_held, cost_of_units_held, realised_gain).
    """
    lots = []  # [units left, cost per unit], oldest first
    realised = 0.0
    for t in txns.itertuples():
        if t.txn_type != "SELL":
            lots.append([t.units, t.amount / t.units])
            continue
        to_sell, cost_of_sold = t.units, 0.0
        while to_sell > TOLERANCE:
            if not lots:
                raise ValueError(f"Sell on {t.txn_date:%Y-%m-%d} is more units than were held.")
            taken = min(to_sell, lots[0][0])
            cost_of_sold += taken * lots[0][1]
            lots[0][0] -= taken
            to_sell -= taken
            if lots[0][0] <= TOLERANCE:
                lots.pop(0)
        realised += t.amount - cost_of_sold
    units_held = sum(units for units, _ in lots)
    cost_held = sum(units * cost for units, cost in lots)
    return units_held, cost_held, realised


def xirr(dates, flows):
    """Annual return r that makes the cash flows' present value zero:
        sum( flow / (1 + r) ** (days since first flow / 365) ) = 0
    Returns None when there is no answer (e.g. no money ever came back, or all flows on one day).
    """
    dates = pd.to_datetime(pd.Series(dates))
    years = ((dates - dates.min()).dt.days / 365.0).to_numpy()
    flows = np.asarray(flows, dtype=float)

    def present_value(rate):
        return np.sum(flows / (1 + rate) ** years)

    try:
        # brentq searches for the rate where present_value = 0, between -99.99% and a huge upper limit:
        # annualising a big gain made in a few weeks really does give rates in the thousands of %.
        return brentq(present_value, -0.9999, 1e6)
    except ValueError:  # same sign at both ends: no rate solves it
        return None


def holdings(txns, latest_prices):
    """One row per instrument: FIFO cost, current value, gains and XIRR.

    latest_prices: DataFrame indexed by instrument_id with price_date and close_price.
    Fully sold instruments are kept (units 0) so their realised gain still shows.
    """
    rows = []
    for instrument_id, group in txns.groupby("instrument_id", sort=False):
        units, cost, realised = fifo(group)
        first = group.iloc[0]
        price, price_date = np.nan, pd.NaT
        if instrument_id in latest_prices.index:
            price, price_date = latest_prices.loc[instrument_id, ["close_price", "price_date"]]
        value = units * price if units > TOLERANCE else 0.0

        dates, flows = list(group["txn_date"]), list(cash_flows(group))
        if units > TOLERANCE:  # pretend we sell today at the latest price
            dates.append(price_date)
            flows.append(value)
        rows.append({
            "instrument_id": instrument_id,
            "name": first["name"],
            "type": first["type"],
            "category": first["category"],
            "units": units,
            "avg_cost": cost / units if units > TOLERANCE else np.nan,
            "invested": cost,
            "price": price,
            "price_date": price_date,
            "value": value,
            "unrealised_gain": value - cost,
            "unrealised_pct": (value - cost) / cost if cost > 0 else np.nan,
            "realised_gain": realised,
            "xirr": xirr(dates, flows) if not np.isnan(value) else None,
        })
    return pd.DataFrame(rows)


def summary(txns, holdings_table):
    """Portfolio totals and overall XIRR. Value and XIRR are None if a holding has no price yet."""
    held = holdings_table[holdings_table["units"] > TOLERANCE]
    missing = int(held["value"].isna().sum())
    value = None if missing else held["value"].sum()
    as_of = held["price_date"].max() if len(held) else txns["txn_date"].max()
    overall_xirr = None
    if value is not None:
        overall_xirr = xirr(list(txns["txn_date"]) + [as_of], list(cash_flows(txns)) + [value])
    return {
        "invested": held["invested"].sum(),
        "value": value,
        "unrealised_gain": None if value is None else value - held["invested"].sum(),
        "realised_gain": holdings_table["realised_gain"].sum(),
        "xirr": overall_xirr,
        "as_of": as_of,
        "holdings_without_price": missing,
    }


def value_vs_nifty(txns, prices, nifty):
    """Daily value of the portfolio next to a "what if" Nifty 50 portfolio that received
    exactly the same cash on the same days (sells take cash out of it too).

    prices: instrument_id, price_date, close_price.  nifty: price_date, close_value.
    Returns a DataFrame indexed by date with cash_in, invested, portfolio_value, nifty_value.
    """
    start = txns["txn_date"].min()
    calendar = pd.DatetimeIndex(sorted(
        set(nifty.loc[nifty["price_date"] >= start, "price_date"]) | set(txns["txn_date"])
    ))

    def on_calendar(series_by_date):
        # Fill gaps (holidays, NAV not yet out) with the last known price, then keep calendar days.
        # bfill only matters before the first stored price, e.g. a trade on a weekend.
        return series_by_date.reindex(series_by_date.index.union(calendar)).ffill().bfill().reindex(calendar)

    signed_units = txns["units"].where(txns["txn_type"] != "SELL", -txns["units"])
    units = (txns.assign(signed_units=signed_units)
             .pivot_table(index="txn_date", columns="instrument_id", values="signed_units", aggfunc="sum", fill_value=0)
             .reindex(calendar, fill_value=0).cumsum())
    price = on_calendar(prices.pivot(index="price_date", columns="instrument_id", values="close_price"))
    price = price.reindex(columns=units.columns)
    # A held instrument with no price at all makes the day's value unknown (NaN), never silently lower.
    holding_value = (units * price).where(units.abs() > TOLERANCE, 0.0)

    cash_in = (-cash_flows(txns)).groupby(txns["txn_date"]).sum().reindex(calendar, fill_value=0.0)
    nifty_close = on_calendar(nifty.set_index("price_date")["close_value"])
    nifty_units = (cash_in / nifty_close).cumsum()

    return pd.DataFrame({
        "cash_in": cash_in,
        "invested": cash_in.cumsum(),
        "portfolio_value": holding_value.sum(axis=1, skipna=False),
        "nifty_value": nifty_units * nifty_close,
    }, index=calendar)


def drawdown(values, cash_in):
    """How far below its previous peak the investment is on each day (0 = at a peak, -0.2 = 20% below).

    Uses a time-weighted index, so adding new money can't hide a loss:
        day return = (value today - cash added today) / value yesterday - 1
    """
    yesterday = values.shift(1)
    daily_return = ((values - cash_in) / yesterday - 1).where(yesterday > 0, 0.0).fillna(0.0)
    index = (1 + daily_return).cumprod()
    return index / index.cummax() - 1
