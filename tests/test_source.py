import unittest
from app.source import canonical_url, summarize

ID = "aqz-KE-bpKQ"
WATCH = "https://www.youtube.com/watch?v=" + ID


class SourceTests(unittest.TestCase):
    def test_supported_urls(self):
        for raw in (WATCH, f"https://youtu.be/{ID}?si=a", f"https://m.youtube.com/shorts/{ID}",
                    f"http://youtube.com/embed/{ID}", WATCH + "&list=discard&t=2"):
            with self.subTest(raw=raw):
                self.assertEqual(canonical_url(raw), WATCH)

    def test_invalid_urls(self):
        for raw in ("file:///etc/passwd", WATCH.replace("www.", "attacker."),
                    WATCH.replace(".com", ".com.evil"), WATCH.replace(".com", ".com:8080"),
                    WATCH.replace("www.", "name@www."), WATCH + "&v=", WATCH + "\n",
                    "https://youtu.be/invalid", "https://youtube.com/playlist?list=x"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                canonical_url(raw)

    def setUp(self):
        self.info = dict(id=ID, availability="public", live_status="not_live",
                         formats=[dict(height=720, vcodec="avc1"), dict(height=480, vcodec="none"),
                                  dict(height=1080, vcodec="vp9", has_drm=True)])

    def test_heights(self):
        self.assertEqual(summarize(self.info, WATCH)["heights"], [720])

    def test_restrictions(self):
        for override in (dict(id="other"), dict(availability=None), dict(availability="unlisted"),
                         dict(live_status="is_live"), dict(formats=[])):
            with self.subTest(override=override), self.assertRaises(ValueError):
                summarize(self.info | override, WATCH)
