FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml ./
COPY backend ./backend
COPY data ./data
COPY eval ./eval

RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -e .

ENV PYTHONPATH=/app/backend
EXPOSE 8000

CMD ["uvicorn", "pramaan.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
