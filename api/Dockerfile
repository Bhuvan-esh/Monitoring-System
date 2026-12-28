FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt
COPY config/settings.yaml config/settings.yaml
COPY db db
COPY services/logs.py services/
COPY api api
COPY web web

FROM base AS test
COPY api/requirements-dev.txt api/requirements-dev.txt
RUN pip install --no-cache-dir -r api/requirements-dev.txt
COPY services services
COPY scripts scripts
COPY tests tests
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", "--ignore=tests/vision", "--ignore=tests/web"]

FROM base AS app
RUN useradd --system app && mkdir /images && chown app /images
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"]
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "3"]
