from collections import Counter
import datetime as dt
from decimal import Decimal
from pathlib import Path

from urbancart import files, report, transform, warehouse


def test_all_supplied_days_and_old_day_rerun(conn):
    landing = Path(__file__).resolve().parents[1] / "data" / "landing"
    catalog = transform.load_catalog(landing)
    published = {}
    failed = []
    total_rows = 0
    for day_number in range(1, 15):
        day = dt.date(2026, 12, day_number)
        expected = files.expected_stores(landing, day)
        selected = files.list_sales_files(landing, day)
        batches = {
            store: transform.read_sales_file(path, day, catalog)
            for store, path in selected.items() if store in expected
        }
        for batch in batches.values():
            assert batch.rows_read == len(batch.rows) + len(batch.rejects) + batch.duplicates
        warehouse.load_sales(conn, day, batches)
        total_rows += sum(len(batch.rows) for batch in batches.values())
        problems = warehouse.check_quality(conn, day, 0.05)
        expected_problems = [
            f"HIGH_REJECTS:{store}" for store, batch in sorted(batches.items())
            if batch.rows_read and len(batch.rejects) * 20 > batch.rows_read
        ] if batches else ["NO_DATA"]
        assert problems == expected_problems
        if problems:
            failed.append(day)
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM urbancart.daily_store_sales WHERE business_date=%s",
                    (day,),
                )
                assert cursor.fetchone()[0] == 0
            continue

        warehouse.build_daily_summary(conn, day)
        expected_mart = []
        for store, batch in sorted(batches.items()):
            positive = [row for row in batch.rows if row["qty"] > 0]
            negative = [row for row in batch.rows if row["qty"] < 0]
            expected_mart.append((
                store, len({row["receipt_id"] for row in positive}),
                sum((row["qty"] for row in positive), Decimal(0)),
                sum((row["amount"] for row in positive), Decimal(0)),
                -sum((row["amount"] for row in negative), Decimal(0)),
                sum((row["amount"] for row in batch.rows), Decimal(0)),
            ))
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT store_id, receipts, items, gross_amount, refunds_amount, net_amount "
                "FROM urbancart.daily_store_sales WHERE business_date=%s ORDER BY store_id",
                (day,),
            )
            assert cursor.fetchall() == expected_mart
        reasons = Counter(reason for batch in batches.values() for _, reason in batch.rejects)
        actual = report.build_report(conn, day, expected, selected)
        assert actual == {
            "business_date": day.isoformat(), "expected_stores": expected,
            "loaded_stores": sorted(batches),
            "missing_stores": sorted(set(expected) - batches.keys()),
            "ignored_files": sorted(
                path.name for store, path in selected.items() if store not in expected
            ),
            "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
            "rows_rejected": sum(len(batch.rejects) for batch in batches.values()),
            "duplicates": sum(batch.duplicates for batch in batches.values()),
            "rejects_by_reason": dict(sorted(reasons.items())),
            "net_amount": format(sum((row[-1] for row in expected_mart), Decimal(0)), ".2f"),
        }
        published[day] = actual

    assert len(published) == 13
    assert len(failed) == 1
    first_day = min(published)
    selected = files.list_sales_files(landing, first_day)
    expected = files.expected_stores(landing, first_day)
    batches = {
        store: transform.read_sales_file(path, first_day, catalog)
        for store, path in selected.items() if store in expected
    }
    warehouse.load_sales(conn, first_day, batches)
    warehouse.build_daily_summary(conn, first_day)
    assert report.build_report(conn, first_day, expected, selected) == published[first_day]
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM urbancart.sales_lines")
        assert cursor.fetchone()[0] == total_rows
