-- One row per fund bought by SIP: instalments, money put in, units and their value today.
-- avg_cost is what one unit cost on average. Buying the same amount every month buys more
-- units when the price is low, so it is usually below the simple average price ("rupee cost averaging").
SELECT
    i.instrument_id,
    i.name,
    COUNT(*)                                   AS instalments,
    MIN(t.txn_date)                            AS first_sip,
    MAX(t.txn_date)                            AS last_sip,
    SUM(t.amount)                              AS total_invested,
    SUM(t.units)                               AS units_bought,
    ROUND(SUM(t.amount) / SUM(t.units), 4)     AS avg_cost,
    lp.close_price                             AS latest_price,
    lp.price_date                              AS latest_price_date,
    ROUND(SUM(t.units) * lp.close_price, 2)    AS current_value
FROM transactions AS t
JOIN instruments AS i
    ON i.instrument_id = t.instrument_id
LEFT JOIN v_latest_price AS lp
    ON lp.instrument_id = t.instrument_id
WHERE t.portfolio_id = :portfolio_id
  AND t.txn_type = 'SIP'
GROUP BY i.instrument_id, i.name, lp.close_price, lp.price_date
ORDER BY total_invested DESC
