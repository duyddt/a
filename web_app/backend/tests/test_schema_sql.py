"""database/schema.sql (sinh bởi scripts/build_schema_sql.py) phải luôn cho ra đúng schema mà migration của app tạo.

Phần dùng PostgreSQL chạy trong hai schema tạm của DB test (TEST_DATABASE_URL), không đụng tới bảng của test khác.
"""
import importlib.util
import os

import pytest

from app.config import BASE_DIR

URL = os.environ.get("TEST_DATABASE_URL")
SCHEMA_SQL = BASE_DIR / "database" / "schema.sql"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_schema_sql", BASE_DIR / "scripts" / "build_schema_sql.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_schema_sql_is_regenerated_from_every_migration():
    text = SCHEMA_SQL.read_text(encoding="utf-8")
    assert text == load_builder().render(), "chạy: python scripts/build_schema_sql.py"
    for path in sorted((BASE_DIR / "database" / "migrations").glob("*.sql")):
        assert f"VALUES ('{path.name}')" in text


def test_create_database_script_takes_the_password_as_a_variable():
    text = (BASE_DIR / "database" / "create_database.sql").read_text(encoding="utf-8")
    assert ":'db_password'" in text and "%L" in text  # mật khẩu không viết sẵn trong tệp, được trích dẫn an toàn


@pytest.mark.skipif(not URL, reason="cần TEST_DATABASE_URL")
def test_schema_sql_builds_the_same_schema_as_the_migrations_and_the_app_migrates_nothing_after_it():
    import psycopg
    from psycopg.conninfo import make_conninfo

    from app.db import create_pool, migrate

    def pool_in(schema):
        return create_pool(make_conninfo(URL, options=f"-c search_path={schema}"))

    def catalog(conn, schema):
        def norm(value):
            return None if value is None else str(value).replace(f"{schema}.", "")

        columns = conn.execute(
            "SELECT table_name, column_name, data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_schema = %s ORDER BY 1, 2", (schema,)).fetchall()
        constraints = conn.execute(
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE connamespace = %s::regnamespace ORDER BY 1, 2", (schema,)).fetchall()
        indexes = conn.execute(
            "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = %s ORDER BY 1, 2", (schema,)).fetchall()
        return [tuple(norm(v) for v in row) for row in columns + constraints + indexes]

    with psycopg.connect(URL, autocommit=True) as conn:
        for schema in ("t_schema_mig", "t_schema_sql"):
            conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            conn.execute(f"CREATE SCHEMA {schema}")
        try:
            pool = pool_in("t_schema_mig")
            try:
                assert len(migrate(pool)) >= 10
            finally:
                pool.close()

            conn.execute("SET search_path TO t_schema_sql")
            conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
            with pytest.raises(psycopg.errors.RaiseException):  # chạy lần hai trên DB đã có bảng: dừng ngay, không đổi gì
                conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
            conn.execute("ROLLBACK")
            conn.execute("SET search_path TO public")

            pool = pool_in("t_schema_sql")
            try:
                assert migrate(pool) == []  # web app khởi động trên DB dựng từ schema.sql: không chạy lại migration nào
            finally:
                pool.close()

            assert catalog(conn, "t_schema_sql") == catalog(conn, "t_schema_mig")
            assert len(catalog(conn, "t_schema_sql")) > 50
        finally:
            for schema in ("t_schema_mig", "t_schema_sql"):
                conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
