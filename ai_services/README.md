# Service AI

Các service AI (OCR, model học máy / học sâu, thuật toán xử lý văn bản) đứng riêng với web app. Web app
(`web_app/backend/app/clients/ai_client.py`) chỉ gọi tới qua HTTP, nên đổi hay nâng cấp model không phải sửa hay build
lại web app. Mỗi service là một thư mục, có Dockerfile, requirements và test riêng.

| Service | Việc | Cổng |
|---|---|---|
| `document_ai/` | Đọc lớp chữ PDF, OCR trang scan (Tesseract 5 LSTM, model `vie`; Gemini tùy chọn), tách Điều → Khoản → Điểm, toạ độ từng từ để tô sáng | 8001 |

## document_ai

### Chạy

```powershell
# Từ thư mục gốc dự án. Cần chương trình Tesseract 5 kèm gói tiếng Việt 'vie', nếu không thì dùng Docker.
$env:PYTHONPATH = "ai_services/document_ai;shared"     # macOS/Linux: export PYTHONPATH=ai_services/document_ai:shared
python -m uvicorn document_ai.main:app --port 8001

# Hoặc bằng Docker (image đã có Tesseract + model tiếng Việt):
docker build -f ai_services/document_ai/Dockerfile -t document-ai .
docker run -d -p 127.0.0.1:8001:8001 document-ai
```

Test: `python -m pytest ai_services/document_ai/tests`. Test không cần Tesseract: OCR được thay bằng hàm giả.

### Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `OCR_WORKERS` | `min(4, số nhân CPU)` | Số trang OCR cùng lúc. Mỗi trang là một tiến trình tesseract một luồng. |
| `AI_MAX_JOBS` | `2` | Số văn bản xử lý cùng lúc; yêu cầu vượt quá phải chờ đến lượt. |
| `AI_SERVICE_TOKEN` | trống | Có giá trị thì mọi yêu cầu `/v1` phải gửi `Authorization: Bearer <token>`. Web app gửi cùng biến này. |
| `GEMINI_API_KEY` | trống | OCR dự phòng bằng Gemini. Ảnh trang được gửi ra máy chủ Google, nên chỉ bật khi được phép. |

### API (phiên bản `v1`)

Chỉ mở trong mạng nội bộ. Docker Compose dùng `expose`, không dùng `ports`. Tài liệu tương tác: `GET /docs`.

**`GET /health`** (không cần token)

```json
{"status": "ok", "version": "1", "engines": {"tesseract": true, "gemini": false},
 "ocr_workers": 4, "max_jobs": 2, "words_engine": "tesseract-vie-200dpi"}
```

`status` là `no-ocr` khi không có engine OCR nào. Lúc đó PDF có lớp chữ vẫn tách được, còn PDF scan thì bị từ chối.

**`POST /v1/documents/extract`**

- Gửi lên: multipart `pdf` (tệp PDF, tối đa 50 MB), `filename` (tùy chọn; quyết định `document_id`, ví dụ `ND254_2026.pdf` → `ND254_2026`).
- `200` trả về:

  ```json
  {
    "document": { "document_id": "ND254_2026", "document_no": "254/2026/NĐ-CP", "legal_units": [ ... ] },
    "page_words": { "5": [["Điều", 0.1, 0.1, 0.18, 0.115, 0], ...] },
    "words_engine": "tesseract-vie-200dpi",
    "engine": {"tesseract": true, "gemini": false},
    "seconds": 12.1
  }
  ```

  - `document` đúng hợp đồng `LegalDocument` trong `shared/legal_contracts`.
  - `page_words` chỉ có các trang đã OCR. Mỗi từ là `[chữ, trái, trên, phải, dưới, số dòng]`, toạ độ chuẩn hoá 0..1 theo trang.
- `422` `{"code": "no_text", "detail": "..."}`: không đọc được chữ nào (bản scan và không có OCR).
- `400`: tệp không phải PDF, hoặc PDF hỏng.
- `401`: sai token.
- `413`: tệp quá 50 MB.

**`POST /v1/pages/words`**

- Gửi lên: multipart `pdf`, `pages` = `"1,3,5"`.
- `200` trả về `{"page_words": {"1": [...]}, "words_engine": "..."}`.
- Cần Tesseract, thiếu thì trả `503`.
- Web app gọi API này khi người soát mở một trang scan chưa có toạ độ từ. Nó chỉ gửi trang đó, cắt thành PDF một trang. Lệnh `python -m app.cli page-words` cũng gọi API này.

### Thay hoặc thêm model

- **Engine OCR mới** (ví dụ VietOCR / PaddleOCR chạy GPU):
  1. Thêm `document_ai/ocr/<tên>.py`.
  2. Gọi engine đó trong `ocr_page_image()` và `engines()` (`document_ai/ocr/__init__.py`).
  3. Nếu engine trả toạ độ từng từ, đổi `ENGINE` trong `document_ai/ocr/words.py` và cả `ENGINE` trong `web_app/backend/app/services/page_words.py`. Web app sẽ coi toạ độ cũ là hết hạn và OCR lại khi cần.
- **Bộ tách cấu trúc bằng học máy** (ví dụ PhoBERT phân loại dòng): thay `parse_legal_document` trong `pipeline.py`. Đầu ra vẫn là `LegalDocument`.
- **Service AI mới** (ví dụ hỏi đáp pháp lý): tạo thư mục mới cạnh `document_ai/` với Dockerfile riêng, thêm vào `docker-compose.yml`, và thêm một client trong `web_app/backend/app/clients/`.

Giữ nguyên hợp đồng API `v1`. Thay đổi không tương thích thì mở `/v2`.
