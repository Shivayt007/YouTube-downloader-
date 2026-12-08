import math

from app.source import canonical_url


def public_video(info, url, max_seconds):
    if info.get("id") != canonical_url(url).split("=")[1] or info.get("availability") != "public":
        raise ValueError("This service accepts videos that YouTube identifies as public.")
    if info.get("age_limit", 0) or info.get("live_status") not in ("not_live", "was_live"):
        raise ValueError("Choose a completed, unrestricted public video.")
    duration = info.get("duration")
    if not isinstance(duration, (int, float)) or not 0 < duration <= max_seconds:
        raise ValueError(f"Choose a video with a known duration under {max_seconds // 60} minutes.")


def estimate(fmt, duration):
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if size:
        return int(size)
    rate = fmt.get("tbr")
    return math.ceil(rate * 125 * duration) if rate else None


def catalog(info, max_bytes):
    duration = info["duration"]
    formats = [f for f in info.get("formats", []) if not f.get("has_drm")
               and f.get("protocol") in ("https", "m3u8_native", "http_dash_segments")
               and str(f.get("format_id", "")).isascii()
               and str(f["format_id"]).replace("-", "").replace("_", "").isalnum()]
    audio = [f for f in formats if f.get("acodec") not in (None, "none")]
    if not audio:
        raise ValueError("YouTube returned no usable audio stream.")
    sound = next((f for f in reversed(audio) if f.get("vcodec") == "none"), audio[-1])
    choices = []

    def add(label, kind, selector, size):
        choices.append(dict(id=str(len(choices)), label=label, kind=kind, selector=selector,
                            bytes=size, allowed=size is None or size <= max_bytes))

    for f in reversed(formats):
        if not f.get("height") or f.get("vcodec") in (None, "none"):
            continue
        selector = f["format_id"]
        size = estimate(f, duration)
        if f.get("acodec") in (None, "none"):
            if sound.get("vcodec") != "none":
                continue
            selector += "+" + sound["format_id"]
            other = estimate(sound, duration)
            size = size + other if size and other else None
        label = f"{f['height']}p · {f.get('fps') or '?'} fps · {f['vcodec'].split('.')[0]} · {f['format_id']}"
        for kind in ("mp4", "mkv"):
            add(label, kind, selector, size)
    for rate in (128, 192, 320):
        add(f"MP3 · {rate} kbps", "mp3", sound["format_id"], math.ceil(duration * rate * 125))
    add("M4A · AAC 192 kbps", "m4a", sound["format_id"], math.ceil(duration * 192 * 125))
    return choices
