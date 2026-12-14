# Base images can be overridden, e.g. to use the AWS ECR Docker Hub mirror:
#   --build-arg NODE_IMAGE=public.ecr.aws/docker/library/node:22-alpine
#   --build-arg PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim
ARG NODE_IMAGE=node:22-alpine
ARG PYTHON_IMAGE=python:3.12-slim

# ---------- Stage 1: build the React frontend ----------
FROM ${NODE_IMAGE} AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python API + static frontend ----------
FROM ${PYTHON_IMAGE} AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CLIPFORGE_STORAGE_DIR=/data/storage \
    CLIPFORGE_FRONTEND_DIST=/app/frontend/dist \
    U2NET_HOME=/data/models \
    REMBG_HOME=/data/models \
    OMP_NUM_THREADS=2
# fonts-dejavu-core: fonts for preview graphics; libgomp1: ONNX Runtime / OpenCV threading
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core libgomp1 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=frontend /build/dist /app/frontend/dist
RUN useradd --create-home --uid 10001 clipforge && mkdir -p /data && chown -R clipforge /data /app
USER clipforge
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
# One worker process: jobs run in an in-process thread pool (see CLIPFORGE_JOB_WORKERS).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
