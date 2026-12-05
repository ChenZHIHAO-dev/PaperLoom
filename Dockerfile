FROM node:22-alpine AS web-base
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci

FROM web-base AS web-dev
COPY frontend/ ./
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--strictPort"]

FROM web-base AS web
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS api-base
WORKDIR /app/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/paperloom.sqlite3
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home paperloom && mkdir /data && chown paperloom:paperloom /data
COPY backend/ ./
EXPOSE 8091
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/api/v1/health', timeout=3)"

FROM api-base AS api-dev
RUN pip install --no-cache-dir -r requirements-dev.txt
USER paperloom
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8091", "--reload", "--reload-dir", "/app/backend/app"]

FROM api-base AS app
COPY --from=web /build/frontend/dist /app/frontend/dist
USER paperloom
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8091", "--proxy-headers"]
