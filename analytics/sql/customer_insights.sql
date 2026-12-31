-- Totals only, never one row per customer. Sales without a customer number cannot be
-- assigned to anyone, so their share is shown next to the customer figures.
WITH customers AS (
    SELECT
        customer_id,
        count(DISTINCT invoice_no) AS invoices,
        sum(line_revenue) AS gross_sales
    FROM fact_sales
    WHERE transaction_type = 'sale' AND customer_id <> 'UNKNOWN'
    GROUP BY customer_id
)
SELECT
    count(*) AS customers,
    count(*) FILTER (invoices > 1) AS repeat_customers,
    round(count(*) FILTER (invoices > 1) / nullif(count(*), 0), 4) AS repeat_customer_share,
    round(avg(invoices), 2) AS average_invoices_per_customer,
    round(sum(gross_sales) / nullif(count(*), 0), 2) AS average_gross_sales_per_customer,
    round(
        1 - coalesce(sum(gross_sales), 0) / nullif((
            SELECT sum(line_revenue) FROM fact_sales WHERE transaction_type = 'sale'
        ), 0),
        4
    ) AS gross_sales_share_without_customer
FROM customers
