from pathlib import Path
import psycopg2

# from include.urbancart.files import list_sales_files, expected_stores, sales_ready
from include.urbancart.parsing import (
    parse_sold_at,
    parse_decimal,
    parse_qty,
    parse_price,
    parse_discount,
)
from include.urbancart.files import list_sales_files
from include.urbancart.transform import load_catalog, read_sales_file
from include.urbancart.warehouse import load_sales, build_daily_summary

data_path = Path(__file__).with_name("data")


def main():
    landing_path = data_path / "landing"

    # stores_path = list_sales_files(landing_path, "2026-12-06")

    # expected_store_ids = expected_stores(landing_path, "2026-12-06")

    # sales_ready(landing_path, "2026-12-06", 0.5)

    # parse_sold_at("2026-12-05T14:40:47")
    # parse_sold_at("2026-12-05 14:40:47")
    # parse_sold_at("2026-12-05T14:40:47Z")
    # parse_sold_at("2026-12-05T14:40:47+00:00")
    # parse_sold_at("2026-12-05T14:40:47+03:00")
    # parse_sold_at("2026-12-05T03:16:24Z")

    # parse_decimal("12.32")
    # parse_decimal("1232")
    # parse_decimal("12.")
    # parse_decimal("-323.4")
    # parse_decimal("--323.4")

    # parse_qty("342pcs", "pcs")
    # parse_qty("-2pcs", "pcs")
    # parse_qty("2.1pcs", "pcs")
    # parse_qty("3.42kg", "kg")

    # parse_price("23.324")
    # parse_price("323")
    # parse_price("0")
    # parse_price("-23.324")

    # parse_discount("0.5")
    # parse_discount("50%")
    # parse_discount("50.9%")
    # parse_discount("-20%")
    # parse_discount("100%")
    # parse_discount("")
    # parse_discount("0.15")
    # parse_discount("0.15")
    # parse_discount("0,15")

    # catalog = load_catalog(landing_path)
    # batches = {}
    # for store_id, store_path in stores_path.items():
    #     batch = read_sales_file(store_path, "2026-12-06", catalog)
    #     batches[store_id] = batch

    DSN = "postgresql://urbancart:urbancart@localhost:5434/urbancart"
    with psycopg2.connect(DSN) as conn:
        #     load_sales(conn, "2026-12-06", batches)
        build_daily_summary(conn, "2026-12-06")


if __name__ == "__main__":
    main()
