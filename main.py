from pathlib import Path

# from include.urbancart.files import list_sales_files, expected_stores, sales_ready
from include.urbancart.parsing import (
    parse_sold_at,
    parse_decimal,
    parse_qty,
    parse_price,
    parse_discount,
)

data_path = Path(__file__).with_name("data")


def main():
    landing_path = data_path / "landing"

    # list_sales_files(landing_path, "2026-12-12")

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

    parse_discount("0.5")
    parse_discount("50%")
    parse_discount("50.9%")
    # parse_discount("-20%")
    # parse_discount("100%")
    parse_discount("")
    parse_discount("0.15")
    parse_discount("0.15")
    parse_discount("0,15")


if __name__ == "__main__":
    main()
