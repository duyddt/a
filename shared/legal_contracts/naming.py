"""Quy ước đặt tên tệp và mã văn bản, dùng chung cho web app và service AI.

- `document_id_from_filename`: mã văn bản cho PDF tải lên không kèm JSON (tên tệp bỏ dấu, chỉ giữ chữ, số, `_`, `-`).
- `from_file_name`: (số hiệu, loại văn bản) theo quy ước tên tệp của bộ dữ liệu
  (Danh_muc_van_ban_phap_luat.xlsx): L48_2024_QH15, ND145_2020, TT101_2025_BNNMT.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

FILE_NAME_CONVENTION = re.compile(r"^(L|ND|TT)(\d{1,4})_(\d{4})(?:_([A-Z][A-Z0-9]*))?(?:_|$)")
FILE_NAME_TYPES = {"L": "Luật", "ND": "Nghị định", "TT": "Thông tư"}
_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]+")


def document_id_from_filename(filename: str) -> str:
    """Mã văn bản cho PDF tải lên không kèm JSON: tên tệp bỏ dấu, chỉ giữ chữ, số, gạch dưới, gạch ngang."""
    stem = Path(filename or "VAN_BAN").stem
    ascii_stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode("ascii")
    cleaned = _SAFE_ID.sub("_", ascii_stem).strip("_")
    return (cleaned or "DOC_UPLOAD")[:60]


def from_file_name(document_id: str) -> tuple[str | None, str | None]:
    """(số hiệu, loại văn bản) theo quy ước đặt tên tệp của bộ dữ liệu; (None, None) nếu tên không theo quy ước."""
    match = FILE_NAME_CONVENTION.match(document_id)
    if match is None:
        return None, None
    kind, number, year, issuer = match.groups()
    if kind == "ND":
        return f"{number}/{year}/NĐ-CP", FILE_NAME_TYPES[kind]
    if kind == "L" and issuer and issuer.startswith("QH"):
        return f"{number}/{year}/{issuer}", FILE_NAME_TYPES[kind]
    if kind == "TT" and issuer:
        return f"{number}/{year}/TT-{issuer}", FILE_NAME_TYPES[kind]
    return None, FILE_NAME_TYPES[kind]
