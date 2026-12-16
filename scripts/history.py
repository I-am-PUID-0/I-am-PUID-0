"""Daily observations and separately labelled surviving-star reconstruction."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta

SNAPSHOT_FIELDS = ("stars", "forks", "docker_pulls", "release_count", "contributor_count")


def update_history(previous: dict, projects: dict, config: dict, now: datetime) -> dict:
    today = now.date().isoformat()
    retention = max(366, int(config.get("history", {}).get("retention_days", 400)))
    cutoff = (now.date() - timedelta(days=retention)).isoformat()
    allowed = {p["repository"] for p in config["projects"] + config.get("legacy_projects", [])}
    private = {p["repository"] for p in projects.get("projects", []) if p.get("public") is False}
    allowed -= private
    snapshots = {}
    for source in previous.get("snapshots", []):
        date = source.get("date", "")
        if cutoff <= date <= today:
            snapshots[date] = {"date": date, "projects": {
                name: {key: values.get(key) for key in SNAPSHOT_FIELDS}
                for name, values in source.get("projects", {}).items() if name in allowed}}
    observed = {}
    for row in projects.get("projects", []):
        name = row["repository"]
        if name not in allowed or row.get("public") is not True:
            continue
        # A retained value is NOT a measurement today. Omit stale metrics from
        # snapshots, so an outage never creates a fabricated flat trend.
        metadata = row.get("sources", {}).get("metadata", row.get("sources", {}).get("github", {}))
        github = row.get("sources", {}).get("github", {})
        metric_sources = row.get("sources", {}).get("metrics", {})
        values = {}
        for key in SNAPSHOT_FIELDS:
            source = metadata if key in ("stars", "forks") else (
                row.get("sources", {}).get("docker", {}) if key == "docker_pulls" else
                metric_sources.get("releases" if key == "release_count" else "contributors", github))
            value = len(row["releases"]) if key == "release_count" and isinstance(row.get("releases"), list) else row.get(key)
            values[key] = value if (source.get("fetched_at") or "")[:10] == today and not source.get("stale") else None
        observed[name] = values
    # On same-day temporary failures retain earlier actual observations.
    day = snapshots.setdefault(today, {"date": today, "projects": {}})
    for name, values in observed.items():
        old = day["projects"].setdefault(name, {})
        for key, value in values.items():
            if value is not None or key not in old:
                old[key] = value
    reconstructed = {name: value for name, value in deepcopy(previous.get("reconstructed_stars", {})).items()
                     if name in allowed}
    for row in projects.get("projects", []):
        name = row["repository"]
        source = row.get("star_reconstruction")
        if name not in allowed or not source or name in reconstructed:
            continue
        by_day = Counter(stamp[:10] for stamp in source.get("timestamps", []))
        running = 0
        points = []
        for date, count in sorted(by_day.items()):
            running += count
            if date >= cutoff:
                points.append({"date": date, "stars": running})
        reconstructed[name] = {"points": points, "complete": bool(source.get("complete")),
                               "method": "Timestamps of currently retained stargazers; excludes unstars. Not historical net totals.",
                               "collected_at": source.get("collected_at")}
    return {"schema_version": 1, "snapshots": [snapshots[k] for k in sorted(snapshots)],
            "reconstructed_stars": reconstructed}
