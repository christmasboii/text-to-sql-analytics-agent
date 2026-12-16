"""Load the 9 Olist CSVs into DuckDB with short, readable table names."""
import duckdb

from src.config import DATA_DIR, DB_PATH

TABLES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


def main() -> None:
    DB_PATH.unlink(missing_ok=True)
    con = duckdb.connect(str(DB_PATH))
    for t, f in TABLES.items():
        con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_csv_auto('{(DATA_DIR / f).as_posix()}', header=true)")
        print(f"{t:<22}{con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>10,}")
    con.close()


if __name__ == "__main__":
    main()
