import plotly.express as px
import streamlit as st

from app.common import load_analysis, pct, portfolio_id, rupees, show_sql

result = load_analysis(portfolio_id())
if result is None:
    st.info("This portfolio has no transactions yet. Add some on the **Transactions** page.", icon=":material/info:")
    st.stop()

s = result["summary"]
st.caption(f"Prices as of {s['as_of']:%d %b %Y}")
if s["holdings_without_price"]:
    st.warning("Value and XIRR can't be worked out until every holding has a price. "
               "Use **Update prices** on the Data quality page.",
               title=f"{s['holdings_without_price']} holding(s) have no price yet", icon=":material/warning:")

with st.container(horizontal=True):
    st.metric("Current value", rupees(s["value"]), border=True)
    st.metric("Invested (cost of units held)", rupees(s["invested"]), border=True)
    st.metric("Unrealised gain", rupees(s["unrealised_gain"]), border=True,
              delta=None if s["unrealised_gain"] is None else pct(s["unrealised_gain"] / s["invested"]))
    st.metric("Realised gain", rupees(s["realised_gain"]), border=True)
    st.metric("XIRR (annual return)", pct(s["xirr"]), border=True,
              help="The yearly return that accounts for when each rupee went in or came out.")

daily = result["daily"]
if daily is None:
    st.info("No Nifty 50 prices yet, so the comparison charts are hidden. Run **Update prices**.", icon=":material/info:")
else:
    chart = daily.rename(columns={"invested": "Money put in", "portfolio_value": "Portfolio",
                                  "nifty_value": "Same cash in Nifty 50"})
    st.subheader("Portfolio vs the same cash in the Nifty 50")
    fig = px.line(chart, y=["Portfolio", "Same cash in Nifty 50", "Money put in"],
                  labels={"index": "", "value": "₹", "variable": ""})
    st.plotly_chart(fig, alt="Daily value of the portfolio next to the Nifty 50 bought with the same cash on the same days")

    st.subheader("Drawdown (fall from the previous peak)")
    drawdown = daily.rename(columns={"portfolio_drawdown": "Portfolio", "nifty_drawdown": "Nifty 50"})
    fig = px.line(drawdown, y=["Portfolio", "Nifty 50"], labels={"index": "", "value": "", "variable": ""})
    fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(fig, alt=f"Worst drawdown: portfolio {pct(daily['portfolio_drawdown'].min())}, "
                             f"Nifty 50 {pct(daily['nifty_drawdown'].min())}")
    st.caption("Time-weighted, so new money added on a bad day can't hide a loss.")

allocation = result["allocation"]
if not allocation.empty:
    st.subheader("Allocation")
    fig = px.sunburst(allocation, path=["asset_type", "category"], values="current_value")
    fig.update_traces(texttemplate="%{label}<br>%{percentRoot:.1%}")
    st.plotly_chart(fig, alt="Share of current value by asset type and category")

show_sql("portfolio_transactions", "price_history", "benchmark_history", "allocation")
