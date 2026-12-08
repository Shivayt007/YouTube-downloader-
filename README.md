# Framekeep · Public YouTube downloader

FastAPI serves a mobile-first interface and a single media worker. Redis runs privately over a Unix socket in the same container for a one-App EasyPanel deployment. Only the worker and two bounded previews contact YouTube. The operator can supply a server-side cookie file. Visitors never upload cookies or sign in.

## Deploy on your existing EasyPanel App

1. Use GitHub source **Shivayt007/YouTube-downloader-**, branch **main**, build path **/**, Dockerfile builder, path **Dockerfile**. Leave Start Command empty and replicas at **1**. The image includes Python, yt-dlp with its matching EJS package, Deno, Redis and FFmpeg.
2. Under **Domains**, point the downloader's own HTTPS hostname to container port **8000** using HTTP internally. Use the downloader hostname for PUBLIC_HOST, not your admin panel hostname. Use EasyPanel's existing ingress for TLS. Leave host port publishing disabled. Configure DNS directly to the VPS for the instructions below.
3. Under **Mounts/Storage**, add a named volume at **/data**. This holds queue state, the IP hashing key, temporary media and the blocklist. The container runs as UID/GID 10001. A new Docker named volume inherits the image directory ownership; an existing bind directory must be writable by 10001.
4. Upload your Netscape-format export as **/data/cookies/cookies.txt** on the private volume, or mount the file at that exact container path. The file must be readable by UID 10001. Leave both cookie environment fields empty for automatic detection. The preview, worker and operator probe check this file on every operation. Replace it to rotate the session or remove it to use anonymous mode. For active downloads, use an atomic rename when replacing the file in the volume. Keep the file out of GitHub and chat.
5. In Cloudflare Turnstile create a widget for the exact downloader hostname, choose Managed and keep pre-clearance off. Set these **Environment** fields:

| Name | Value |
| --- | --- |
| PUBLIC_HOST | Bare downloader hostname, without scheme, port or slash |
| CONTACT_EMAIL | Monitored takedown and support address |
| TURNSTILE_SITE_KEY | Widget site key |
| TURNSTILE_SECRET | Widget secret key |
| TRUSTED_PROXY_CIDRS | Exact IP of the EasyPanel ingress on the app-facing network with /32 for IPv4 or /128 for IPv6 |

   To find the ingress, use the **VPS host** terminal: run `docker ps --format '{{.Names}}'` and identify the running Traefik and app containers. For each name run `docker inspect --format '{{range $k,$v := .NetworkSettings.Networks}}{{println $k $v.IPAddress}}{{end}}' CONTAINER` with CONTAINER replaced by its actual name. Choose the ingress IP on the common network. A Swarm ingress path may present a different immediate peer. To identify the actual source, observe the app-facing connection on the host while opening the domain. Trust only verified ingress peers that sanitize forwarded headers; never trust the whole Internet. Keep the application inaccessible directly. Recheck after proxy/network changes. Without a trusted hop, all users behind that proxy share its quotas. Additional CDN proxies require their own verified trust configuration.
6. Click **Deploy**, then open the downloader domain. Paste a permitted public YouTube link, confirm permission, complete Turnstile, preview and choose an output. /healthz reports API, Redis and worker health. Files appear after processing and expire after 30 minutes. Add an EasyPanel health check for /healthz if available.

**Only PUBLIC_HOST in Environment:** place the contact email, Turnstile keys and (when needed) trusted proxy CIDRs in separate plain-text files under /data/config. Name each file exactly like its variable in the table and put just its value inside. Set these up before starting the app. Existing environment values take precedence. Restart after changing configuration files. Cookie uploads are picked up immediately for new operations.

The four required settings are operator-specific. A missing value fails startup with its name. The IP hashing key is created on the persistent volume. To refresh cookies replace the private mount contents, redeploy if the mount mechanism requires it, and keep the same path. The next new child process reads the current file.

**Environment-only cookie option for EasyPanel.** If your panel has no file-mount editor, leave YOUTUBE_COOKIE_FILE empty and set YOUTUBE_COOKIES_B64 to the single-line Base64 encoding of your Netscape cookies.txt export. Generate it locally on Windows with PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\cookies.txt).Path)) | Set-Clipboard`. Paste it only into the private EasyPanel Environment field, save and deploy. Base64 is reversible and must be protected like the original cookie file. The mounted file takes priority when both are set.

## Standalone VPS with Compose and Caddy

Use a Linux VPS with Docker Engine and Compose, DNS pointing directly to it, and inbound TCP 80/443. Clone the repository and run from its root:

```sh
cp .env.example .env
chmod 600 .env
mkdir -p secrets
```

Fill the four required fields in .env. To enable cookies, place the exported file in secrets/youtube-cookies.txt, set its ownership/permissions as above, and set YOUTUBE_COOKIE_FILE=/run/secrets/youtube-cookies.txt. Alternatively upload /data/cookies/cookies.txt in the state volume and leave both cookie fields empty. Start with:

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

Run `python -m unittest discover -s tests -v` inside the image. For Compose use `docker compose exec api python -m unittest discover -s tests -v`. Local tests cover URL handling, visibility, format selection, IP trust and media conversion. A successful health check does not demonstrate YouTube session acceptance. A live download requires your domain, Turnstile credentials, reachable YouTube and usable source formats.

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
