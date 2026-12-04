-- Data quality: traded instruments whose newest price is old, or missing.
-- "Old" means more than 3 days before the latest Nifty 50 trading day.
-- A 1-day lag is normal for fund NAVs, which are published late in the evening.
SELECT
    i.symbol,
    i.name,
    lp.price_date AS newest_price_date,
    market.latest_trading_day
FROM instruments AS i
JOIN (SELECT DISTINCT instrument_id FROM transactions) AS traded
    ON traded.instrument_id = i.instrument_id
LEFT JOIN v_latest_price AS lp
    ON lp.instrument_id = i.instrument_id
CROSS JOIN (
    SELECT MAX(price_date) AS latest_trading_day
    FROM benchmark_prices
    WHERE benchmark = '^NSEI'
) AS market
WHERE lp.price_date IS NULL
   OR lp.price_date < market.latest_trading_day - INTERVAL 3 DAY
ORDER BY newest_price_date
