"""Cautious aggregation: unknown is not zero; project activity is not personal."""
from __future__ import annotations

from datetime import datetime, timedelta


def metric_is_stale(row: dict, metric: str) -> bool:
    sources = row.get("sources", {})
    if sources.get("github", {}).get("stale") and not sources.get("metadata"):
        return True
    if metric in ("stars", "forks"):
        source = sources.get("metadata", sources.get("github", {}))
    elif metric == "docker_pulls":
        source = sources.get("docker", {})
    else:
        source = sources.get("metrics", {}).get(
            "releases" if metric == "release_count" else "contributors", sources.get("github", {}))
    return bool(source.get("stale"))


def summarize(projects_doc: dict, history_doc: dict, contributions_doc: dict,
              config: dict, now: datetime) -> dict:
    registry = [p for p in config["projects"] if p.get("include_in_metrics", True)]
    registry += [p for p in config.get("legacy_projects", []) if p.get("include_in_metrics", False)]
    by_name = {p["repository"]: p for p in projects_doc.get("projects", [])}
    rows = [by_name.get(p["repository"], {}) for p in registry]
    coverage = {}
    result = {"coverage": coverage}
    for metric in ("stars", "forks", "docker_pulls"):
        applicable = [by_name.get(p["repository"], {}) for p in registry
                      if metric != "docker_pulls" or p.get("docker_repository")]
        values = [p[metric] for p in applicable if p.get("public") is True and type(p.get(metric)) is int]
        coverage[metric] = {"covered": len(values), "expected": len(applicable), "complete": len(values) == len(applicable)}
        coverage[metric]["stale"] = sum(1 for r in applicable if metric_is_stale(r, metric))
        result[metric] = sum(values) if values else None
    contributor_rows = [r for r in rows if r.get("public") is True and isinstance(r.get("contributors"), list)]
    contributors = {login.lower() for r in contributor_rows for login in r["contributors"]}
    result["unique_contributors"] = len(contributors) if contributor_rows else None
    coverage["unique_contributors"] = {"covered": len(contributor_rows), "expected": len(rows),
                                        "complete": len(contributor_rows) == len(rows)}
    known_projects = [r for r in rows if r.get("public") is True and type(r.get("archived")) is bool]
    result["active_projects"] = sum(1 for r in known_projects if not r["archived"]) if known_projects else None
    coverage["active_projects"] = {"covered": len(known_projects), "expected": len(rows),
                                    "complete": len(known_projects) == len(rows)}
    result["public_commits"] = contributions_doc.get("total") if contributions_doc.get("available") else None
    since = (now - timedelta(days=30)).isoformat()
    known_releases = [r for r in rows if r.get("public") is True and isinstance(r.get("releases"), list)]
    result["releases_30d"] = sum(1 for r in known_releases for release in r["releases"]
                                  if release.get("published_at", "") >= since) if known_releases else None
    coverage["releases_30d"] = {"covered": len(known_releases), "expected": len(rows),
                                "complete": len(known_releases) == len(rows)}
    # Deltas require actual observations within one day of the requested dates.
    # A 25-day-old snapshot is not a 30-day baseline.
    snapshots = history_doc.get("snapshots", [])
    result["deltas"] = {}
    for days in (7, 30, 90, 365):
        target = now.date() - timedelta(days=days)
        eligible = [s for s in snapshots if abs((datetime.fromisoformat(s["date"]).date() - target).days) <= 1]
        baseline = min(eligible, key=lambda s: abs((datetime.fromisoformat(s["date"]).date() - target).days)) if eligible else None
        delta = {}
        for metric in ("stars", "forks", "docker_pulls", "contributor_count", "release_count"):
            names = [p["repository"] for p in registry if metric != "docker_pulls" or p.get("docker_repository")]
            changes = []
            for name in names:
                current = by_name.get(name, {})
                old = (baseline or {}).get("projects", {}).get(name, {})
                current_value = len(current["releases"]) if metric == "release_count" and isinstance(current.get("releases"), list) else current.get(metric)
                if (current.get("public") is not True or metric_is_stale(current, metric)
                        or type(old.get(metric)) is not int or type(current_value) is not int):
                    break
                changes.append(current_value - old[metric])
            delta[metric] = sum(changes) if len(changes) == len(names) and names else None
        result["deltas"][str(days)] = delta
    sparklines = {}
    for entry in registry:
        name = entry["repository"]
        if by_name.get(name, {}).get("public") is not True:
            continue
        points = [{"date": s["date"], "stars": s["projects"][name]["stars"], "source": "snapshot"}
                  for s in snapshots if type(s.get("projects", {}).get(name, {}).get("stars")) is int]
        # Never splice reconstructed surviving stars into a net snapshot series.
        if len(points) < 2:
            reconstructed = history_doc.get("reconstructed_stars", {}).get(name, {})
            points = [dict(p, source="reconstructed-retained") for p in reconstructed.get("points", [])]
        sparklines[name] = points
    result["star_sparklines"] = sparklines
    return result
