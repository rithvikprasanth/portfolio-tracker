-- Daily prices of every instrument this portfolio has ever traded.
SELECT
    p.instrument_id,
    p.price_date,
    p.close_price
FROM prices AS p
WHERE p.instrument_id IN (
    SELECT instrument_id FROM transactions WHERE portfolio_id = :portfolio_id
)
ORDER BY p.instrument_id, p.price_date
