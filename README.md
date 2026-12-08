# YouTube downloader · Stage 1

Private VPS compatibility checkpoint. The API exposes GET /healthz. A separate operator command checks public video metadata from the same container that will run yt-dlp. It prints the title, channel, duration in seconds, thumbnail URL and accessible video heights. It does not save media. The site has no public download endpoint at this stage.

## Files

- app/main.py — FastAPI health endpoint
- app/source.py — canonical YouTube URLs and public-video checks
- app/probe.py — bounded metadata probe
- app/__init__.py — Python package marker
- tests/test_source.py — validation and metadata tests
- requirements.txt — API dependencies
- Dockerfile, .dockerignore — Python, yt-dlp, EJS, Deno and FFmpeg image
- compose.yaml, .env.example — local-only deployment configuration
- README.md — deployment and test instructions

## VPS with Docker Compose

Extract the ZIP and open a terminal inside youtube-downloader. Docker Engine with the Compose plugin must be installed.

```sh
cp .env.example .env
docker compose up -d --build
docker compose exec api python -m unittest discover -s tests -v
curl -fsS http://127.0.0.1:8180/healthz
```

Expect four passing tests and {"status":"ok","stage":1}. A successful build also checks Python dependency compatibility, the EJS import, Deno, FFmpeg and ffprobe. To test YouTube access from the deployed container, paste a link to a public, completed video you have permission to download.

```sh
read -r -p "Public YouTube video URL: " VIDEO_URL
docker compose exec api python -m app.probe --permission-confirmed "$VIDEO_URL"
```

Success prints JSON with a nonempty heights array. If the extractor reports a sign-in requirement, HTTP 403 or another failure, report the error line. Do not supply cookies. To stop the checkpoint run `docker compose down`.

## EasyPanel

Push the extracted files to your repository with Dockerfile at its root. Create an App service, select that repository and branch as its source and Dockerfile as its build method. Deploy without adding a public domain. The internal port is 8000. In the app service console, run:

```sh
python -m unittest discover -s tests -v
python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/healthz').read().decode())"
printf 'Public YouTube video URL: '
read -r VIDEO_URL
python -m app.probe --permission-confirmed "$VIDEO_URL"
```

## Updating yt-dlp

Use the upstream stable release tag as YTDLP_VERSION in .env for Compose, or change the Dockerfile ARG default for an EasyPanel Dockerfile build. Rebuild the image, run the four tests, then repeat the live probe before using the new version. Pip resolves the matched yt-dlp-ejs package via the default extra. To roll back, restore the previous version and rebuild.

- https://github.com/yt-dlp/yt-dlp/releases/latest
- https://github.com/yt-dlp/yt-dlp/wiki/EJS
- https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide

## Next checkpoints

2. Protected preview, quality and size estimates, permission confirmation, blocklist, Turnstile and IP limits.
3. Redis jobs, quotas, conversion, progress, resource limits, expiring links and cleanup.
4. Mobile interface, policy and contact pages, HTTPS proxy, deployment and end-to-end tests.

Stop after the Stage 1 probe and report the result before continuing.
