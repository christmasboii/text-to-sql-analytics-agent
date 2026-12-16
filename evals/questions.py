"""60 evaluation questions with gold SQL, in three difficulty tiers.

Run `python -m evals.questions` to validate every gold query and write evals/questions.jsonl.
Gold SQL was written by hand and checked against the data; results are compared by execution, so any
correct SQL that produces the same values scores as a match.
"""
import json
from pathlib import Path

Q = [
    # ---------------- easy: one table, simple filter/aggregate ----------------
    ("easy", "How many orders are in the database?", "SELECT COUNT(*) FROM orders"),
    ("easy", "How many orders were delivered?", "SELECT COUNT(*) FROM orders WHERE order_status = 'delivered'"),
    ("easy", "How many orders were canceled?", "SELECT COUNT(*) FROM orders WHERE order_status = 'canceled'"),
    ("easy", "How many unique customers are there?", "SELECT COUNT(DISTINCT customer_unique_id) FROM customers"),
    ("easy", "How many sellers are there?", "SELECT COUNT(*) FROM sellers"),
    ("easy", "How many distinct product categories are there in the products table (excluding missing)?",
     "SELECT COUNT(DISTINCT product_category_name) FROM products WHERE product_category_name IS NOT NULL"),
    ("easy", "What is the average review score across all reviews?", "SELECT ROUND(AVG(review_score), 2) FROM reviews"),
    ("easy", "How many orders are there per order status?",
     "SELECT order_status, COUNT(*) AS n FROM orders GROUP BY order_status"),
    ("easy", "Which 5 customer states have the most customers (unique customers)?",
     "SELECT customer_state, COUNT(DISTINCT customer_unique_id) AS n FROM customers GROUP BY 1 ORDER BY n DESC LIMIT 5"),
    ("easy", "How many payments were made with each payment type?",
     "SELECT payment_type, COUNT(*) AS n FROM payments GROUP BY 1"),
    ("easy", "What is the total value of all payments?", "SELECT ROUND(SUM(payment_value), 2) FROM payments"),
    ("easy", "What is the average item price?", "SELECT ROUND(AVG(price), 2) FROM order_items"),
    ("easy", "What is the maximum freight value charged for a single item?", "SELECT MAX(freight_value) FROM order_items"),
    ("easy", "How many reviews gave a score of 1?", "SELECT COUNT(*) FROM reviews WHERE review_score = 1"),
    ("easy", "What is the distribution of review scores (count per score)?",
     "SELECT review_score, COUNT(*) AS n FROM reviews GROUP BY 1"),
    ("easy", "Which 5 cities have the most sellers?",
     "SELECT seller_city, COUNT(*) AS n FROM sellers GROUP BY 1 ORDER BY n DESC LIMIT 5"),
    ("easy", "What is the average number of payment installments for credit card payments?",
     "SELECT ROUND(AVG(payment_installments), 2) FROM payments WHERE payment_type = 'credit_card'"),
    ("easy", "When was the first order placed and when was the last one?",
     "SELECT MIN(order_purchase_timestamp), MAX(order_purchase_timestamp) FROM orders"),
    ("easy", "How many products weigh more than 10 kg?", "SELECT COUNT(*) FROM products WHERE product_weight_g > 10000"),
    ("easy", "How many orders were placed in 2017?",
     "SELECT COUNT(*) FROM orders WHERE year(order_purchase_timestamp) = 2017"),
    # ---------------- medium: joins, dates, grouping ----------------
    ("medium", "What was the total revenue (sum of item prices) in 2017?",
     "SELECT ROUND(SUM(i.price), 2) FROM order_items i JOIN orders o USING (order_id) WHERE year(o.order_purchase_timestamp) = 2017"),
    ("medium", "What is monthly revenue (sum of item prices) by purchase month in 2018?",
     "SELECT date_trunc('month', o.order_purchase_timestamp) AS month, ROUND(SUM(i.price), 2) AS revenue FROM order_items i JOIN orders o USING (order_id) WHERE year(o.order_purchase_timestamp) = 2018 GROUP BY 1"),
    ("medium", "What are the top 5 product categories by revenue, using English category names?",
     "SELECT t.product_category_name_english, ROUND(SUM(i.price), 2) AS revenue FROM order_items i JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) GROUP BY 1 ORDER BY revenue DESC LIMIT 5"),
    ("medium", "Which 5 product categories (English) sold the most items?",
     "SELECT t.product_category_name_english, COUNT(*) AS items FROM order_items i JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) GROUP BY 1 ORDER BY items DESC LIMIT 5"),
    ("medium", "What is the average review score per payment type?",
     "SELECT p.payment_type, ROUND(AVG(r.review_score), 2) FROM payments p JOIN reviews r USING (order_id) GROUP BY 1"),
    ("medium", "Which 5 customer states generate the most revenue (sum of item prices)?",
     "SELECT c.customer_state, ROUND(SUM(i.price), 2) AS revenue FROM order_items i JOIN orders o USING (order_id) JOIN customers c USING (customer_id) GROUP BY 1 ORDER BY revenue DESC LIMIT 5"),
    ("medium", "How many orders were placed per year?",
     "SELECT year(order_purchase_timestamp) AS yr, COUNT(*) FROM orders GROUP BY 1"),
    ("medium", "What is the average delivery time in days (purchase to customer delivery) for delivered orders?",
     "SELECT ROUND(AVG(date_diff('day', order_purchase_timestamp, order_delivered_customer_date)), 2) FROM orders WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL"),
    ("medium", "What share of delivered orders arrived after the estimated delivery date? Give a percentage.",
     "SELECT ROUND(100.0 * AVG(CASE WHEN order_delivered_customer_date > order_estimated_delivery_date THEN 1 ELSE 0 END), 2) FROM orders WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL"),
    ("medium", "Which 5 sellers have the highest revenue? Show seller_id and revenue.",
     "SELECT seller_id, ROUND(SUM(price), 2) AS revenue FROM order_items GROUP BY 1 ORDER BY revenue DESC LIMIT 5"),
    ("medium", "What is the average order value, where order value is the sum of item prices in the order?",
     "SELECT ROUND(AVG(v), 2) FROM (SELECT order_id, SUM(price) AS v FROM order_items GROUP BY 1)"),
    ("medium", "How many orders contain more than one item?",
     "SELECT COUNT(*) FROM (SELECT order_id FROM order_items GROUP BY 1 HAVING COUNT(*) > 1)"),
    ("medium", "What is the average freight value per item for each of the 5 customer states with the highest average freight?",
     "SELECT c.customer_state, ROUND(AVG(i.freight_value), 2) AS avg_freight FROM order_items i JOIN orders o USING (order_id) JOIN customers c USING (customer_id) GROUP BY 1 ORDER BY avg_freight DESC LIMIT 5"),
    ("medium", "What is the average review score for orders delivered late versus on time?",
     "SELECT CASE WHEN o.order_delivered_customer_date > o.order_estimated_delivery_date THEN 'late' ELSE 'on_time' END AS status, ROUND(AVG(r.review_score), 2) FROM orders o JOIN reviews r USING (order_id) WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL GROUP BY 1"),
    ("medium", "How many orders were placed on each day of the week? Use the day name.",
     "SELECT dayname(order_purchase_timestamp) AS dow, COUNT(*) FROM orders GROUP BY 1"),
    ("medium", "What were the 3 months with the most orders?",
     "SELECT date_trunc('month', order_purchase_timestamp) AS month, COUNT(*) AS n FROM orders GROUP BY 1 ORDER BY n DESC LIMIT 3"),
    ("medium", "Which 5 seller states have the most sellers?",
     "SELECT seller_state, COUNT(*) AS n FROM sellers GROUP BY 1 ORDER BY n DESC LIMIT 5"),
    ("medium", "What is the total payment value by payment type?",
     "SELECT payment_type, ROUND(SUM(payment_value), 2) FROM payments GROUP BY 1"),
    ("medium", "What is the average product weight in grams for the 5 heaviest product categories on average (English names)?",
     "SELECT t.product_category_name_english, ROUND(AVG(p.product_weight_g), 2) AS w FROM products p JOIN category_translation t USING (product_category_name) GROUP BY 1 ORDER BY w DESC LIMIT 5"),
    ("medium", "How many customers placed more than one order?",
     "SELECT COUNT(*) FROM (SELECT c.customer_unique_id FROM orders o JOIN customers c USING (customer_id) GROUP BY 1 HAVING COUNT(DISTINCT o.order_id) > 1)"),
    # ---------------- hard: multi-step logic, windows, ratios ----------------
    ("hard", "What percentage of unique customers placed more than one order?",
     "SELECT ROUND(100.0 * AVG(CASE WHEN n > 1 THEN 1 ELSE 0 END), 2) FROM (SELECT c.customer_unique_id, COUNT(DISTINCT o.order_id) AS n FROM orders o JOIN customers c USING (customer_id) GROUP BY 1)"),
    ("hard", "For each month of 2017, what was revenue (sum of item prices) and the month-over-month growth in percent?",
     "WITH m AS (SELECT date_trunc('month', o.order_purchase_timestamp) AS month, SUM(i.price) AS rev FROM order_items i JOIN orders o USING (order_id) WHERE year(o.order_purchase_timestamp) = 2017 GROUP BY 1) SELECT month, ROUND(rev, 2), ROUND(100 * (rev / LAG(rev) OVER (ORDER BY month) - 1), 2) FROM m"),
    ("hard", "Which 5 product categories (English) have the lowest average review score, among categories with at least 100 reviewed orders?",
     "SELECT t.product_category_name_english, ROUND(AVG(r.review_score), 2) AS s FROM order_items i JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) JOIN reviews r USING (order_id) GROUP BY 1 HAVING COUNT(DISTINCT i.order_id) >= 100 ORDER BY s ASC LIMIT 5"),
    ("hard", "Which 5 customer states have the highest share of late deliveries (percentage of delivered orders that arrived after the estimate)?",
     "SELECT c.customer_state, ROUND(100.0 * AVG(CASE WHEN o.order_delivered_customer_date > o.order_estimated_delivery_date THEN 1 ELSE 0 END), 2) AS late_pct FROM orders o JOIN customers c USING (customer_id) WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL GROUP BY 1 ORDER BY late_pct DESC LIMIT 5"),
    ("hard", "What share of total revenue (sum of item prices) comes from the top 10 product categories (English)? Give a percentage.",
     "WITH c AS (SELECT t.product_category_name_english AS cat, SUM(i.price) AS rev FROM order_items i JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) GROUP BY 1) SELECT ROUND(100.0 * (SELECT SUM(rev) FROM (SELECT rev FROM c ORDER BY rev DESC LIMIT 10)) / (SELECT SUM(price) FROM order_items), 2)"),
    ("hard", "For the top 3 seller states by revenue, what is the revenue and the number of sellers in each?",
     "SELECT s.seller_state, ROUND(SUM(i.price), 2) AS revenue, COUNT(DISTINCT s.seller_id) AS sellers FROM order_items i JOIN sellers s USING (seller_id) GROUP BY 1 ORDER BY revenue DESC LIMIT 3"),
    ("hard", "What is the average number of days between a customer's first and second order, for customers with at least two orders?",
     "WITH o AS (SELECT c.customer_unique_id AS u, o.order_purchase_timestamp AS ts, ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id ORDER BY o.order_purchase_timestamp) AS rn FROM orders o JOIN customers c USING (customer_id)) SELECT ROUND(AVG(date_diff('day', a.ts, b.ts)), 2) FROM o a JOIN o b ON a.u = b.u AND a.rn = 1 AND b.rn = 2"),
    ("hard", "What percentage of orders were paid with more than one payment method type?",
     "SELECT ROUND(100.0 * AVG(CASE WHEN n > 1 THEN 1 ELSE 0 END), 2) FROM (SELECT order_id, COUNT(DISTINCT payment_type) AS n FROM payments GROUP BY 1)"),
    ("hard", "Which 5 sellers with at least 50 orders have the highest average review score?",
     "SELECT i.seller_id, ROUND(AVG(r.review_score), 2) AS s FROM (SELECT DISTINCT order_id, seller_id FROM order_items) i JOIN reviews r USING (order_id) GROUP BY 1 HAVING COUNT(DISTINCT i.order_id) >= 50 ORDER BY s DESC LIMIT 5"),
    ("hard", "What is the average delivery time in days for each customer state, for the 5 slowest states?",
     "SELECT c.customer_state, ROUND(AVG(date_diff('day', o.order_purchase_timestamp, o.order_delivered_customer_date)), 2) AS d FROM orders o JOIN customers c USING (customer_id) WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL GROUP BY 1 ORDER BY d DESC LIMIT 5"),
    ("hard", "What share of revenue (sum of item prices) comes from orders where the customer and seller are in the same state? Give a percentage.",
     "SELECT ROUND(100.0 * SUM(CASE WHEN c.customer_state = s.seller_state THEN i.price ELSE 0 END) / SUM(i.price), 2) FROM order_items i JOIN orders o USING (order_id) JOIN customers c USING (customer_id) JOIN sellers s USING (seller_id)"),
    ("hard", "For each review score, what is the average delivery time in days for delivered orders?",
     "SELECT r.review_score, ROUND(AVG(date_diff('day', o.order_purchase_timestamp, o.order_delivered_customer_date)), 2) FROM orders o JOIN reviews r USING (order_id) WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL GROUP BY 1"),
    ("hard", "Which product category (English) had the largest revenue growth in absolute terms from 2017 to 2018?",
     "WITH y AS (SELECT t.product_category_name_english AS cat, SUM(CASE WHEN year(o.order_purchase_timestamp) = 2017 THEN i.price ELSE 0 END) AS r17, SUM(CASE WHEN year(o.order_purchase_timestamp) = 2018 THEN i.price ELSE 0 END) AS r18 FROM order_items i JOIN orders o USING (order_id) JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) GROUP BY 1) SELECT cat, ROUND(r18 - r17, 2) AS growth FROM y ORDER BY growth DESC LIMIT 1"),
    ("hard", "What is the cumulative number of orders by month for 2017?",
     "SELECT month, SUM(n) OVER (ORDER BY month) FROM (SELECT date_trunc('month', order_purchase_timestamp) AS month, COUNT(*) AS n FROM orders WHERE year(order_purchase_timestamp) = 2017 GROUP BY 1)"),
    ("hard", "What percentage of orders have a review with a written comment message?",
     "SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN r.review_comment_message IS NOT NULL THEN o.order_id END) / COUNT(DISTINCT o.order_id), 2) FROM orders o LEFT JOIN reviews r USING (order_id)"),
    ("hard", "For credit card payments, what is the average payment value for each number of installments from 1 to 10?",
     "SELECT payment_installments, ROUND(AVG(payment_value), 2) FROM payments WHERE payment_type = 'credit_card' AND payment_installments BETWEEN 1 AND 10 GROUP BY 1"),
    ("hard", "Which 3 cities (customer city) have the most unique customers with repeat purchases (more than one order)?",
     "SELECT city, COUNT(*) AS n FROM (SELECT c.customer_unique_id, any_value(c.customer_city) AS city FROM orders o JOIN customers c USING (customer_id) GROUP BY 1 HAVING COUNT(DISTINCT o.order_id) > 1) GROUP BY 1 ORDER BY n DESC LIMIT 3"),
    ("hard", "What is the ratio of total freight to total item price, in percent, for each of the 5 product categories (English) with the highest ratio, among categories with at least 500 items sold?",
     "SELECT t.product_category_name_english, ROUND(100.0 * SUM(i.freight_value) / SUM(i.price), 2) AS ratio FROM order_items i JOIN products p USING (product_id) JOIN category_translation t USING (product_category_name) GROUP BY 1 HAVING COUNT(*) >= 500 ORDER BY ratio DESC LIMIT 5"),
    ("hard", "What is the median order value (sum of item prices per order)?",
     "SELECT ROUND(MEDIAN(v), 2) FROM (SELECT order_id, SUM(price) AS v FROM order_items GROUP BY 1)"),
    ("hard", "In which month was the share of late deliveries the highest, among months with at least 1000 delivered orders?",
     "SELECT date_trunc('month', order_purchase_timestamp) AS month, ROUND(100.0 * AVG(CASE WHEN order_delivered_customer_date > order_estimated_delivery_date THEN 1 ELSE 0 END), 2) AS late_pct FROM orders WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL GROUP BY 1 HAVING COUNT(*) >= 1000 ORDER BY late_pct DESC LIMIT 1"),
]


def main() -> None:
    from src.db import run_sql

    out = Path(__file__).with_name("questions.jsonl")
    assert len(Q) == 60, len(Q)
    with out.open("w", encoding="utf-8") as f:
        for i, (tier, q, sql) in enumerate(Q, 1):
            r = run_sql(sql)
            assert r.ok and r.rows, f"gold query {i} failed: {r.error}"
            f.write(json.dumps({"id": i, "tier": tier, "question": q, "gold_sql": sql}) + "\n")
    print(f"wrote {len(Q)} questions -> {out}")


if __name__ == "__main__":
    main()
