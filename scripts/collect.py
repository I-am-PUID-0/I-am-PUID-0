"""Refresh only the registry; preserve last-known-good values field by field."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import logging

from .docker_client import DockerClient
from .github_client import GitHubClient, PrivateRepository
from .http_client import ApiError, HttpClient


def collect(config: dict, previous_projects: dict, previous_contributions: dict,
            now: datetime, *, github=None, docker=None) -> tuple[dict, dict]:
    registry = config["projects"] + config.get("legacy_projects", [])
    settings = config.get("refresh", {})
    http = HttpClient(timeout=settings.get("timeout_seconds", 20), retries=settings.get("retries", 3))
    github = github or GitHubClient([p["repository"] for p in registry], http=http,
                                    max_pages=settings.get("max_pages", 30))
    docker = docker or DockerClient(HttpClient(token="", timeout=settings.get("timeout_seconds", 20),
                                                retries=settings.get("retries", 3)))
    previous = {p["repository"]: p for p in previous_projects.get("projects", [])}
    rows = []
    stamp = now.isoformat()
    for entry in registry:
        name = entry["repository"]
        logging.getLogger(__name__).info("Collecting public registry project %s", name)
        row = deepcopy(previous.get(name, {"repository": name}))
        sources = row.setdefault("sources", {})
        errors = []
        try:
            metadata = github.metadata(name)
        except PrivateRepository:
            rows.append({"repository": name, "public": False,
                         "sources": {"github": {"fetched_at": stamp, "stale": False,
                                                 "error": "Repository is not public; cached values removed"}}})
            continue
        except ApiError as exc:
            old = sources.get("github", {})
            sources["github"] = {"fetched_at": old.get("fetched_at"), "stale": True, "error": str(exc)}
            # Public identity could not be reverified, so no retained metric
            # qualifies as a fresh observation even if a prior metadata-source
            # entry exists from an earlier successful run.
            for key in ("metadata", "docker"):
                if key in sources:
                    sources[key]["stale"] = True
            for source in sources.get("metrics", {}).values():
                source["stale"] = True
            # Never begin other requests before public identity verification.
            rows.append(row)
            continue
        row.update({"public": True, "stars": metadata["stargazers_count"], "forks": metadata["forks_count"],
                    "language": metadata.get("language"), "archived": bool(metadata.get("archived")),
                    "description": metadata.get("description") or "", "updated_at": stamp})
        row["repository"] = name
        metric_fetches = [
            ("releases", lambda: github.releases(name)),
            ("contributors", lambda: github.contributors(name)),
            ("build", lambda: github.build(name, workflow=entry.get("build_workflow"), branch=metadata.get("default_branch"))),
        ]
        if not row["archived"]:
            metric_fetches.append(("activity_30d", lambda: github.recent_activity(
                name, now - timedelta(days=30), f'{config["profile"]["username"]}/{config["profile"]["username"]}')))
        else:
            row["activity_30d"] = None
        metric_sources = sources.setdefault("metrics", {})
        for key, fetch in metric_fetches:
            try:
                value = fetch()
                row[key] = value
                if key == "contributors":
                    row["contributor_count"] = len(value)
                metric_sources[key] = {"fetched_at": stamp, "stale": False, "error": None}
            except ApiError as exc:
                errors.append(f"{key}: {exc}")
                row.setdefault(key, None)
                old = metric_sources.get(key, {})
                metric_sources[key] = {"fetched_at": old.get("fetched_at"), "stale": True, "error": str(exc)}
        sources["github"] = {"fetched_at": stamp, "stale": bool(errors), "error": "; ".join(errors) or None}
        # Distinguish a successful metadata fetch from a retained optional metric.
        sources["metadata"] = {"fetched_at": stamp, "stale": False, "error": None}
        if entry.get("docker_repository"):
            try:
                row["docker_pulls"] = docker.pulls(entry["docker_repository"])
                sources["docker"] = {"fetched_at": stamp, "stale": False, "error": None}
            except ApiError as exc:
                row.setdefault("docker_pulls", None)
                old = sources.get("docker", {})
                sources["docker"] = {"fetched_at": old.get("fetched_at"), "stale": True, "error": str(exc)}
        else:
            row["docker_pulls"] = None
        # Reconstruct once, then use snapshots. These are surviving stars, not
        # historic net star totals (GitHub cannot recover people who unstarred).
        if config.get("history", {}).get("reconstruct_stars") and not row.get("star_reconstruction"):
            try:
                stars = github.stargazers(name, max_pages=config["history"].get("star_max_pages", 30))
                row["star_reconstruction"] = {"timestamps": [v["starred_at"] for v in stars],
                                               "collected_at": stamp, "complete": True}
            except ApiError as exc:
                sources["star_reconstruction"] = {"fetched_at": None, "stale": True, "error": str(exc)}
        rows.append(row)
    projects_doc = {"schema_version": 1, "updated_at": stamp, "projects": rows}
    logging.getLogger(__name__).info("Collecting public authored commit history")
    try:
        contributions = github.public_commits(config["profile"]["username"], now)
        contributions["stale"] = False
        contributions["error"] = None
    except ApiError as exc:
        contributions = deepcopy(previous_contributions) if previous_contributions.get("available") else {
            "schema_version": 1, "updated_at": None, "available": False,
            "days": [], "total": None, "source": "Public authored commit history unavailable",
            "partial": False, "filtered": True, "summary": {}}
        contributions["stale"] = True
        contributions["error"] = str(exc)
    return projects_doc, contributions
