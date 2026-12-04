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
