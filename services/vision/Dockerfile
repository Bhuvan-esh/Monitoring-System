FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MODEL_DIR=/models ORT_DISABLE_TELEMETRY=1
COPY services/vision/requirements.txt services/vision/requirements.txt
RUN pip install --no-cache-dir -r services/vision/requirements.txt
RUN useradd --system app && mkdir /models /outbox && chown app /models /outbox
COPY config/settings.yaml config/settings.yaml
COPY services services
USER app

FROM base AS test
USER root
RUN pip install --no-cache-dir pytest==9.2.0 httpx==0.29.0
USER app
COPY tests/vision tests/vision
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/vision"]

FROM base AS app
EXPOSE 8100
# The first start downloads the face models, which can take several minutes.
HEALTHCHECK --interval=10s --timeout=5s --start-period=900s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health')"]
CMD ["uvicorn", "services.vision.server:app", "--host", "0.0.0.0", "--port", "8100", "--timeout-graceful-shutdown", "3"]
