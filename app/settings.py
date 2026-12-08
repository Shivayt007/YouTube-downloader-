import hashlib
import hmac
import ipaddress
import os
import re
import secrets
from pathlib import Path

from app.source import canonical_url

DATA = Path(os.getenv("DATA_DIR", "/data"))
MEDIA = DATA / "media"
MAX_BYTES = int(os.getenv("MAX_FILE_MB", "512")) * 1024**2
MAX_DISK = int(os.getenv("MAX_MEDIA_MB", "3072")) * 1024**2
RESERVE = int(os.getenv("MIN_FREE_MB", "512")) * 1024**2
MAX_DURATION = int(os.getenv("MAX_DURATION_MIN", "60")) * 60
JOB_TIMEOUT = int(os.getenv("JOB_TIMEOUT_MIN", "30")) * 60
PROXIES = []


def client_ip(peer, forwarded, networks=None):
    trusted = PROXIES if networks is None else networks
    current = ipaddress.ip_address(peer)
    for value in reversed(forwarded.split(",") if forwarded else []):
        if not any(current in network for network in trusted):
            break
        current = ipaddress.ip_address(value.strip())
    return str(current)


def anonymous_key(ip):
    return hmac.new(os.environ["IP_HASH_SECRET"].encode(), ip.encode(), hashlib.sha256).hexdigest()


def blocked(url):
    path = DATA / "blocklist.txt"
    entries = os.getenv("BLOCKED_VIDEO_IDS", "").split(",")
    if path.exists():
        entries += path.read_text().splitlines()
    target = canonical_url(url).split("=")[1]
    for entry in entries:
        entry = entry.partition("#")[0].strip()
        if "://" in entry:
            try:
                entry = canonical_url(entry).split("=")[1]
            except ValueError:
                continue
        if entry == target:
            return True
    return False


def check_settings():
    (DATA / "cookies").mkdir(mode=0o700, parents=True, exist_ok=True)
    config = DATA / "config"
    config.mkdir(mode=0o700, exist_ok=True)
    for name in ("CONTACT_EMAIL", "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET", "TRUSTED_PROXY_CIDRS"):
        source = config / name
        if not os.getenv(name) and source.is_file():
            os.environ[name] = source.read_text().strip()
    PROXIES[:] = [ipaddress.ip_network(s.strip()) for s in os.getenv("TRUSTED_PROXY_CIDRS", "").split(",") if s.strip()]
    if not os.getenv("IP_HASH_SECRET"):
        DATA.mkdir(parents=True, exist_ok=True)
        secret_path = DATA / ".ip-secret"
        if not secret_path.exists():
            with os.fdopen(os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
                stream.write(secrets.token_hex(32))
        os.environ["IP_HASH_SECRET"] = secret_path.read_text().strip()
    for name in ("PUBLIC_HOST",):
        if not os.getenv(name, "").strip():
            raise RuntimeError(f"Set {name} in the deployment environment.")
    if len(os.environ["IP_HASH_SECRET"]) < 32:
        raise RuntimeError("IP_HASH_SECRET requires at least 32 characters.")
    if bool(os.getenv("TURNSTILE_SITE_KEY")) != bool(os.getenv("TURNSTILE_SECRET")):
        raise RuntimeError("Configure both Turnstile keys together or leave both empty.")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", os.environ["PUBLIC_HOST"]) or (os.getenv("CONTACT_EMAIL") and not re.fullmatch(
            r"[\w.+-]+@[\w.-]+\.[\w-]+", os.environ["CONTACT_EMAIL"])):
        raise RuntimeError("Check PUBLIC_HOST and CONTACT_EMAIL.")
    if min(MAX_BYTES, MAX_DISK, RESERVE, MAX_DURATION, JOB_TIMEOUT) <= 0:
        raise RuntimeError("Resource limits must be positive.")
    if os.getenv("YOUTUBE_COOKIE_FILE") and not Path(os.environ["YOUTUBE_COOKIE_FILE"]).is_file():
        raise RuntimeError("The configured cookie file is missing.")
