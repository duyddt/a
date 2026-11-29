"""OCR dự phòng bằng Google Gemini (model đa phương thức, gọi qua API). Chỉ dùng khi đặt GEMINI_API_KEY.

Chỉ trả chữ, không có toạ độ từng từ. Ảnh trang được gửi ra máy chủ của Google: chỉ bật khi được phép.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import urllib.request

log = logging.getLogger("document-ai")

MODEL_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
PROMPT = ("Hãy chép lại chính xác từng chữ nguyên văn tiếng Việt trong trang văn bản pháp luật này, "
          "giữ nguyên xuống dòng, tuyệt đối không bình luận thêm:")


def gemini_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def ocr_gemini(pil_image) -> str:
    """Chữ của ảnh trang; không có khóa, lỗi mạng hay khóa sai thì trả chuỗi rỗng."""
    api_key = gemini_key()
    if not api_key:
        return ""
    try:
        buffer = io.BytesIO()
        pil_image.save(buffer, format="PNG")
        payload = {"contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(buffer.getvalue()).decode("ascii")}},
        ]}]}
        # Khóa gửi qua header (không đặt trong URL để không lộ trong log của proxy/máy chủ trung gian)
        request = urllib.request.Request(MODEL_URL, data=json.dumps(payload).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as exc:
        log.warning("Gemini OCR lỗi khi đọc một trang: %s", type(exc).__name__)
        return ""
