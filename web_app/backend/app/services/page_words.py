"""Toạ độ từng từ trên trang scan / ảnh chụp, để tô sáng đúng vùng của Điều/Khoản/Điểm.

PDF scan không có lớp chữ nên không biết chữ nằm ở đâu trên ảnh. Service AI (ai_services/document_ai) OCR ảnh trang
200 DPI bằng Tesseract và trả hộp bao của từng từ kèm số dòng; highlight.py so khớp nội dung đơn vị với chuỗi từ này
rồi tô đúng các dòng. Mô-đun này chỉ lưu / nạp kết quả và hỏi service AI khi trang chưa có toạ độ.

Kết quả là dữ liệu dẫn xuất, tính lại được, nhưng OCR tốn 1–3 giây mỗi trang nên được lưu lại:
- chế độ PostgreSQL: bảng `page_words`, khóa (sha256 của PDF, số trang), dùng chung cho mọi máy chạy app
  (OCR bù cho văn bản đã nhập: `python -m app.cli page-words`);
- chế độ thư mục file: tệp JSON trong thư mục bộ đệm của văn bản (`words/pNNN.json`), bỏ đi khi PDF đổi.
Trang chưa có toạ độ mà service AI đang chạy thì OCR ngay khi có người xem trang đó (mỗi trang một lần).
"""
from __future__ import annotations

import io
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

Rect = tuple[float, float, float, float]
ENGINE = "tesseract-vie-200dpi"  # phải trùng ENGINE của service AI (document_ai/ocr/words.py): đổi cách OCR thì đổi cả hai


@dataclass(frozen=True)
class Word:
    text: str
    box: Rect  # (trái, trên, phải, dưới) chuẩn hoá theo trang, 0..1
    line: int  # số thứ tự dòng trên trang; các từ cùng dòng có cùng số


def to_json(words: tuple[Word, ...]) -> list[list]:
    return [[w.text, *w.box, w.line] for w in words]


def from_json(rows: list) -> tuple[Word, ...]:
    return tuple(Word(row[0], (row[1], row[2], row[3], row[4]), row[5]) for row in rows)


# ---------------------------------------------------------------- hỏi service AI


MIN_TEXT_CHARS = 15  # trang có ít chữ hơn coi như ảnh scan (cùng ngưỡng với service AI)
PAGES_PER_REQUEST = 8  # OCR bù: số trang gửi trong một yêu cầu (service AI OCR song song các trang này)


def ocr_ready() -> bool:
    """Service AI đang chạy và có Tesseract (kết quả /health được nhớ 30 giây)."""
    from app.clients import ai_client

    return ai_client.words_available()


def subset_pdf(pdf_source, pages: list[int]) -> bytes:
    """PDF mới chỉ gồm các trang `pages` (đánh số từ 1) của `pdf_source` (đường dẫn hoặc bytes).

    Gửi cho service AI ít byte hơn cả văn bản; trang giữ nguyên kích thước nên ảnh 200 DPI và toạ độ y như bản gốc."""
    import pypdfium2 as pdfium

    from .render_pdf import PDFIUM_LOCK

    with PDFIUM_LOCK:
        source = pdfium.PdfDocument(str(pdf_source) if isinstance(pdf_source, Path) else pdf_source)
        target = pdfium.PdfDocument.new()
        try:
            target.import_pages(source, [page - 1 for page in pages])
            buffer = io.BytesIO()
            target.save(buffer)
        finally:
            target.close()
            source.close()
    return buffer.getvalue()


def ocr_pages(pdf_source, pages: list[int]) -> dict[int, tuple[Word, ...]]:
    """Toạ độ từng từ của các trang `pages` do service AI OCR. Lỗi thì ném AIServiceError."""
    from app.clients import ai_client

    rows, _engine = ai_client.page_words(subset_pdf(pdf_source, pages), list(range(1, len(pages) + 1)))
    return {pages[index - 1]: from_json(page_rows) for index, page_rows in rows.items()}


def ocr_page(loaded, page: int) -> tuple[Word, ...] | None:
    """Toạ độ từ của một trang do service AI OCR; service lỗi thì None (highlight.py ước lượng theo bố cục)."""
    from app.clients.ai_client import AIServiceError

    try:
        return ocr_pages(loaded.pdf_path, [page]).get(page)
    except AIServiceError as exc:
        log.warning("Không lấy được toạ độ chữ trang %s từ service AI: %s", page, exc)
        return None


# ---------------------------------------------------------------- lưu / nạp


