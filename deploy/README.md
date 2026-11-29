# Đưa hệ thống lên server

Hệ thống gồm 3 service, chạy bằng Docker Compose (`docker-compose.yml` ở thư mục gốc):

```
Internet ──HTTPS──> nginx (trên server) ──> web  127.0.0.1:8080   FastAPI + giao diện Jinja/HTMX
                                              │
                                              ├──> db   (mạng nội bộ)   PostgreSQL 16: văn bản, PDF gốc, thẩm định, tài khoản
                                              └──> ai   (mạng nội bộ)   service AI: OCR Tesseract + tách Điều/Khoản/Điểm
```

Chỉ `web` mở cổng, và chỉ ở `127.0.0.1`. `db` và `ai` không có cổng ra ngoài.

## 1. Yêu cầu

| | Tối thiểu | Khuyến nghị |
|---|---|---|
| Hệ điều hành | Ubuntu 22.04/24.04 (hoặc Linux bất kỳ có Docker) | |
| CPU | 2 nhân | 4–8 nhân (OCR mỗi trang dùng một nhân) |
| RAM | 2 GB | 4–8 GB |
| Ổ đĩa | 10 GB | 20 GB trở lên (PDF gốc lưu trong PostgreSQL) |
| Phần mềm | Docker Engine 24+ có Compose v2, nginx, certbot | |

Không cần GPU. Service AI hiện chỉ dùng CPU.

## 2. Cài đặt lần đầu

```bash
# Docker (Ubuntu)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER   # đăng xuất rồi đăng nhập lại

# Mã nguồn
git clone <địa chỉ repo> /opt/review && cd /opt/review
cp .env.example .env
nano .env
```

Trong `.env`, bắt buộc đặt:

| Biến | Giá trị |
|---|---|
| `POSTGRES_PASSWORD` | mật khẩu mạnh, ví dụ sinh bằng `openssl rand -base64 24` |
| `SECRET_KEY` | `openssl rand -hex 32` (khóa ký phiên đăng nhập) |
| `AI_SERVICE_TOKEN` | `openssl rand -hex 24` (web app gửi khóa này khi gọi service AI) |
| `FORWARDED_ALLOW_IPS` | `*`: tin IP và `https` do nginx gửi (an toàn vì cổng 8080 chỉ mở cho 127.0.0.1) |

Nên đặt thêm:
- `ADMIN_PASSWORD`. Nếu để trống, lần đầu chạy hệ thống sinh mật khẩu ngẫu nhiên.
- `OCR_WORKERS`, `AI_CPUS`, `AI_MEMORY` theo cấu hình máy.

Giữ `APP_BIND=127.0.0.1`. Không bao giờ đưa `.env` lên Git.

```bash
docker compose up -d --build
docker compose ps                       # db, ai, web đều "running" / "healthy"
docker compose exec web cat /storage/initial_admin_password.txt   # nếu không đặt ADMIN_PASSWORD
curl -s http://127.0.0.1:8080/healthz
docker compose exec web python -c "import urllib.request;print(urllib.request.urlopen('http://ai:8001/health').read().decode())"
```

Đăng nhập bằng `admin`, đổi mật khẩu, rồi xóa tệp `initial_admin_password.txt`:

```bash
docker compose exec web rm /storage/initial_admin_password.txt
```

## 3. HTTPS bằng nginx

```bash
sudo apt install nginx certbot
sudo cp deploy/nginx/review.conf /etc/nginx/sites-available/review.conf
sudo sed -i 's/review.example.vn/ten-mien-cua-ban.vn/g' /etc/nginx/sites-available/review.conf
sudo mkdir -p /var/www/certbot
# Lấy chứng chỉ lần đầu: tạm chỉ bật khối server cổng 80, hoặc dùng: sudo certbot certonly --standalone -d ten-mien-cua-ban.vn
sudo ln -s /etc/nginx/sites-available/review.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Mở tường lửa cho 80 và 443, không mở 8080:

```bash
sudo ufw allow OpenSSH && sudo ufw allow 'Nginx Full' && sudo ufw enable
```

## 4. Cơ sở dữ liệu

Có hai cách:

- **Docker Compose (mặc định):** container `db` tự tạo role và database theo `POSTGRES_USER` và `POSTGRES_DB`. Web app tự chạy migration (`database/migrations/`) mỗi lần khởi động.
- **PostgreSQL có sẵn trên server** (không dùng container `db`):

  ```bash
  psql -U postgres -v db_password='MAT_KHAU_MANH' -f database/create_database.sql
  psql -v ON_ERROR_STOP=1 -U review -d review -f database/schema.sql      # tùy chọn: dựng sẵn toàn bộ bảng
  ```

  Sau đó đặt `DATABASE_URL=postgresql://review:...@<máy>:5432/review` cho service `web`.

  Chi tiết xem `database/README.md`.

### Sao lưu và khôi phục

```bash
# Sao lưu (nên đặt cron hằng ngày, chép tệp ra máy khác)
docker compose exec -T db pg_dump -U review -d review -Fc > backup/review_$(date +%F).dump

# Khôi phục vào DB trống
docker compose exec -T db pg_restore -U review -d review --clean --if-exists < backup/review_2026-11-29.dump
```

Volume `storage` chỉ là bộ đệm ảnh trang, kèm khóa ký phiên nếu không đặt `SECRET_KEY`. Mọi dữ liệu nằm trong PostgreSQL.

## 5. Cập nhật phiên bản

```bash
cd /opt/review
git pull
docker compose up -d --build     # web tự chạy migration mới khi khởi động
docker image prune -f
```

## 6. Vận hành

| Việc | Lệnh |
|---|---|
| Xem log | `docker compose logs -f web` / `docker compose logs -f ai` |
| Nhập cả thư mục PDF | chép vào `./database/data/...`, rồi `docker compose exec web python -m app.cli import-pdfs /seed/<thư mục>` |
| OCR bù toạ độ chữ cho văn bản scan cũ | `docker compose exec web python -m app.cli page-words` |
| Khởi động lại một service | `docker compose restart ai` |

Khi service AI tắt hoặc lỗi, web app vẫn chạy bình thường: xem văn bản, thẩm định, và tô sáng bằng toạ độ đã lưu. Chỉ việc tải lên PDF chưa kèm `document.json` bị từ chối kèm lý do "Service AI chưa sẵn sàng".

## 7. Tách service AI sang máy khác (ví dụ máy có GPU)

1. Trên máy AI:

   ```bash
   docker build -f ai_services/document_ai/Dockerfile -t document-ai .
   docker run -d -p <IP nội bộ>:8001:8001 -e AI_SERVICE_TOKEN=... document-ai
   ```

2. Trên máy web, trong `.env`, đặt `DOCKER_AI_SERVICE_URL=http://<IP nội bộ>:8001`, rồi bỏ service `ai` khỏi compose hoặc đặt `scale: 0`.

Chỉ mở cổng 8001 trong mạng nội bộ, và luôn đặt `AI_SERVICE_TOKEN`.
