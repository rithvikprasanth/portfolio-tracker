-- Daily Nifty 50 closes, used for the "what if I had bought the index" comparison.
SELECT
    price_date,
    close_value
FROM benchmark_prices
WHERE benchmark = '^NSEI'
ORDER BY price_date
