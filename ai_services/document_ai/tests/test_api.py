"""API HTTP của service AI (document_ai/main.py): hợp đồng mà web app (app/clients/ai_client.py) dựa vào."""
import io

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

from document_ai import main
from document_ai.ocr import gemini, tesseract
from document_ai.ocr.words import ENGINE, Word

LAW_PAGE = ("QUỐC HỘI\nLuật số: 48/2024/QH15\nLUẬT\nTHUẾ GIÁ TRỊ GIA TĂNG\n"
            "Điều 1. Phạm vi điều chỉnh\nLuật này quy định về thuế giá trị gia tăng.\n"
            "Điều 2. Đối tượng chịu thuế\nHàng hóa, dịch vụ dùng cho sản xuất.\n")
BOXES = (Word("Điều", (0.1, 0.1, 0.2, 0.12), 0), Word("1.", (0.21, 0.1, 0.24, 0.12), 0))


def blank_pdf(pages: int) -> bytes:
    pdf = pdfium.PdfDocument.new()
    try:
        for index in range(pages):
            pdf.new_page(595 + index, 842)
        buffer = io.BytesIO()
        pdf.save(buffer)
    finally:
        pdf.close()
    return buffer.getvalue()


@pytest.fixture
def ocr(monkeypatch):
    """Tesseract giả: trả LAW_PAGE và BOXES cho mọi trang, ghi lại kích thước ảnh nhận được."""
    calls = []
    monkeypatch.setattr(tesseract, "tesseract_ready", lambda: True)
    monkeypatch.setattr(tesseract, "ocr_image", lambda image: calls.append(image.size) or (LAW_PAGE, BOXES))
    monkeypatch.setattr(gemini, "gemini_key", lambda: "")
    monkeypatch.delenv("AI_SERVICE_TOKEN", raising=False)
    return calls


@pytest.fixture
def no_ocr(monkeypatch):
    monkeypatch.setattr(tesseract, "tesseract_ready", lambda: False)
    monkeypatch.setattr(gemini, "gemini_key", lambda: "")
    monkeypatch.delenv("AI_SERVICE_TOKEN", raising=False)


client = TestClient(main.app)


def test_health_reports_the_engines_and_the_word_engine(ocr):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["engines"] == {"tesseract": True, "gemini": False}
    assert body["words_engine"] == ENGINE and body["ocr_workers"] >= 1


def test_health_without_any_engine_says_so(no_ocr):
    assert client.get("/health").json()["status"] == "no-ocr"


def test_extract_returns_the_document_and_word_boxes_of_ocred_pages(ocr):
    response = client.post("/v1/documents/extract", data={"filename": "L48_2024_QH15.pdf"},
                           files={"pdf": ("upload.pdf", blank_pdf(2), "application/pdf")})
    assert response.status_code == 200
    body = response.json()
    assert body["document"]["document_id"] == "L48_2024_QH15"
    assert [unit["unit_id"] for unit in body["document"]["legal_units"]][:2] == ["L48_2024_QH15_D1", "L48_2024_QH15_D2"]
    assert body["page_words"] == {"1": [["Điều", 0.1, 0.1, 0.2, 0.12, 0], ["1.", 0.21, 0.1, 0.24, 0.12, 0]],
                                  "2": [["Điều", 0.1, 0.1, 0.2, 0.12, 0], ["1.", 0.21, 0.1, 0.24, 0.12, 0]]}
    assert body["words_engine"] == ENGINE and len(ocr) == 2


def test_extract_takes_the_document_id_from_the_uploaded_name_when_no_filename_is_given(ocr):
    body = client.post("/v1/documents/extract", files={"pdf": ("ND9_2026.pdf", blank_pdf(1), "application/pdf")}).json()
    assert body["document"]["document_id"] == "ND9_2026"


def test_scan_without_ocr_is_a_422_with_the_reason(no_ocr):
    response = client.post("/v1/documents/extract", files={"pdf": ("SCAN.pdf", blank_pdf(1), "application/pdf")})
    assert response.status_code == 422 and response.json()["code"] == "no_text" and "OCR" in response.json()["detail"]


@pytest.mark.parametrize("content", [b"not a pdf", b"%PDF-1.7 broken"])
def test_bad_files_are_a_400(ocr, content):
    response = client.post("/v1/documents/extract", files={"pdf": ("x.pdf", content, "application/pdf")})
    assert response.status_code == 400


def test_token_is_required_when_configured(ocr, monkeypatch):
    monkeypatch.setenv("AI_SERVICE_TOKEN", "bi-mat")
    files = {"pdf": ("L48_2024_QH15.pdf", blank_pdf(1), "application/pdf")}
    assert client.post("/v1/documents/extract", files=files).status_code == 401
    assert client.post("/v1/documents/extract", files=files, headers={"Authorization": "Bearer sai"}).status_code == 401
    assert client.post("/v1/documents/extract", files=files, headers={"Authorization": "Bearer bi-mat"}).status_code == 200
    assert client.get("/health").status_code == 200  # kiểm tra sức khỏe không cần khóa


def test_page_words_ocrs_only_the_requested_pages_at_200_dpi(ocr):
    response = client.post("/v1/pages/words", data={"pages": "2"}, files={"pdf": ("x.pdf", blank_pdf(3), "application/pdf")})
    assert response.status_code == 200
    assert list(response.json()["page_words"]) == ["2"] and len(ocr) == 1
    assert ocr[0][0] == round(596 * 200 / 72)  # trang 2 (rộng 596pt), ảnh 200 DPI như lúc nhập văn bản


@pytest.mark.parametrize(("pages", "status"), [("9", 400), ("a,b", 400), ("", 400)])
def test_page_words_rejects_bad_page_lists(ocr, pages, status):
    response = client.post("/v1/pages/words", data={"pages": pages}, files={"pdf": ("x.pdf", blank_pdf(2), "application/pdf")})
    assert response.status_code in (status, 422)


def test_page_words_without_tesseract_is_a_503(no_ocr):
    response = client.post("/v1/pages/words", data={"pages": "1"}, files={"pdf": ("x.pdf", blank_pdf(1), "application/pdf")})
    assert response.status_code == 503 and "Tesseract" in response.json()["detail"]
