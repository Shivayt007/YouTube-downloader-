import json
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool

from app import jobs, settings as cfg
from app.source import canonical_url

STATIC = Path(__file__).parent / "static"
LIMIT = """
local n=redis.call('INCR',KEYS[1])
if n==1 then redis.call('EXPIRE',KEYS[1],60) end
return n
"""


@asynccontextmanager
async def lifespan(app):
    cfg.check_settings()
    runtime = jobs.start()
    app.state.runtime = runtime
    try:
        yield
    finally:
        jobs.stop(runtime)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=STATIC), name="assets")


@app.middleware("http")
async def headers(request, next_handler):
    if request.method == "POST" and (not request.headers.get("content-length","").isdigit()
                                     or int(request.headers["content-length"]) > 8192):
        return JSONResponse({"detail":"Request body exceeds the allowed size or has no length."}, status_code=413)
    res = await next_handler(request)
    res.headers.update({"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
                        "Referrer-Policy":"no-referrer", "X-Frame-Options":"DENY",
                        "Content-Security-Policy":"default-src 'self'; script-src 'self' https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; img-src 'self' https://i.ytimg.com; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"})
    return res


@app.get("/")
def home():
    return FileResponse(STATIC/"index.html")


@app.get("/healthz")
def health():
    server, threads, _ = app.state.runtime
    if server.poll() is not None or not all(t.is_alive() for t in threads) or not jobs.redis.ping():
        raise HTTPException(503, "Service unavailable.")
    return {"status":"ok"}


