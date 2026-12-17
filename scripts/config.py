"""Validate operator-owned configuration before making any network requests."""
from pathlib import Path
import re
from urllib.parse import urlsplit

import yaml

REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def load_config(path: Path) -> dict:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_config(value)
    return value


def validate_config(value: dict) -> None:
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("config: expected schema_version 1")
    profile = value.get("profile", {})
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", profile.get("username", "")):
        raise ValueError("config: invalid public profile username")
    overview = value.get("overview", {})
    if not isinstance(overview, dict) or overview.get("scope", "configured") not in {"configured", "public_owned_plus_configured"}:
        raise ValueError("config: unknown overview scope")
    for field in ("include_archived", "include_forks"):
        if field in overview and type(overview[field]) is not bool:
            raise ValueError(f"config: overview.{field} must be boolean")
    repositories, slugs = set(), set()
    projects = value.get("projects")
    if not isinstance(projects, list) or not projects:
        raise ValueError("config: projects must be a nonempty explicit allowlist")
    for project in projects + value.get("legacy_projects", []):
        if not isinstance(project, dict):
            raise ValueError("config: invalid project entry")
        repo, slug = project.get("repository", ""), project.get("slug", "")
        if not REPOSITORY.fullmatch(repo) or any(p in {".", ".."} for p in repo.split("/")):
            raise ValueError("config: invalid repository")
        if repo.lower() in repositories or slug in slugs or not SLUG.fullmatch(slug):
            raise ValueError("config: duplicate repository or invalid/duplicate slug")
        repositories.add(repo.lower())
        slugs.add(slug)
        for key in ("display_name", "role", "description"):
            text = project.get(key, "")
            if not isinstance(text, str) or not text or len(text) > 300 or any(ord(c) < 32 for c in text):
                raise ValueError(f"config: invalid {key}")
        docker = project.get("docker_repository")
        if docker is not None and not REPOSITORY.fullmatch(docker):
            raise ValueError("config: invalid Docker repository")
        for key in ("featured", "flagship", "include_in_metrics"):
            if key in project and not isinstance(project[key], bool):
                raise ValueError(f"config: {key} must be boolean")
        for key in ("upstream", "website", "attribution_source", "relationship_source"):
            if project.get(key):
                validate_url(project[key])
    for key in ("sponsors_url", "website", "discord_url", "discord_source"):
        if profile.get(key):
            validate_url(profile[key])
    if not re.fullmatch(r"[0-9*/,\-]+(?: +[0-9*/,\-]+){4}", str(value.get("refresh", {}).get("cron", ""))):
        raise ValueError("config: expected a five-field UTC cron schedule")
    for key, default, low, high in (("timeout_seconds", 20, 1, 60), ("retries", 3, 1, 5), ("max_pages", 30, 1, 100)):
        number = value.get("refresh", {}).get(key, default)
        if type(number) is not int or not low <= number <= high:
            raise ValueError(f"config: refresh.{key} must be between {low} and {high}")
    for key, enabled in value.get("sections", {}).items():
        if type(enabled) is not bool:
            raise ValueError(f"config: sections.{key} must be boolean")
    for section, field in (("animation", "enabled"), ("screenshot", "enabled"), ("releases", "include_prereleases"), ("history", "reconstruct_stars")):
        if field in value.get(section, {}) and type(value[section][field]) is not bool:
            raise ValueError(f"config: {section}.{field} must be boolean")
    for theme in value.get("themes", {}).values():
        for color in theme.values():
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                raise ValueError("config: theme values must be six-digit hex colors")
    retention = value.get("history", {}).get("retention_days", 400)
    if not isinstance(retention, int) or isinstance(retention, bool) or not 366 <= retention <= 3660:
        raise ValueError("config: retain between 366 and 3660 days for year comparisons")
    period = value.get("animation", {}).get("period_seconds", 14)
    if not isinstance(period, (int, float)) or isinstance(period, bool) or not 8 <= period <= 120:
        raise ValueError("config: animation period must be between 8 and 120 seconds")
    screenshot = value.get("screenshot", {})
    for key in ("dark_url", "light_url"):
        if screenshot.get(key):
            validate_url(screenshot[key], {"dumbarr.com"})


def validate_url(value: str, allowed_hosts: set[str] | None = None) -> None:
    if not isinstance(value, str):
        raise ValueError("config: URL must be text")
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.port not in (None, 443) or any(c in value for c in "\r\n<>\"")):
        raise ValueError("config: expected a credential-free HTTPS URL")
    if allowed_hosts and url.hostname not in allowed_hosts:
        raise ValueError("config: URL host is not allowed")
