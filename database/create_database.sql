-- =====================================================================================================================
-- Tạo tài khoản (role) và database cho web app. Chạy MỘT lần bằng tài khoản quản trị PostgreSQL (postgres):
--
--     psql -U postgres -v db_password='MAT_KHAU_MANH' -f database/create_database.sql
--
-- Tùy chọn: -v db_user=review -v db_name=review (mặc định đều là "review"). Chạy lại không sao: role/database đã có
-- thì bỏ qua (mật khẩu của role đã có KHÔNG bị đổi). Sau đó tạo bảng bằng một trong hai cách:
--   (1) để web app tự chạy migration khi khởi động (mặc định), hoặc
--   (2) psql -v ON_ERROR_STOP=1 -U review -d review -f database/schema.sql
-- Dùng docker compose thì không cần tệp này: container postgres tự tạo role và DB theo POSTGRES_USER/POSTGRES_DB.
-- =====================================================================================================================

\set ON_ERROR_STOP on

\if :{?db_password}
\else
    \echo 'Thiếu mật khẩu. Chạy lại với: -v db_password=...'
    \quit
\endif
\if :{?db_user}
\else
    \set db_user review
\endif
\if :{?db_name}
\else
    \set db_name review
\endif

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'db_user', :'db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'db_user')
\gexec

-- template0 + UTF8: tiếng Việt lưu và so sánh đúng, không phụ thuộc mã hóa mặc định của máy chủ
SELECT format('CREATE DATABASE %I OWNER %I ENCODING %L TEMPLATE template0', :'db_name', :'db_user', 'UTF8')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name')
\gexec

\connect :"db_name"

-- PostgreSQL 15+: chỉ chủ schema public được tạo bảng trong đó. Giao cho tài khoản của web app.
ALTER SCHEMA public OWNER TO :"db_user";
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"db_name" TO :"db_user";

\echo 'Xong: đã có role' :'db_user' 'và database' :'db_name'
