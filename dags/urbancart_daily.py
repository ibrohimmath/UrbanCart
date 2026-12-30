"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

Useful imports (Airflow 3):
    import pendulum
    from airflow.sdk import DAG, task, Variable
    from airflow.exceptions import AirflowFailException
    from airflow.providers.standard.sensors.python import PythonSensor
    from airflow.providers.postgres.hooks.postgres import PostgresHook

Your pipeline code is the `urbancart` package in include/ (it's on PYTHONPATH):
    from urbancart import files, transform, warehouse, report
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pendulum
from airflow.sdk import DAG, Variable
from airflow.sdk.exceptions import AirflowFailException
from airflow.providers.standard.operators.python import PythonOperator
from airflow.providers.standard.sensors.python import PythonSensor

TASHKENT = "Asia/Tashkent"


def _business_date(logical_date: pendulum.DateTime) -> dt.date:
    """The run at 06:00 on D loads business day D-1 (business day ends 04:00 on D).
    Airflow 3: a cron run's logical_date IS the timestamp it fires at, so the 6 Dec
    06:00 run has logical_date 2026-12-06 — subtract one day to get the business day."""
    return pendulum.instance(logical_date).in_timezone(TASHKENT).date() - dt.timedelta(days=1)


def _get_conn():
    # imported here, not at module top, so it's never pulled in during DAG parsing
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    return PostgresHook(postgres_conn_id="urbancart_dw").get_conn()


def _wait_for_sales(**context) -> bool:
    from urbancart.files import sales_ready

    business_date = _business_date(context["logical_date"])
    landing_dir = Variable.get(
        "urbancart_landing_dir", default="/opt/airflow/data/landing"
    )
    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return sales_ready(landing_dir, business_date, min_share)


def _create_tables_task(**context) -> None:
    from urbancart.warehouse import create_tables

    conn = _get_conn()
    try:
        create_tables(conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _load_sales_task(**context) -> dict:
    from urbancart.files import expected_stores, list_sales_files
    from urbancart.transform import load_catalog, read_sales_file
    from urbancart.warehouse import load_sales

    business_date = _business_date(context["logical_date"])
    landing_dir = Variable.get(
        "urbancart_landing_dir", default="/opt/airflow/data/landing"
    )

    expected = set(expected_stores(landing_dir, business_date))
    files = list_sales_files(landing_dir, business_date)
    catalog = load_catalog(landing_dir)

    # only expected stores get loaded; files from stores not expected that day are
    # left out here (they show up as ignored_files in the report instead)
    batches = {
        store_id: read_sales_file(path, business_date, catalog)
        for store_id, path in files.items()
        if store_id in expected
    }

    conn = _get_conn()
    try:
        load_sales(conn, business_date, batches)
    finally:
        conn.close()

    return {
        "business_date": business_date.isoformat(),
        "stores": len(batches),
        "rows_loaded": sum(len(b.rows) for b in batches.values()),
    }


def _check_quality_task(**context) -> None:
    from urbancart.warehouse import check_quality, clear_daily_summary

    business_date = _business_date(context["logical_date"])
    max_reject_rate = float(
        Variable.get("urbancart_max_reject_rate", default="0.05")
    )

    conn = _get_conn()
    try:
        problems = check_quality(conn, business_date, max_reject_rate)
        if problems:
            clear_daily_summary(conn, business_date)
            reports_dir = Path(Variable.get(
                "urbancart_reports_dir", default="/opt/airflow/reports"
            ))
            (reports_dir / f"{business_date.isoformat()}.json").unlink(missing_ok=True)
    finally:
        conn.close()

    if problems:
        # bad data isn't fixed by retrying — fail immediately, no retries
        raise AirflowFailException(
            f"Quality gate failed for {business_date}: {problems}"
        )


def _build_daily_summary_task(**context) -> None:
    from urbancart.warehouse import build_daily_summary

    business_date = _business_date(context["logical_date"])
    conn = _get_conn()
    try:
        build_daily_summary(conn, business_date)
    finally:
        conn.close()


def _write_report_task(**context) -> None:
    from urbancart.files import expected_stores, list_sales_files
    from urbancart.report import build_report

    business_date = _business_date(context["logical_date"])
    landing_dir = Variable.get(
        "urbancart_landing_dir", default="/opt/airflow/data/landing"
    )
    reports_dir = Variable.get(
        "urbancart_reports_dir", default="/opt/airflow/reports"
    )

    expected = expected_stores(landing_dir, business_date)
    files = list_sales_files(landing_dir, business_date)

    conn = _get_conn()
    try:
        report = build_report(conn, business_date, expected, files)
    finally:
        conn.close()

    out_dir = Path(reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{business_date.isoformat()}.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )


default_args = {
    "owner": "data-team",
    "retries": 2,
    "retry_delay": dt.timedelta(minutes=5),
}

with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz=TASHKENT),
    end_date=pendulum.datetime(2026, 12, 15, 6, 0, tz=TASHKENT),
    catchup=True,
    max_active_runs=1,
    default_args=default_args,
    tags=["urbancart"],
) as dag:

    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=_wait_for_sales,
        mode="reschedule",
        poke_interval=600,  # 10 minutes, in seconds
        timeout=10800,  # 3 hours, in seconds
    )

    create_tables = PythonOperator(
        task_id="create_tables",
        python_callable=_create_tables_task,
    )

    load_sales = PythonOperator(
        task_id="load_sales",
        python_callable=_load_sales_task,
    )

    check_quality = PythonOperator(
        task_id="check_quality",
        python_callable=_check_quality_task,
        retries=0,  # belt-and-suspenders; AirflowFailException already skips retries on its own
    )

    build_daily_summary = PythonOperator(
        task_id="build_daily_summary",
        python_callable=_build_daily_summary_task,
    )

    write_report = PythonOperator(
        task_id="write_report",
        python_callable=_write_report_task,
    )

    (
        [wait_for_sales, create_tables]
        >> load_sales
        >> check_quality
        >> build_daily_summary
        >> write_report
    )
