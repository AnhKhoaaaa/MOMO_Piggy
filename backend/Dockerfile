FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml .
COPY app ./app
RUN pip install --no-cache-dir .

# Match the repository layout used to locate shared data at /app/data.
RUN mkdir backend && mv app pyproject.toml backend/
WORKDIR /app/backend

COPY alembic.ini .
COPY alembic ./alembic

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
