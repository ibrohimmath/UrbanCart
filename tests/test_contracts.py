import csv
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from urbancart import files, parsing, report, transform, warehouse


DAY = dt.date(2027, 2, 10)
HEADER = "receipt_id,line_no,sold_at,sku,qty,unit_price,discount,payment\n"


def write_sales(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=HEADER.strip().split(","))
        writer.writeheader()
        writer.writerows(rows)
    return path


def sale(**changes):
    return {
        "receipt_id": "R001",
        "line_no": "1",
        "sold_at": "2027-02-10 04:00:00",
        "sku": "SKU-1",
        "qty": "2",
        "unit_price": "1.25",
        "discount": "",
        "payment": "cash",
        **changes,
    }


def test_file_selection_is_case_insensitive_and_ignores_nonfiles(tmp_path):
    folder = tmp_path / "sales" / DAY.isoformat()
    folder.mkdir(parents=True)
    for name in (
        "a1.csv", "A1_v2.csv", "a1_V12.CSV", "A2.csv",
        "A2_v3.csv.part", "README.txt", "A3.csv.bak",
    ):
        (folder / name).write_text(HEADER)
    (folder / "A2_v4.csv").touch()
    (folder / "A4.csv").mkdir()
    found = files.list_sales_files(str(tmp_path), DAY)
    assert {store: path.name for store, path in found.items()} == {
        "A1": "a1_V12.CSV", "A2": "A2.csv"
    }
    assert files.list_sales_files(tmp_path, DAY + dt.timedelta(days=1)) == {}


def test_expected_and_readiness_boundaries_accept_string_paths(tmp_path):
    (tmp_path / "stores.csv").write_text(
        "store_id,opened_on,closed_on\n"
        "A1,2027-02-10,\nA2,2027-02-01,2027-02-10\n"
        "A3,2027-02-11,\nA4,2027-02-01,\n"
    )
    folder = tmp_path / "sales" / DAY.isoformat()
    folder.mkdir(parents=True)
    for store in ("A1", "A2", "A3"):
        (folder / f"{store}.csv").write_text(HEADER)
    assert files.expected_stores(str(tmp_path), DAY) == ["A1", "A4"]
    assert files.sales_ready(str(tmp_path), DAY, 0.5)
    assert not files.sales_ready(str(tmp_path), DAY, 0.51)
    assert files.sales_ready(str(tmp_path), dt.date(2027, 1, 1), 1)


@pytest.mark.parametrize("text", [
    "1\n", "1.2\n", " 1", "1 ", "1\t", "+1", "1e2", "NaN",
    "Infinity", ".5", "1.", "1,000.00", "-", "",
])
def test_decimal_rejects_non_numeric_syntax(text):
    with pytest.raises(ValueError):
        parsing.parse_decimal(text)


@pytest.mark.parametrize("text,expected", [
    ("-2", "-2"), ("0,848", "0.848"), ("3.0", "3"), ("001", "1"),
])
def test_decimal_valid_syntax(text, expected):
    assert parsing.parse_decimal(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["1\n", "15\n%", "-0.1", "100%", "1.5", "120%"])
def test_discount_rejects_invalid_values(text):
    with pytest.raises(ValueError):
        parsing.parse_discount(text)


@pytest.mark.parametrize("text,expected", [
    ("15%", ".15"), ("0,15", ".15"), ("0%", "0"), ("99.9%", ".999"), ("", "0"),
])
def test_discount_valid_values(text, expected):
    assert parsing.parse_discount(text) == Decimal(expected)


@pytest.mark.parametrize("text", [
    "2027-02-09T23:00:00Z", "2027-02-10T06:00:00+07:00", "10.02.2027 04:00:00",
])
def test_timestamps_convert_before_business_date(text):
    timestamp = parsing.parse_sold_at(text)
    assert timestamp == dt.datetime(2027, 2, 10, 4, tzinfo=parsing.TZ)
    assert parsing.business_date_of(timestamp) == DAY
    before_boundary = timestamp - dt.timedelta(seconds=1)
    assert parsing.business_date_of(before_boundary) == DAY - dt.timedelta(days=1)


