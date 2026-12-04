import streamlit as st

from analytics.metrics import TOLERANCE
from app.common import load_analysis, portfolio_id, show_sql

result = load_analysis(portfolio_id())
if result is None:
    st.info("This portfolio has no transactions yet. Add some on the **Transactions** page.", icon=":material/info:")
    st.stop()

holdings = result["holdings"]
if not st.toggle("Show fully sold holdings"):
    holdings = holdings[holdings["units"] > TOLERANCE]

st.dataframe(
    holdings,
    hide_index=True,
    column_order=["name", "type", "category", "units", "avg_cost", "invested", "price", "price_date",
                  "value", "unrealised_gain", "unrealised_pct", "realised_gain", "xirr"],
    column_config={
        "name": st.column_config.TextColumn("Name", pinned=True),
        "type": "Type",
        "category": "Category",
        "units": st.column_config.NumberColumn("Units", format="%.4f"),
        "avg_cost": st.column_config.NumberColumn("Avg cost", format="₹%.4f"),
        "invested": st.column_config.NumberColumn("Invested", format="₹%.2f"),
        "price": st.column_config.NumberColumn("Price / NAV", format="₹%.4f"),
        "price_date": st.column_config.DateColumn("Price date"),
        "value": st.column_config.NumberColumn("Value", format="₹%.2f"),
        "unrealised_gain": st.column_config.NumberColumn("Unrealised", format="₹%.2f"),
        "unrealised_pct": st.column_config.NumberColumn("Unrealised %", format="percent"),
        "realised_gain": st.column_config.NumberColumn("Realised", format="₹%.2f"),
        "xirr": st.column_config.NumberColumn("XIRR", format="percent"),
    },
    alt="Each holding with its FIFO cost, current value, gains and XIRR",
)
st.caption("Cost and gains use FIFO: each sell is matched to the oldest units bought first, as in Indian tax rules.")

st.subheader("SIPs")
sips = result["sips"]
if sips.empty:
    st.caption("No SIP instalments in this portfolio.")
else:
    st.dataframe(
        sips.drop(columns=["instrument_id"]),
        hide_index=True,
        column_config={
            "name": st.column_config.TextColumn("Fund", pinned=True),
            "instalments": "Instalments",
            "first_sip": st.column_config.DateColumn("First"),
            "last_sip": st.column_config.DateColumn("Last"),
            "total_invested": st.column_config.NumberColumn("Invested", format="₹%.2f"),
            "units_bought": st.column_config.NumberColumn("Units", format="%.4f"),
            "avg_cost": st.column_config.NumberColumn("Avg cost", format="₹%.4f"),
            "latest_price": st.column_config.NumberColumn("Latest NAV", format="₹%.4f"),
            "latest_price_date": st.column_config.DateColumn("NAV date"),
            "current_value": st.column_config.NumberColumn("Value", format="₹%.2f"),
            "xirr": st.column_config.NumberColumn("XIRR", format="percent"),
        },
        alt="Each SIP: instalments, amount invested, average cost, current value and XIRR",
    )
    st.caption("Average cost is below the average NAV when the SIP bought more units on dips (rupee-cost averaging).")

show_sql("portfolio_transactions", "price_history", "sip_summary")
