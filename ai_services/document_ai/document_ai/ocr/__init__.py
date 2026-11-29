"""Các engine OCR. Thêm engine mới (ví dụ VietOCR/PaddleOCR chạy GPU): viết một module cạnh tesseract.py rồi thêm vào
ocr_page_image() và engines(). API HTTP của service không đổi, web app không phải sửa."""
from __future__ import annotations

import logging

from . import gemini, tesseract
from .words import ENGINE, Word, to_json, words_from_tsv

log = logging.getLogger("document-ai")


def engines() -> dict[str, bool]:
    return {"tesseract": tesseract.tesseract_ready(), "gemini": bool(gemini.gemini_key())}


def ocr_available() -> bool:
    return any(engines().values())


def ocr_page_image(pil_image) -> tuple[str, tuple[Word, ...] | None]:
    """(chữ, toạ độ từng từ) của ảnh một trang. Tesseract (offline) cho cả hai trong một lần nhận dạng;
    không được thì Gemini (nếu có khóa), chỉ có chữ."""
    if tesseract.tesseract_ready():
        try:
            text, words = tesseract.ocr_image(pil_image)
            if text and text.strip():
                return text.strip(), words
        except Exception as exc:
            log.warning("Tesseract lỗi khi OCR một trang: %s", type(exc).__name__)
    return gemini.ocr_gemini(pil_image), None


__all__ = ["ENGINE", "Word", "engines", "ocr_available", "ocr_page_image", "to_json", "words_from_tsv"]
