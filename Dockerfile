FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app app
COPY pipeline pipeline
COPY wsgi.py .
COPY data/recipes.json data/embeddings.npy data/embeddings.json data/

# Bake the embedding model into the image and check the index matches the data,
# so the container starts without downloading anything.
RUN python -m pipeline.build_index \
    && useradd --create-home appuser \
    && chown -R appuser /app
USER appuser

# Render sets PORT; Hugging Face Spaces uses 7860; default 8000 elsewhere.
EXPOSE 8000
CMD gunicorn wsgi:app --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4 --timeout 60 --access-logfile -
