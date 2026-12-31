-- One row per calendar day. Days without transactions are kept with zeros, so that
-- charts and forecasts see the real gaps in trading.
SELECT
    d.full_date AS date,
    d.is_weekend,
    count(DISTINCT f.invoice_no) FILTER (f.transaction_type = 'sale') AS invoices,
    coalesce(sum(f.quantity) FILTER (f.transaction_type = 'sale'), 0) AS units_sold,
    coalesce(sum(f.line_revenue) FILTER (f.transaction_type = 'sale'), 0) AS gross_sales,
    coalesce(sum(f.line_revenue), 0) AS net_sales
FROM dim_date AS d
LEFT JOIN fact_sales AS f USING (date_key)
GROUP BY d.full_date, d.is_weekend
ORDER BY d.full_date
