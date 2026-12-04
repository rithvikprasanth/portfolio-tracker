-- Reusable building blocks for the analytics. Run after schema.sql.
-- Do not put semicolons inside comments: the Python loader splits statements on them.

-- Net units still held, per portfolio and instrument.
-- BUY and SIP add units, SELL removes them. Fully sold positions are left out.
CREATE OR REPLACE VIEW v_holdings AS
SELECT
    t.portfolio_id,
    t.instrument_id,
    SUM(CASE WHEN t.txn_type = 'SELL' THEN -t.units ELSE t.units END) AS net_units
FROM transactions AS t
GROUP BY t.portfolio_id, t.instrument_id
HAVING net_units > 0;


-- The most recent stored price for each instrument.
-- The inner query finds each instrument's newest date (fast, thanks to the prices primary key),
-- the join fetches the price on that date.
CREATE OR REPLACE VIEW v_latest_price AS
SELECT
    p.instrument_id,
    p.price_date,
    p.close_price
FROM prices AS p
JOIN (
    SELECT instrument_id, MAX(price_date) AS price_date
    FROM prices
    GROUP BY instrument_id
) AS latest
    ON  latest.instrument_id = p.instrument_id
    AND latest.price_date    = p.price_date;


-- Current market value of each portfolio = sum of (units held x latest price).
-- Portfolios with no holdings show 0. If a holding has no price yet, its value can't be known:
-- holdings_without_price says how many, so the total is never silently too low.
CREATE OR REPLACE VIEW v_portfolio_value AS
SELECT
    pf.portfolio_id,
    pf.name                                                   AS portfolio_name,
    COUNT(h.instrument_id)                                    AS holdings_count,
    ROUND(COALESCE(SUM(h.net_units * lp.close_price), 0), 2)  AS current_value,
    SUM(h.instrument_id IS NOT NULL AND lp.close_price IS NULL) AS holdings_without_price,
    MIN(lp.price_date)                                        AS oldest_price_date
FROM portfolios AS pf
LEFT JOIN v_holdings     AS h  ON h.portfolio_id   = pf.portfolio_id
LEFT JOIN v_latest_price AS lp ON lp.instrument_id = h.instrument_id
GROUP BY pf.portfolio_id, pf.name;
