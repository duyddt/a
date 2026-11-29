"""Luồng "chỉ tải lên PDF" phía web app (app/services/pdf_parser.py + app/clients/ai_client.py) và hàm khoảng cách
của thang đo. Phần OCR và tách cấu trúc nằm ở service AI: ai_services/document_ai/tests/test_pipeline.py.
"""
import io
import json
import random
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app.clients import ai_client
from app.services import pdf_parser
from app.services.models import ImportProblem
from app.services.pdf_parser import auto_build_json_from_pdf
from app.services.review import _edit_distance_seq

ROOT = Path(__file__).resolve().parents[3]  # gốc dự án (web_app/backend/tests/ -> ../../..)
LAW_PAGE = ("QUỐC HỘI\nLuật số: 48/2024/QH15\nLUẬT\nTHUẾ GIÁ TRỊ GIA TĂNG\n"
            "Điều 1. Phạm vi điều chỉnh\nLuật này quy định về thuế giá trị gia tăng.\n")


def blank_pdf(pages: int) -> bytes:
    """PDF toàn trang trắng, không có lớp chữ (như bản scan khi chưa OCR được)."""
    pdf = pdfium.PdfDocument.new()
    try:
        for _ in range(pages):
            pdf.new_page(595, 842)
        buffer = io.BytesIO()
        pdf.save(buffer)
    finally:
        pdf.close()
    return buffer.getvalue()


@pytest.fixture
def no_seed(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_parser, "_seed_dir", lambda: tmp_path)
    return tmp_path


# ---------------------------------------------------------------- L1: khớp văn bản mẫu chỉ vì trùng số trang

def test_pdf_with_same_page_count_as_a_seed_is_not_taken_for_that_seed(no_seed):
    seed = no_seed / "ND254_2026"
    (seed / "ocr_pages").mkdir(parents=True)
    for page in range(1, 4):
        (seed / "ocr_pages" / f"p{page:03d}.txt").write_text("PRINTED_PAGE: none\n\nx", encoding="utf-8")
    (seed / "document.json").write_bytes(b'{"seed": true}')
    other = blank_pdf(3)
    (seed / "source.pdf").write_bytes(other + b"%khac")

    assert pdf_parser._find_matching_seed_json(other) is None

    (seed / "source.pdf").write_bytes(other)  # đúng từng byte: vẫn nhận ra văn bản mẫu
    assert pdf_parser._find_matching_seed_json(other) == b'{"seed": true}'


# ---------------------------------------------------------------- gọi service AI


def test_pdf_matching_a_seed_never_calls_the_ai_service(no_seed, ai_service):
    seed = no_seed / "ND254_2026"
    seed.mkdir()
    pdf = blank_pdf(1)
    (seed / "source.pdf").write_bytes(pdf)
    (seed / "document.json").write_bytes(b'{"seed": true}')
    assert auto_build_json_from_pdf(pdf, "x.pdf") == b'{"seed": true}'
    assert ai_service.calls == []


def test_scan_is_ocred_by_the_ai_service_and_word_boxes_come_back(no_seed, ai_service):
    from app.services.page_words import Word

    boxes = (Word("Điều", (0.1, 0.1, 0.2, 0.12), 0), Word("1.", (0.21, 0.1, 0.24, 0.12), 0))
    ai_service.ocr = lambda image: (LAW_PAGE, boxes)
    words: dict = {}
    doc = json.loads(auto_build_json_from_pdf(blank_pdf(2), "L48_2024_QH15.pdf", words_out=words))
    assert ai_service.calls == [("POST", "/v1/documents/extract")]
    assert doc["document_id"] == "L48_2024_QH15" and doc["document_no"] == "48/2024/QH15"
    assert [unit["unit_id"] for unit in doc["legal_units"]][:1] == ["L48_2024_QH15_D1"]
    assert words == {1: boxes, 2: boxes}  # toạ độ của mọi trang đã OCR, đúng kiểu Word để Importer lưu


