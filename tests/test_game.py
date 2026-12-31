"""Offline tests. All pictures and coordinates are synthetic."""

import base64
import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, TiffImagePlugin

SKILL = Path(__file__).resolve().parents[1] / "skills" / "travel-memory-game"
sys.path.insert(0, str(SKILL / "scripts"))
import build_game as builder

TEMPLATE = (
    '<!doctype html><style>__GAME_STYLE__</style>'
    '<script type="application/json" id="trip">__TRIP_JSON__</script>'
    '<script>__GAME_CODE__</script>'
)


class GameTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.photos = self.root / "photos"
        self.photos.mkdir()
        self.source = self.root / "trip.json"
        self.game = self.root / "game.html"
        self.assets = self.root / "assets"
        self.assets.mkdir()
        for name, body in (("template.html", TEMPLATE), ("game.css", "body{}"), ("game.js", "void 0;")):
            (self.assets / name).write_text(body, encoding="utf-8")
        marker = patch.object(builder, "ASSETS", self.assets)
        marker.start()
        self.addCleanup(marker.stop)

    def cli(self, *args, success=True):
        log = io.StringIO()
        with patch.object(sys, "argv", ["build_game.py", *map(str, args)]):
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                result = builder.main()
        self.assertEqual(result, 0 if success else 1, log.getvalue())

    def write_trip(self, stops, **fields):
        obj = {"title": "A walk", "stops": stops, **fields}
        self.source.write_text(json.dumps(obj), encoding="utf-8")

    def payload(self):
        html = self.game.read_text(encoding="utf-8")
        match = re.search(r'<script type="application/json" id="trip">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        return json.loads(match[1])

    def test_scan_and_build_oriented_photos(self):
        exif = Image.Exif()
        ratio = TiffImagePlugin.IFDRational
        pos = (ratio(12), ratio(30), ratio(0))
        exif[34853] = {1: "N", 2: pos, 3: "W", 4: pos}
        exif[36867] = "2024:01:02 11:00:00"
        exif[274] = 6
        Image.new("RGB", (30, 20), "blue").save(self.photos / "z.jpg", exif=exif)
        sub = self.photos / "sub"
        sub.mkdir()
        Image.new("RGBA", (2200, 100)).save(sub / "a.png")
        (sub / "bad.jpg").write_bytes(b"not a JPEG")
        self.cli("scan", self.photos, "--out", self.source)
        first, second = json.loads(self.source.read_text(encoding="utf-8"))["stops"]
        self.assertEqual((first["day"], first["lat"], first["lon"]), ("2024-01-02", 12.5, -12.5))
        self.assertEqual(second["photos"][0]["src"], "photos/sub/a.png")
        self.assertEqual(second["confidence"], "unknown")
        self.assertNotIn("lat", second)
        self.assertNotIn("day", second)
        self.cli("build", self.source, "--out", self.game)
        for stop, size in zip(self.payload()["stops"], [(20, 30), (2048, 93)]):
            prefix, data = stop["photos"][0]["src"].split(",", 1)
            self.assertEqual(prefix, "data:image/jpeg;base64")
            with Image.open(io.BytesIO(base64.b64decode(data))) as image:
                self.assertEqual(image.size, size)
                self.assertFalse(image.getexif())

    def test_script_escaping_and_field_whitelist(self):
        title = "</script><script>bad()</script> & __GAME_CODE__"
        self.write_trip([{"name": "Pier", "photos": [], "note": title,
                          "dialogue": [{"name": "Guide", "text": title, "ignore": "omit-me"}],
                          "approach": [[0, 0], [0, 0.01]]}], title=title, ignore="omit-me")
        self.cli("build", self.source, "--out", self.game)
        html = self.game.read_text(encoding="utf-8")
        self.assertEqual(html.count("</script>"), 2)
        self.assertNotIn("omit-me", html)
        self.assertEqual(self.payload()["title"], title)
        self.assertEqual(self.payload()["stops"][0]["dialogue"][0]["text"], title)

    def test_reject_paths_and_invalid_data_before_writing(self):
        for src in ("../outside.png", "/absolute.jpg", "https://example.org/x.jpg",
                    "C:/folder/file.jpg", "data:image/jpeg;base64,AA", "photos/missing.png"):
            with self.subTest(src=src):
                self.write_trip([{"name": "Pier", "photos": [{"src": src}]}])
                self.cli("build", self.source, "--out", self.game, success=False)
                self.assertFalse(self.game.exists())
        self.write_trip([{"name": "Pier", "photos": [], "lat": 91, "lon": 15}])
        self.cli("build", self.source, "--out", self.game, success=False)
        self.cli("scan", self.photos, "--out", self.assets / "draft.json", success=False)
        self.assertFalse(self.game.exists())

    def test_links_are_rejected(self):
        Image.new("RGB", (8, 8)).save(self.photos / "one.png")
        try:
            (self.root / "alias").symlink_to(self.photos, target_is_directory=True)
        except OSError:
            self.skipTest("This host does not permit directory symlinks.")
        self.write_trip([{"name": "Pier", "photos": [{"src": "alias/one.png"}]}])
        self.cli("build", self.source, "--out", self.game, success=False)
        self.assertFalse(self.game.exists())

    def test_force_protects_edited_files(self):
        self.write_trip([])
        action = ("build", self.source, "--out", self.game)
        self.cli(*action)
        self.assertEqual(self.payload()["stops"], [])
        original = self.game.read_bytes()
        self.cli(*action, success=False)
        self.cli(*action, "--force")
        self.assertEqual(self.game.read_bytes(), original)
        self.game.write_bytes(b"edited")
        self.cli(*action, "--force", success=False)
        self.assertEqual(self.game.read_bytes(), b"edited")
        self.cli("scan", self.photos, "--out", self.source, "--force", success=False)

    def test_template_must_contain_each_marker_once(self):
        (self.assets / "template.html").write_text(TEMPLATE + "__TRIP_JSON__", encoding="utf-8")
        self.write_trip([])
        self.cli("build", self.source, "--out", self.game, success=False)
        self.assertFalse(self.game.exists())

    @unittest.skipUnless(all((SKILL / "assets" / name).is_file()
                             for name in ("template.html", "game.css", "game.js")),
                         "The complete game assets are required for this integration test.")
    def test_shipped_template(self):
        self.write_trip([])
        with patch.object(builder, "ASSETS", SKILL / "assets"):
            self.cli("build", self.source, "--out", self.game)
        self.assertEqual(self.payload()["title"], "A walk")


if __name__ == "__main__":
    unittest.main()
