FROM denoland/deno:bin-2.9.8 AS deno
FROM python:3.12-slim-bookworm
ARG YTDLP_VERSION=2026.12.06
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg redis-server ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "yt-dlp[default]==${YTDLP_VERSION}" && pip check && python -c "import yt_dlp_ejs" && deno --version && ffprobe -version
RUN useradd --create-home --uid 10001 downloader && install -d -m 700 -o downloader -g downloader /data
COPY app app
COPY tests tests
USER downloader
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--no-proxy-headers","--no-access-log"]