def test_scan_without_any_ocr_engine_is_refused_with_the_reason(no_seed, ai_service):
    with pytest.raises(ImportProblem) as caught:
        auto_build_json_from_pdf(blank_pdf(2), "SCAN_2026.pdf")
    assert caught.value.document_id == "SCAN_2026" and "OCR" in caught.value.problems[0]


def test_ai_service_down_refuses_the_upload_with_a_clear_reason(no_seed):
    with pytest.raises(ImportProblem) as caught:
        auto_build_json_from_pdf(blank_pdf(1), "SCAN_2026.pdf")
    assert "Service AI chưa sẵn sàng" in caught.value.problems[0] and "document.json" in caught.value.problems[0]
    assert ai_client.health() is None and not ai_client.words_available()


def test_ai_service_token_is_sent_and_checked(no_seed, ai_service, monkeypatch):
    ai_service.ocr = lambda image: (LAW_PAGE, ())
    monkeypatch.setenv("AI_SERVICE_TOKEN", "bi-mat")
    with pytest.raises(ImportProblem) as caught:
        monkeypatch.setattr(ai_client, "_settings", lambda: _settings_with_token("sai"))
        auto_build_json_from_pdf(blank_pdf(1), "L48_2024_QH15.pdf")
    assert "AI_SERVICE_TOKEN" in caught.value.problems[0]
    monkeypatch.setattr(ai_client, "_settings", lambda: _settings_with_token("bi-mat"))
    assert json.loads(auto_build_json_from_pdf(blank_pdf(1), "L48_2024_QH15.pdf"))["document_id"] == "L48_2024_QH15"


def _settings_with_token(token):
    from dataclasses import replace

    from app.config import load_settings

    return replace(load_settings(), ai_service_token=token)


def test_health_is_remembered_so_page_views_do_not_ask_every_time(ai_service):
    ai_service.ocr = lambda image: ("", ())
    assert ai_client.words_available() and ai_client.words_available()
    assert ai_service.calls == [("GET", "/health")]


# ---------------------------------------------------------------- L10: khoảng cách chỉnh sửa phải là Levenshtein thật

def levenshtein(a, b) -> int:
    previous = list(range(len(b) + 1))
    for i, item_a in enumerate(a, 1):
        current = [i]
        for j, item_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (item_a != item_b)))
        previous = current
    return previous[-1]


def test_edit_distance_matches_levenshtein_on_random_strings_and_word_lists():
    rng = random.Random(7)
    for _ in range(400):
        a = "".join(rng.choice("aăâdđ ") for _ in range(rng.randint(0, 40)))
        b = "".join(rng.choice("aăâdđ ") for _ in range(rng.randint(0, 40)))
        assert _edit_distance_seq(a, b) == levenshtein(a, b)
        assert _edit_distance_seq(a.split(), b.split()) == levenshtein(a.split(), b.split())
    long_a = "x" * 150 + "y" * 150
    assert _edit_distance_seq(long_a, long_a[::-1]) == levenshtein(long_a, long_a[::-1])


def test_scattered_ocr_errors_in_long_units_are_counted_exactly():
    doc = json.loads((ROOT / "database" / "data" / "ND254_2026" / "document.json").read_text(encoding="utf-8"))
    texts = [unit["content"] for unit in doc["legal_units"] if 1500 < len(unit["content"]) < 2500][:4]
    swap = {"đ": "d", "ế": "ê", "ạ": "a", "ư": "u", "ơ": "o", "ộ": "ô", "ả": "a", "ố": "ô"}
    rng = random.Random(1)
    assert len(texts) == 4
    for truth in texts:
        ocr = list(truth)
        for index in rng.sample([i for i, ch in enumerate(truth) if ch in swap], 25):
            ocr[index] = swap[ocr[index]]
        assert _edit_distance_seq("".join(ocr), truth) == 25
