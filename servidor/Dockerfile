FROM python:3.12-slim

# FFmpeg convierte a MP3 / une audio+video. Deno lo necesita yt-dlp para YouTube.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -U --pre -r requirements.txt

COPY servidor_nube.py .

ENV PYTHONUNBUFFERED=1
CMD ["python", "servidor_nube.py"]