class FileWordCache:
    """Chế độ thư mục file: words/pNNN.json cạnh ảnh trang, kèm khoá của PDF lúc OCR."""

    def __init__(self, directory: Path):
        self.directory = directory

    def get(self, key: str, page: int) -> tuple[Word, ...] | None:
        try:
            data = json.loads((self.directory / f"p{page:03d}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if data.get("key") != key or data.get("engine") != ENGINE:
            return None
        return from_json(data["words"])

    def put(self, key: str, page: int, words: tuple[Word, ...]) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            payload = {"key": key, "engine": ENGINE, "words": to_json(words)}
            (self.directory / f"p{page:03d}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            log.warning("Không lưu được toạ độ chữ OCR trang %s vào %s", page, self.directory, exc_info=True)


class DbWordCache:
    """Chế độ PostgreSQL: bảng page_words (migration 008), khóa theo sha256 của PDF."""

    def __init__(self, pool):
        self.pool = pool

    def get(self, key: str, page: int) -> tuple[Word, ...] | None:
        from app import repository

        with self.pool.connection() as conn:
            rows = repository.get_page_words(conn, key, page, ENGINE)
        return from_json(rows) if rows is not None else None

    def put(self, key: str, page: int, words: tuple[Word, ...]) -> None:
        from app import repository

        with self.pool.connection() as conn:
            repository.put_page_words(conn, key, page, ENGINE, to_json(words))


def _cache_and_key(loaded) -> tuple[object, str]:
    cache = getattr(loaded, "word_cache", None)
    key = getattr(loaded, "pdf_sha256", None)
    if cache is not None and key:
        return cache, key
    stat = loaded.pdf_path.stat()
    return FileWordCache(loaded.directory / "words"), f"{stat.st_size}:{stat.st_mtime_ns}"


def cached(loaded, page: int) -> tuple[Word, ...] | None:
    cache, key = _cache_and_key(loaded)
    return cache.get(key, page)


def store(loaded, page: int, words: tuple[Word, ...]) -> None:
    cache, key = _cache_and_key(loaded)
    cache.put(key, page, words)


_locks: dict[tuple[str, int], threading.Lock] = {}
_locks_guard = threading.Lock()


def for_page(loaded, page: int) -> tuple[Word, ...] | None:
    """Toạ độ từ của trang: lấy bản đã lưu; chưa có mà service AI đang chạy thì OCR ngay (mỗi trang một lần)."""
    words = cached(loaded, page)
    if words is not None or not ocr_ready():
        return words
    _, key = _cache_and_key(loaded)
    with _locks_guard:
        lock = _locks.setdefault((key, page), threading.Lock())
    with lock:  # hai người cùng mở một trang: người sau chờ và dùng kết quả của người trước
        words = cached(loaded, page)
        if words is None:
            words = ocr_page(loaded, page)
            if words is not None:
                store(loaded, page, words)
    return words


# ---------------------------------------------------------------- OCR bù cho văn bản đã nhập


def backfill(pool, document_ids: list[str] | None = None, workers: int | None = None, force: bool = False,
             report=print) -> dict[str, int]:
    """OCR các trang chỉ có ảnh mà chưa có toạ độ từ (văn bản nhập trước khi có tính năng này, hoặc nhập kèm
    document.json nên không phải OCR). Trả {document_id: số trang vừa OCR}. Trang có lớp chữ thì bỏ qua.

    `workers`: số trang gửi service AI trong một yêu cầu (mặc định PAGES_PER_REQUEST); service AI tự OCR song song."""
    import time

    from app import repository

    if not ocr_ready():
        raise RuntimeError("Service AI chưa sẵn sàng (hoặc chưa có Tesseract kèm gói tiếng Việt 'vie') nên chưa OCR được")
    with pool.connection() as conn:
        ids = document_ids or [row["document_id"] for row in repository.list_documents(conn)]
    batch = workers or PAGES_PER_REQUEST
    done: dict[str, int] = {}
    for document_id in ids:
        with pool.connection() as conn:
            found = repository.get_pdf_with_sha(conn, document_id)
            if found is None:
                report(f"{document_id}: không có văn bản / PDF trong DB, bỏ qua")
                continue
            pdf_bytes, digest = found
            have = set() if force else repository.pages_with_words(conn, digest, ENGINE)
        started = time.perf_counter()
        todo = [page for page in _pages_without_text(pdf_bytes) if page not in have]
        for start in range(0, len(todo), batch):  # lưu từng nhóm ngay khi xong: dừng giữa chừng thì lần sau làm tiếp
            found_words = ocr_pages(pdf_bytes, todo[start:start + batch])
            with pool.connection() as conn:
                for page, words in found_words.items():
                    repository.put_page_words(conn, digest, page, ENGINE, to_json(words))
        done[document_id] = len(todo)
        report(f"{document_id}: OCR {len(todo)} trang ({time.perf_counter() - started:.0f} giây), "
               f"{len(have)} trang đã có từ trước")
    return done


def _pages_without_text(pdf_bytes: bytes) -> list[int]:
    """Các trang (đánh số từ 1) gần như không có lớp chữ: bản scan / ảnh chụp, cần OCR mới có toạ độ từ."""
    import pypdfium2 as pdfium

    from .render_pdf import PDFIUM_LOCK

    pages = []
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_bytes)
        try:
            for index in range(len(pdf)):
                page = pdf[index]
                try:
                    textpage = page.get_textpage()
                    try:
                        if textpage.count_chars() < MIN_TEXT_CHARS:
                            pages.append(index + 1)
                    finally:
                        textpage.close()
                finally:
                    page.close()
        finally:
            pdf.close()
    return pages


__all__ = ["ENGINE", "DbWordCache", "FileWordCache", "Word", "backfill", "cached", "for_page", "from_json", "ocr_page",
           "ocr_pages", "ocr_ready", "store", "subset_pdf", "to_json"]
