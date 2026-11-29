# Web app: backend FastAPI + giao diện (web_app/frontend). Không cài OCR: mọi phần AI gọi sang service ai.
# Build từ thư mục gốc dự án (cần shared/ và database/):  docker build -f web_app/backend/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/srv/web_app/backend:/srv/shared

COPY web_app/backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Giữ đúng bố cục thư mục của dự án dưới /srv: app tìm giao diện và migration theo đường dẫn tương đối với gốc dự án
COPY shared /srv/shared
COPY database/migrations /srv/database/migrations
COPY web_app/frontend /srv/web_app/frontend
COPY web_app/backend/app /srv/web_app/backend/app
COPY scripts /srv/scripts
WORKDIR /srv/web_app/backend

# Chạy bằng tài khoản thường (không phải root); /storage chứa bộ đệm ảnh trang và khóa ký phiên
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /storage \
    && chown appuser:appuser /storage
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
# Sau reverse proxy (nginx): đặt FORWARDED_ALLOW_IPS (uvicorn tự đọc) để nhận đúng IP người dùng và https, xem deploy/README.md
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
