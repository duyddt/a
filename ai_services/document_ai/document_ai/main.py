"""API HTTP của service AI (FastAPI). Chạy: uvicorn document_ai.main:app --port 8001

GET  /health                 engine nào sẵn sàng, số trang OCR song song
POST /v1/documents/extract   multipart: pdf, filename  -> {document, page_words, engine, ...}
POST /v1/pages/words         multipart: pdf, pages="1,3" -> {page_words, words_engine}

Chỉ mở trong mạng nội bộ (docker compose: `expose`, không `ports`). Đặt AI_SERVICE_TOKEN thì mọi yêu cầu /v1 phải
gửi header `Authorization: Bearer <token>`. Không lưu gì: PDF chỉ nằm trong bộ nhớ khi đang xử lý.
"""
from __future__ import annotations

import hmac
import logging
import os
import threading
import time

import pypdfium2 as pdfium
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from . import pipeline
from .ocr import ENGINE, engines, to_json

log = logging.getLogger("document-ai")
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     [document-ai] %(message)s")

API_VERSION = "1"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def _max_jobs() -> int:
    """Số văn bản xử lý cùng lúc (AI_MAX_JOBS, mặc định 2). Mỗi văn bản đã OCR song song OCR_WORKERS trang,
    nên nhận thêm việc chỉ làm các việc cùng chậm đi; yêu cầu vượt quá phải chờ đến lượt."""
    try:
        return max(1, int(os.environ.get("AI_MAX_JOBS", "2")))
    except ValueError:
        return 2


JOBS = threading.BoundedSemaphore(_max_jobs())

app = FastAPI(title="Document AI service", version=API_VERSION,
              description="OCR và tách cấu trúc văn bản pháp luật cho web app thẩm định")


def require_token(authorization: str = Header(default="")) -> None:
    expected = os.environ.get("AI_SERVICE_TOKEN", "").strip()
    if not expected:
        return
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Sai hoặc thiếu AI_SERVICE_TOKEN")


def _read_pdf(pdf: UploadFile) -> bytes:
    data = pdf.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDF quá lớn (tối đa 50 MB)")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Tệp tải lên không phải PDF")
    return data


@app.get("/health")
def health() -> dict:
    ready = engines()
    return {"status": "ok" if any(ready.values()) else "no-ocr", "version": API_VERSION, "engines": ready,
            "ocr_workers": pipeline.ocr_workers(), "max_jobs": _max_jobs(), "words_engine": ENGINE}


@app.post("/v1/documents/extract", dependencies=[Depends(require_token)])
def extract(pdf: UploadFile = File(...), filename: str = Form("")) -> JSONResponse:
    data = _read_pdf(pdf)
    name = filename or pdf.filename or "document.pdf"
    started = time.perf_counter()
    with JOBS:
        try:
            document, words = pipeline.extract_document(data, name)
        except pipeline.NoTextError as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc), "code": "no_text"})
        except pdfium.PdfiumError as exc:
            log.warning("PDF hỏng %s: %s", name, exc)
            raise HTTPException(status_code=400, detail="PDF hỏng hoặc không đọc được") from None
        except Exception:
            log.exception("Không đọc được PDF %s", name)
            raise HTTPException(status_code=400, detail="PDF hỏng hoặc không đọc được") from None
    seconds = round(time.perf_counter() - started, 2)
    log.info("%s: %d đơn vị, OCR %d trang, %.2f giây", name, len(document["legal_units"]), len(words), seconds)
    return JSONResponse({
        "document": document,
        "page_words": {str(page): to_json(page_words) for page, page_words in sorted(words.items())},
        "words_engine": ENGINE,
        "engine": engines(),
        "seconds": seconds,
    })


@app.post("/v1/pages/words", dependencies=[Depends(require_token)])
def page_words(pdf: UploadFile = File(...), pages: str = Form(...)) -> JSONResponse:
    data = _read_pdf(pdf)
    try:
        wanted = [int(part) for part in pages.replace(" ", "").split(",") if part]
    except ValueError:
        raise HTTPException(status_code=400, detail="pages phải là danh sách số trang, ví dụ 1,3,5") from None
    if not wanted:
        raise HTTPException(status_code=400, detail="Chưa chọn trang nào")
    with JOBS:
        try:
            words = pipeline.words_for_pages(data, wanted)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except pdfium.PdfiumError as exc:
            log.warning("PDF hỏng: %s", exc)
            raise HTTPException(status_code=400, detail="PDF hỏng hoặc không đọc được") from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except Exception:
            log.exception("Không OCR được các trang %s", wanted)
            raise HTTPException(status_code=400, detail="PDF hỏng hoặc không đọc được") from None
    return JSONResponse({"page_words": {str(page): to_json(w) for page, w in sorted(words.items())},
                         "words_engine": ENGINE})
