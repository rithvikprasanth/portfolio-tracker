from datetime import date

import pandas as pd
import streamlit as st

from analytics.portfolio import run_query
from app import crud
from app.common import engine, refresh, show_sql
from pipeline.instruments import add_instrument, search_funds, search_stocks

TYPES = list(crud.TXN_TYPES)


def done(message, **state):
    """After a write: clear caches, remember the message, rerun so every table shows the change."""
    refresh()
    # A new table key also clears the row selection, which could point at a different row now.
    st.session_state.update(flash=message, txn_table=st.session_state.get("txn_table", 0) + 1, **state)
    st.rerun()


if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"), icon=":material/check_circle:")

with st.popover("New portfolio", icon=":material/add:"):
    with st.form("new_portfolio", clear_on_submit=True):
        name = st.text_input("Portfolio name", max_chars=100)
        if st.form_submit_button("Create", type="primary"):
            try:
                new_id = crud.create_portfolio(engine(), name)
            except Exception as error:
                st.error(error)
            else:
                done(f"Portfolio '{name.strip()}' created.", select_portfolio=new_id)

pid = st.session_state.get("portfolio_id")
if pid is None:
    st.info("Create a portfolio first.", icon=":material/info:")
    st.stop()

instruments = crud.list_instruments(engine())
labels = {row.instrument_id: f"{row.name} ({row.symbol})" for row in instruments.itertuples()}

# ---------- Find a fund or stock at its source and add it ----------
with st.expander("Find and add a fund or stock", icon=":material/search:"):
    st.caption("Funds come from AMFI's scheme list, stocks from Yahoo Finance (NSE only). "
               "Nothing is typed in by hand, so every symbol is one the price pipeline can fetch.")
    with st.form("search"):
        kind = st.segmented_control("Type", ["MF", "STOCK"], default="MF", required=True,
                                    format_func={"MF": "Mutual fund", "STOCK": "NSE stock"}.get)
        query = st.text_input("Search", placeholder="e.g. parag parikh flexi direct growth, or infosys")
        if st.form_submit_button("Search", icon=":material/search:") and query.strip():
            try:
                found = search_funds(query) if kind == "MF" else search_stocks(query)
            except Exception as error:
                st.error(f"Search failed: {error}")
            else:
                symbol_column = "scheme_code" if kind == "MF" else "symbol"
                st.session_state.search_results = (kind, found.rename(columns={symbol_column: "symbol"}))
    if "search_results" in st.session_state:
        kind, found = st.session_state.search_results
        if found.empty:
            st.caption("No matches. Try fewer or different words.")
        else:
            st.dataframe(found, hide_index=True, alt="Search results from the data source")
            choice = st.selectbox("Instrument to add", found["symbol"],
                                  format_func=dict(zip(found["symbol"], found["name"])).get)
            if st.button("Add instrument", icon=":material/add:"):
                try:
                    new_id = add_instrument(engine(), kind, choice)
                except Exception as error:
                    st.error(error)
                else:
                    st.session_state.pop("search_results")
                    done(f"Added {labels.get(new_id) or choice}. You can now pick it below.")

# ---------- Add one transaction ----------
with st.expander("Add a transaction", icon=":material/add_circle:", expanded=True):
    if not labels:
        st.caption("Add a fund or stock first (above).")
    else:
        with st.form("add_txn", clear_on_submit=True):
            instrument_id = st.selectbox("Fund or stock", list(labels), format_func=labels.get)
            left, right = st.columns(2)
            txn_date = left.date_input("Date", max_value=date.today())
            txn_type = right.segmented_control("Type", TYPES, default="BUY", required=True)
            units = left.number_input("Units", min_value=0.0, step=1.0, format="%.4f")
            price = right.number_input("Price / NAV per unit (₹)", min_value=0.0, format="%.4f")
            amount = left.number_input("Amount paid or received (₹)", min_value=0.0, value=None, format="%.2f",
                                       help="Leave blank for units × price. Fill it in to include brokerage and stamp duty.")
            notes = right.text_input("Notes (optional)", max_chars=255)
            if st.form_submit_button("Add transaction", type="primary"):
                try:
                    crud.add_transaction(engine(), pid, instrument_id, txn_date=txn_date, txn_type=txn_type,
                                         units=units, price=price, amount=amount, notes=notes)
                except Exception as error:
                    st.error(error)
                else:
                    done(f"{txn_type} of {labels[instrument_id]} added.")

