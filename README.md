# Stock & Mutual Fund Portfolio Tracker

> Work in progress. See [PROGRESS.md](PROGRESS.md) for status.

A web app that records stock and mutual fund transactions (BUY / SELL / SIP), fetches daily
prices and NAVs from free public sources, stores them in a normalised MySQL database, and shows
holdings, returns (absolute and XIRR), asset allocation and performance against the Nifty 50.

**Stack:** Python · MySQL 8 · SQLAlchemy · Pandas · SciPy · Plotly · Streamlit · pytest

## Data sources
| What | Source |
|---|---|
| MF scheme list + latest NAVs | AMFI `NAVAll.txt` |
| Historical MF NAVs | [api.mfapi.in](https://api.mfapi.in) |
| NSE stock prices, Nifty 50 | yfinance (`.NS` tickers, `^NSEI`) |

## Run locally (Windows)
1. Install Python 3.11+ and MySQL 8.
2. Run `sql/setup_database.sql` as root in MySQL Workbench, using your own password.
3. Copy `.env.example` to `.env` and fill in the same password.
4. Create the environment and install packages:
   ```powershell
   py -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
5. Check the setup, build the tables and run the tests:
   ```powershell
   .venv\Scripts\python -m pipeline.db
   .venv\Scripts\python -m pipeline.check_sources
   .venv\Scripts\python -m pipeline.init_db
   .venv\Scripts\python -m pipeline.update
   .venv\Scripts\python -m analytics.portfolio
   .venv\Scripts\python -m pytest
   ```

Database design and ER diagram: [docs/er_diagram.md](docs/er_diagram.md).

## Metrics
| Metric | How |
|---|---|
| Realised / unrealised gain | FIFO matching of sells to the oldest buys |
| XIRR | Annual return from dated cash flows, solved with SciPy |
| Allocation | SQL group-by with a window function for the % |
| Value vs Nifty 50 | Same cash put into the Nifty 50 on the same days |
| Drawdown | Fall from the previous peak, on a time-weighted index |
| SIP summary | Instalments, average cost, current value, XIRR |

---
*Not investment advice. For education only.*
