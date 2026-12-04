"""Every write the dashboard makes: portfolios, transactions and CSV import. No Streamlit here,
so each function can be tested directly against the test database.

Safety rule used by every transaction write: make the change, then re-run FIFO on the affected
instruments inside the same database transaction. If any sell would now be larger than the units
held (for example after deleting an earlier buy), FIFO raises and the whole change is rolled back.
"""
import pandas as pd
from sqlalchemy import text

from analytics import metrics
from pipeline.instruments import add_instrument

TXN_TYPES = ("BUY", "SELL", "SIP")
CSV_COLUMNS = ["txn_date", "txn_type", "instrument_type", "symbol", "units", "price", "amount", "notes"]


def create_portfolio(engine, name):
    name = name.strip()
    if not name:
        raise ValueError("Portfolio name can't be empty.")
    with engine.begin() as conn:
        return conn.execute(text("INSERT INTO portfolios (name) VALUES (:name)"), {"name": name}).lastrowid


def list_instruments(engine):
    with engine.connect() as conn:
        return pd.read_sql(text("SELECT instrument_id, type, symbol, name FROM instruments ORDER BY name"), conn)


def check_no_oversell(conn, portfolio_id, instrument_ids):
    """Run FIFO on each instrument's transactions as they are now (inside the open transaction)."""
    for instrument_id in set(instrument_ids):
        txns = pd.read_sql(text("""
            SELECT txn_date, txn_type, units, amount FROM transactions
            WHERE portfolio_id = :p AND instrument_id = :i ORDER BY txn_date, txn_id
        """), conn, params={"p": portfolio_id, "i": instrument_id})
        txns["txn_date"] = pd.to_datetime(txns["txn_date"])
        txns[["units", "amount"]] = txns[["units", "amount"]].astype(float)
        metrics.fifo(txns)  # raises ValueError on an oversell -> engine.begin() rolls back


def clean_txn(txn):
    """Validate one transaction dict and fill the amount if it was left blank."""
    txn_type = str(txn["txn_type"]).strip().upper()
    if txn_type not in TXN_TYPES:
        raise ValueError(f"Type must be BUY, SELL or SIP, not {txn['txn_type']!r}.")
    units, price = float(txn["units"]), float(txn["price"])
    if not (units > 0 and price > 0):  # also catches blank cells (NaN)
        raise ValueError("Units and price must be more than 0.")
    try:
        txn_date = pd.to_datetime(str(txn["txn_date"]), format="ISO8601").date()
    except ValueError:
        raise ValueError(f"Date must be YYYY-MM-DD, not {txn['txn_date']!r}.") from None
    if txn_date > pd.Timestamp.today().date():
        raise ValueError(f"Date {txn_date} is in the future.")
    amount = txn.get("amount")
    # Blank amount = units x price. Fill it in yourself to include brokerage and stamp duty.
    amount = round(units * price, 2) if amount is None or pd.isna(amount) or amount == "" else float(amount)
    if amount <= 0:
        raise ValueError("Amount must be more than 0.")
    notes = txn.get("notes")
    return {
        "txn_date": txn_date,
        "txn_type": txn_type,
        "units": units,
        "price": price,
        "amount": amount,
        "notes": None if notes is None or pd.isna(notes) or not str(notes).strip() else str(notes).strip(),
    }


def add_transaction(engine, portfolio_id, instrument_id, **txn):
    row = clean_txn(txn) | {"portfolio_id": portfolio_id, "instrument_id": instrument_id}
    with engine.begin() as conn:
        txn_id = conn.execute(text("""
            INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount, notes)
            VALUES (:portfolio_id, :instrument_id, :txn_date, :txn_type, :units, :price, :amount, :notes)
        """), row).lastrowid
        check_no_oversell(conn, portfolio_id, [instrument_id])
    return txn_id


def get_transaction(conn, txn_id):
    row = conn.execute(text("SELECT portfolio_id, instrument_id FROM transactions WHERE txn_id = :t"),
                       {"t": txn_id}).one_or_none()
    if row is None:
        raise ValueError(f"Transaction {txn_id} doesn't exist.")
    return row


def update_transaction(engine, txn_id, **txn):
    row = clean_txn(txn) | {"txn_id": txn_id}
    with engine.begin() as conn:
        portfolio_id, instrument_id = get_transaction(conn, txn_id)
        conn.execute(text("""
            UPDATE transactions
            SET txn_date = :txn_date, txn_type = :txn_type, units = :units, price = :price,
                amount = :amount, notes = :notes
            WHERE txn_id = :txn_id
        """), row)
        check_no_oversell(conn, portfolio_id, [instrument_id])


def delete_transaction(engine, txn_id):
    with engine.begin() as conn:
        portfolio_id, instrument_id = get_transaction(conn, txn_id)
        conn.execute(text("DELETE FROM transactions WHERE txn_id = :t"), {"t": txn_id})
        check_no_oversell(conn, portfolio_id, [instrument_id])


def read_csv(file):
    """Read an uploaded CSV. Required columns: txn_date, txn_type, instrument_type, symbol, units, price.
    Optional: amount (blank = units x price), notes."""
    df = pd.read_csv(file, dtype={"symbol": str})
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in CSV_COLUMNS[:6] if c not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing column(s): {', '.join(missing)}.")
    for optional in ("amount", "notes"):
        if optional not in df.columns:
            df[optional] = None
    return df[CSV_COLUMNS]


def import_csv(engine, portfolio_id, df, lookup=add_instrument):
    """Import every row or none. Unknown symbols are looked up at their source (AMFI / Yahoo) first.
    Returns the number of transactions added. Errors name the CSV row (row 2 = first data row).
    Instruments found at the source stay saved even if the import then fails: they are reference data."""
    rows, instrument_ids = [], {}
    for i, raw in enumerate(df.to_dict("records"), start=2):
        try:
            key = (str(raw["instrument_type"]).strip().upper(), str(raw["symbol"]).strip())
            if key not in instrument_ids:
                instrument_ids[key] = lookup(engine, *key)
            rows.append(clean_txn(raw) | {"portfolio_id": portfolio_id, "instrument_id": instrument_ids[key]})
        except Exception as error:
            raise ValueError(f"CSV row {i}: {error}") from error
    if not rows:
        raise ValueError("The CSV has no transactions.")
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO transactions (portfolio_id, instrument_id, txn_date, txn_type, units, price, amount, notes)
            VALUES (:portfolio_id, :instrument_id, :txn_date, :txn_type, :units, :price, :amount, :notes)
        """), rows)
        check_no_oversell(conn, portfolio_id, [r["instrument_id"] for r in rows])
    return len(rows)