def test_validation_order_duplicates_rounding_and_normalization(tmp_path):
    path = write_sales(tmp_path / "A1.csv", [
        sale(sold_at="bad", sku="missing", qty="0", unit_price="0", discount="100%"),
        sale(sold_at="2027-02-10 03:59:59", sku="missing", qty="0"),
        sale(sku="missing", qty="0"),
        sale(qty="1.5", unit_price="0", discount="100%"),
        sale(unit_price="0", discount="100%"),
        sale(discount="100%"),
        sale(sku=" s ku-1 ", qty="3.0", unit_price="0.335"),
        sale(line_no="01"),
        sale(qty="0"),
        sale(receipt_id="R001R", qty="-1", unit_price="0.335"),
    ])
    batch = transform.read_sales_file(path, DAY, {"SKU-1": "pcs"})
    reasons = [
        "BAD_TIMESTAMP", "WRONG_DATE", "UNKNOWN_SKU",
        "BAD_QTY", "BAD_PRICE", "BAD_DISCOUNT",
    ]
    assert batch.rejects == list(zip(range(2, 8), reasons)) + [(10, "BAD_QTY")]
    assert batch.rows_read == 10
    assert batch.duplicates == 1
    assert [row["amount"] for row in batch.rows] == [Decimal("1.01"), Decimal("-0.34")]
    assert batch.rows[0]["line_no"] == 1
    assert batch.rows[0]["payment"] == "CASH"
    assert batch.rows[0]["sku"] == "SKU-1"
    assert batch.rows_read == len(batch.rows) + len(batch.rejects) + batch.duplicates


def test_rejects_use_physical_line_numbers(tmp_path):
    path = tmp_path / "A1.csv"
    path.write_text(HEADER + "\nR1,1,bad,SKU-1,1,10,,cash\n")
    batch = transform.read_sales_file(path, DAY, {"SKU-1": "pcs"})
    assert batch.rows_read == 1
    assert batch.rejects == [(3, "BAD_TIMESTAMP")]


def test_multiline_fields_report_the_starting_line(tmp_path):
    path = write_sales(tmp_path / "A1.csv", [sale(qty="1\n"), sale(sold_at="bad")])
    batch = transform.read_sales_file(path, DAY, {"SKU-1": "pcs"})
    assert batch.rows_read == 2
    assert batch.rejects == [(2, "BAD_QTY"), (4, "BAD_TIMESTAMP")]


def test_inactive_catalog_products_are_valid(tmp_path):
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog" / "products.csv").write_text(
        "sku,unit,active\nSKU-1,pcs,false\n"
    )
    catalog = transform.load_catalog(tmp_path)
    batch = transform.read_sales_file(write_sales(tmp_path / "A1.csv", [sale()]), DAY, catalog)
    assert batch.rows_read == len(batch.rows) == 1


def test_header_only_and_reordered_european_file(tmp_path):
    path = tmp_path / "A1.csv"
    path.write_text(HEADER)
    assert transform.read_sales_file(path, DAY, {}).rows_read == 0
    path.write_text(
        "cashier_id;payment;discount;unit_price;qty;sku;sold_at;line_no;receipt_id\n"
        "42;card;15%;10,50;0,848;sku-2;11.02.2027 03:59:59;1;R2\n"
    )
    batch = transform.read_sales_file(path, DAY, {"SKU-2": "kg"})
    assert batch.rejects == []
    assert batch.rows[0]["amount"] == Decimal("7.57")


def make_batch(tmp_path, day=DAY, **changes):
    path = write_sales(tmp_path / "A1.csv", [sale(sold_at=f"{day} 12:00:00", **changes)])
    return transform.read_sales_file(path, day, {"SKU-1": "pcs"})


def fetch(conn, query, params=()):
    with conn.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchall()


def test_reload_replaces_entire_day_and_preserves_other_days(conn, tmp_path):
    next_day = DAY + dt.timedelta(days=1)
    batch = make_batch(tmp_path)
    warehouse.load_sales(conn, DAY, {"A1": batch, "A2": batch})
    warehouse.load_sales(conn, next_day, {"A1": make_batch(tmp_path, next_day, receipt_id="next")})
    warehouse.load_sales(conn, DAY, {"A2": batch})
    for table in ("sales_lines", "load_audit"):
        actual = fetch(
            conn, "SELECT business_date, store_id FROM urbancart." + table
            + " ORDER BY business_date, store_id",
        )
        assert actual == [(DAY, "A2"), (next_day, "A1")]
    warehouse.load_sales(conn, DAY, {})
    assert warehouse.check_quality(conn, DAY, 0.05) == ["NO_DATA"]
    assert fetch(conn, "SELECT business_date FROM urbancart.sales_lines") == [(next_day,)]


