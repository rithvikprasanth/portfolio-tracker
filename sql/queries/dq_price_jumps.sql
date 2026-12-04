-- Data quality: day-to-day moves bigger than 20 percent.
-- For a mutual fund that is almost always a data error.
-- For a stock it usually means a split or bonus issue, so the units held need adjusting.
-- LAG() looks at the previous stored price of the same instrument.
WITH moves AS (
    SELECT
        i.symbol,
        i.name,
        i.type,
        p.price_date,
        p.close_price,
        LAG(p.close_price) OVER (PARTITION BY p.instrument_id ORDER BY p.price_date) AS previous_close
    FROM prices AS p
    JOIN instruments AS i ON i.instrument_id = p.instrument_id
)
SELECT
    symbol,
    name,
    type,
    price_date,
    previous_close,
    close_price,
    ROUND(100 * (close_price - previous_close) / previous_close, 1) AS change_pct
FROM moves
WHERE ABS(close_price - previous_close) / previous_close > 0.20
ORDER BY price_date DESC
