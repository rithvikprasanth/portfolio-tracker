"""Helpers shared by the dashboard pages: the database engine, cached loading, number formats."""
import streamlit as st

from analytics.portfolio import analyse, list_portfolios
from pipeline.db import QUERY_DIR, get_engine


@st.cache_resource
def engine():
    """One connection pool for the whole app, shared by every visitor."""
    return get_engine()


@st.cache_data(ttl="1h")
def load_analysis(portfolio_id):
    """Every Phase 3 metric for one portfolio. Cleared by refresh() after any change."""
    return analyse(engine(), portfolio_id)


@st.cache_data(ttl="1h")
def load_portfolios():
    return list_portfolios(engine())


def refresh():
    """Forget cached results so every page re-reads the database."""
    st.cache_data.clear()


def show_sql(*names):
    """An expander with the SQL file(s) behind what is on screen."""
    with st.expander("Show SQL", icon=":material/code:"):
        for name in names:
            st.caption(f"sql/queries/{name}.sql")
            st.code((QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8"), language="sql")


def rupees(value):
    return "n/a" if value is None else f"{'-' if value < 0 else ''}₹{abs(value):,.0f}"


def pct(value):
    return "n/a" if value is None else f"{value:.2%}"


def portfolio_id():
    """The portfolio picked in the sidebar, or stop the page with a hint if there is none yet."""
    selected = st.session_state.get("portfolio_id")
    if selected is None:
        st.info("No portfolio yet. Create one on the **Transactions** page.", icon=":material/info:")
        st.stop()
    return selected
