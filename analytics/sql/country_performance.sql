-- Country is the customer's country, not a store location.
SELECT
    coalesce(country, 'Not given') AS country,
    count(DISTINCT invoice_no) FILTER (transaction_type = 'sale') AS invoices,
    coalesce(sum(line_revenue) FILTER (transaction_type = 'sale'), 0) AS gross_sales,
    sum(line_revenue) AS net_sales
FROM fact_sales
GROUP BY ALL
ORDER BY net_sales DESC, country
