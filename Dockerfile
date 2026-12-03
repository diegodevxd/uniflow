# syntax=docker/dockerfile:1
# UniFlow · Sistema Universitario — imagen de demo (FastAPI + SQLite + PyMuPDF)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencias del sistema mínimas para los wheels de PyMuPDF/uvicorn
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Usuario no root y directorios escribibles (la app crea capturas/ y comprobantes/ al importar)
RUN groupadd --system uniflow \
    && useradd --system --gid uniflow --home-dir /app --shell /usr/sbin/nologin uniflow \
    && mkdir -p /data/comprobantes /app/capturas_uni /app/comprobantes_generados \
    && chown -R uniflow:uniflow /app /data

USER uniflow

ENV UNIFLOW_DB_PATH=/data/uniflow.db \
    UNIFLOW_COMPROBANTES_DIR=/data/comprobantes \
    OLLAMA_BASE_URL=http://localhost:11434 \
    OLLAMA_MODEL=bonsai-2:2b

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=12 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
