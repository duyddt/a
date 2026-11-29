import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "data"  # văn bản mẫu 3 trang, nội dung giữ chỗ
SAMPLE_DIR = FIXTURES / "ND254_2026"


@pytest.fixture
def data_dir(tmp_path):
    """Bản sao của tests/fixtures/data để test không ghi ảnh trang vào repo."""
    target = tmp_path / "data"
    shutil.copytree(FIXTURES, target, ignore=shutil.ignore_patterns("pages"))
    return target


@pytest.fixture
def sample_pdf() -> bytes:
    return (SAMPLE_DIR / "source.pdf").read_bytes()


@pytest.fixture
def sample_json() -> bytes:
    return (SAMPLE_DIR / "document.json").read_bytes()


# ---------------------------------------------------------------- service AI (ai_services/document_ai)


@pytest.fixture(autouse=True)
def ai_service_offline(monkeypatch):
    """Mặc định test KHÔNG gọi service AI thật nào (kể cả khi máy đang chạy một service ở cổng 8001):
    trỏ tới cổng không có gì nghe và xóa kết quả /health đã nhớ."""
    from app.clients import ai_client

    monkeypatch.setenv("AI_SERVICE_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("AI_SERVICE_TOKEN", raising=False)
    ai_client._health = (0.0, None)
    yield
    ai_client._health = (0.0, None)


class AiService:
    """Service AI thật (document_ai.main.app) chạy ngay trong tiến trình test; web app gọi tới nó qua ai_client như
    qua HTTP. `ocr` thay Tesseract: hàm (ảnh) -> (chữ, các từ); None = máy không có OCR nào."""

    def __init__(self, monkeypatch):
        from fastapi.testclient import TestClient

        from app.clients import ai_client
        from document_ai import main as ai_main
        from document_ai.ocr import gemini, tesseract

        self.calls: list[tuple[str, str]] = []
        self.ocr = None
        self.client = TestClient(ai_main.app)
        monkeypatch.setattr(tesseract, "tesseract_ready", lambda: self.ocr is not None)
        monkeypatch.setattr(tesseract, "ocr_image", lambda image: self.ocr(image))
        monkeypatch.setattr(gemini, "gemini_key", lambda: "")
        monkeypatch.setenv("AI_SERVICE_URL", "http://ai-service.test")

        def send(method, url, body, headers, timeout):
            path = url.removeprefix("http://ai-service.test")
            self.calls.append((method, path))
            response = self.client.request(method, path, content=body, headers=headers)
            return response.status_code, response.content

        monkeypatch.setattr(ai_client, "_send", send)


@pytest.fixture
def ai_service(monkeypatch):
    return AiService(monkeypatch)
