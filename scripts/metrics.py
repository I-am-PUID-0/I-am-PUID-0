"""Cautious aggregation: unknown is not zero; project activity is not personal."""
from __future__ import annotations

from datetime import datetime, timedelta
from copy import deepcopy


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


def apply_portfolio(summary: dict, portfolio_doc: dict, config: dict, now: datetime) -> dict:
    """Override adoption totals only; selected-project metrics keep their scope.

    An unavailable catalog must never silently fall back to four featured-card
    totals. Portfolio comparisons require an identical immutable member key.
    """
    from .portfolio import SCOPE, membership_key
    result = deepcopy(summary)
    if config.get("overview", {}).get("scope", "configured") != SCOPE:
        return result
    result["portfolio_scope"] = SCOPE
    available = portfolio_doc.get("available") is True
    rows = [row for row in portfolio_doc.get("repositories", []) if row.get("public") is True]
    expected = portfolio_doc.get("expected_repositories", [row["repository"] for row in rows])
    result["repository_count"] = len(rows) if available else None
    coverage = result.setdefault("coverage", {})
    for metric in ("stars", "forks"):
        values = [row[metric] for row in rows if type(row.get(metric)) is int and row[metric] >= 0]
        complete = available and len(values) == len(expected)
        result[metric] = (sum(values) if values or not expected else None) if available else None
        coverage[metric] = {"covered": len(values) if available else 0, "expected": len(expected),
                            "complete": complete, "available": available,
                            "stale": sum(1 for row in rows if metric_is_stale(row, metric))}
    coverage["repository_count"] = {"covered": len(rows) if available else 0,
                                    "expected": len(expected), "available": available,
                                    "complete": available and len(rows) == len(expected)}
    by_name = {row["repository"].casefold(): row for row in rows}
    current_key = portfolio_doc.get("scope_key") or membership_key(expected)
    for days in (7, 30, 90, 365):
        target = now.date() - timedelta(days=days)
        eligible = [snapshot for snapshot in portfolio_doc.get("snapshots", [])
                    if snapshot.get("scope_key") == current_key
                    and abs((datetime.fromisoformat(snapshot["date"]).date() - target).days) <= 1]
        baseline = min(eligible, key=lambda s: abs((datetime.fromisoformat(s["date"]).date() - target).days)) if eligible else None
        delta = result.setdefault("deltas", {}).setdefault(str(days), {})
        for metric in ("stars", "forks"):
            delta[metric] = None
            if not available or not coverage[metric]["complete"] or not baseline:
                continue
            previous = {name.casefold(): values for name, values in baseline.get("repositories", {}).items()}
            changes = []
            for name in expected:
                row = by_name.get(name.casefold(), {})
                old = previous.get(name.casefold(), {}).get(metric)
                if metric_is_stale(row, metric) or type(old) is not int or type(row.get(metric)) is not int:
                    break
                changes.append(row[metric] - old)
            if len(changes) == len(expected):
                delta[metric] = sum(changes)
    return result
