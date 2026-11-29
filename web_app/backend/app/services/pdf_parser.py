"""Dựng document.json khi người dùng chỉ tải lên PDF (không kèm JSON).

1. PDF trùng TỪNG BYTE với source.pdf của một văn bản mẫu trong database/data/ thì dùng document.json đã soát của văn bản đó.
2. Ngược lại: gửi PDF tới service AI (ai_services/document_ai, qua app/clients/ai_client.py). Service AI đọc lớp chữ,
   OCR trang scan, tách Điều → Khoản → Điểm, trả document.json kèm toạ độ từng từ của các trang đã OCR.
3. Service AI không chạy, hoặc không đọc được chữ nào (bản scan, chưa có OCR): từ chối nhập, nêu rõ lý do.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.clients import ai_client
from legal_contracts import document_id_from_filename

from .models import ImportProblem

__all__ = ["auto_build_json_from_pdf", "document_id_from_filename"]


def _seed_dir() -> Path:
    """Thư mục dữ liệu mẫu (biến DATA_DIR trong .env / môi trường; mặc định <dự án>/database/data)."""
    from app.config import load_settings

    return load_settings().data_dir


def _find_matching_seed_json(pdf_bytes: bytes) -> bytes | None:
    """document.json của văn bản mẫu có source.pdf trùng SHA-256 với tệp tải lên.

    Chỉ khớp theo nội dung tệp: hai PDF cùng số trang có thể là hai văn bản hoàn toàn khác nhau."""
    data_dir = _seed_dir()
    if not data_dir.is_dir():
        return None
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    for folder in sorted(data_dir.iterdir()):
        seed_pdf, seed_json = folder / "source.pdf", folder / "document.json"
        if seed_pdf.is_file() and seed_json.is_file() and hashlib.sha256(seed_pdf.read_bytes()).hexdigest() == pdf_sha:
            return seed_json.read_bytes()
    return None


def auto_build_json_from_pdf(pdf_bytes: bytes, filename: str = "document.pdf", words_out: dict | None = None) -> bytes:
    """Nhận bytes của file PDF, trả về bytes của document.json (xem docstring của module).

    `words_out` nhận {số trang: toạ độ từng từ} của các trang service AI đã OCR, để Importer lưu cho việc tô sáng."""
    matched_seed = _find_matching_seed_json(pdf_bytes)
    if matched_seed is not None:
        return matched_seed
    try:
        document, rows, _engine = ai_client.extract(pdf_bytes, filename)
    except ai_client.AIServiceError as exc:
        raise ImportProblem(document_id_from_filename(filename), [str(exc)]) from exc
    if words_out is not None and rows:
        from .page_words import from_json

        for page, page_rows in rows.items():
            words_out[page] = from_json(page_rows)
    return json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
