SELECT
    *,
    round(gross_sales_value / nullif(invoice_count, 0), 2) AS average_order_value
FROM sales_metrics
