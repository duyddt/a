"""Từ PDF ra document.json: đọc lớp chữ từng trang, OCR trang chỉ có ảnh, tách Điều → Khoản → Điểm.

1. Đọc lớp chữ từng trang (pypdfium2). Trang gần như không có chữ (bản scan) thì dựng ảnh 200 DPI và OCR, song song
   OCR_WORKERS trang. Tesseract trả cả chữ lẫn toạ độ từng từ; toạ độ gửi về để web app tô sáng trên bản scan.
2. Tách cấu trúc bằng legal_parser.py (luật nhận dạng tiêu đề Điều/Khoản/Điểm, không dùng model học máy).
3. Không đọc được chữ nào (bản scan, máy chưa có OCR) thì báo NoTextError, không tạo đơn vị giữ chỗ.
"""
from __future__ import annotations

import os
import threading
import unicodedata
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor

import pypdfium2 as pdfium

from legal_contracts import LegalDocument, LegalUnit, document_id_from_filename

from .legal_parser import parse_legal_document, plausible_title
from .ocr import ocr_available, ocr_page_image, tesseract
from .ocr.words import Word

UNKNOWN_DOCUMENT_NO = "(chưa rõ số hiệu)"
UNKNOWN_DOCUMENT_TYPE = "Văn bản pháp lý"
MIN_TEXT_CHARS = 15  # trang có ít chữ hơn coi như ảnh scan
OCR_DPI = 200
NO_TEXT_MESSAGE = (
    "Không đọc được chữ nào trong PDF: đây là bản scan chưa có lớp chữ và service AI chưa OCR được "
    "(cần Tesseract kèm gói tiếng Việt 'vie', hoặc GEMINI_API_KEY). Hãy cài OCR rồi tải lại, "
    "hoặc tải kèm document.json."
)

# pdfium không an toàn đa luồng: mọi lệnh pdfium trong service chạy trong khóa này.
PDFIUM_LOCK = threading.RLock()


class NoTextError(ValueError):
    """PDF không có chữ nào đọc được (lớp chữ trống và không OCR được)."""


def ocr_workers() -> int:
    """Số trang OCR cùng lúc: biến môi trường OCR_WORKERS, mặc định min(4, số nhân CPU).

    Mỗi trang là một tiến trình tesseract một luồng (OMP_THREAD_LIMIT=1), nên thêm luồng là nhanh thêm, đến khi hết nhân
    CPU hoặc hết RAM (mỗi ảnh trang 200 DPI khoảng 12 MB khi đang chờ OCR)."""
    try:
        workers = int(os.environ.get("OCR_WORKERS", ""))
    except ValueError:
        workers = 0
    return workers if workers > 0 else min(4, os.cpu_count() or 1)


def clean(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def render_for_ocr(page):
    """Ảnh trang để OCR. Gọi trong PDFIUM_LOCK; trả bản sao để bitmap của pdfium được giải phóng ngay trong khóa."""
    return page.render(scale=OCR_DPI / 72).to_pil().copy()


def _page_text(pdf, index: int, use_ocr: bool):
    """(chữ trong lớp chữ của trang, ảnh trang nếu cần OCR hoặc None)."""
    with PDFIUM_LOCK:
        page = pdf[index]
        try:
            textpage = page.get_textpage()
            try:
                text = clean(textpage.get_text_range() or "")
            finally:
                textpage.close()
            image = render_for_ocr(page) if len(text) < MIN_TEXT_CHARS and use_ocr else None
        finally:
            page.close()
    return text, image


def extract_pages_text(pdf_bytes: bytes, words_out: dict | None = None) -> list[str]:
    """Chữ của từng trang. Trang gần như không có lớp chữ thì OCR (chỉ khi có engine OCR; không thì để trống).

    `words_out` (nếu có) nhận {số trang: toạ độ từng từ} của các trang đã OCR bằng Tesseract.

    Mọi lệnh pdfium chạy trong PDFIUM_LOCK và trên luồng gọi hàm này; OCR chạy song song trên ocr_workers() luồng,
    ngoài khóa. Chỉ dựng trước tối đa 2 × số luồng ảnh để văn bản dài không chiếm hết RAM.
    """
    use_ocr = ocr_available()
    workers = ocr_workers()
    pages: list[str] = []
    waiting: deque[tuple[int, Future]] = deque()  # (trang, kết quả OCR), theo thứ tự trang

    def collect_oldest() -> None:
        index, future = waiting.popleft()
        text, words = future.result()
        pages[index] = clean(text) or pages[index]
        if words and words_out is not None:
            words_out[index + 1] = words

    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_bytes)
        page_count = len(pdf)
    try:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ocr") as executor:
            for index in range(page_count):
                while len(waiting) >= 2 * workers:
                    collect_oldest()
                text, image = _page_text(pdf, index, use_ocr)
                pages.append(text)
                if image is not None:
                    waiting.append((index, executor.submit(ocr_page_image, image)))
                    del image  # ảnh chỉ còn trong hàng đợi OCR, xong là được giải phóng
            while waiting:
                collect_oldest()
    finally:
        with PDFIUM_LOCK:
            pdf.close()
    return pages


