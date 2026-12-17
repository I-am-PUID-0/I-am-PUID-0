"""Public screenshot provenance, malformed responses and cold-start integration."""
from argparse import Namespace
from copy import deepcopy
from email.message import Message
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from scripts.config import load_config
from scripts.main import run
from scripts.screenshot import NoRedirect, collect_screenshots

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_BASE = "https://dumbarr.com/assets/images/guides/showcase/preview/"


class Response(io.BytesIO):
    def __init__(self, blob, mime="image/webp"):
        super().__init__(blob)
        self.headers = Message()
        self.headers["Content-Type"] = mime


class ScreenshotTests(unittest.TestCase):
    def setUp(self):
        self.config = {"screenshot": {"enabled": True, "dark_url": PUBLIC_BASE + "dark.webp",
            "light_url": PUBLIC_BASE + "light.webp", "caption": "Public documentation example"}}
        self.previous = {"schema_version": 1, "dark": {"sha256": "old-dark", "url": PUBLIC_BASE + "dark.webp"},
                         "light": {"sha256": "old-light", "url": PUBLIC_BASE + "light.webp"}}

    def collect_with(self, responses, previous=None):
        opener = Mock()
        opener.open.side_effect = responses
        with patch("scripts.screenshot.urllib.request.build_opener", return_value=opener):
            outputs = collect_screenshots(self.config, self.previous if previous is None else previous)
        return outputs, opener

    def test_real_reviewed_webp_accepted_with_hash_and_no_credentials(self):
        # The committed real asset exercises VP8X + ANIM + ANMF, not a fake magic header.
        image = (ROOT / "assets/static/dashboard-dark.webp").read_bytes()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "must-not-be-forwarded", "GH_TOKEN": "nor-this"}):
            outputs, opener = self.collect_with([Response(image), Response(image, "application/octet-stream")])
        for theme in ("dark", "light"):
            self.assertEqual(outputs[f"assets/static/dashboard-{theme}.webp"], image)
        provenance = json.loads(outputs["data/screenshot.json"])
        self.assertEqual(provenance["dark"]["sha256"], hashlib.sha256(image).hexdigest())
        self.assertEqual(provenance["light"]["status"], "current")
        for call in opener.open.call_args_list:
            request = call.args[0]
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIsNone(request.get_header("Cookie"))
            self.assertIsNone(request.get_header("Proxy-Authorization"))
            self.assertTrue(request.full_url.startswith(PUBLIC_BASE))
        self.assertNotIn("must-not-be-forwarded", outputs["data/screenshot.json"])

    def test_network_or_redirect_failure_preserves_provenance_and_image(self):
        failures = [URLError("unavailable"), HTTPError(PUBLIC_BASE + "light.webp", 302, "redirect", {}, None)]
        outputs, _ = self.collect_with(failures)
        self.assertFalse(any(name.endswith(".webp") for name in outputs))
        provenance = json.loads(outputs["data/screenshot.json"])
        self.assertEqual(provenance["dark"]["sha256"], "old-dark")
        self.assertEqual(provenance["light"]["sha256"], "old-light")
        self.assertIn("retained", provenance["light"]["status"])
        self.assertNotIn("status", self.previous["dark"], "input provenance must not be mutated")
        with self.assertRaisesRegex(ValueError, "redirect"):
            NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/private")

    def test_html_and_oversized_payloads_never_replace_image(self):
        outputs, _ = self.collect_with([Response(b"<html>unavailable</html>", "text/html"), Response(b"x" * 5_000_001)])
        self.assertFalse(any(name.endswith(".webp") for name in outputs))

    def test_truncated_magic_header_webp_never_replaces_image(self):
        # Valid RIFF magic alone is not a valid image: it has no pixel chunks.
        broken = b"RIFF\x04\x00\x00\x00WEBP"
        outputs, _ = self.collect_with([Response(broken), Response(broken)])
        self.assertFalse(any(name.endswith(".webp") for name in outputs))
        self.assertEqual(json.loads(outputs["data/screenshot.json"])["dark"]["sha256"], "old-dark")

    def test_unreviewed_source_refused_before_network(self):
        for url in ("https://example.org/dashboard.webp", "https://dumbarr.com/private.webp", PUBLIC_BASE + "dark.webp?token=bad"):
            with self.subTest(url=url), patch("scripts.screenshot.urllib.request.build_opener") as opener:
                self.config["screenshot"]["dark_url"] = url
                with self.assertRaisesRegex(ValueError, "unreviewed"):
                    collect_screenshots(self.config, self.previous)
                opener.return_value.open.assert_not_called()

    def test_disabled_collection_does_not_contact_network(self):
        self.config["screenshot"]["enabled"] = False
        with patch("scripts.screenshot.urllib.request.build_opener") as opener:
            self.assertEqual(collect_screenshots(self.config, self.previous), {})
            opener.assert_not_called()


class ColdScreenshotIntegrationTests(unittest.TestCase):
    def test_first_screenshot_failure_hides_image_in_effective_render_configuration(self):
        config = load_config(ROOT / "config.yaml")
        config["overview"] = {"scope": "configured"}
        config["screenshot"]["enabled"] = True
        project_doc = {"schema_version": 1, "updated_at": "2026-12-16T12:00:00+00:00", "projects": []}
        captured = {}
        def render(effective_config, *args):
            captured.update(deepcopy(effective_config))
            return {"README.md": "Public profile; no missing screenshot markup.\n"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = Namespace(root=root, refresh=True, validate=False)
            with patch("scripts.main.load_config", return_value=config), \
                    patch("scripts.main.read_json", side_effect=[{}, {}, {}, {}]), \
                    patch("scripts.collect.collect", return_value=(project_doc, {})), \
                    patch("scripts.history.update_history", return_value={}), \
                    patch("scripts.screenshot.collect_screenshots", return_value={"data/screenshot.json": '{"schema_version":1}'}), \
                    patch("scripts.render.render", side_effect=render):
                self.assertEqual(run(args), 0)
            self.assertFalse(captured["screenshot"]["enabled"])
            self.assertTrue(config["screenshot"]["enabled"], "operator configuration must remain unchanged")
            self.assertTrue((root / "README.md").exists())


if __name__ == "__main__":
    unittest.main()
