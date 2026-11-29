"""Cấu hình từ biến môi trường (và file `.env` ở gốc dự án nếu có). Không có mật khẩu hay khóa nào trong mã nguồn.

Thứ tự ưu tiên: biến môi trường của tiến trình > file `.env` > giá trị mặc định.
Đường dẫn tương đối (DATA_DIR, STORAGE_DIR, AUTO_IMPORT_DIR) tính từ thư mục gốc dự án, nên chạy lệnh
từ thư mục nào cũng cho cùng kết quả.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# web_app/backend/app/config.py -> gốc dự án là parents[3]. Docker image giữ nguyên bố cục này dưới /srv.
BASE_DIR = Path(__file__).resolve().parents[3]
FRONTEND_DIR = BASE_DIR / "web_app" / "frontend"  # templates/ (Jinja2) và static/ (CSS, JS, font, hướng dẫn)
MIGRATIONS_DIR = BASE_DIR / "database" / "migrations"
ENV_FILE = BASE_DIR / ".env"
DEFAULT_AI_SERVICE_URL = "http://127.0.0.1:8001"


@dataclass(frozen=True)
class Settings:
    data_dir: Path  # chế độ thư mục file: database/data/<document_id>/{source.pdf,document.json}
    storage_dir: Path  # bộ đệm (source.pdf chép từ PostgreSQL, ảnh trang dựng khi xem) và khóa ký phiên tự sinh
    conninfo: str | None  # chuỗi kết nối PostgreSQL; None = chế độ thư mục file
    auto_import_dir: Path | None  # nếu có, mỗi lần khởi động nhập mọi thư mục con của nó (nhập lại không tạo trùng)
    secret_key: str | None = None  # None: tự sinh một lần và lưu ở storage_dir/.secret_key
    admin_username: str = "admin"
    # ADMIN_PASSWORD. None: lần đầu tạo admin với mật khẩu ngẫu nhiên ghi vào storage_dir/initial_admin_password.txt,
    # sau đó không bao giờ tự đặt lại. Có giá trị: mỗi lần khởi động mật khẩu admin được đặt theo giá trị này.
    admin_password: str | None = None
    db_connect_timeout: float = 10.0  # giây chờ PostgreSQL khi khởi động trước khi chuyển sang chế độ chỉ xem
    session_max_age: int = 14 * 24 * 3600  # thời hạn phiên đăng nhập (giây)
    # service AI (ai_services/document_ai): OCR và tách cấu trúc khi tải lên PDF không kèm document.json
    ai_service_url: str = DEFAULT_AI_SERVICE_URL
    ai_service_token: str | None = None  # AI_SERVICE_TOKEN, gửi dạng "Authorization: Bearer ..."
    ai_service_timeout: float = 900.0  # giây chờ một văn bản (OCR văn bản scan 100 trang mất vài phút)


def read_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    """Đọc file .env dạng KEY=VALUE (bỏ dòng trống, dòng # và dấu nháy bao quanh). Không có file thì trả {}."""
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _resolve(value: str | None, default: Path) -> Path:
    if not value:
        return default
    path = Path(value).expanduser()
    return path if path.is_absolute() else (BASE_DIR / path)


def load_settings(environ: Mapping[str, str] | None = None, env_file: Path | None = ENV_FILE) -> Settings:
    env: dict[str, str] = read_env_file(env_file) if env_file else {}
    env.update(os.environ if environ is None else environ)

    def get(name: str) -> str | None:
        value = env.get(name)
        return value.strip() if value and value.strip() else None

    conninfo = get("DATABASE_URL")
    if conninfo is None and get("POSTGRES_HOST"):
        from psycopg.conninfo import make_conninfo  # tự escape ký tự đặc biệt trong mật khẩu

        conninfo = make_conninfo(
            host=get("POSTGRES_HOST"),
            port=get("POSTGRES_PORT") or "5432",
            dbname=get("POSTGRES_DB") or "review",
            user=get("POSTGRES_USER") or "review",
            password=env.get("POSTGRES_PASSWORD", ""),
        )
    auto = get("AUTO_IMPORT_DIR")
    try:
        timeout = float(get("DB_CONNECT_TIMEOUT") or 10)
    except ValueError:
        timeout = 10.0
    try:
        session_days = float(get("SESSION_DAYS") or 14)
    except ValueError:
        session_days = 14.0
    try:
        ai_timeout = float(get("AI_SERVICE_TIMEOUT") or 900)
    except ValueError:
        ai_timeout = 900.0
    return Settings(
        data_dir=_resolve(get("DATA_DIR"), BASE_DIR / "database" / "data"),
        storage_dir=_resolve(get("STORAGE_DIR"), BASE_DIR / "storage"),
        conninfo=conninfo,
        auto_import_dir=_resolve(auto, BASE_DIR) if auto else None,
        secret_key=get("SECRET_KEY"),
        admin_username=get("ADMIN_USERNAME") or "admin",
        admin_password=get("ADMIN_PASSWORD"),
        db_connect_timeout=max(1.0, timeout),
        session_max_age=max(3600, int(session_days * 24 * 3600)),
        ai_service_url=(get("AI_SERVICE_URL") or DEFAULT_AI_SERVICE_URL).rstrip("/"),
        ai_service_token=get("AI_SERVICE_TOKEN"),
        ai_service_timeout=max(10.0, ai_timeout),
    )
