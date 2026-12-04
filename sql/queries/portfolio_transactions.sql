-- Every transaction of one portfolio, with the instrument details, oldest first.
-- FIFO needs this order: txn_id breaks ties between trades on the same day.
SELECT
    t.txn_id,
    t.txn_date,
    t.txn_type,
    t.units,
    t.price,
    t.amount,
    t.notes,
    i.instrument_id,
    i.type,
    i.symbol,
    i.name,
    i.category,
    i.amc
FROM transactions AS t
JOIN instruments AS i
    ON i.instrument_id = t.instrument_id
WHERE t.portfolio_id = :portfolio_id
ORDER BY t.txn_date, t.txn_id
