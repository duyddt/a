# Service AI document_ai: OCR (Tesseract 5 LSTM, tiếng Việt) + tách cấu trúc văn bản pháp luật.
# Build từ thư mục gốc dự án (cần shared/):  docker build -f ai_services/document_ai/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/srv/ai_services/document_ai:/srv/shared

# OCR offline: chương trình Tesseract kèm model tiếng Việt (vie)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie \
    && rm -rf /var/lib/apt/lists/*

COPY ai_services/document_ai/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY shared /srv/shared
COPY ai_services/document_ai/document_ai /srv/ai_services/document_ai/document_ai
WORKDIR /srv/ai_services/document_ai

RUN useradd --create-home --uid 1000 aiuser
USER aiuser

EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"
CMD ["uvicorn", "document_ai.main:app", "--host", "0.0.0.0", "--port", "8001"]
