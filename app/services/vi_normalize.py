"""Chuẩn hóa văn bản tiếng Việt sau bước trích xuất PDF / OCR.

Gồm 4 bước tất định (không làm thay đổi nghĩa và giữ nguyên cấu trúc ngắt dòng cho legal_parser):
1. Chuẩn hóa Unicode về dạng dựng sẵn NFC (PDF/OCR thường trả về dạng tổ hợp NFD).
2. Chuẩn hóa xuống dòng (\r\n, \r -> \n) và loại bỏ ký tự ẩn (BOM, zero-width space, non-breaking space).
3. Thống nhất vị trí dấu thanh tiếng Việt theo chuẩn mới cho âm tiết mở (hoá -> hóa, hoà -> hòa, uỷ -> ủy...),
   không đổi khi có phụ âm cuối (đoàn, khoản, toán...) hoặc vần uy sau q (quý, quỹ...), giữ nguyên hoa/thường.
4. Gộp nhiều khoảng trắng liên tiếp trên cùng một dòng và bỏ khoảng trắng thừa hai đầu mỗi dòng.
"""
from __future__ import annotations

import re
import unicodedata

_INVISIBLE = re.compile(r"[\ufeff\u200b\u200c\u200d]")
_MULTI_SPACE = re.compile(r"[ \t\u00a0]+")

_OA_OE_LOWER = {
    "oà": "òa", "oá": "óa", "oả": "ỏa", "oã": "õa", "oạ": "ọa",
    "oè": "òe", "oé": "óe", "oẻ": "ỏe", "oẽ": "õe", "oẹ": "ọe",
}
_UY_LOWER = {
    "uỳ": "ùy", "uý": "úy", "uỷ": "ủy", "uỹ": "ũy", "uỵ": "ụy",
}


def _expand_cases(mapping: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for old, new in mapping.items():
        out[old] = new
        out[old.upper()] = new.upper()
        out[old[0].upper() + old[1]] = new[0].upper() + new[1]
    return out


_OA_OE_MAP = _expand_cases(_OA_OE_LOWER)
_UY_MAP = _expand_cases(_UY_LOWER)
_TONE_MAP = {**_OA_OE_MAP, **_UY_MAP}

# Chỉ áp dụng cho âm tiết mở (sau đó không phải chữ cái) và không áp dụng vần uy sau q/Q (quý, quỹ...)
_TONE_PATTERN = re.compile(
    rf"(?:(?:{'|'.join(_OA_OE_MAP)})|(?<![qQ])(?:{'|'.join(_UY_MAP)}))(?![^\W\d_])"
)


def normalize_vietnamese(text: str) -> str:
    """Chuẩn hóa tiếng Việt cho toàn văn một trang (giữ nguyên các dấu xuống dòng có nghĩa)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE.sub("", text)
    text = _TONE_PATTERN.sub(lambda m: _TONE_MAP[m.group(0)], text)
    lines = [_MULTI_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()