# ---------- CSV import ----------
with st.expander("Import from CSV", icon=":material/upload_file:"):
    st.caption("Columns: `txn_date` (YYYY-MM-DD), `txn_type` (BUY/SELL/SIP), `instrument_type` (MF/STOCK), "
               "`symbol` (AMFI scheme code or NSE ticker like INFY.NS), `units`, `price`, "
               "optional `amount` (blank = units × price) and `notes`. All rows are imported, or none.")
    st.download_button("Download empty template", ",".join(crud.CSV_COLUMNS) + "\n",
                        file_name="transactions_template.csv", mime="text/csv", icon=":material/download:")
    upload = st.file_uploader("CSV file", type="csv")
    if upload is not None:
        try:
            csv_rows = crud.read_csv(upload)
        except Exception as error:
            st.error(f"Couldn't read the file: {error}")
        else:
            st.dataframe(csv_rows, hide_index=True, alt="Rows found in the uploaded CSV")
            if st.button(f"Import {len(csv_rows)} rows", type="primary", icon=":material/upload:"):
                try:
                    count = crud.import_csv(engine(), pid, csv_rows)
                except Exception as error:
                    st.error(error, title="Nothing was imported")
                else:
                    done(f"Imported {count} transactions.")

# ---------- All transactions, with edit / delete ----------
st.subheader("All transactions")
txns = run_query(engine(), "portfolio_transactions", portfolio_id=pid)
if txns.empty:
    st.caption("No transactions yet.")
    st.stop()

event = st.dataframe(
    txns,
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    key=f"txn_rows_{st.session_state.get('txn_table', 0)}",
    column_order=["txn_date", "txn_type", "name", "symbol", "units", "price", "amount", "notes"],
    column_config={
        "txn_date": st.column_config.DateColumn("Date"),
        "txn_type": "Type",
        "name": "Name",
        "symbol": "Symbol",
        "units": st.column_config.NumberColumn("Units", format="%.4f"),
        "price": st.column_config.NumberColumn("Price", format="₹%.4f"),
        "amount": st.column_config.NumberColumn("Amount", format="₹%.2f"),
        "notes": "Notes",
    },
    alt="Every transaction in this portfolio, oldest first. Select a row to edit or delete it.",
)
show_sql("portfolio_transactions")

if not event.selection.rows:
    st.caption("Select a row to edit or delete it.")
    st.stop()

row = txns.iloc[event.selection.rows[0]]
with st.form("edit_txn", border=True):
    st.markdown(f"**Edit transaction {row.txn_id}**: {row['name']}")
    left, right = st.columns(2)
    txn_date = left.date_input("Date", value=row.txn_date.date(), max_value=date.today())
    txn_type = right.segmented_control("Type", TYPES, default=row.txn_type, required=True)
    units = left.number_input("Units", min_value=0.0, value=row.units, format="%.4f")
    price = right.number_input("Price / NAV per unit (₹)", min_value=0.0, value=row.price, format="%.4f")
    amount = left.number_input("Amount (₹)", min_value=0.0, value=row.amount, format="%.2f")
    notes = right.text_input("Notes", value="" if pd.isna(row.notes) else row.notes, max_chars=255)
    confirm = st.checkbox("Yes, I want to delete this transaction")
    with st.container(horizontal=True):
        save = st.form_submit_button("Save changes", type="primary")
        delete = st.form_submit_button("Delete", icon=":material/delete:")
try:
    if save:
        crud.update_transaction(engine(), int(row.txn_id), txn_date=txn_date, txn_type=txn_type,
                                units=units, price=price, amount=amount, notes=notes)
        done(f"Transaction {row.txn_id} updated.")
    if delete:
        if not confirm:
            st.warning("Tick the box to confirm the delete.")
        else:
            crud.delete_transaction(engine(), int(row.txn_id))
            done(f"Transaction {row.txn_id} deleted.")
except ValueError as error:
    st.error(error, title="Not saved")
