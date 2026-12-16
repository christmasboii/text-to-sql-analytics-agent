FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY api ./api
COPY app ./app
COPY evals ./evals
# The DuckDB file is built from the Kaggle CSVs (python -m src.build_db) and mounted at runtime:
#   docker run -p 8000:8000 --env-file .env -v "$PWD/data:/app/data" olist-agent
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
