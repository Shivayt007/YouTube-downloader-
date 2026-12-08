"""Child process: accepts only validated server-generated job specifications on stdin."""
import base64
import json
import os
import shutil
import subprocess
import sys
import resource
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from app import settings
from app.catalog import catalog, public_video
from app.settings import MAX_BYTES, MAX_DURATION, blocked
from app.source import canonical_url


@contextmanager
def cookie_copy():
    source = os.getenv("YOUTUBE_COOKIE_FILE")
    with tempfile.TemporaryDirectory() as folder:
        path = None
        encoded = os.getenv("YOUTUBE_COOKIES_B64")
        if not source and not encoded:
            uploaded = settings.DATA / "cookies" / "cookies.txt"
            if uploaded.is_file():
                source = uploaded
        if source or encoded:
            path = Path(folder) / "cookies.txt"
            if source:
                shutil.copyfile(source, path)
            else:
                path.write_bytes(base64.b64decode(encoded.strip(), validate=True))
            path.chmod(0o600)
        yield str(path) if path else None


def convert(source, dest, kind, label):
    args = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source)]
    if kind in ("m4a", "mp3"):
        rate = label.split()[2] if kind == "mp3" else "192"
        args += ["-map", "0:a:0", "-vn", "-c:a", "libmp3lame" if kind == "mp3" else "aac", "-b:a", rate+"k"]
    else:
        args += ["-map", "0:v:0", "-map", "0:a:0", "-c", "copy"]
        if kind == "mp4":
            args += ["-movflags", "+faststart", "-strict", "-2"]
    subprocess.run(args + ["-map_metadata", "-1", str(dest)], check=True, stdout=subprocess.DEVNULL)


def run(spec):
    from yt_dlp import YoutubeDL
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_BYTES, MAX_BYTES))
    url = canonical_url(spec["url"])
    if blocked(url):
        raise ValueError("This video has been blocked.")
    folder = Path.cwd()
    tick = 0.0

    def progress(event):
        nonlocal tick
        now = time.monotonic()
        if now - tick < 1:
            return
        tick = now
        total = event.get("total_bytes") or event.get("total_bytes_estimate")
        state = dict(phase="Downloading", speed=event.get("speed"), eta=event.get("eta"),
                     percent=round(100 * event.get("downloaded_bytes", 0) / total, 1) if total else None)
        write_progress(folder, state)

    with cookie_copy() as cookies:
        opts = dict(quiet=True, no_warnings=True, noprogress=True, noplaylist=True, cachedir=False,
                    socket_timeout=15, retries=2, fragment_retries=2, cookiefile=cookies,
                    outtmpl=str(folder / "source.%(ext)s"), max_filesize=MAX_BYTES,
                    merge_output_format="mkv", overwrites=True, progress_hooks=[progress])
        if spec.get("choice"):
            opts["format"] = spec["choice"]["selector"]
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            public_video(info, url, MAX_DURATION)
            choices = catalog(info, MAX_BYTES)
            if "choice" not in spec:
                return dict(title=info["title"], channel=info.get("channel"), duration=info["duration"],
                            thumbnail="https://i.ytimg.com/vi/"+info["id"]+"/hqdefault.jpg", choices=choices)
            choice = spec["choice"]
            if not any(all(c[k] == choice[k] for k in ("selector", "kind", "label")) and c["allowed"] for c in choices):
                raise ValueError("The available formats changed. Preview the link again.")
            # Process the already checked metadata, without fetching a new video identity.
            ydl.process_info(info)
        sources = [p for p in folder.glob("source.*") if p.suffix not in (".part", ".ytdl")]
        if len(sources) != 1:
            raise ValueError("The requested streams were unavailable or exceeded the size limit.")
        write_progress(folder, dict(phase="Converting", speed=None, eta=None, percent=None))
        dest = folder / ("download." + choice["kind"])
        convert(sources[0], dest, choice["kind"], choice["label"])
        if not 0 < dest.stat().st_size <= MAX_BYTES:
            raise ValueError("The completed file exceeded the size limit.")
        sources[0].unlink()
        return {"file": dest.name}


def write_progress(folder, data):
    tmp = folder / "state.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(folder / "state.json")


if __name__ == "__main__":
    try:
        print(json.dumps(run(json.load(sys.stdin))))
    except Exception as exc:
        msg = str(exc).lower()
        if type(exc) is ValueError:
            safe = str(exc)
        elif "sign in" in msg or "403" in msg or "bot" in msg:
            safe = "YouTube declined this server session. The operator may need to refresh its cookies."
        else:
            safe = "YouTube extraction or media processing failed for this format."
        print(json.dumps({"error": safe}))
        sys.exit(1)
