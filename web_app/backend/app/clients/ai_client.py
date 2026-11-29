"""Gọi service AI (ai_services/document_ai) qua HTTP: OCR, tách Điều → Khoản → Điểm, toạ độ từng từ.

Web app không tự chạy OCR hay model nào: mọi phần AI nằm ở service riêng, đổi/nâng cấp model không phải sửa web app.
Cấu hình: AI_SERVICE_URL (mặc định http://127.0.0.1:8001), AI_SERVICE_TOKEN, AI_SERVICE_TIMEOUT (giây).

Service AI không chạy hoặc lỗi thì báo AIServiceError với lý do đọc được; web app vẫn chạy bình thường (PDF kèm
document.json và PDF trùng văn bản mẫu vẫn nhập được, tô sáng dùng toạ độ đã lưu hoặc ước lượng theo bố cục).
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
import uuid

log = logging.getLogger("review-app")

HEALTH_TTL = 30.0  # giây nhớ kết quả /health, để mỗi lần xem trang không phải hỏi lại service AI
HEALTH_TIMEOUT = 3.0
WORDS_TIMEOUT = 120.0  # OCR vài trang để lấy toạ độ chữ


class AIServiceError(Exception):
    """Lỗi khi gọi service AI. `unavailable`: không kết nối được (service tắt, sai địa chỉ, quá thời gian chờ)."""

    def __init__(self, message: str, *, unavailable: bool = False, status: int | None = None):
        super().__init__(message)
        self.unavailable = unavailable
        self.status = status


def _settings():
    from app.config import load_settings

    return load_settings()


def _multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + value.encode() + b"\r\n")
    for name, (filename, content, ctype) in files.items():
        safe = filename.replace('"', "_").replace("\r", "_").replace("\n", "_")
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{safe}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _send(method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
    """Gửi một yêu cầu HTTP, trả (mã trạng thái, nội dung). Lỗi kết nối thì để urllib ném lỗi.

    Tách riêng để test thay bằng app FastAPI của service AI chạy ngay trong tiến trình test."""
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _call(method: str, path: str, *, fields=None, files=None, timeout: float | None = None) -> dict:
    settings = _settings()
    url = settings.ai_service_url + path
    headers = {"Accept": "application/json"}
    if settings.ai_service_token:
        headers["Authorization"] = f"Bearer {settings.ai_service_token}"
    body = None
    if fields is not None or files is not None:
        body, headers["Content-Type"] = _multipart(fields or {}, files or {})
    try:
        status, raw = _send(method, url, body, headers, timeout or settings.ai_service_timeout)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        _remember_health(None)
        reason = getattr(exc, "reason", exc)
        log.warning("Không gọi được service AI %s: %s", url, reason)
        raise AIServiceError(
            f"Service AI chưa sẵn sàng (không kết nối được tới {settings.ai_service_url}) nên chưa OCR / tách được cấu "
            "trúc PDF không kèm document.json. Hãy bật service AI rồi tải lại, hoặc tải kèm document.json.",
            unavailable=True) from exc
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        data = {}
    if status >= 400:
        detail = data.get("detail") if isinstance(data, dict) else None
        if not isinstance(detail, str):
            detail = f"service AI trả lỗi HTTP {status}"
        raise AIServiceError(detail, status=status)
    return data


# ---------------------------------------------------------------- /health (có nhớ tạm)

_health_lock = threading.Lock()
_health: tuple[float, dict | None] = (0.0, None)


def _remember_health(value: dict | None) -> None:
    global _health
    with _health_lock:
        _health = (time.monotonic(), value)


def health(max_age: float = HEALTH_TTL) -> dict | None:
    """Kết quả GET /health của service AI; None nếu không kết nối được. Nhớ trong `max_age` giây."""
    with _health_lock:
        checked, value = _health
    if checked and time.monotonic() - checked < max_age:
        return value
    try:
        value = _call("GET", "/health", timeout=HEALTH_TIMEOUT)
    except AIServiceError:
        value = None
    _remember_health(value)
    return value


def words_available() -> bool:
    """Service AI đang chạy và có Tesseract (engine duy nhất cho toạ độ từng từ)."""
    found = health()
    return bool(found and (found.get("engines") or {}).get("tesseract"))


# ---------------------------------------------------------------- các lệnh


def _page_rows(data: dict) -> dict[int, list]:
    return {int(page): rows for page, rows in (data.get("page_words") or {}).items()}


def extract(pdf_bytes: bytes, filename: str) -> tuple[dict, dict[int, list], str | None]:
    """(document.json dạng dict, {số trang: [[chữ, trái, trên, phải, dưới, dòng], ...]}, tên engine toạ độ)."""
    data = _call("POST", "/v1/documents/extract", fields={"filename": filename},
                 files={"pdf": (filename or "document.pdf", pdf_bytes, "application/pdf")})
    document = data.get("document")
    if not isinstance(document, dict):
        raise AIServiceError("Service AI trả kết quả không đúng định dạng (thiếu document)")
    return document, _page_rows(data), data.get("words_engine")


def page_words(pdf_bytes: bytes, pages: list[int]) -> tuple[dict[int, list], str | None]:
    """Toạ độ từng từ của các trang (đánh số từ 1) của PDF: ({số trang: hàng toạ độ}, tên engine)."""
    data = _call("POST", "/v1/pages/words", fields={"pages": ",".join(str(p) for p in pages)},
                 files={"pdf": ("pages.pdf", pdf_bytes, "application/pdf")},
                 timeout=max(WORDS_TIMEOUT, 15.0 * len(pages)))
    return _page_rows(data), data.get("words_engine")
