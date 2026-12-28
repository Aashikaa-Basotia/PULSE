FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir fastapi "uvicorn[standard]" asyncpg redis pydantic croniter httpx prometheus-client opentelemetry-api opentelemetry-sdk

COPY engine ./engine
COPY sdk ./sdk
COPY examples ./examples
COPY fakes ./fakes

EXPOSE 8000

CMD ["uvicorn", "engine.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
