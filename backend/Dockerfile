FROM python:3.12-slim

WORKDIR /app

# System deps: libpq for psycopg2, build tools for any source wheels (torch/
# chromadb pull prebuilt wheels on linux/amd64, this is a safety net for
# other platforms), curl for the healthcheck.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq-dev gcc curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/Data /app/logs /app/uploads /app/chroma_db

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

# One worker by default — safe with local-disk ChromaDB (CHROMA_HOST unset).
# To run multiple workers, set CHROMA_HOST/CHROMA_PORT to a Chroma server
# (see docker-compose.yml) and raise WEB_CONCURRENCY.
ENV WEB_CONCURRENCY=1
CMD ["sh", "-c", "alembic upgrade head && gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w ${WEB_CONCURRENCY} -b 0.0.0.0:8000 --timeout 120"]
