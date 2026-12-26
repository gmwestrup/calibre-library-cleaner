FROM python:3.12-slim

LABEL org.opencontainers.image.title="Calibre Library Cleaner" \
      org.opencontainers.image.description="Dedupe, canonicalize and stage a messy ebook library as Author/Series/Title with Calibre OPF sidecars" \
      org.opencontainers.image.source="https://github.com/gmwestrup/calibre-library-cleaner" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY core.py app.py ./
COPY assets ./assets

ENV SOURCE_DIR=/source \
    DEST_DIR=/staged \
    DATA_DIR=/data \
    ONLINE_LOOKUP=0 \
    PORT=8720

EXPOSE 8720
HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8720')+'/api/state',timeout=4)"
CMD ["python", "app.py"]
