FROM python:3.11-slim AS runtime
WORKDIR /app
RUN apt-get update && apt-get install -y gcc g++ libpq-dev curl && rm -rf /var/lib/apt/lists/*
COPY requirements-runtime-linux-x86_64.txt .
RUN pip install --no-cache-dir -r requirements-runtime-linux-x86_64.txt && pip check
COPY . .
RUN mkdir -p data/faiss data/uploads
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]

# CI-only test dependencies never enter the default production target.
FROM runtime AS ci-test
RUN pip install --no-cache-dir -c requirements-runtime-linux-x86_64.txt pytest==9.2.0 pytest-asyncio==1.5.0 && pip check

FROM runtime AS production