def _page_units(doc_id: str, pages_text: list[str]) -> list[LegalUnit]:
    """Văn bản có chữ nhưng không có Điều nào (bảng, danh mục...): mỗi trang một đơn vị để người soát xem."""
    units = []
    for page, text in enumerate(pages_text, start=1):
        content = text.strip() or f"[Trang {page} không đọc được chữ]"
        units.append(LegalUnit(
            unit_id=f"{doc_id}_TRANG_{page}",
            title=f"Trang {page}: {content.splitlines()[0].strip()[:80]}",
            content=content,
            is_confident=False,  # chưa tách được cấu trúc Điều/Khoản/Điểm
            source_pages=[page],
        ))
    return units


def build_document_from_pages(pages_text: list[str], filename: str = "document.pdf") -> dict:
    """document.json (dạng dict) từ chữ của từng trang (pages_text[i] là trang i + 1). Không có chữ thì NoTextError."""
    doc_id = document_id_from_filename(filename)
    parsed = parse_legal_document(pages_text, doc_id)
    if not parsed.has_text:
        raise NoTextError(NO_TEXT_MESSAGE)

    meta = parsed.metadata
    first_line = next((line.strip() for text in pages_text for line in text.splitlines() if line.strip()), "")
    # không đọc được tên: dùng "Luật số 109/2025/QH15" chứ không lấy quốc hiệu hay chữ rác OCR của dòng đầu
    numbered = f"{meta.document_type} số {meta.document_no}" if meta.document_type and meta.document_no else None
    doc = LegalDocument(
        document_id=doc_id,
        document_no=meta.document_no or UNKNOWN_DOCUMENT_NO,
        document_type=meta.document_type or UNKNOWN_DOCUMENT_TYPE,
        title=(meta.title or numbered or (first_line[:180] if plausible_title(first_line) else None)
               or f"Văn bản trích xuất từ {filename}"),
        issued_date=meta.issued_date,
        effective_from=meta.effective_from,
        legal_units=parsed.units or _page_units(doc_id, pages_text),
    )
    return doc.model_dump(mode="json")


def extract_document(pdf_bytes: bytes, filename: str = "document.pdf") -> tuple[dict, dict[int, tuple[Word, ...]]]:
    """(document.json, {số trang: toạ độ từng từ của các trang đã OCR})."""
    words: dict[int, tuple[Word, ...]] = {}
    pages = extract_pages_text(pdf_bytes, words)
    return build_document_from_pages(pages, filename), words


def words_for_pages(pdf_bytes: bytes, pages: list[int]) -> dict[int, tuple[Word, ...]]:
    """Toạ độ từng từ (Tesseract) của các trang được chỉ định (đánh số từ 1), OCR song song ocr_workers() trang.

    Dùng cho trang chưa có toạ độ khi người soát mở ra, và cho lệnh OCR bù `python -m app.cli page-words`."""
    if not tesseract.tesseract_ready():
        raise RuntimeError("Service AI chưa có Tesseract kèm gói tiếng Việt 'vie' nên không lấy được toạ độ chữ")
    workers = ocr_workers()
    result: dict[int, tuple[Word, ...]] = {}
    waiting: deque[tuple[int, Future]] = deque()

    def collect_oldest() -> None:
        page, future = waiting.popleft()
        result[page] = future.result()[1]

    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_bytes)
        page_count = len(pdf)
    try:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ocr-words") as executor:
            for page in sorted(set(pages)):
                if not 1 <= page <= page_count:
                    raise ValueError(f"PDF không có trang {page} (có {page_count} trang)")
                while len(waiting) >= 2 * workers:
                    collect_oldest()
                with PDFIUM_LOCK:
                    pdf_page = pdf[page - 1]
                    try:
                        image = render_for_ocr(pdf_page)
                    finally:
                        pdf_page.close()
                waiting.append((page, executor.submit(tesseract.ocr_image, image)))
                del image
            while waiting:
                collect_oldest()
    finally:
        with PDFIUM_LOCK:
            pdf.close()
    return result
