# Progress

| Phase | What | Status |
|---|---|---|
| 0 | Setup and checks | Done |
| 1 | Database design | Done |
| 2 | Data pipeline | Done |
| 3 | Analytics layer | Done |
| 4 | Dashboard | Done |
| 5 | Demo data + notebook | Done (waiting for review) |
| 6 | Ask-your-portfolio (optional) | Not started |
| 7 | Deploy + README | Not started |

## Phase 0 notes (2026-12-04)
- MySQL Server 8.0.46 is installed and running as the `MySQL80` Windows service on port 3306.
- MySQL Workbench is not installed. MySQL Installer is present and can add it.
- All three data sources were verified working on 2026-12-04 (`python -m pipeline.check_sources`).
- AMFI's `NAVAll.txt` changed format to 8 fields (new `Plan` and `Option` columns) and now
  redirects to `portal.amfiindia.com`.

## Phase 1 notes (2026-12-04)
- `sql/schema.sql` + `sql/views.sql`: 5 tables, 3 views, CHECK constraints and indexes.
- `python -m pipeline.init_db` builds the database. It refuses to wipe existing transactions unless `--reset` is given.
- `pytest` runs 8 schema tests against `portfolio_tracker_test`, never the real database.
- Tested on a throwaway local MySQL 8.0.46 instance, since `.env` isn't set up yet.
- Design notes and ER diagram: `docs/er_diagram.md`.

## Phase 2 notes (2026-12-04)
- `python -m pipeline.update`: incremental, idempotent price update for every traded instrument + Nifty 50,
  then 3 SQL data-quality checks, a Markdown report (`data/reports/dq_report.md`) and a log (`logs/pipeline.log`).
- `pipeline/instruments.py`: AMFI scheme list (with AMC + category), fund and NSE stock search, `add_instrument`.
- 18 tests pass (10 new). End-to-end run on a throwaway MySQL with one real fund (PPFAS Flexi Cap Direct Growth)
  and one real stock (INFY.NS) in a TEST portfolio. The second run fetched 0 new rows, as expected.
- Found: mfapi can lag AMFI by a day, so AMFI's latest NAV now tops up mfapi's history.
- Still waiting on you: MySQL Workbench, running `sql/setup_database.sql`, creating `.env`.

## Phase 3 notes (2026-12-04)
- `analytics/metrics.py`: pure functions for FIFO, XIRR, holdings, portfolio summary, value vs Nifty 50, drawdown.
- `analytics/portfolio.py`: loads a portfolio with the SQL in `sql/queries/` and runs every metric.
  `python -m analytics.portfolio` prints a report.
- Allocation (window function) and SIP summary are pure SQL: `allocation.sql`, `sip_summary.sql`.
- 30 tests pass (12 new, each with the expected numbers worked out by hand in a comment).
- End-to-end run on a throwaway MySQL with real prices (PPFAS Flexi Cap Direct Growth, INFY.NS) and made-up TEST trades.
- Bug found by that run and fixed with a regression test: on days only one instrument traded,
  the others dropped out of the daily value, giving a fake -94% drawdown.
- Still waiting on you: MySQL Workbench, running `sql/setup_database.sql`, creating `.env`.

## Phase 4 notes (2026-12-04)
- `streamlit run streamlit_app.py`: four pages (Overview, Holdings, Transactions, Data quality),
  sidebar portfolio picker, "Show SQL" expanders and a not-investment-advice footer on every page.
- `app/crud.py`: every write (new portfolio, add/edit/delete transaction, CSV import). Each change is
  re-checked with FIFO inside its database transaction and rolled back if a sell would exceed the units held.
- Funds and stocks are added only by searching AMFI / Yahoo Finance from the Transactions page.
- Light/dark: Streamlit's built-in theme switch (⋮ menu > Settings). Charts follow it.
- 46 tests pass (16 new: write layer, CSV import, and every page loading with AppTest).
- Checked in the running app on a throwaway MySQL with real prices and a TEST portfolio:
  Update prices, add (and a refused oversell), edit/delete, new portfolio, overview totals checked by hand.
- Still waiting on you: MySQL Workbench, running `sql/setup_database.sql`, creating `.env`.

## Phase 5 notes (2026-12-04)
- `data/sample/demo_transactions.csv`: 79 made-up DEMO trades on real prices (4 funds, 4 NSE stocks, Jan 2024 to Nov 2026).
  Fund codes and tickers were checked against AMFI and Yahoo Finance, not typed from memory.
- `python -m pipeline.demo` loads it into "DEMO portfolio (made-up trades)" and fetches prices. It refuses to load twice.
  `--make-csv` rebuilds the CSV from the plan in `pipeline/demo.py`.
- `notebooks/portfolio_analysis.ipynb`: the same analysis as the dashboard, with charts and written findings.
- 47 tests pass (1 new: the demo CSV passes the upload checks, is labelled DEMO and never oversells).
- Checked on a throwaway MySQL: load, second-load refusal, report, notebook run end to end, every dashboard page.
- Found: Yahoo's "unadjusted" close is still adjusted for splits and bonuses (HDFC Bank shows ₹713.9 in March 2024
  because of its 2025 1:1 bonus). Fine for the demo, but a real trade typed at the real price on an old date
  will not line up with the history. Not fixed yet; see risks.
- Still waiting on you: MySQL Workbench, running `sql/setup_database.sql`, creating `.env`.
