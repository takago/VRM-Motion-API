# Compile the checked-in UI source using the pinned npm lockfile.
FROM node:22-bookworm-slim AS studio-build
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/*.js ./
RUN mkdir -p ../motion_api/ui && npm run build:ui

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backends/voice-to-vrma/ /tmp/voice-to-vrma/
RUN pip install --no-cache-dir /tmp/voice-to-vrma && rm -rf /tmp/voice-to-vrma

COPY motion_api/ motion_api/
# Extract only the MIT-licensed Silero ONNX model; no Torch or GPU runtime.
RUN pip download --no-deps --only-binary=:all: silero-vad==6.2.0 -d /tmp/silero \
    && python motion_api/install_vad.py /tmp/silero/*.whl /opt/silero-vad \
    && rm -rf /tmp/silero \
    && python -c "from motion_api.voice_live import VoiceDetector; print(VoiceDetector()(bytes(1024)))"
COPY --from=studio-build /src/motion_api/ui/app.js motion_api/ui/app.js
RUN mkdir -p /var/lib/motion-engine && chown 1000:1000 /var/lib/motion-engine && chmod 700 /var/lib/motion-engine
USER 1000:1000
EXPOSE 28003
HEALTHCHECK --interval=20s --timeout=5s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:28003/livez', timeout=3)"]
CMD ["python","-m","uvicorn","motion_api.server:app","--host","0.0.0.0","--port","28003","--no-access-log"]
