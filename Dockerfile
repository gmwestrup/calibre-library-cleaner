FROM python:3.12-slim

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
CMD ["python", "app.py"]
