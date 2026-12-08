# Framekeep · Public YouTube downloader

FastAPI serves a mobile-first interface and a single media worker. Redis runs privately over a Unix socket in the same container for a one-App EasyPanel deployment. Only the worker and two bounded previews contact YouTube. The operator can supply a server-side cookie file. Visitors never upload cookies or sign in.

## Deploy on your existing EasyPanel App

1. Use GitHub source **Shivayt007/YouTube-downloader-**, branch **main**, build path **/**, Dockerfile builder, path **Dockerfile**. Leave Start Command empty and replicas at **1**. The image includes Python, yt-dlp with its matching EJS package, Deno, Redis and FFmpeg.
2. Under **Domains**, point the downloader's own HTTPS hostname to container port **8000** using HTTP internally. Use the downloader hostname for PUBLIC_HOST, not your admin panel hostname. Use EasyPanel's existing ingress for TLS. Leave host port publishing disabled. Configure DNS directly to the VPS for the instructions below.
3. Under **Mounts/Storage**, add a named volume at **/data**. This holds queue state, the IP hashing key, temporary media and the blocklist. The container runs as UID/GID 10001. A new Docker named volume inherits the image directory ownership; an existing bind directory must be writable by 10001.
4. Upload your Netscape-format export as **/data/cookies/cookies.txt** on the private volume, or mount the file at that exact container path. The file must be readable by UID 10001. Leave both cookie environment fields empty for automatic detection. The preview, worker and operator probe check this file on every operation. Replace it to rotate the session or remove it to use anonymous mode. For active downloads, use an atomic rename when replacing the file in the volume. Keep the file out of GitHub and chat.
5. Set **PUBLIC_HOST** to the bare downloader hostname in Environment. This is the **only required variable**. Deploy, then open the domain. The built-in single-use arithmetic question runs locally. It offers basic screening; configure both Turnstile keys for stronger bot protection. Rate limits and quotas apply in both modes.
6. Optional settings: CONTACT_EMAIL replaces the default public GitHub issues contact link. TURNSTILE_SITE_KEY and TURNSTILE_SECRET enable Cloudflare verification for this hostname. TRUSTED_PROXY_CIDRS accepts verified ingress addresses; without it all visitors behind the same proxy share that peer's quota. Each optional setting can also be supplied as a file of the same name under /data/config. Environment values take priority. Restart after configuration changes. Cookie uploads take effect on the next operation.

**Environment-only cookie option for EasyPanel.** If your panel has no file-mount editor, leave YOUTUBE_COOKIE_FILE empty and set YOUTUBE_COOKIES_B64 to the single-line Base64 encoding of your Netscape cookies.txt export. Generate it locally on Windows with PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\cookies.txt).Path)) | Set-Clipboard`. Paste it only into the private EasyPanel Environment field, save and deploy. Base64 is reversible and must be protected like the original cookie file. The mounted file takes priority when both are set.

## Standalone VPS with Compose and Caddy

Use a Linux VPS with Docker Engine and Compose, DNS pointing directly to it, and inbound TCP 80/443. Clone the repository and run from its root:

```sh
cp .env.example .env
chmod 600 .env
mkdir -p secrets
```

Set PUBLIC_HOST in .env. All other settings are optional. To enable cookies, place the exported file in secrets/youtube-cookies.txt, set its ownership/permissions as above, and set YOUTUBE_COOKIE_FILE=/run/secrets/youtube-cookies.txt. Alternatively upload /data/cookies/cookies.txt in the state volume and leave both cookie fields empty. Start with:

```sh
docker compose up -d --build
docker compose logs --tail=80 api caddy
```

Caddy obtains HTTPS automatically, replaces the forwarded IP with the immediate client address and reaches the API on a private network. Only Caddy publishes ports. The configured subnet must be available on your host. If you change it, also change Caddy's static address and the API trust setting.

## Processing and limits

The server validates and rebuilds every submitted URL using its YouTube video ID. It checks public availability, live status, age restriction and duration at preview and again before downloading. The visitor selects an opaque format choice from a short-lived preview. Video entries show available non-DRM formats with usable audio, source resolution, codec, fps and estimated size. MP4 and MKV preserve source codecs by remuxing compatible streams; player support varies by codec. MP3 supports 128/192/320 kbps and M4A uses AAC at 192 kbps. Format availability and source sizes may change, and container overhead can change final size.

Defaults are 6 preview attempts/minute/IP, 5 accepted jobs/day/IP (UTC), 12 waiting jobs, one worker, 60 minutes/video, 512 MiB/file and 3072 MiB/media with a 512 MiB free-space reserve. See .env.example for overrides. Queue admission consumes the preview ticket and daily quota atomically. Processing checks disk usage repeatedly and aborts oversized jobs; these polling limits can overshoot between checks. Provision a filesystem quota or dedicated volume for a hard physical storage ceiling. Interrupting a running job marks it failed on restart. Waiting jobs are persisted in Redis with AOF. One app replica per volume is required.

Progress describes the current input stream. Merging/encoding may have no ETA. Download/status links use random 256-bit bearer tokens. Refreshing the page with its job fragment restores job status. The API enforces link expiry at 30 minutes and a background sweep removes expired media; startup also sweeps after downtime. A transfer already in progress can finish. Quota hashes are salted; app access logging is disabled. Configure your proxy's log retention separately.

## Blocking a video

Add its video ID to BLOCKED_VIDEO_IDS (comma-separated) and redeploy, or add a video ID or canonical URL on its own line in /data/blocklist.txt. The file is read for each preview, admission, worker start, status and download. Active blocked jobs lose public access immediately and any completed media is swept. To add an ID from the EasyPanel App shell:

```sh
printf 'Video ID to block: '
read -r VIDEO_ID
printf '%s\n' "$VIDEO_ID" >> /data/blocklist.txt
```

## Tests and updates

Run `python -m unittest discover -s tests -v` inside the image. For Compose use `docker compose exec api python -m unittest discover -s tests -v`. Local tests cover URL handling, visibility, format selection, IP trust and media conversion. A successful health check does not demonstrate YouTube session acceptance. A live download requires your domain, reachable YouTube and usable source formats.

To update yt-dlp, select an upstream release, change YTDLP_VERSION in .env for Compose or the Dockerfile ARG default for EasyPanel, rebuild and redeploy. Install yt-dlp[default] together so its EJS package stays compatible. Roll back to the previous image or version if necessary.

- https://github.com/yt-dlp/yt-dlp/releases
- https://github.com/yt-dlp/yt-dlp/wiki/EJS
- https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies
- https://developers.cloudflare.com/turnstile/get-started/server-side-validation/

## Files

| Path | Purpose |
| --- | --- |
| app/main.py | Public API, Turnstile, IP limits, tickets, status, file and policy routes |
| app/jobs.py | Redis lifecycle, atomic admission, worker, expiry and subprocess limits |
| app/media.py, app/catalog.py | Cookie-scoped extraction, format catalogue and FFmpeg |
| app/settings.py, app/source.py | Deployment settings, IP trust, blocklist and URL validation |
| app/probe.py | Private operator metadata probe using the same cookie source as the worker |
| app/static/ | HTML, CSS and browser JavaScript for downloader and policy pages |
| tests/ | Python test suite |
| Dockerfile, compose.yaml, Caddyfile | EasyPanel and standalone deployment |
| .env.example, requirements.txt | Configuration and Python dependencies |
