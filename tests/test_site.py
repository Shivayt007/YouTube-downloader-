import base64
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app import settings as cfg
from app.catalog import catalog, public_video
from app.media import convert, cookie_copy

URL = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
INFO = dict(id="aqz-KE-bpKQ", availability="public", duration=12, live_status="not_live",
            formats=[dict(format_id="140", protocol="https", acodec="aac", vcodec="none", filesize=100),
                     dict(format_id="137", protocol="https", vcodec="avc1", acodec="none", height=1080, filesize=200)])


class WebsiteTests(unittest.TestCase):
    def test_public_only(self):
        public_video(INFO, URL, 60)
        for fields in ({"availability":"unlisted"}, {"availability":"private"}, {"age_limit":18},
                       {"availability":"subscriber_only"}, {"duration":70}, {"live_status":"is_live"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                public_video(INFO | fields, URL, 60)

    def test_formats_and_limits(self):
        choices = catalog(INFO, 299)
        self.assertEqual([c["kind"] for c in choices], ["mp4","mkv","mp3","mp3","mp3","m4a"])
        self.assertEqual((choices[0]["bytes"],choices[0]["selector"],choices[0]["allowed"]), (300,"137+140",False))
        self.assertTrue(catalog(INFO, 300)[0]["allowed"])

    def test_proxy_trust(self):
        trust = [ipaddress.ip_network("10.2.0.5/32")]
        self.assertEqual(cfg.client_ip("10.2.0.5", "192.0.2.99, 192.0.2.20", trust), "192.0.2.20")
        self.assertEqual(cfg.client_ip("192.0.2.20", "192.0.2.99", trust), "192.0.2.20")

    def test_cookie_is_private_and_ephemeral(self):
        cookie = b"# Netscape HTTP Cookie File\n"
        with patch.dict(os.environ, {"YOUTUBE_COOKIE_FILE":"", "YOUTUBE_COOKIES_B64":base64.b64encode(cookie).decode()}):
            with cookie_copy() as name:
                path = Path(name)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.read_bytes(), cookie)
            self.assertFalse(path.exists())

    def test_automatic_cookie_rotation(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cfg, "DATA", Path(folder)), patch.dict(
                os.environ, {"YOUTUBE_COOKIE_FILE": "", "YOUTUBE_COOKIES_B64": ""}):
            with cookie_copy() as missing:
                self.assertIsNone(missing)
            source = Path(folder) / "cookies" / "cookies.txt"
            source.parent.mkdir()
            for value in ("first", "rotated"):
                source.write_text(value)
                with cookie_copy() as name:
                    self.assertEqual(Path(name).read_text(), value)
                    self.assertNotEqual(Path(name), source)
            source.unlink()
            with cookie_copy() as missing:
                self.assertIsNone(missing)

    def test_host_only_environment(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cfg, "DATA", Path(folder)), patch.dict(
                os.environ, {"PUBLIC_HOST":"video.example.org"}, clear=True), patch.object(cfg, "PROXIES", []):
            config = Path(folder) / "config"
            config.mkdir()
            for key, value in dict(CONTACT_EMAIL="support@example.org", TURNSTILE_SITE_KEY="site",
                                   TURNSTILE_SECRET="secret", TRUSTED_PROXY_CIDRS="10.1.1.1/32").items():
                (config / key).write_text(value)
            cfg.check_settings()
            self.assertTrue((Path(folder) / "cookies").is_dir())
            self.assertEqual(os.environ["TURNSTILE_SITE_KEY"], "site")
            self.assertEqual(cfg.client_ip("10.1.1.1", "192.0.2.1"), "192.0.2.1")

    def test_blocklist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cfg, "DATA", Path(tmp)):
            (Path(tmp)/"blocklist.txt").write_text(URL)
            self.assertTrue(cfg.blocked(URL))

    def test_ffmpeg_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder/"input.mkv"
            subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=size=64x64:rate=5",
                            "-f","lavfi","-i","sine=frequency=440","-t","1","-c:v","mpeg4","-c:a","aac",
                            str(source)],check=True)
            for kind,label in (("mp4",""),("mkv",""),("mp3","MP3 · 128 kbps"),("mp3","MP3 · 192 kbps"),
                               ("mp3","MP3 · 320 kbps"),("m4a","")):
                with self.subTest(kind=kind,label=label):
                    dest = folder/("out."+kind)
                    convert(source, dest, kind, label)
                    result = subprocess.check_output(["ffprobe","-loglevel","error","-show_streams",
                                                      "-of","json",str(dest)])
                    streams = json.loads(result)["streams"]
                    self.assertIn("audio",[s["codec_type"] for s in streams])
                    self.assertEqual(any(s["codec_type"]=="video" for s in streams),kind in ("mp4","mkv"))
                    if kind=="mp3":
                        self.assertEqual(int(streams[0]["bit_rate"]), int(label.split()[2])*1000)

class MinimalSettingsTests(unittest.TestCase):
    def test_host_only_with_empty_volume(self):
        from app.main import config
        with tempfile.TemporaryDirectory() as folder, patch.object(cfg, "DATA", Path(folder)), patch.dict(
                os.environ, {"PUBLIC_HOST":"video.example.org"}, clear=True), patch.object(cfg, "PROXIES", []):
            cfg.check_settings()
            self.assertIsNone(config()["siteKey"])
            self.assertIsNone(config()["contact"])
