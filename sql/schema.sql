-- Recreates every table and view from scratch.
-- WARNING: this DELETES ALL DATA in the current database.
-- Run with:  python -m pipeline.init_db
-- (or in Workbench: double-click portfolio_tracker to make it the default schema, then run
--  this file and then views.sql)
-- Do not put semicolons inside comments: the Python loader splits statements on them.

-- Views first, then child tables before the tables they point to.
DROP VIEW IF EXISTS v_portfolio_value, v_holdings, v_latest_price;
DROP TABLE IF EXISTS transactions, prices, benchmark_prices, instruments, portfolios;


-- One row per portfolio (e.g. "My portfolio", "Demo portfolio").
CREATE TABLE portfolios (
    portfolio_id  INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    name          VARCHAR(100)  NOT NULL,
    created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (portfolio_id),
    CONSTRAINT uq_portfolios_name UNIQUE (name)
) ENGINE = InnoDB;


-- One row per thing you can own. Facts about a fund or stock live here once,
-- not repeated on every transaction.
CREATE TABLE instruments (
    instrument_id  INT UNSIGNED           NOT NULL AUTO_INCREMENT,
    type           ENUM('STOCK', 'MF')    NOT NULL,
    symbol         VARCHAR(30)            NOT NULL,  -- the key used to fetch prices: yfinance ticker (RELIANCE.NS) or AMFI scheme code
    name           VARCHAR(255)           NOT NULL,
    category       VARCHAR(100)           NULL,      -- MF: SEBI category (e.g. Large Cap Fund). Stock: sector
    amc            VARCHAR(100)           NULL,      -- fund house, only for mutual funds
    PRIMARY KEY (instrument_id),
    -- Same symbol can't be added twice. Also the index used to look an instrument up by symbol.
    CONSTRAINT uq_instruments_type_symbol UNIQUE (type, symbol),
    CONSTRAINT chk_instruments_amc_only_for_mf CHECK (type = 'MF' OR amc IS NULL)
) ENGINE = InnoDB;


-- One row per buy, sell or SIP instalment.
CREATE TABLE transactions (
    txn_id         INT UNSIGNED                 NOT NULL AUTO_INCREMENT,
    portfolio_id   INT UNSIGNED                 NOT NULL,
    instrument_id  INT UNSIGNED                 NOT NULL,
    txn_date       DATE                         NOT NULL,
    txn_type       ENUM('BUY', 'SELL', 'SIP')   NOT NULL,
    units          DECIMAL(18, 4)               NOT NULL,
    price          DECIMAL(18, 4)               NOT NULL,  -- price or NAV per unit
    amount         DECIMAL(18, 2)               NOT NULL,  -- cash actually paid or received, including charges and stamp duty
    notes          VARCHAR(255)                 NULL,
    PRIMARY KEY (txn_id),
    -- No ON DELETE rule = RESTRICT: you can't delete a portfolio or instrument that still has transactions.
    CONSTRAINT fk_txn_portfolio  FOREIGN KEY (portfolio_id)  REFERENCES portfolios (portfolio_id),
    CONSTRAINT fk_txn_instrument FOREIGN KEY (instrument_id) REFERENCES instruments (instrument_id),
    CONSTRAINT chk_txn_units  CHECK (units > 0),
    CONSTRAINT chk_txn_price  CHECK (price > 0),
    CONSTRAINT chk_txn_amount CHECK (amount > 0),
    -- Holdings, FIFO and XIRR read "this portfolio's transactions per instrument, oldest first".
    INDEX idx_txn_portfolio_instrument_date (portfolio_id, instrument_id, txn_date),
    -- "Which instruments does anyone hold?" (the pipeline's list of what to fetch) and the FK check.
    INDEX idx_txn_instrument (instrument_id)
) ENGINE = InnoDB;


-- Daily closing price (stocks) or NAV (mutual funds).
CREATE TABLE prices (
    instrument_id  INT UNSIGNED    NOT NULL,
    price_date     DATE            NOT NULL,
    close_price    DECIMAL(18, 4)  NOT NULL,
    -- One price per instrument per day. Makes re-runs idempotent (upsert instead of duplicate),
    -- and rows are stored sorted by instrument then date, so "latest price" and
    -- "price history for one fund" are fast range reads.
    PRIMARY KEY (instrument_id, price_date),
    -- Prices can be re-downloaded, so deleting an unused instrument may delete its prices.
    CONSTRAINT fk_prices_instrument FOREIGN KEY (instrument_id)
        REFERENCES instruments (instrument_id) ON DELETE CASCADE,
    CONSTRAINT chk_prices_close CHECK (close_price > 0)
) ENGINE = InnoDB;


-- Daily index level for comparison benchmarks. Kept apart from prices so an index can never
-- be bought, sold or counted as a holding by mistake.
CREATE TABLE benchmark_prices (
    benchmark    VARCHAR(20)     NOT NULL,  -- yfinance symbol, e.g. ^NSEI for the Nifty 50
    price_date   DATE            NOT NULL,
    close_value  DECIMAL(18, 4)  NOT NULL,
    PRIMARY KEY (benchmark, price_date),
    CONSTRAINT chk_benchmark_close CHECK (close_value > 0)
) ENGINE = InnoDB;
