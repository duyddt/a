# ADR-002: Tách phần AI thành service riêng, gọi qua HTTP

- Trạng thái: Đã chấp nhận (2026-11-29)
- Liên quan: `ai_services/README.md`, `deploy/README.md`, `docs/bao-cao-hieu-nang-tach-service-ai.md`

## Bối cảnh

Trước đây, toàn bộ hệ thống nằm trong một package `app/`:
- route web và giao diện;
- nghiệp vụ thẩm định;
- phần AI:
  - OCR Tesseract/Gemini (`pdf_parser.py`, phần OCR của `page_words.py`);
  - tách cấu trúc Điều/Khoản/Điểm (`legal_parser.py`).

OCR chạy ngay trong tiến trình web, nên có ba vấn đề:

1. Image web phải kèm Tesseract (thêm khoảng 150 MB). Mọi máy chạy web đều phải có OCR, nếu không thì PDF scan bị từ chối.
2. Đổi model (ví dụ OCR chạy GPU, phân loại cấu trúc bằng học sâu) là phải sửa, build và triển khai lại web app.
3. OCR chiếm CPU/RAM ngay trong tiến trình phục vụ người soát. Không giới hạn riêng được, và không chuyển được sang máy khác.

Nhóm cần đưa hệ thống lên server và để phần AI phát triển độc lập.

## Quyết định

- Phần AI chuyển sang `ai_services/document_ai`. Đây là một FastAPI riêng ở cổng 8001, không đụng tới DB, có 3 API:
  - `GET /health`;
  - `POST /v1/documents/extract`;
  - `POST /v1/pages/words`.
- Web app (`web_app/`) chỉ gọi qua HTTP bằng `web_app/backend/app/clients/ai_client.py`.
- Hợp đồng dữ liệu dùng chung nằm ở `shared/legal_contracts`: `LegalDocument`, `LegalUnit`, quy ước tên tệp.
- Các phần sau ở lại web app vì chạy theo từng lượt xem hoặc gắn với DB:
  - so khớp PDF mẫu;
  - lưu toạ độ từ (`page_words`);
  - tô vàng (`highlight.py`);
  - dựng ảnh trang;
  - thang đo CER/WER/UEM/SFI.
- Web app chỉ lo giao tiếp HTTP với service AI:
  - service AI không chạy thì việc tải PDF không kèm `document.json` bị từ chối kèm lý do; mọi việc khác vẫn chạy;
  - kết quả `/health` được nhớ 30 giây, để xem trang không phải hỏi lại mỗi lần.
- Bảo vệ service AI:
  - Docker Compose chỉ `expose` cổng 8001 trong mạng nội bộ;
  - tùy chọn `AI_SERVICE_TOKEN` (Bearer).
- Frontend giữ Jinja2 + HTMX, chỉ tách thư mục `web_app/frontend`. Không viết lại thành SPA.

## Phương án đã cân nhắc

| Phương án | Vì sao không chọn |
|---|---|
| Giữ một tiến trình, chỉ tách thư mục (gọi hàm trực tiếp) | Không giải quyết được vấn đề 1 và 3. Đổi model vẫn phải build lại web. |
| Hàng đợi (Redis/Celery) giữa web và AI | Thêm một hạ tầng phải vận hành. Lượng tải hiện tại (một nhóm nhỏ, vài văn bản mỗi ngày) chưa cần. Có thể thêm sau mà không đổi API `v1`. |
| gRPC | Thêm công cụ sinh mã. JSON qua HTTP đủ nhanh: chi phí gọi rất nhỏ so với thời gian OCR. |

## Hệ quả

- Tốt:
  - Image web nhỏ hơn (303 MB, trước là 453 MB).
  - Web không còn chạy OCR: lúc đo, tiến trình web dùng tối đa khoảng 0,7 nhân CPU, trước là 4,6 nhân.
  - Giới hạn được CPU/RAM của AI (`AI_CPUS`, `AI_MEMORY`) để web luôn mượt.
  - Chuyển được AI sang máy có GPU chỉ bằng `DOCKER_AI_SERVICE_URL`.
  - Thêm model không phải động vào web.
- Chi phí:
  - Thêm một service phải chạy và theo dõi.
  - Thời gian tải lên tăng thêm phần gửi PDF qua mạng nội bộ (đo được khoảng 0,1 giây trên 12 giây).
  - Chạy local cần 2 tiến trình (hoặc dùng Docker cho service AI).
- Hai bên phải cùng đổi hằng `ENGINE` (tên cách OCR ra toạ độ) khi đổi engine OCR. Ghi chú đã đặt ở cả hai tệp.
