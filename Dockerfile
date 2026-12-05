# Advisor Stock Briefing: container for free hosting (Render, Hugging Face Spaces, Cloud Run, Koyeb).
# The Gemini key is passed at runtime as a secret env var (GEMINI_API_KEY); it is never baked into the image.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BRIEFING_CACHE_DIR=/tmp/sec-cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
RUN useradd -m appuser
USER appuser
EXPOSE 8000
# Hosts set $PORT (Render: 10000, HF Spaces: 7860); defaults to 8000 locally.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
