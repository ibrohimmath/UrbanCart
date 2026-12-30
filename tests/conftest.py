import os

import pytest

from urbancart import warehouse


@pytest.fixture
def conn():
    dsn = os.environ.get("URBANCART_TEST_DSN")
    if not dsn:
        pytest.skip("set URBANCART_TEST_DSN to a disposable database")
    import psycopg2

    connection = psycopg2.connect(dsn)
    with connection.cursor() as cursor:
        cursor.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    connection.commit()
    warehouse.create_tables(connection)
    try:
        yield connection
    finally:
        connection.close()
