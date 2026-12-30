FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAVEGENIE_MODE=web \
    HOST=0.0.0.0 \
    PORT=8000 \
    FILE_TTL_MINUTES=45

# Install FFmpeg and CA certificates for HD/4K merging & MP3/GIF conversion
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY static ./static

RUN mkdir -p downloads data/cleaned data/tmp_cookies

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