def test_failed_replacement_rolls_back_every_store(conn, tmp_path):
    import psycopg2

    batch = make_batch(tmp_path)
    warehouse.load_sales(conn, DAY, {"A1": batch, "A2": batch})
    before = fetch(conn, "SELECT * FROM urbancart.load_audit ORDER BY store_id")
    broken = make_batch(tmp_path, qty="999999999999")
    with pytest.raises(psycopg2.Error):
        warehouse.load_sales(conn, DAY, {"A3": batch, "A4": broken})
    assert fetch(conn, "SELECT * FROM urbancart.load_audit ORDER BY store_id") == before
    assert fetch(conn, "SELECT store_id FROM urbancart.sales_lines ORDER BY store_id") == [
        ("A1",), ("A2",),
    ]


def test_summary_report_quality_and_empty_store(conn, tmp_path):
    path = write_sales(tmp_path / "A1.csv", [
        sale(), sale(line_no="2", qty="1"), sale(receipt_id="R001R", qty="-1"),
        sale(), sale(sku="bad"),
    ])
    batch = transform.read_sales_file(path, DAY, {"SKU-1": "pcs"})
    warehouse.load_sales(conn, DAY, {"A1": batch, "A2": transform.Batch("A2.csv")})
    assert warehouse.check_quality(conn, DAY, 0.2) == []
    assert warehouse.check_quality(conn, DAY, 0.199) == ["HIGH_REJECTS:A1"]
    for iteration in range(2):
        warehouse.build_daily_summary(conn, DAY)
        actual = fetch(
            conn, "SELECT store_id, receipts, items, gross_amount, refunds_amount, "
            "net_amount FROM urbancart.daily_store_sales ORDER BY store_id",
        )
        assert actual == [
            ("A1", 1, Decimal("3"), Decimal("3.75"), Decimal("1.25"), Decimal("2.50")),
            ("A2", 0, 0, 0, 0, 0),
        ]
    result = report.build_report(
        conn, DAY, ["A3", "A2", "A1"], {"A1": path, "X1": Path("X1_v2.csv")}
    )
    assert result == {
        "business_date": DAY.isoformat(), "expected_stores": ["A1", "A2", "A3"],
        "loaded_stores": ["A1", "A2"], "missing_stores": ["A3"], "ignored_files": ["X1_v2.csv"],
        "rows_loaded": 3, "rows_rejected": 1, "duplicates": 1,
        "rejects_by_reason": {"UNKNOWN_SKU": 1}, "net_amount": "2.50",
    }


def test_reloading_clears_old_rejects_and_quality_problems_are_sorted(conn, tmp_path):
    bad = make_batch(tmp_path, qty="0")
    warehouse.load_sales(conn, DAY, {"Z9": bad, "A1": bad})
    assert warehouse.check_quality(conn, DAY, 0.05) == ["HIGH_REJECTS:A1", "HIGH_REJECTS:Z9"]
    warehouse.load_sales(conn, DAY, {"A1": make_batch(tmp_path)})
    assert fetch(conn, "SELECT * FROM urbancart.rejects") == []
    assert warehouse.check_quality(conn, DAY, 0.05) == []


def test_withdrawing_summary_preserves_raw_data_and_other_days(conn, tmp_path):
    next_day = DAY + dt.timedelta(days=1)
    warehouse.load_sales(conn, DAY, {"A1": make_batch(tmp_path)})
    warehouse.load_sales(conn, next_day, {"A1": make_batch(tmp_path, next_day, receipt_id="next")})
    warehouse.build_daily_summary(conn, DAY)
    warehouse.build_daily_summary(conn, next_day)
    warehouse.clear_daily_summary(conn, DAY)
    assert fetch(conn, "SELECT business_date FROM urbancart.daily_store_sales") == [(next_day,)]
    actual = fetch(conn, "SELECT business_date FROM urbancart.sales_lines ORDER BY business_date")
    assert actual == [(DAY,), (next_day,)]


@pytest.mark.parametrize("operation", ["check_quality", "build_report"])
def test_read_operations_close_transactions_and_rollback_errors(conn, operation):
    import psycopg2

    def invoke():
        if operation == "check_quality":
            return warehouse.check_quality(conn, DAY, 0.05)
        return report.build_report(conn, DAY, [], {})

    invoke()
    assert conn.get_transaction_status() == psycopg2.extensions.TRANSACTION_STATUS_IDLE
    with conn.cursor() as cursor:
        cursor.execute("DROP TABLE urbancart.load_audit")
    conn.commit()
    with pytest.raises(psycopg2.Error):
        invoke()
    assert conn.get_transaction_status() == psycopg2.extensions.TRANSACTION_STATUS_IDLE
