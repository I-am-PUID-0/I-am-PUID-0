"""Public Docker Hub pull counters are downloads, never people or installs."""
import re
from .http_client import ApiError, HttpClient


class DockerClient:
    def __init__(self, http: HttpClient | None = None):
        self.http = http or HttpClient(token="")

    def pulls(self, repository: str) -> int:
        if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repository):
            raise ApiError("Invalid Docker repository")
        data = self.http.get_json(f"https://hub.docker.com/v2/repositories/{repository}/")
        if not isinstance(data, dict) or data.get("is_private") is True:
            raise ApiError("Docker repository is not public")
        value = data.get("pull_count")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ApiError("Docker Hub pull count unavailable")
        return value
