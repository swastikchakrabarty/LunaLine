FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml alembic.ini ./
COPY docs ./docs
COPY src ./src
COPY alembic ./alembic
COPY scripts ./scripts

RUN uv pip install --system --no-cache .

EXPOSE 8000

CMD ["uvicorn", "lunaline.main:app", "--host", "0.0.0.0", "--port", "8000"]
