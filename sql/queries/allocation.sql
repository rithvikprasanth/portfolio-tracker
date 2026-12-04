-- Asset allocation: current value per asset type and category, and its share of the total.
-- SUM(...) OVER () is a window function over the grouped rows: it gives the grand total
-- on every row, so the percentage needs no second query.
-- Holdings with no price yet can't be valued, so they are left out (v_portfolio_value counts them).
SELECT
    i.type                                    AS asset_type,
    COALESCE(i.category, 'Uncategorised')     AS category,
    COUNT(*)                                  AS holdings,
    ROUND(SUM(h.net_units * lp.close_price), 2) AS current_value,
    ROUND(100 * SUM(h.net_units * lp.close_price)
              / SUM(SUM(h.net_units * lp.close_price)) OVER (), 2) AS pct_of_portfolio
FROM v_holdings AS h
JOIN instruments AS i
    ON i.instrument_id = h.instrument_id
JOIN v_latest_price AS lp
    ON lp.instrument_id = h.instrument_id
WHERE h.portfolio_id = :portfolio_id
GROUP BY i.type, COALESCE(i.category, 'Uncategorised')
ORDER BY current_value DESC
