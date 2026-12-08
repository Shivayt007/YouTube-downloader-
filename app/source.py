import re
from urllib.parse import parse_qs, urlsplit


def canonical_url(raw: str) -> str:
    """Only the validated 11-character ID ever enters the extractor URL."""
    if len(raw) > 2048 or not raw.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in raw):
        raise ValueError("Enter a YouTube video URL without spaces or control characters.")
    parsed = urlsplit(raw)
    host = parsed.netloc.lower()
    if parsed.scheme not in {"http", "https"} or host not in {
        "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"
    }:
        raise ValueError("Use a youtube.com or youtu.be video link.")
    parts = parsed.path.strip("/").split("/")
    if host == "youtu.be" and len(parts) == 1:
        video_id = parts[0]
    elif host != "youtu.be" and parsed.path == "/watch":
        ids = parse_qs(parsed.query, keep_blank_values=True).get("v", [])
        video_id = ids[0] if len(ids) == 1 else ""
    elif host != "youtu.be" and len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
        video_id = parts[1]
    else:
        video_id = ""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
        raise ValueError("The link must identify one YouTube video.")
    return f"https://www.youtube.com/watch?v={video_id}"


def summarize(info: dict, url: str) -> dict:
    if info.get("id") != url.split("=")[-1] or info.get("availability") != "public":
        raise ValueError("YouTube did not confirm this video is public.")
    if info.get("live_status") not in {"not_live", "was_live"}:
        raise ValueError("Only completed videos are supported.")
    qualities = sorted({f["height"] for f in info.get("formats", [])
                        if f.get("vcodec") not in (None, "none") and isinstance(f.get("height"), int)
                        and not f.get("has_drm")})
    if not qualities:
        raise ValueError("YouTube returned no accessible video qualities.")
    return {"title": info.get("title"), "channel": info.get("channel"),
            "duration_seconds": info.get("duration"), "thumbnail": info.get("thumbnail"),
            "heights": qualities}
