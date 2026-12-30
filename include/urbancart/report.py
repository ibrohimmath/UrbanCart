"""T7: the daily report that operations reads every morning."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal


def build_report(
    conn, business_date: dt.date, expected: list[str], files: dict
) -> dict:
    """T7. The report dict of DATASET.md §5."""
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT store_id, rows_loaded, rows_rejected, duplicates
                   FROM urbancart.load_audit WHERE business_date = %s""",
                (business_date,),
            )
            audit_rows = cur.fetchall()

            cur.execute(
                """SELECT reason, COUNT(*) FROM urbancart.rejects
                   WHERE business_date = %s GROUP BY reason""",
                (business_date,),
            )
            reason_rows = cur.fetchall()

            cur.execute(
                "SELECT COALESCE(SUM(net_amount), 0) FROM urbancart.daily_store_sales WHERE business_date = %s",
                (business_date,),
            )
            (net_amount,) = cur.fetchone()
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    loaded_stores = sorted(r[0] for r in audit_rows)

    return {
        "business_date": business_date.isoformat(),
        "expected_stores": sorted(expected),
        "loaded_stores": loaded_stores,
        "missing_stores": sorted(set(expected) - set(loaded_stores)),
        "ignored_files": sorted(
            path.name for store_id, path in files.items() if store_id not in expected
        ),
        "rows_loaded": sum(r[1] for r in audit_rows),
        "rows_rejected": sum(r[2] for r in audit_rows),
        "duplicates": sum(r[3] for r in audit_rows),
        "rejects_by_reason": dict(sorted(reason_rows)),
        "net_amount": str(Decimal(net_amount).quantize(Decimal("0.01"))),
    }
