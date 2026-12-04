import pandas as pd
import streamlit as st

from app.common import engine, refresh, show_sql
from pipeline.update import DQ_CHECKS, run_dq_checks, run_update

st.caption("Prices are fetched for every fund and stock that has a transaction, plus the Nifty 50. "
           "Only days not already stored are downloaded, so running it twice is safe.")

if st.button("Update prices", type="primary", icon=":material/refresh:", key="update_prices"):
    with st.status("Fetching prices from AMFI, mfapi.in and Yahoo Finance...", expanded=True) as status:
        summaries, _ = run_update(engine())
        refresh()
        failed = [s["series"] for s in summaries if s["status"] == "FAILED"]
        status.update(label=f"{len(failed)} series failed" if failed else "Prices updated",
                      state="error" if failed else "complete")
        st.dataframe(pd.DataFrame(summaries), hide_index=True, alt="What each price series fetched and saved")
    if failed:
        st.error("Failed: " + ", ".join(failed) + ". The rest were saved; try again later.", title="Some series failed")

st.subheader("Checks")
for name, problems in run_dq_checks(engine()).items():
    title = DQ_CHECKS[name]
    st.markdown(f"**{title}**")
    if problems.empty:
        st.success("None found.", icon=":material/check:")
    else:
        st.dataframe(problems, hide_index=True, alt=f"Rows that failed the check: {title}")
    show_sql(name)
