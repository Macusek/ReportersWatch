FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV RW_OFFLINE_FIXTURE_DIR=/app/demo_data
COPY media_core /app/media_core
RUN pip install --no-cache-dir /app/media_core[dev]
COPY demo_data /app/demo_data
RUN python demo_data/generate.py && python demo_data/generate_face.py
CMD ["python", "-m", "media_core", "probe", "demo_data/synthetic.mp4"]
