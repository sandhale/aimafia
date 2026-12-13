# ai.Mafia - one container: React build + FastAPI server (serves the built frontend itself).
#   docker build -t aimafia .
#   docker run -p 8000:8000 --env-file backend/.env aimafia

# ---- 1) build the frontend
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2) runtime
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
# app/main.py looks for ../../frontend/dist relative to itself, i.e. /app/frontend/dist
COPY --from=web /web/dist /app/frontend/dist

RUN useradd --create-home --uid 10001 mafia
USER mafia
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
CMD ["python", "run.py"]
