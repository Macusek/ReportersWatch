FROM python:3.12-slim-trixie AS speech-weights
COPY scripts/install_whisper_base.py /tmp/install_whisper_base.py
RUN python /tmp/install_whisper_base.py /opt/reporterswatch/models/whisper-base

FROM python:3.12-slim-trixie AS face-weights
COPY scripts/install_yunet.py /tmp/install_yunet.py
RUN python /tmp/install_yunet.py /opt/reporterswatch/models/yunet

FROM python:3.12-slim-trixie AS base
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg gosu && rm -rf /var/lib/apt/lists/*
COPY media_core/pyproject.toml /media_core/
COPY media_core/src /media_core/src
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

FROM base AS worker
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr=5.5.0-1+b1 tesseract-ocr-eng=1:4.1.0-2 tesseract-ocr-pol=1:4.1.0-2 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir '/media_core[local-models]'
COPY --from=speech-weights /opt/reporterswatch/models /opt/reporterswatch/models
COPY --from=face-weights /opt/reporterswatch/models /opt/reporterswatch/models
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

FROM base AS api
