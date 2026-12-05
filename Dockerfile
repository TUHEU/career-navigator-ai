# One Dockerfile for every service:  docker build --build-arg SERVICE=career -f Dockerfile .
FROM python:3.12-slim
ARG SERVICE
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app:/common MODEL_DIR=/app/models
WORKDIR /app
# The career service reads scanned CVs (OCR) and legacy .doc files; the other services need none of this.
RUN if [ "$SERVICE" = "career" ]; then apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng poppler-utils antiword \
    && rm -rf /var/lib/apt/lists/*; fi
COPY services/${SERVICE}/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY common /common
COPY services/${SERVICE}/ /app/
# Train the small neural networks while building, so containers start in about a second.
# (services without models just import cleanly)
RUN mkdir -p /app/models && python -c "import app" \
    && mkdir -p /data && useradd --system --uid 10001 app && chown -R app /app/models /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status==200 else 1)"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning"]
