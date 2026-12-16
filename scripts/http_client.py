"""Small bounded API transport. Credentials never cross an origin or redirect."""
from __future__ import annotations

import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ApiError(RuntimeError):
    """A deliberately non-sensitive, operator-readable collection failure."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpClient:
    ALLOWED_HOSTS = frozenset({"api.github.com", "hub.docker.com"})

    def __init__(self, token: str | None = None, *, timeout: int = 20,
                 retries: int = 3, sleep=time.sleep, opener=None):
        self.token = token if token is not None else os.getenv("GITHUB_TOKEN", os.getenv("GH_TOKEN", ""))
        self.timeout = min(60, max(1, timeout))
        self.retries = min(5, max(1, retries))
        self.sleep = sleep
        self.opener = opener or build_opener(NoRedirect())
        self.remaining: int | None = None

    @staticmethod
    def check_url(url: str) -> str:
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except (TypeError, ValueError):
            raise ApiError("Malformed API destination") from None
        if (parsed.scheme != "https" or parsed.hostname not in HttpClient.ALLOWED_HOSTS
                or parsed.username or parsed.password or port not in (None, 443)):
            raise ApiError("API destination is not allowlisted")
        return parsed.hostname

    def request_json(self, url: str, *, payload: dict | None = None,
                     accept: str = "application/vnd.github+json") -> tuple[Any, dict]:
        host = self.check_url(url)
        headers = {"User-Agent": "circuit-profile/1.0", "Accept": accept}
        if host == "api.github.com":
            headers["X-GitHub-Api-Version"] = "2022-11-28"
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
        if payload is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, headers=headers,
                          data=json.dumps(payload).encode() if payload is not None else None)
        for attempt in range(self.retries):
            try:
                with self.opener.open(request, timeout=self.timeout) as response:
                    response_headers = dict(response.headers.items())
                    remaining = response.headers.get("X-RateLimit-Remaining")
                    if remaining is not None:
                        self.remaining = int(remaining)
                    # Bound unexpectedly large public API responses.
                    body = response.read(8 * 1024 * 1024 + 1)
                    if len(body) > 8 * 1024 * 1024:
                        raise ApiError("API response exceeds size limit")
                    return json.loads(body), response_headers
            except HTTPError as exc:
                retry_after = exc.headers.get("Retry-After", "0") if exc.headers else "0"
                try:
                    retry_delay = float(retry_after)
                except (ValueError, TypeError):
                    retry_delay = 0
                retryable = exc.code in (429, 500, 502, 503, 504) or (
                    exc.code == 403 and exc.headers and
                    (exc.headers.get("X-RateLimit-Remaining") == "0" or retry_delay > 0))
                if not retryable or attempt + 1 >= self.retries or retry_delay > 30:
                    raise ApiError(f"{host} HTTP {exc.code}; previous valid values retained") from None
                self.sleep(max(2 ** attempt, retry_delay))
            except (URLError, TimeoutError, OSError):
                if attempt + 1 >= self.retries:
                    raise ApiError(f"{host} unavailable; previous valid values retained") from None
                self.sleep(2 ** attempt)
            except (ValueError, UnicodeError):
                raise ApiError(f"{host} returned invalid JSON or rate-limit metadata") from None
        raise ApiError("API retry budget exhausted")

    def get_json(self, url: str, **kwargs) -> Any:
        return self.request_json(url, **kwargs)[0]

    def paginate(self, url: str, *, max_pages: int = 30, accept="application/vnd.github+json") -> list:
        """Only return a complete page set; callers preserve old data on a cap."""
        items = []
        for _ in range(max_pages):
            data, headers = self.request_json(url, accept=accept)
            if not isinstance(data, list):
                raise ApiError("Expected a paginated API array")
            items.extend(data)
            link = next((value for key, value in headers.items() if key.lower() == "link"), "")
            next_url = None
            for part in link.split(","):
                if 'rel="next"' in part:
                    next_url = part.split("<", 1)[-1].split(">", 1)[0]
            if not next_url:
                return items
            self.check_url(next_url)
            if urlsplit(next_url).hostname != urlsplit(url).hostname:
                raise ApiError("Pagination changed API origin")
            url = next_url
        raise ApiError("Pagination limit reached; incomplete data not substituted")
