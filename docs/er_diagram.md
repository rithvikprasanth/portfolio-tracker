# Database design

## ER diagram

```mermaid
erDiagram
    portfolios ||--o{ transactions : "has"
    instruments ||--o{ transactions : "traded in"
    instruments ||--o{ prices : "priced daily"

    portfolios {
        INT portfolio_id PK
        VARCHAR name UK
        DATETIME created_at
    }
    instruments {
        INT instrument_id PK
        ENUM type "STOCK or MF, UK with symbol"
        VARCHAR symbol "ticker or AMFI code, UK with type"
        VARCHAR name
        VARCHAR category
        VARCHAR amc "MF only"
    }
    transactions {
        INT txn_id PK
        INT portfolio_id FK
        INT instrument_id FK
        DATE txn_date
        ENUM txn_type "BUY, SELL, SIP"
        DECIMAL units "> 0"
        DECIMAL price "> 0"
        DECIMAL amount "> 0"
        VARCHAR notes
    }
    prices {
        INT instrument_id PK, FK
        DATE price_date PK
        DECIMAL close_price "> 0"
    }
    benchmark_prices {
        VARCHAR benchmark PK
        DATE price_date PK
        DECIMAL close_value "> 0"
    }
```

Views built on top: `v_holdings` (net units per portfolio and instrument),
`v_latest_price` (newest price per instrument), `v_portfolio_value` (units × latest price, per portfolio).

## Why each table exists (normalisation)

The rule behind 3NF: **every fact is stored once, in the table whose key it depends on.**

| Table | What its key identifies | Anomaly it prevents |
|---|---|---|
| `portfolios` | one portfolio | Without it, the portfolio name would be repeated on every transaction. Renaming would mean updating hundreds of rows (**update anomaly**). |
| `instruments` | one stock or fund | Name, category and AMC depend on the instrument, not on a trade. If they lived on `transactions`, one SIP row could say "Large Cap" and the next "Flexi Cap" for the same fund (**update anomaly**), and you couldn't add a fund to track before buying it (**insertion anomaly**). |
| `transactions` | one trade | Each column describes that trade only. Deleting a trade can't erase what the fund *is*, because that lives in `instruments` (no **deletion anomaly**). |
| `prices` | one instrument on one day | A price depends on (instrument, date), not on any trade. Stored on trades, it would be duplicated, and there'd be no price for days you didn't trade. |
| `benchmark_prices` | one index on one day | Same shape as `prices`, kept separate so an index can never be bought, sold or counted as a holding. |

**Why `amount` is not redundant:** it looks like `units × price`, but it isn't. Stamp duty and
brokerage are taken out of the cash, and MF units are rounded to 3–4 decimals. `amount` is the
real cash that left or entered the bank, which is exactly what XIRR needs. Storing a value that
could be derived would break 3NF. This one can't be derived, so it stays.

**What the views do *not* store:** holdings and portfolio value are always calculated from
transactions and prices, never saved. A saved "units held" column would go stale the moment a
transaction is added or edited.

## Indexes, and the query each one speeds up

| Index | Query it serves |
|---|---|
| `portfolios` PK, `instruments` PK, `transactions` PK | Fetching or joining one row by its id. |
| `uq_portfolios_name` | Stops two portfolios having the same name, and finds one by name. |
| `uq_instruments_type_symbol` | Stops duplicate instruments. Lookup by symbol during CSV import and price updates ("which instrument is `RELIANCE.NS`?"). |
| `idx_txn_portfolio_instrument_date` | Holdings, FIFO and XIRR: "this portfolio's transactions, per instrument, oldest first". `EXPLAIN` shows MySQL uses it for both the filter and the sort (no filesort). It also serves the `portfolio_id` foreign key. |
| `idx_txn_instrument` | The pipeline's "which instruments are held at all?" and the `instrument_id` foreign key check. |
| `prices` PK (instrument_id, price_date) | InnoDB stores rows in PK order, so one fund's history is one contiguous range, and the newest price per fund (`v_latest_price`) is read from the index alone. It also makes re-running the pipeline idempotent: `INSERT … ON DUPLICATE KEY UPDATE`. |
| `benchmark_prices` PK | Same, for the Nifty 50 series. |

**Not indexed on purpose:** `prices.price_date` alone, instrument names, and `txn_type`. No query
filters on them yet, and every index slows down inserts and takes disk space. Indexes get added
when a real query needs one, after checking with `EXPLAIN`.

## Rules the database can't enforce (handled in Python)
- **Selling more units than you hold.** A `CHECK` can only see the row being inserted, not your
  other transactions. Validated in the transaction form and the CSV import (Phase 4).
- **Transaction dates in the future.** MySQL `CHECK` can't use `CURDATE()`. Validated in the app.
