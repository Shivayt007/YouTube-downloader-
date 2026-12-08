import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from app import settings as cfg

ROOT = str(Path(__file__).resolve().parents[1])
TTL = 1800
STOP = threading.Event()
PREVIEWS = threading.BoundedSemaphore(2)
redis = None

ENQUEUE = """
if redis.call('LLEN','queue') >= tonumber(ARGV[1]) then return -1 end
if tonumber(redis.call('GET',KEYS[1]) or 0) >= tonumber(ARGV[2]) then return -2 end
local spec = redis.call('GET',KEYS[2])
if not spec then return -3 end
redis.call('SET',KEYS[3],ARGV[4],'EX',86400)
redis.call('DEL',KEYS[2])
redis.call('INCR',KEYS[1])
redis.call('EXPIRE',KEYS[1],86400)
redis.call('RPUSH','queue',ARGV[3])
return 1
"""


def sizes(folder, pattern):
    for path in folder.glob(pattern):
        try:
            if path.is_file():
                yield path.stat().st_size
        except FileNotFoundError:
            continue


def usage():
    return sum(sizes(cfg.MEDIA, "**/*"))


def capacity():
    try:
        return usage() < cfg.MAX_DISK and shutil.disk_usage(cfg.MEDIA).free > cfg.RESERVE
    except FileNotFoundError:
        return False


def child(spec, folder, timeout):
    env = dict(os.environ, PYTHONPATH=ROOT, TMPDIR=str(folder))
    # Only the media subprocess needs the cookie path. Drop unrelated service secrets.
    for key in ("TURNSTILE_SECRET", "IP_HASH_SECRET", "REDIS_URL"):
        env.pop(key, None)
    with tempfile.TemporaryFile(dir=folder) as output:
        proc = subprocess.Popen([sys.executable, "-m", "app.media"], cwd=folder, env=env,
                                stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        deadline = time.monotonic() + timeout
        try:
            proc.stdin.write(json.dumps(spec).encode())
            proc.stdin.close()
            while proc.poll() is None:
                if STOP.wait(.35) or time.monotonic() >= deadline:
                    raise ValueError("The operation was interrupted or exceeded the time limit.")
                if not capacity() or any(n > cfg.MAX_BYTES for n in sizes(folder, "*")):
                    raise ValueError("The file or server storage limit was reached.")
            output.seek(0)
            data = json.loads(output.read(2_000_000))
            if proc.returncode or data.get("error"):
                raise ValueError(data.get("error", "Media processing failed."))
            return data
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()


def preview(url):
    if not PREVIEWS.acquire(blocking=False):
        raise ValueError("Preview slots are busy. Try again shortly.")
    try:
        with tempfile.TemporaryDirectory(dir=cfg.MEDIA, prefix="preview-") as folder:
            return child({"url": url}, Path(folder), 90)
    finally:
        PREVIEWS.release()


def fetch(job):
    raw = redis.get("job:"+job)
    return json.loads(raw) if raw else None


def save(job, data, ttl=86400):
    redis.set("job:"+job, json.dumps(data), ex=ttl)


def clean():
    now = time.time()
    for folder in cfg.MEDIA.iterdir():
        if folder.name.startswith("preview-") or not folder.is_dir():
            continue
        data = fetch(folder.name)
        if not data or (data.get("expires", now+1) <= now or cfg.blocked(data["url"])):
            if not data or data["status"] != "working":
                shutil.rmtree(folder, ignore_errors=True)


def worker():
    while not STOP.is_set():
        item = redis.blpop("queue", timeout=1)
        if not item:
            continue
        job = item[1]
        data = fetch(job)
        if not data:
            continue
        folder = cfg.MEDIA / job
        try:
            if cfg.blocked(data["url"]):
                raise ValueError("This video has been blocked.")
            folder.mkdir(mode=0o700)
            data["status"] = "working"
            save(job, data)
            result = child(data, folder, cfg.JOB_TIMEOUT)
            data.update(status="ready", file=result["file"], expires=int(time.time())+TTL)
            save(job, data, TTL)
        except Exception as exc:
            shutil.rmtree(folder, ignore_errors=True)
            message = str(exc) if type(exc) is ValueError else "Processing failed. Please preview again."
            data.update(status="error", error=message)
            save(job, data, TTL)


def maintain():
    while not STOP.wait(1):
        clean()


def start():
    import redis as driver
    global redis
    cfg.MEDIA.mkdir(parents=True, exist_ok=True)
    STOP.clear()
    socket_dir = tempfile.TemporaryDirectory()
    sock = socket_dir.name + "/redis.sock"
    dbdir = cfg.DATA / "redis"
    dbdir.mkdir(exist_ok=True)
    server = subprocess.Popen(["redis-server", "--port", "0", "--unixsocket", sock, "--dir", str(dbdir),
                               "--appendonly", "yes", "--appendfsync", "everysec", "--save", "",
                               "--maxmemory", "128mb", "--maxmemory-policy", "noeviction"],
                              stdout=subprocess.DEVNULL)
    try:
        redis = driver.Redis(unix_socket_path=sock, decode_responses=True, socket_timeout=5)
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("Redis exited. Check write access to the data volume.")
            try:
                if redis.ping():
                    break
            except driver.ConnectionError:
                time.sleep(.05)
        else:
            raise RuntimeError("Redis startup timed out.")
        queued = set(redis.lrange("queue", 0, -1))
        for key in redis.scan_iter("job:*"):
            job = key[4:]
            data = fetch(job)
            if data and (data["status"] == "working" or (data["status"] == "queued" and job not in queued)):
                shutil.rmtree(cfg.MEDIA / job, ignore_errors=True)
                data.update(status="error", error="Service restarted during processing. Please preview again.")
                save(job, data, TTL)
        for folder in cfg.MEDIA.glob("preview-*"):
            shutil.rmtree(folder, ignore_errors=True)
        clean()
        threads = [threading.Thread(target=f, daemon=True) for f in (worker, maintain)]
        for t in threads:
            t.start()
        return server, threads, socket_dir
    except BaseException:
        server.terminate()
        server.wait()
        socket_dir.cleanup()
        raise


def stop(runtime):
    server, threads, socket_dir = runtime
    STOP.set()
    for t in threads:
        t.join(6)
    server.terminate()
    server.wait()
    socket_dir.cleanup()