@app.get("/api/config")
def config():
    return {"siteKey":os.getenv("TURNSTILE_SITE_KEY"), "contact":os.getenv("CONTACT_EMAIL"),
            "maxMinutes":cfg.MAX_DURATION//60, "maxMB":cfg.MAX_BYTES//1024**2}


class Preview(BaseModel):
    url: str = Field(max_length=2048)
    permission: StrictBool
    token: str = Field(min_length=1, max_length=2048)


class Download(BaseModel):
    ticket: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    choice: str = Field(pattern=r"^\d{1,4}$")
    permission: StrictBool


def identify(req):
    try:
        addr = cfg.client_ip(req.client.host, req.headers.get("x-forwarded-for", ""))
    except ValueError:
        raise HTTPException(400, "Invalid client address.")
    return addr, cfg.anonymous_key(addr)


def throttle(key, maximum):
    if jobs.redis.eval(LIMIT, 1, key) > maximum:
        raise HTTPException(429, "Too many requests. Try again in one minute.")


@app.get("/api/challenge")
def challenge(request: Request):
    if os.getenv("TURNSTILE_SECRET"):
        raise HTTPException(404)
    _, key = identify(request)
    throttle("challenge:"+key, 12)
    a, b = secrets.randbelow(40)+5, secrets.randbelow(40)+5
    nonce = secrets.token_urlsafe(24)
    jobs.redis.set("challenge:"+key+":"+nonce, str(a+b), ex=300)
    return {"id": nonce, "question": f"What is {a} + {b}?"}


def verify(token, addr):
    if not os.getenv("TURNSTILE_SECRET"):
        nonce, _, answer = token.partition(":")
        if re.fullmatch(r"[A-Za-z0-9_-]{32}", nonce):
            expected = jobs.redis.getdel("challenge:"+cfg.anonymous_key(addr)+":"+nonce)
            if expected is not None and answer == expected:
                return
        raise HTTPException(403, "Answer the new verification question and try again.")
    body = urlencode(dict(secret=os.environ["TURNSTILE_SECRET"], response=token, remoteip=addr)).encode()
    try:
        with urlopen("https://challenges.cloudflare.com/turnstile/v0/siteverify", data=body, timeout=8) as r:
            result = json.load(r)
    except (OSError, ValueError):
        raise HTTPException(503, "Verification service is busy. Try again.")
    if not (result.get("success") and result.get("hostname") == os.environ["PUBLIC_HOST"]
            and result.get("action") == "preview"):
        raise HTTPException(403, "Verification expired or failed. Complete the check again.")


def allowed(url):
    if cfg.blocked(url):
        raise HTTPException(451, "This video is blocked.")


@app.post("/api/preview")
def preview(data: Preview, request: Request):
    addr, key = identify(request)
    throttle("pre:"+key, 6)
    if not data.permission:
        raise HTTPException(400, "Confirm you have permission first.")
    try:
        url = canonical_url(data.url)
        allowed(url)
        verify(data.token, addr)
        info = jobs.preview(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    ticket = secrets.token_urlsafe(32)
    jobs.redis.set("preview:"+key+":"+ticket, json.dumps({"url":url, **info}), ex=300)
    return {**info, "choices":[{k:v for k,v in c.items() if k != "selector"} for c in info["choices"]],
            "ticket":ticket}


@app.post("/api/jobs", status_code=202)
def enqueue(data: Download, request: Request):
    _, key = identify(request)
    throttle("create:"+key, 10)
    if not data.permission:
        raise HTTPException(400, "Confirm you have permission first.")
    ticket = "preview:"+key+":"+data.ticket
    raw = jobs.redis.get(ticket)
    if not raw:
        raise HTTPException(410, "Preview expired or already used. Preview again.")
    info = json.loads(raw)
    allowed(info["url"])
    choice = next((c for c in info["choices"] if c["id"] == data.choice and c["allowed"]), None)
    if not choice:
        raise HTTPException(400, "Choose an available format within the file limit.")
    if not jobs.capacity():
        raise HTTPException(503, "Storage is busy. Try again later.")
    job = secrets.token_urlsafe(32)
    state = dict(url=info["url"], title=info["title"], choice=choice, status="queued")
    day = datetime.now(timezone.utc).date().isoformat()
    code = jobs.redis.eval(jobs.ENQUEUE, 3, "quota:"+day+":"+key, ticket, "job:"+job,
                           int(os.getenv("MAX_QUEUE","12")), int(os.getenv("DAILY_JOBS","5")), job, json.dumps(state))
    if code < 0:
        raise HTTPException(410 if code == -3 else 429,
                            {-1:"Queue is full. Try later.", -2:"Daily quota reached. Resets at midnight UTC.",
                             -3:"Preview already used. Preview again."}[code])
    return {"id":job}


def lookup(job):
    item = jobs.fetch(job) if re.fullmatch(r"[a-zA-Z0-9_-]{43}", job) else None
    if not item or item.get("expires", time.time()+1) <= time.time():
        raise HTTPException(410, "Link expired or unknown.")
    allowed(item["url"])
    return item


@app.get("/api/jobs/{job}")
def status(job: str, request: Request):
    _, key = identify(request)
    throttle("poll:"+key, 180)
    data = lookup(job)
    out = {k:data[k] for k in ("status","error","expires") if k in data}
    if data["status"] == "working":
        try:
            out.update(json.loads((cfg.MEDIA/job/"state.json").read_text()))
        except FileNotFoundError:
            pass
    return out


@app.get("/download/{job}")
def download(job: str, request: Request):
    _, key = identify(request)
    throttle("file:"+key, 30)
    item = lookup(job)
    if item["status"] != "ready":
        raise HTTPException(409, "File is not ready.")
    path = cfg.MEDIA/job/item["file"]
    if not path.is_file():
        raise HTTPException(410, "File has expired.")
    name = re.sub(r"[^\w .-]", "", item["title"]).strip(" .")[:100] or "video"
    return FileResponse(path, filename=name+path.suffix, media_type="application/octet-stream")


@app.get("/{page}")
def policy(page: str):
    if page not in {"terms","privacy","copyright","contact"}:
        raise HTTPException(404)
    return FileResponse(STATIC/"policy.html")
