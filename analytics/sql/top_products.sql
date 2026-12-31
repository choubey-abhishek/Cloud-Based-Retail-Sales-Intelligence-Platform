-- Codes such as postage or fees are not products, so they are left out of this ranking.
-- They do count in the sales totals.
SELECT
    f.stock_code,
    p.description,
    coalesce(sum(f.quantity) FILTER (f.transaction_type = 'sale'), 0) AS units_sold,
    coalesce(sum(f.line_revenue) FILTER (f.transaction_type = 'sale'), 0) AS gross_sales,
    sum(f.line_revenue) AS net_sales
FROM fact_sales AS f
INNER JOIN dim_product AS p USING (stock_code)
WHERE regexp_full_match(f.stock_code, '[0-9]{5}[A-Z]*')
GROUP BY f.stock_code, p.description
ORDER BY net_sales DESC, f.stock_code
LIMIT $limit
