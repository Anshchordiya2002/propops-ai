FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY propops/ ./propops/
COPY prompts/ ./prompts/
COPY data/ ./data/

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import requests; requests.get('http://localhost:8000/health').raise_for_status()"
CMD ["uvicorn", "propops.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
