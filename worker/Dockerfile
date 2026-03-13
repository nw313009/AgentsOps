FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
COPY worker/ ./worker/

RUN pip install --no-cache-dir .

COPY . .

CMD ["python", "-m", "worker.main"]
