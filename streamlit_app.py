"""Dashboard entry point. Run:  streamlit run streamlit_app.py

This file builds the navigation, the sidebar portfolio picker and the footer.
Each page lives in app/app_pages/. Light/dark mode: ⋮ menu > Settings > Theme.
"""
import streamlit as st

from app.common import load_portfolios

pages = st.navigation([
    st.Page("app/app_pages/overview.py", title="Overview", icon=":material/dashboard:",
            help="Value, gains and XIRR of the selected portfolio, its allocation and how it did against the Nifty 50."),
    st.Page("app/app_pages/holdings.py", title="Holdings", icon=":material/account_balance_wallet:",
            help="Each fund and stock: units, FIFO cost, value, gains and XIRR, plus the SIP summary."),
    st.Page("app/app_pages/transactions.py", title="Transactions", icon=":material/receipt_long:",
            help="Add, edit, delete or import (CSV) buys, sells and SIPs. Add funds and stocks from AMFI or Yahoo."),
    st.Page("app/app_pages/data_quality.py", title="Data quality", icon=":material/fact_check:",
            help="Fetch the latest prices and see the data-quality checks: missing days, big jumps and stale prices."),
])

try:
    portfolios = load_portfolios()
except Exception as error:  # no .env, wrong password, MySQL not running...
    st.error(f"{error}\n\nCheck that MySQL is running and that `.env` has the right `DB_*` values "
             "(see README, 'Run locally').", title="Can't reach the database", icon=":material/error:")
    st.stop()

# A page that just created a portfolio asks for it to be selected on the next run.
if "select_portfolio" in st.session_state:
    st.session_state.portfolio_id = st.session_state.pop("select_portfolio")

names = dict(zip(portfolios["portfolio_id"], portfolios["name"]))
st.sidebar.selectbox("Portfolio", list(names), format_func=names.get, key="portfolio_id")

st.title(pages.title)
pages.run()

st.divider()
st.caption("For information and education only. Not investment advice. Prices come from AMFI, "
           "mfapi.in and Yahoo Finance and may be delayed or wrong.")
