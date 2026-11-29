# Cơ sở dữ liệu (PostgreSQL 16)

| Tệp | Dùng khi nào |
|---|---|
| `create_database.sql` | Tạo role và database trên một PostgreSQL có sẵn, chạy bằng tài khoản `postgres`. Docker Compose không cần tệp này. |
| `schema.sql` | Dựng sẵn toàn bộ bảng trên DB trống bằng `psql`. Tệp sinh tự động từ `migrations/`, không sửa tay. |
| `migrations/NNN_*.sql` | Nguồn gốc của schema. Web app tự chạy các tệp chưa áp dụng mỗi lần khởi động và ghi tên vào `schema_migrations`. |
| `data/<MÃ_VĂN_BẢN>/` | Văn bản mẫu đã soát: `source.pdf`, `document.json`, `ocr_pages/`. Nhập vào DB bằng `python -m app.cli import-dir database/data/<MÃ>` hoặc `AUTO_IMPORT_DIR=database/data`; Docker Compose gắn thư mục này vào `/seed` và tự nhập khi khởi động. Web app cũng so PDF tải lên với các `source.pdf` ở đây (khớp từng byte thì dùng luôn `document.json`, không gọi service AI). Thư mục con `pages/`, `words/` là bộ đệm, không commit. |

## Tạo database trên server

```bash
psql -U postgres -v db_password='MAT_KHAU_MANH' -f database/create_database.sql
# tùy chọn: -v db_user=review -v db_name=review   (mặc định "review")

# tùy chọn: dựng bảng ngay, không chờ web app khởi động
psql -v ON_ERROR_STOP=1 -U review -d review -f database/schema.sql
```

Đặt chuỗi kết nối cho web app: `DATABASE_URL=postgresql://review:MAT_KHAU_MANH@<máy>:5432/review`.

- `create_database.sql` chạy lại được: role hoặc database đã có thì bỏ qua, và không đổi mật khẩu.
- `schema.sql` chạy trong một giao dịch. Nếu DB đã có bảng, tệp dừng ngay và không đổi gì. Vì `schema.sql` đã ghi tên các migration vào `schema_migrations`, web app khởi động sau đó sẽ không chạy lại migration nào.

## Thêm thay đổi schema

1. Thêm `migrations/011_<tên>.sql`. Không sửa migration đã áp dụng.
2. `python scripts/build_schema_sql.py` để sinh lại `schema.sql`.
3. `python -m pytest web_app/backend/tests/test_schema_sql.py`. Đặt `TEST_DATABASE_URL` để so schema dựng từ `schema.sql` với schema dựng bằng migration.

## Các bảng

| Bảng | Nội dung |
|---|---|
| `document`, `legal_unit` | Văn bản và các Điều/Khoản/Điểm, giữ thứ tự trong tệp |
| `document_pdf` | PDF gốc. PostgreSQL là nơi lưu duy nhất. |
| `review_event` | Lịch sử thẩm định, chỉ ghi thêm (trigger chặn UPDATE và DELETE). Cột `track` là bản riêng của từng người. |
| `reviewer_account`, `reviewer_progress` | Tài khoản, vai trò, mật khẩu băm PBKDF2; vị trí đang soát |
| `category`, `document_category` | Thư mục chủ đề và văn bản trong từng thư mục |
| `page_words` | Toạ độ từng từ OCR của trang scan, khóa theo SHA-256 của PDF |
| `workflow_event` | Phân công, Hoàn thành, Trả lại, Hoàn tất phê duyệt. Chỉ ghi thêm. |
| `schema_migrations` | Migration đã áp dụng |

## Sao lưu và khôi phục

Xem `deploy/README.md`, mục 4. Lệnh sao lưu: `pg_dump -Fc`. Lệnh khôi phục: `pg_restore --clean --if-exists`.
