"""T4: read one POS file into valid rows and rejects."""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""

    file_name: str
    rows: list[dict] = field(default_factory=list)  # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(
        default_factory=list
    )  # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(
        Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8"
    ) as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def read_sales_file(
    path: Path, business_date: dt.date, catalog: dict[str, str]
) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    # print(catalog.keys())
    # (receipt_id, line_no)
    recorded = set()
    rows = []
    rejects = []
    lines_cnt = 0
    duplicates_cnt = 0

    with open(path, newline="", encoding="utf-8") as f:
        header = f.readline()
        f.seek(0)
        delimiter = ";" if ";" in header else ","
        file = csv.DictReader(f, delimiter=delimiter)
        for ind, line in enumerate(file):
            # if ind == 10:
            # break

            lines_cnt += 1
            line_num = ind + 2

            try:
                parsed_datetime = parsing.parse_sold_at(line["sold_at"])
            except ValueError:
                rejects.append((line_num, "BAD_TIMESTAMP"))
                continue

            row_business_date = parsing.business_date_of(parsed_datetime)
            if str(row_business_date) != str(business_date):
                rejects.append((line_num, "WRONG_DATE"))
                continue

            sku_normalised = parsing.normalise_sku(line["sku"])
            if sku_normalised not in catalog:
                rejects.append((line_num, "UNKNOWN_SKU"))
                continue

            qty = line["qty"]
            unit = catalog[sku_normalised]
            try:
                if unit == "pcs":
                    qty = Decimal(parsing.parse_int(qty))
                elif unit == "kg":
                    qty = parsing.parse_decimal(qty)

                if qty == Decimal("0"):
                    rejects.append((line_num, "BAD_QTY"))
                    continue

            except ValueError:
                rejects.append((line_num, "BAD_QTY"))
                continue

            try:
                price = parsing.parse_price(line["unit_price"])
                if price <= 0:
                    rejects.append((line_num, "BAD_PRICE"))
                    continue
            except ValueError:
                rejects.append((line_num, "BAD_PRICE"))
                continue

            try:
                discount = parsing.parse_discount(line["discount"])
            except ValueError:
                rejects.append((line_num, "BAD_DISCOUNT"))
                continue

            if (line["receipt_id"], line["line_no"]) in recorded:
                duplicates_cnt += 1
                continue

            amount = Decimal(qty) * price * (1 - discount)
            amount = amount.quantize(Decimal("0.01"), ROUND_HALF_UP)

            recorded.add((line["receipt_id"], line["line_no"]))
            rows.append(
                {
                    "receipt_id": line["receipt_id"],
                    "line_no": int(line["line_no"]),
                    "sold_at": parsed_datetime,
                    "sku": sku_normalised,
                    "qty": qty,
                    "unit_price": price,
                    "discount": discount,
                    "amount": amount,
                    "payment": line["payment"].upper(),
                }
            )

    # print(rows)
    # print(rejects)

    return Batch(
        file_name=path.name,
        rows=rows,
        rejects=rejects,
        rows_read=lines_cnt,
        duplicates=duplicates_cnt,
    )
