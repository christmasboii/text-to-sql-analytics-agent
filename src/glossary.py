"""Semantic layer: business definitions the agent must use, so 'revenue' or 'late' means one thing.

Each entry: term -> (definition, canonical SQL pattern). The agent sees these as part of its prompt
when semantic_layer=True. The ablation in evals/run_eval.py measures what they are worth.

Note for honest evaluation: the grain rules (one row per order / per order-seller before averaging)
were written after the error analysis of the first eval run, so the 60-question set is not a clean
test of them. The 20 ambiguous/unanswerable questions were written afterwards and are not affected.
"""

GLOSSARY = {
    "revenue / sales / GMV": ("value of items sold, excluding freight",
                              "SUM(order_items.price)"),
    "payments / amount paid": ("what customers paid, incl. freight and instalment interest",
                               "SUM(payments.payment_value)"),
    "order value / basket / AOV": ("item value per order; average it per order, not per item",
                                   "AVG(v) FROM (SELECT order_id, SUM(price) v FROM order_items GROUP BY 1)"),
    "delivered order": ("order that reached the customer",
                        "order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL"),
    "delivery time": ("days from purchase to delivery, delivered orders only",
                      "date_diff('day', order_purchase_timestamp, order_delivered_customer_date)"),
    "late delivery / late share": ("delivered after the estimated date, as a share of delivered orders",
                                   "order_delivered_customer_date > order_estimated_delivery_date"),
    "customer": ("a person, not an order: always use customers.customer_unique_id "
                 "(customer_id is one per order)", "COUNT(DISTINCT customer_unique_id)"),
    "repeat customer": ("customer_unique_id with more than one distinct order_id", "HAVING COUNT(DISTINCT order_id) > 1"),
    "active customer": ("customer with at least one order in the last 90 days of data "
                        "(data ends 2018-10-17)", "order_purchase_timestamp >= TIMESTAMP '2018-07-19'"),
    "product category": ("use English names via category_translation", "category_translation.product_category_name_english"),
    "review score / satisfaction": ("reviews.review_score (1-5), one review per order", "AVG(review_score)"),
    "per-order and per-seller metrics": ("reviews and payments are per order; order_items has one row per item. "
                                         "Before averaging a per-order value across items or sellers, reduce to one row "
                                         "per order (or per order-seller pair) to avoid counting multi-item orders twice",
                                         "SELECT DISTINCT order_id, seller_id FROM order_items"),
    "share of orders with X": ("denominator is all orders unless the question says otherwise", "COUNT(DISTINCT orders.order_id)"),
    "time coverage": ("orders from 2016-09-04 to 2018-10-17; 2016 and Sep-Oct 2018 are partial months. There is no "
                      "'today': relative dates like 'last month' need clarification", ""),
}


def glossary_text() -> str:
    lines = ["Business definitions (semantic layer), use these exactly:"]
    for term, (definition, sql) in GLOSSARY.items():
        lines.append(f"- {term}: {definition}" + (f"  [{sql}]" if sql else ""))
    return "\n".join(lines)
