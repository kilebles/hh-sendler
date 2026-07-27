FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir aiogram httpx asyncpg pydantic-settings loguru

COPY src/ ./src/
COPY texts/ ./texts/

CMD ["python", "-m", "src.main"]
