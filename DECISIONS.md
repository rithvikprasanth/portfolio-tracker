# Design decisions

| # | Decision | Why |
|---|---|---|
| 1 | Python 3.14 in a `.venv` | Meets the 3.11+ requirement. A venv keeps project packages separate from the rest of the system, so versions are reproducible. |
| 2 | Pin direct dependencies only in `requirements.txt` | Exact versions make installs repeatable. Sub-dependencies are resolved by pip, which keeps the file readable. |
| 3 | Separate `portfolio_app` MySQL user, rights on `portfolio_tracker.*` only | Principle of least privilege: a bug or leaked password can't affect other databases or create users. The app never uses root. |
| 4 | Database charset `utf8mb4` | AMFI scheme names contain characters like `’`. MySQL's old `utf8` can't store every Unicode character. |
| 5 | Secrets in `.env`, template in `.env.example` | The password never goes into Git. `.env.example` shows other people which settings they need. |
| 6 | Build the DB URL with `sqlalchemy.URL.create` | It escapes special characters in passwords, which a hand-built URL string would break on. |
| 7 | Phase 0 picks the sample scheme code from the AMFI file | Scheme codes are never typed from memory, so a wrong or retired code can't slip in. |
| 8 | Parse AMFI by 8 `;`-separated fields | Format seen on 2026-12-04. The parser must check the field count and fail loudly if AMFI changes it again. |
| 9 | (For Phase 2) Ignore today's yfinance row while the market is open | During trading hours yfinance returns a live price as "today", not the final close. |
| 10 | `amc_or_exchange` split: `amc` (MFs only, CHECK-enforced), sector goes in `category` | One column should mean one thing. Every stock is on NSE (already in the `.NS` ticker), so "exchange" carried no information. |
| 11 | `symbol` stores the exact key used to fetch prices (`RELIANCE.NS` or AMFI scheme code) | The pipeline can fetch any instrument with no translation table. |
| 12 | Keys named `portfolio_id`, `instrument_id`, `txn_id` instead of `id` | A foreign key has the same name as the key it points to, which makes joins easier to read. |
| 13 | `DECIMAL` for units, prices and money, never `FLOAT` | FLOAT is binary and can't store 0.1 exactly, so sums drift. Money must be exact. |
| 14 | Keep `amount` even though it looks like `units × price` | It's the real cash including stamp duty and charges, so it can't be derived. XIRR needs real cash flows. |
| 15 | Foreign keys from `transactions` use RESTRICT. `prices` → `instruments` uses CASCADE | Trades are irreplaceable, so deleting a portfolio with trades is blocked. Prices can be downloaded again. |
| 16 | ENUM for `type` and `txn_type` instead of lookup tables | Small, fixed lists that rarely change. Lookup tables would add joins for no benefit. |
| 17 | Keep `benchmark_prices` separate instead of putting Nifty into `instruments` | It makes a bad state impossible: an index can't be bought or show up as a holding. |
| 18 | Holdings and value are views, not stored columns | A stored "units held" goes stale whenever a transaction changes. A view is always current. |
| 19 | Oversell and future-date checks done in Python, not SQL | A MySQL CHECK can't look at other rows or use `CURDATE()`. Triggers would work but make the schema harder to load and test. |
| 20 | Separate `portfolio_tracker_test` database for pytest | Tests wipe and rebuild their database, so they must never point at real data. |
| 21 | `init_db` refuses to run when transactions exist unless `--reset` | Rebuilding the schema drops every table, so the guard prevents accidental data loss. |
| 22 | Views report `holdings_without_price` instead of silently summing | A missing price would otherwise make the portfolio look smaller than it is. |
| 23 | Retries: urllib3 `Retry` for AMFI/mfapi (1s, 2s, 4s), a small loop for yfinance | Standard library behaviour, no hand-written HTTP retry code. 404s aren't retried because a wrong code won't start working. |
| 24 | 1-second pause between API calls | Free public APIs, so be polite and avoid being rate-limited or blocked. |
| 25 | Incremental start = day after newest stored price, unless an older trade needs a backfill | Fetches only what's missing. The backfill rule covers trades added later with an older date. |
| 26 | Upsert with `INSERT … AS new ON DUPLICATE KEY UPDATE` | Re-running is safe (idempotent), and corrected source values overwrite old ones. The `AS new` form replaces the deprecated `VALUES()`. |
| 27 | Each series saved in its own DB transaction, and one failure doesn't stop the rest | Partial progress is kept, and the next run carries on from where it stopped. |
| 28 | Clean in Python before inserting (bad, zero, duplicate rows), report each one | The DB CHECK would reject the whole batch. Cleaning first saves the good rows and records why others were dropped. |
| 29 | Data-quality checks are SQL files in `sql/queries/` | The dashboard can run the same queries live and show the SQL behind them. |
| 30 | "Missing date" = a day the Nifty 50 traded but the instrument has no price | Uses the real NSE trading calendar instead of guessing holidays. |
| 31 | Jump check (>20%) applies to stocks too | For a stock it usually means a split or bonus, which needs the units adjusting. |
| 32 | Stock search via Yahoo Finance search, filtered to exchange `NSI` | No new data source needed, and it returns the exact ticker yfinance needs, plus sector. |
| 33 | AMC and category parsed from AMFI's heading lines | No extra API call per fund, and the category is AMFI's official SEBI category. |
| 34 | AMFI file decoded as UTF-8 explicitly | AMFI sends no charset, so `requests` would guess Latin-1 and garble names. |
| 35 | AMFI file cached for the day in `data/cache/` | Fund search shouldn't re-download a 2 MB file on every keystroke. |
| 36 | AMFI's latest NAV tops up mfapi's history | mfapi was found a day behind AMFI (2 Dec vs 3 Dec). |
| 37 | Unadjusted stock closes from yfinance | Stored prices should match what was actually paid. Splits are caught by the jump check. |
| 38 | FIFO for matching sells to buys | Indian income-tax rules use FIFO for shares and fund units, so realised gains match what a tax statement shows. |
| 39 | Overselling raises an error in FIFO | Selling units never bought means bad data. Failing loudly beats reporting a wrong gain. |
| 40 | XIRR solved with SciPy `brentq` (bracketed root search) | Always converges when an answer exists and returns None when none does. Newton's method can jump off and fail on unusual cash flows. |
| 41 | XIRR upper limit 1,000,000 (100,000,000%) | Annualising a big gain made in a few weeks really does give huge rates. A low limit returned "no answer" for valid data. |
| 42 | Analytics use floats, the database keeps DECIMAL | NumPy/SciPy need floats. The error (~1e-12) is far below one paisa and the results are only displayed, never stored. |
| 43 | Metrics are pure functions, SQL loading is separate | Each formula can be tested with hand-worked numbers and no database. |
| 44 | Allocation and SIP summary in SQL | They are plain group-bys. The window function `SUM(SUM(x)) OVER ()` gives the percentage in one query. |
| 45 | Benchmark = "same cash into the Nifty 50 on the same days" | Comparing with the index's % change ignores when money went in. Feeding the index the same cash flows is a fair like-for-like test. |
| 46 | Drawdown on a time-weighted index, not on raw value | New money raises the raw value and hides losses. The daily return excludes that day's cash. |
| 47 | Missing prices are carried forward from the last known price | Fund NAVs aren't published on holidays and can be a day late. A held instrument with no price at all makes the value unknown, never silently lower. |
| 48 | SIP XIRR values all SIP units at today's price | Simple and right when SIP units haven't been sold. Marked with a `shortcut:` comment. |
| 49 | Multipage app with `st.navigation`, pages in `app/app_pages/` | One file per page keeps each short. The entry point owns the shared parts (portfolio picker, footer). |
| 50 | All writes in `app/crud.py`, with no Streamlit code | The rules for changing data can be tested directly with pytest, separately from the UI. |
| 51 | FIFO re-check after every write, inside the same DB transaction | One rule covers add, edit, delete and import. Deleting a buy that a later sell needs is refused, and nothing is half-saved. |
| 52 | CSV import is all-or-nothing, and errors name the CSV row | A half-imported file is hard to fix. The user corrects the row and uploads again. |
| 53 | Blank amount = units × price | Quick entry, while still letting the user type the real amount with brokerage and stamp duty. |
| 54 | New instruments only via AMFI / Yahoo search | Prevents made-up symbols that the price pipeline could never fetch. |
| 55 | Plotly charts (as planned), not Streamlit's ECharts | Plotly was the agreed stack. With `theme="streamlit"` it follows light/dark mode. |
| 56 | Results cached with `st.cache_data`, cleared after every write or price update | Pages switch instantly, and data is never shown stale after a change. |
| 57 | Light/dark from Streamlit's built-in theme switch | No custom CSS to maintain. The default themes are already high-contrast. |
| 58 | Demo = made-up trades at real prices, every row labelled DEMO | Invented prices would make every metric meaningless. Real prices keep the numbers honest while the trades stay clearly fictional. |
| 59 | Demo CSV is generated by code (`pipeline/demo.py --make-csv`) and committed | Anyone can see exactly how it was made and rebuild it, but the dashboard works without calling the APIs for it. |
| 60 | Demo loads through `crud.import_csv` | It proves the upload path works and gets the same validation and FIFO checks, with no second loader to maintain. |
| 61 | Trades on a holiday use the next trading day's price | That is what a real SIP or order placed on a holiday gets. |
| 62 | Notebook reuses `analytics.analyse` instead of new pandas code | The notebook and dashboard can never disagree, and each step's SQL is already in `sql/queries/`. |
