"""ASGI request tests with Redis, upstream metadata and Turnstile replaced at the boundary."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app import main
from app.catalog import catalog
from test_site import INFO, URL


async def request(path, method="GET", payload=None):
    data = json.dumps(payload).encode() if payload is not None else b""
    headers = [(b"host", b"localhost"), (b"content-type",b"application/json"),(b"content-length",str(len(data)).encode())]
    scope = dict(type="http", asgi={"version":"3.0","spec_version":"2.4"}, http_version="1.1",
                 method=method, scheme="http", path=path, raw_path=path.encode(), query_string=b"",
                 headers=headers, client=("127.0.0.1",443), server=("localhost",80),root_path="")
    messages = []
    async def receive():
        return {"type":"http.request","body":data,"more_body":False}
    async def send(event):
        messages.append(event)
    await main.app(scope, receive, send)
    return messages[0]["status"], b"".join(m.get("body",b"") for m in messages[1:])


class Routes(unittest.TestCase):
    def test_pages(self):
        for route in ("/","/privacy","/terms","/copyright","/contact","/assets/site.js"):
            with self.subTest(route=route):
                status,body = asyncio.run(request(route))
                self.assertEqual(status,200)
                self.assertTrue(body)

    def test_preview_queue_and_file_routes(self):
        store = {}
        fake = MagicMock()
        fake.set.side_effect = lambda k,v,ex: store.update({k:v})
        fake.get.side_effect = store.get

        def evaluate(script,count,*args):
            if script == main.LIMIT:
                return 1
            quota,ticket,record,limit,daily,job,state = args
            store.pop(ticket)
            store[record] = state
            return 1

        fake.eval.side_effect = evaluate
        info = dict(title="Example", channel="Test", duration=12, thumbnail="", choices=catalog(INFO,1000000))
        with tempfile.TemporaryDirectory() as folder, patch.object(main.jobs,"redis",fake), patch.object(
                main.jobs,"preview",return_value=info), patch.object(main,"verify"), patch.object(main.jobs,"capacity",return_value=True
                ), patch.object(main.cfg,"MEDIA",Path(folder)), patch.dict(os.environ,IP_HASH_SECRET="test"*10):
            payload = dict(url=URL,permission=True,token="valid")
            self.assertEqual(asyncio.run(request("/api/preview","POST",payload|{"permission":False}))[0],400)
            code,body = asyncio.run(request("/api/preview","POST",payload))
            self.assertEqual(code,200)
            preview = json.loads(body)
            self.assertNotIn("selector",preview["choices"][0])
            submission = dict(ticket=preview["ticket"],choice="0",permission=True)
            code,body = asyncio.run(request("/api/jobs","POST",submission))
            self.assertEqual(code,202)
            job = json.loads(body)["id"]
            self.assertEqual(asyncio.run(request("/api/jobs","POST",submission))[0],410)
            code,body = asyncio.run(request("/api/jobs/"+job))
            self.assertEqual(json.loads(body)["status"],"queued")
            self.assertEqual(asyncio.run(request("/download/"+job))[0],409)
            state = json.loads(store["job:"+job])
            directory = Path(folder)/job
            directory.mkdir()
            (directory/"download.mp4").write_bytes(b"demo")
            store["job:"+job] = json.dumps(state|dict(status="ready",file="download.mp4",expires=9999999999))
            self.assertEqual(asyncio.run(request("/download/"+job)),(200,b"demo"))
            store["job:"+job] = json.dumps(state|dict(status="ready",file="download.mp4",expires=1))
            self.assertEqual(asyncio.run(request("/download/"+job))[0],410)
            main.jobs.clean()
            self.assertFalse(directory.exists())

    def test_local_question_is_bound_and_single_use(self):
        from fastapi import HTTPException
        store = {}
        fake = MagicMock()
        fake.set.side_effect = lambda k,v,ex: store.update({k:v})
        fake.getdel.side_effect = lambda k: store.pop(k,None)
        fake.eval.return_value = 1
        with patch.dict(os.environ, {"IP_HASH_SECRET":"x"*32}, clear=True), patch.object(main.jobs,"redis",fake):
            code, body = asyncio.run(request("/api/challenge"))
            self.assertEqual(code,200)
            nonce = json.loads(body)["id"]
            token = nonce+":"+next(iter(store.values()))
            with self.assertRaises(HTTPException):
                main.verify(token,"192.0.2.1")
            main.verify(token,"127.0.0.1")
            with self.assertRaises(HTTPException):
                main.verify(token,"127.0.0.1")
