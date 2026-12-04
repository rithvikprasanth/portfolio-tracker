# Progress

| Phase | What | Status |
|---|---|---|
| 0 | Setup and checks | Done |
| 1 | Database design | Done |
| 2 | Data pipeline | Done (waiting for review) |
| 3 | Analytics layer | Not started |
| 4 | Dashboard | Not started |
| 5 | Demo data + notebook | Not started |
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
