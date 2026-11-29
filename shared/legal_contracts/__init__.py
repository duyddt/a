"""Hợp đồng dữ liệu dùng chung giữa web app (web_app/backend) và service AI (ai_services/document_ai)."""
from .identifiers import make_document_id, make_unit_id
from .legal_document import LegalDocument, LegalUnit
from .naming import document_id_from_filename, from_file_name

__all__ = ["LegalDocument", "LegalUnit", "document_id_from_filename", "from_file_name", "make_document_id",
           "make_unit_id"]
