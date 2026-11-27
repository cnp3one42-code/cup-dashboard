# ---------- stage 1: build frontend ----------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG APP_BASE_PATH=/cupli-dashboard
ENV VITE_BASE_PATH=${APP_BASE_PATH}
RUN npm run build

# ---------- stage 2: runtime ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Bangkok \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd --create-home appuser
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./backend/
COPY --from=web /web/dist ./frontend/dist
COPY config/ ./config/
RUN mkdir -p /app/logs /app/import && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
