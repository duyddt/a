"""Sinh database/schema.sql: toàn bộ schema (ghép các migration theo thứ tự) kèm ghi tên vào schema_migrations.

    python scripts/build_schema_sql.py          # ghi lại database/schema.sql
    python scripts/build_schema_sql.py --check  # chỉ kiểm tra tệp đã khớp với database/migrations/ chưa

Chạy lại mỗi khi thêm migration. Web app vẫn tự chạy migration khi khởi động (app/db.py); schema.sql dùng để dựng
sẵn DB trống trên server (psql) hoặc để đọc toàn bộ cấu trúc ở một chỗ. Test test_schema_sql.py kiểm tra cả hai cách
cho ra cùng một schema.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "database" / "migrations"
OUT = ROOT / "database" / "schema.sql"

HEADER = """\
-- =====================================================================================================================
-- Schema PostgreSQL của web app thẩm định dữ liệu pháp lý. TỆP SINH TỰ ĐỘNG từ database/migrations/ bằng
-- scripts/build_schema_sql.py: không sửa tay, hãy thêm migration mới rồi chạy lại script.
--
-- Chỉ dùng cho DB TRỐNG (đã tạo bằng database/create_database.sql):
--     psql -v ON_ERROR_STOP=1 -U review -d review -f database/schema.sql
-- Cả tệp chạy trong một giao dịch. Các migration được ghi vào schema_migrations nên khi web app khởi động sẽ
-- không chạy lại migration nào. Không chạy tệp này thì web app cũng tự tạo đủ bảng ở lần khởi động đầu.
-- =====================================================================================================================

BEGIN;

DO $guard$
BEGIN
    IF to_regclass('schema_migrations') IS NOT NULL OR to_regclass('document') IS NOT NULL THEN
        RAISE EXCEPTION 'DB đã có bảng: schema.sql chỉ dùng cho DB trống. DB đang chạy thì để web app tự migrate.';
    END IF;
END
$guard$;

CREATE TABLE schema_migrations (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"""


def render() -> str:
    parts = [HEADER]
    for path in sorted(MIGRATIONS.glob("*.sql")):
        body = path.read_text(encoding="utf-8").strip()
        parts.append(f"\n-- ---------------------------------------------------------------------------- {path.name}\n\n"
                     f"{body}\n\nINSERT INTO schema_migrations (version) VALUES ('{path.name}');\n")
    parts.append("\nCOMMIT;\n")
    return "".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="không ghi, trả mã 1 nếu schema.sql đã cũ")
    args = parser.parse_args()
    text = render()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("database/schema.sql chưa khớp database/migrations/: chạy python scripts/build_schema_sql.py", file=sys.stderr)
            return 1
        print("database/schema.sql khớp database/migrations/")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Đã ghi {OUT.relative_to(ROOT)} ({len(list(MIGRATIONS.glob('*.sql')))} migration)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
