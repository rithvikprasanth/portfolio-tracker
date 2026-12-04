-- Data quality: trading days with no price.
-- A trading day is a day the Nifty 50 has a value. For each instrument we look between its
-- first and last stored price and count the trading days that have no price row.
SELECT
    i.symbol,
    i.name,
    COUNT(*)           AS missing_days,
    MIN(b.price_date)  AS first_missing,
    MAX(b.price_date)  AS last_missing
FROM instruments AS i
JOIN (
    SELECT instrument_id, MIN(price_date) AS first_date, MAX(price_date) AS last_date
    FROM prices
    GROUP BY instrument_id
) AS price_range
    ON price_range.instrument_id = i.instrument_id
JOIN benchmark_prices AS b
    ON  b.benchmark = '^NSEI'
    AND b.price_date BETWEEN price_range.first_date AND price_range.last_date
LEFT JOIN prices AS p
    ON  p.instrument_id = i.instrument_id
    AND p.price_date    = b.price_date
WHERE p.instrument_id IS NULL
GROUP BY i.symbol, i.name
ORDER BY missing_days DESC
