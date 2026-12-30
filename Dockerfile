# Stage 1: build the web app. Node is only needed here, not in the final image.
FROM node:24-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: the app
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY coursemate/ ./coursemate/
COPY --from=web /app/coursemate/static ./coursemate/static
RUN pip install .

COPY notes/sample/ ./notes/sample/

RUN useradd --create-home --uid 1000 coursemate
USER coursemate

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]

ENTRYPOINT ["python", "-m", "coursemate"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
