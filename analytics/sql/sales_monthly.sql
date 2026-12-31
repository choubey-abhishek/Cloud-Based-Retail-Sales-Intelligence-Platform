-- is_complete is false if the data starts or ends inside the month. Such a month must
-- not be compared with full months.
SELECT
    make_date(d.year, d.month, 1) AS month,
    count(DISTINCT d.full_date)
        = day(last_day(make_date(d.year, d.month, 1))) AS is_complete,
    count(DISTINCT f.invoice_no) FILTER (f.transaction_type = 'sale') AS invoices,
    coalesce(sum(f.quantity) FILTER (f.transaction_type = 'sale'), 0) AS units_sold,
    coalesce(sum(f.line_revenue) FILTER (f.transaction_type = 'sale'), 0) AS gross_sales,
    coalesce(sum(f.line_revenue), 0) AS net_sales
FROM dim_date AS d
LEFT JOIN fact_sales AS f USING (date_key)
GROUP BY d.year, d.month
ORDER BY month
