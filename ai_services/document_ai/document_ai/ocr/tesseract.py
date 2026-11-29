"""OCR offline bằng Tesseract 5 (mạng nơ-ron LSTM, model tiếng Việt `vie`)."""
from __future__ import annotations

import logging
import os
import shutil
from functools import lru_cache

from .preprocess import prepare_for_ocr
from .words import Word, words_from_tsv

log = logging.getLogger("document-ai")

_WINDOWS_TESSERACT = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
)

# Tesseract mặc định chia MỘT trang cho nhiều luồng OpenMP mà không nhanh hơn (đo trong Docker: 2,46 và 2,45 giây/trang),
# chỉ chiếm thêm CPU. Service OCR nhiều trang song song (OCR_WORKERS), nên mỗi tiến trình tesseract chỉ cần một luồng.
# Người vận hành đã tự đặt biến này thì giữ nguyên.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


@lru_cache(maxsize=1)
def tesseract_ready() -> bool:
    """Có pytesseract, có chương trình tesseract và có gói ngôn ngữ 'vie'. Kiểm tra một lần cho mỗi tiến trình."""
    try:
        import pytesseract
    except ImportError:
        return False
    if shutil.which("tesseract") is None:
        found = next((path for path in _WINDOWS_TESSERACT if os.path.isfile(path)), None)
        if found is None:
            return False
        pytesseract.pytesseract.tesseract_cmd = found
    try:
        languages = pytesseract.get_languages(config="")
    except Exception as exc:  # tesseract hỏng / không chạy được
        log.warning("Không dùng được Tesseract: %s", type(exc).__name__)
        return False
    if "vie" not in languages:
        log.warning("Tesseract chưa có gói tiếng Việt 'vie' (đang có: %s)", ", ".join(languages))
        return False
    return True


def ocr_image(image) -> tuple[str, tuple[Word, ...]]:
    """(chữ của trang, các từ kèm toạ độ) trong MỘT lần nhận dạng: chữ y hệt image_to_string dùng khi nhập văn bản.
    Ảnh chụp tay được cân bằng độ sáng nền trước (prepare_for_ocr)."""
    import pytesseract

    image = prepare_for_ocr(image)
    text, tsv = pytesseract.run_and_get_multiple_output(image, extensions=["txt", "tsv"], lang="vie")
    width, height = image.size
    return text, words_from_tsv(tsv, width, height)
