FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg gosu && rm -rf /var/lib/apt/lists/*
COPY media_core /media_core
COPY backend/pyproject.toml ./
COPY backend/src ./src
RUN pip install --no-cache-dir /media_core .
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY demo_data /app/demo_data
COPY backend/entrypoint.sh /entrypoint.sh
RUN useradd --uid 1000 --create-home appuser && chmod 755 /entrypoint.sh
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
