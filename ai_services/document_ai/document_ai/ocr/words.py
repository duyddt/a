"""Toạ độ từng từ do OCR trả về, dùng để web app tô sáng đúng vùng của Điều/Khoản/Điểm trên bản scan."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

Rect = tuple[float, float, float, float]
# Đổi khi đổi cách OCR (DPI, ngôn ngữ, tiền xử lý) để web app không dùng lẫn toạ độ cũ. Web app lưu toạ độ kèm tên này.
ENGINE = "tesseract-vie-200dpi"


@dataclass(frozen=True)
class Word:
    text: str
    box: Rect  # (trái, trên, phải, dưới) chuẩn hoá theo trang, 0..1
    line: int  # số thứ tự dòng trên trang; các từ cùng dòng có cùng số


def words_from_tsv(tsv: str, width: int, height: int) -> tuple[Word, ...]:
    """Các từ (theo thứ tự đọc) từ bảng TSV của Tesseract; bỏ dòng tổng hợp và từ rỗng."""
    words: list[Word] = []
    line_ids: dict[tuple[str, str, str], int] = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        line = line_ids.setdefault(key, len(line_ids))
        left, top = int(row["left"]), int(row["top"])
        right, bottom = left + int(row["width"]), top + int(row["height"])
        box = (round(left / width, 5), round(top / height, 5), round(right / width, 5), round(bottom / height, 5))
        words.append(Word(text, box, line))
    return tuple(words)


def to_json(words: tuple[Word, ...]) -> list[list]:
    """[[chữ, trái, trên, phải, dưới, dòng], ...]: dạng gửi qua API và lưu trong bảng page_words của web app."""
    return [[w.text, *w.box, w.line] for w in words]
