"""Schema catalogue with business descriptions, and a small lexical retriever over it."""
from __future__ import annotations

import re
from functools import lru_cache

from src.db import connect

DESCRIPTIONS = {
    "orders": ("One row per order. order_status (delivered, shipped, canceled, unavailable, invoiced, "
               "processing, created, approved). Timestamps for purchase, approval, carrier hand-off, "
               "customer delivery and estimated delivery. Late delivery = order_delivered_customer_date > "
               "order_estimated_delivery_date. Data covers Sep 2016 - Oct 2018.",
               "order purchase date month year status delivery late delay time days"),
    "order_items": ("One row per item in an order (order_item_id = 1..n). price is the item price, "
                    "freight_value is shipping charged for that item. Revenue / GMV = SUM(price); "
                    "joins: order_id -> orders, product_id -> products, seller_id -> sellers.",
                    "revenue sales gmv price freight shipping item basket units quantity product seller"),
    "payments": ("Payments per order; an order can have several rows (payment_sequential). payment_type: "
                 "credit_card, boleto, voucher, debit_card, not_defined. payment_installments = number of "
                 "instalments. payment_value is the amount paid.",
                 "payment paid method credit card boleto voucher installments instalments value amount"),
    "reviews": ("Customer review per order: review_score 1-5, optional Portuguese title/message, "
                "creation and answer timestamps.",
                "review score rating satisfaction stars comment feedback nps"),
    "customers": ("Customer record per order. customer_id is per order; customer_unique_id identifies the "
                  "real person across orders (use it for repeat customers). City, state (2-letter UF code, "
                  "e.g. SP, RJ, MG) and zip prefix.",
                  "customer buyer client state city region location repeat unique people"),
    "sellers": ("Marketplace sellers with city, state (2-letter code) and zip prefix.",
                "seller merchant vendor shop store state city"),
    "products": ("Product catalogue: product_category_name (Portuguese; join category_translation for English), "
                 "name/description length, photo count, weight (g) and dimensions (cm). Note the source "
                 "misspells 'lenght'.",
                 "product category weight size dimensions photos catalogue"),
    "category_translation": ("Maps Portuguese product_category_name to product_category_name_english.",
                             "category english translation name"),
    "geolocation": ("Brazilian zip-code prefixes with lat/lng, city and state; several rows per prefix.",
                    "geolocation latitude longitude zip map coordinates"),
}

JOIN_HINTS = [
    "orders.customer_id = customers.customer_id",
    "order_items.order_id = orders.order_id",
    "payments.order_id = orders.order_id",
    "reviews.order_id = orders.order_id",
    "order_items.product_id = products.product_id",
    "order_items.seller_id = sellers.seller_id",
    "products.product_category_name = category_translation.product_category_name",
]


@lru_cache(maxsize=1)
def columns() -> dict[str, list[tuple[str, str]]]:
    con = connect()
    out = {}
    for (t,) in con.execute("SHOW TABLES").fetchall():
        out[t] = [(c, ty) for c, ty, *_ in con.execute(f"DESCRIBE {t}").fetchall()]
    con.close()
    return out


@lru_cache(maxsize=None)
def samples(table: str, col: str, k: int = 4) -> list[str]:
    con = connect()
    rows = con.execute(f'SELECT DISTINCT "{col}" FROM {table} WHERE "{col}" IS NOT NULL LIMIT {k}').fetchall()
    con.close()
    return [str(r[0])[:30] for r in rows]


def describe(tables: list[str] | None = None, with_samples: bool = True, with_desc: bool = True,
             with_joins: bool = True) -> str:
    cols = columns()
    tables = [t for t in (tables or cols) if t in cols]
    parts = []
    for t in tables:
        lines = [f"TABLE {t}" + (f" -- {DESCRIPTIONS.get(t, ('', ''))[0]}" if with_desc else "")]
        for c, ty in cols[t]:
            s = ""
            if with_samples and ty == "VARCHAR" and not c.endswith("_id") and "message" not in c and "title" not in c:
                s = f"  e.g. {samples(t, c)}"
            lines.append(f"  {c} {ty}{s}")
        parts.append("\n".join(lines))
    joins = [j for j in JOIN_HINTS if all(x.split(".")[0] in tables for x in j.split(" = "))]
    if joins and with_joins:
        parts.append("JOINS:\n  " + "\n  ".join(joins))
    return "\n\n".join(parts)


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z]+", s.lower()))


def retrieve(question: str, k: int = 4) -> list[str]:
    """Rank tables by word overlap between the question and table name/columns/description/keywords.

    'orders' is always included because nearly every business question needs dates or status.
    """
    q = _tokens(question)
    scores = {}
    for t, cols in columns().items():
        desc, kw = DESCRIPTIONS.get(t, ("", ""))
        vocab = _tokens(t.replace("_", " ") + " " + " ".join(c.replace("_", " ") for c, _ in cols) + " " + kw)
        scores[t] = len(q & vocab) + 0.2 * len(q & _tokens(desc))
    ranked = [t for t, s in sorted(scores.items(), key=lambda x: -x[1]) if s > 0][:k]
    if "orders" not in ranked:
        ranked.insert(0, "orders")
    if "products" in ranked and "category_translation" not in ranked:
        ranked.append("category_translation")
    if ("products" in ranked or "sellers" in ranked) and "order_items" not in ranked:
        ranked.append("order_items")
    return ranked
