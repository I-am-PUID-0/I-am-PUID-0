"""Mirror only the reviewed public example dashboard; never contact a deployment."""
import hashlib
import urllib.request
from urllib.error import URLError
from urllib.parse import urlsplit

from scripts.io import json_text


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("screenshot redirects are disabled")


def collect_screenshots(config: dict, previous: dict) -> dict[str, str | bytes]:
    setting = config.get("screenshot", {})
    if not setting.get("enabled"):
        return {}
    outputs = {}
    provenance = dict(previous)
    provenance["schema_version"] = 1
    opener = urllib.request.build_opener(NoRedirect())
    for theme in ("dark", "light"):
        url = setting[f"{theme}_url"]
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname != "dumbarr.com"
                or not parsed.path.startswith("/assets/images/guides/showcase/preview/")
                or parsed.query or parsed.fragment):
            raise ValueError("unreviewed screenshot source")
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "puid-profile/0.1"})
            with opener.open(request, timeout=20) as response:
                blob = response.read(5_000_001)
                if (len(blob) > 5_000_000 or not valid_webp(blob)
                        or response.headers.get_content_type() not in {"image/webp", "application/octet-stream"}):
                    raise ValueError("unexpected public screenshot format")
                outputs[f"assets/static/dashboard-{theme}.webp"] = blob
                provenance[theme] = {"url": url, "sha256": hashlib.sha256(blob).hexdigest(),
                                     "status": "current", "caption": setting["caption"]}
        except (URLError, TimeoutError, OSError, ValueError):
            # Keep the bytes on disk unchanged. Never replace good artwork with an error page.
            provenance[theme] = {**provenance.get(theme, {}), "status": "unavailable; last known image retained"}
    outputs["data/screenshot.json"] = json_text(provenance)
    return outputs


def valid_webp(blob: bytes) -> bool:
    """Validate the complete RIFF container and image/frame signatures.

    This is a bounded structural check, not an image decoder. It rejects
    truncated/empty HTML-with-an-image-header responses without a new dependency.
    """
    if len(blob) < 20 or blob[:4] != b"RIFF" or blob[8:12] != b"WEBP":
        return False
    if int.from_bytes(blob[4:8], "little") != len(blob) - 8:
        return False

    def chunks(data: bytes, start: int, stop: int, frames: bool = False) -> bool:
        position, images = start, 0
        while position < stop:
            if position + 8 > stop:
                return False
            kind = data[position:position+4]
            size = int.from_bytes(data[position+4:position+8], "little")
            payload = position + 8
            end = payload + size
            padded = end + (size % 2)
            if end > stop or padded > stop:
                return False
            if kind == b"VP8 ":
                if size < 10 or data[payload+3:payload+6] != b"\x9d\x01\x2a":
                    return False
                images += 1
            elif kind == b"VP8L":
                if size < 5 or data[payload] != 0x2F:
                    return False
                images += 1
            elif kind == b"ANMF":
                if frames or size < 24 or not chunks(data, payload+16, end, True):
                    return False
                images += 1
            elif kind == b"VP8X" and size != 10:
                return False
            elif kind == b"ANIM" and size != 6:
                return False
            position = padded
        return position == stop and images > 0

    return chunks(blob, 12, len(blob))
