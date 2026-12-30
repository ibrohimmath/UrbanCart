import datetime as dt
import importlib.util
import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest


@pytest.fixture
def dag_module():
    pytest.importorskip("airflow")
    path = Path(__file__).resolve().parents[1] / "dags" / "urbancart_daily.py"
    spec = importlib.util.spec_from_file_location("urbancart_daily", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dag_configuration_and_dependencies(dag_module):
    import pendulum
    from airflow.providers.standard.sensors.python import PythonSensor

    dag = dag_module.dag
    assert dag.dag_id == "urbancart_daily"
    assert str(dag.timezone) == "Asia/Tashkent"
    assert dag.schedule == "0 6 * * *"
    assert dag.start_date == pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent")
    assert dag.end_date == pendulum.datetime(2026, 12, 15, 6, tz="Asia/Tashkent")
    assert dag.catchup is True
    assert dag.max_active_runs == 1
    assert "urbancart" in dag.tags
    dependencies = {
        "wait_for_sales": {"load_sales"}, "create_tables": {"load_sales"},
        "load_sales": {"check_quality"}, "check_quality": {"build_daily_summary"},
        "build_daily_summary": {"write_report"}, "write_report": set(),
    }
    assert {task.task_id: task.downstream_task_ids for task in dag.tasks} == dependencies
    sensor = dag.get_task("wait_for_sales")
    assert isinstance(sensor, PythonSensor)
    assert sensor.mode == "reschedule"
    assert sensor.poke_interval == 600
    assert sensor.timeout == 10800
    for task in dag.tasks:
        assert task.owner == "data-team"
        assert task.retries == (0 if task.task_id == "check_quality" else 2)
        assert task.retry_delay == dt.timedelta(minutes=5)


@pytest.mark.parametrize("logical_date", [
    dt.datetime(2026, 12, 6, 1, tzinfo=dt.timezone.utc),
    dt.datetime(2026, 12, 5, 21, tzinfo=dt.timezone.utc),
])
def test_business_date_uses_local_logical_date(dag_module, logical_date):
    assert dag_module._business_date(logical_date) == dt.date(2026, 12, 5)


def test_dag_tasks_handle_late_corrected_removed_and_failed_reruns(
    dag_module, conn, tmp_path, monkeypatch
):
    import psycopg2
    from airflow.sdk.exceptions import AirflowFailException

    landing = tmp_path / "landing"
    day_dir = landing / "sales" / "2026-12-05"
    day_dir.mkdir(parents=True)
    (landing / "catalog").mkdir()
    (landing / "stores.csv").write_text(
        "store_id,opened_on,closed_on\nA1,2026-01-01,\nB2,2026-01-01,\nX9,2026-01-01,2026-12-05\n"
    )
    (landing / "catalog" / "products.csv").write_text("sku,unit,active\nSKU-1,pcs,false\n")
    header = "receipt_id,line_no,sold_at,sku,qty,unit_price,discount,payment\n"
    sale = "R1,1,2026-12-05 12:00:00,SKU-1,1,10,,cash\n"
    (day_dir / "A1.csv").write_text(header + sale)
    (day_dir / "X9.csv").write_text(header + sale)
    settings = {
        "urbancart_landing_dir": str(landing),
        "urbancart_reports_dir": str(tmp_path / "reports"),
        "urbancart_min_store_share": "0.5",
    }
    get_variable = create_autospec(
        dag_module.Variable.get,
        side_effect=lambda key, default=None: settings.get(key, default),
    )
    monkeypatch.setattr(dag_module.Variable, "get", get_variable)
    monkeypatch.setattr(dag_module, "_get_conn", lambda: psycopg2.connect(conn.dsn))
    context = {"logical_date": dt.datetime(2026, 12, 6, 1, tzinfo=dt.timezone.utc)}
    report_path = tmp_path / "reports" / "2026-12-05.json"

    def run_day():
        assert dag_module._wait_for_sales(**context)
        dag_module._create_tables_task(**context)
        summary = dag_module._load_sales_task(**context)
        assert set(summary) == {"business_date", "stores", "rows_loaded"}
        dag_module._check_quality_task(**context)
        dag_module._build_daily_summary_task(**context)
        dag_module._write_report_task(**context)
        return json.loads(report_path.read_text())

    first = run_day()
    assert first["missing_stores"] == ["B2"]
    assert first["ignored_files"] == ["X9.csv"]
    assert first["net_amount"] == "10.00"
    (day_dir / "B2.csv").write_text(header + sale.replace(",10,", ",5,"))
    late = run_day()
    assert late["loaded_stores"] == ["A1", "B2"]
    assert late["net_amount"] == "15.00"
    assert run_day() == late
    (day_dir / "A1_v2.CSV").write_text(header + sale.replace(",10,", ",12.50,"))
    assert run_day()["net_amount"] == "17.50"
    (day_dir / "B2.csv").unlink()
    removed = run_day()
    assert removed["missing_stores"] == ["B2"]
    assert removed["rows_loaded"] == 1
    (day_dir / "A1_v3.csv").write_text(header + sale + sale.replace("SKU-1", "UNKNOWN"))
    with pytest.raises(AirflowFailException, match="HIGH_REJECTS:A1"):
        run_day()
    assert not report_path.exists()
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM urbancart.daily_store_sales")
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT COUNT(*) FROM urbancart.sales_lines")
        assert cursor.fetchone()[0] == 1
