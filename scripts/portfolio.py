"""Lightweight public-owned overview, independent of curated project cards.

Only repository metadata is discovered. Upstream repositories, releases, CI,
contributors and stargazers are never followed for discovered entries.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import re

from .http_client import ApiError, HttpClient

SCOPE = "public_owned_plus_configured"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*\Z")


def membership_key(names: list[str]) -> str:
    """Keep the original opaque key when pruning private/vanished old members."""
    return hashlib.sha256("\n".join(sorted({name.casefold() for name in names})).encode()).hexdigest()


def _registry(config: dict) -> list[dict]:
    return [p for p in config["projects"] if p.get("include_in_metrics", True)] + [
        p for p in config.get("legacy_projects", []) if p.get("include_in_metrics", False)]


def _metadata_source(row: dict) -> dict:
    sources = row.get("sources") if isinstance(row.get("sources"), dict) else {}
    source = sources.get("metadata", sources.get("github", {}))
    source = source if isinstance(source, dict) else {}
    fetched_at = source.get("fetched_at") if isinstance(source.get("fetched_at"), str) else None
    return {"fetched_at": fetched_at, "stale": bool(source.get("stale")) or not fetched_at,
            "error": source.get("error")}


def _external_row(row: dict, name: str) -> dict:
    source = _metadata_source(row)
    return {"repository": name, "public": True,
            "stars": row.get("stars") if type(row.get("stars")) is int and row["stars"] >= 0 else None,
            "forks": row.get("forks") if type(row.get("forks")) is int and row["forks"] >= 0 else None,
            "id": row.get("id") if type(row.get("id")) is int and row["id"] > 0 else None,
            "fork": row.get("fork") if type(row.get("fork")) is bool else None,
            "archived": row.get("archived") if type(row.get("archived")) is bool else None,
            "updated_at": source["fetched_at"], "sources": {"metadata": source}}


def _owned_row(raw: dict, owner: str, stamp: str) -> dict | None:
    if not isinstance(raw, dict) or type(raw.get("private")) is not bool:
        raise ApiError("Public portfolio metadata privacy schema unavailable")
    if raw["private"]:
        return None  # Never persist even the identity of a private API object.
    name = raw.get("full_name")
    owner_data = raw.get("owner")
    if (not isinstance(name, str) or not NAME.fullmatch(name)
            or not isinstance(owner_data, dict) or not isinstance(owner_data.get("login"), str)
            or name.split("/")[0].casefold() != owner.casefold()
            or owner_data["login"].casefold() != owner.casefold()):
        raise ApiError("Public portfolio owner or repository identity changed")
    if raw.get("visibility", "public") != "public":
        return None
    for field in ("stargazers_count", "forks_count"):
        if type(raw.get(field)) is not int or raw[field] < 0:
            raise ApiError("Invalid public portfolio counter")
    for field in ("fork", "archived"):
        if type(raw.get(field)) is not bool:
            raise ApiError("Invalid public portfolio repository flags")
    identifier = raw.get("id")
    if identifier is not None and (type(identifier) is not int or identifier < 1):
        raise ApiError("Invalid public portfolio repository id")
    return {"repository": name, "id": identifier, "public": True,
            "stars": raw["stargazers_count"], "forks": raw["forks_count"],
            "fork": raw["fork"], "archived": raw["archived"], "updated_at": stamp,
            "sources": {"metadata": {"fetched_at": stamp, "stale": False, "error": None}}}


def _dedupe(rows: list[dict]) -> list[dict]:
    names, identifiers, result = set(), set(), []
    for row in rows:
        name = row["repository"].casefold()
        identifier = row.get("id")
        if name in names or (identifier is not None and identifier in identifiers):
            continue
        names.add(name)
        if identifier is not None:
            identifiers.add(identifier)
        result.append(row)
    return sorted(result, key=lambda row: row["repository"].casefold())


def _snapshots(previous: dict, rows: list[dict], expected: list[str], config: dict,
               now: datetime, *, observe: bool) -> list[dict]:
    allowed = {name.casefold() for name in expected}
    canonical = {name.casefold(): name for name in expected}
    cutoff = (now.date() - timedelta(days=config.get("history", {}).get("retention_days", 400))).isoformat()
    today = now.date().isoformat()
    snapshots = {}
    for original in previous.get("snapshots", []):
        date = original.get("date", "")
        if not cutoff <= date <= today:
            continue
        original_members = original.get("members", list(original.get("repositories", {})))
        # Scope key MUST be based on the original membership, before redaction.
        key = original.get("scope_key") or membership_key(original_members)
        members = sorted({canonical[name.casefold()] for name in original_members if name.casefold() in allowed}, key=str.casefold)
        observations = {canonical[name.casefold()]: {"stars": values.get("stars"), "forks": values.get("forks")}
                        for name, values in original.get("repositories", {}).items() if name.casefold() in allowed}
        snapshots[date] = {"date": date, "scope_key": key, "members": members, "repositories": observations}
    if observe:
        key = membership_key(expected)
        day = snapshots.get(today)
        # Different scope today starts a new observation; never mingle totals.
        if day is None or day["scope_key"] != key:
            day = {"date": today, "scope_key": key, "members": list(expected), "repositories": {}}
            snapshots[today] = day
        for row in rows:
            source = row["sources"]["metadata"]
            if source.get("stale") or (source.get("fetched_at") or "")[:10] != today:
                continue
            values = day["repositories"].setdefault(row["repository"], {})
            for metric in ("stars", "forks"):
                value = row.get(metric)
                if type(value) is int:
                    values[metric] = value
    return [snapshots[date] for date in sorted(snapshots)]


def collect_portfolio(config: dict, projects_doc: dict, previous: dict, now: datetime,
                      *, http: HttpClient | None = None) -> dict:
    owner = config["profile"]["username"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", owner):
        raise ValueError("Invalid configured public portfolio owner")
    setting = config.get("overview", {})
    stamp = now.isoformat()
    if setting.get("scope", "configured") != SCOPE:
        return {"schema_version": 1, "owner": owner, "updated_at": None,
                "available": False, "stale": False, "error": None,
                "repositories": [], "expected_repositories": [], "missing_repositories": [],
                "scope_key": membership_key([]), "snapshots": []}
    registry = _registry(config)
    external = {p["repository"].casefold(): p["repository"] for p in registry
                if p["repository"].split("/")[0].casefold() != owner.casefold()}
    veto = {p["repository"].casefold() for p in config["projects"] + config.get("legacy_projects", [])
            if p.get("include_in_metrics") is False}
    curated = {row["repository"].casefold(): row for row in projects_doc.get("projects", [])}
    private = {name for name, row in curated.items() if row.get("public") is False}
    settings = config.get("refresh", {})
    http = http or HttpClient(token="", timeout=settings.get("timeout_seconds", 20),
                              retries=settings.get("retries", 3))
    try:
        raw_rows = http.paginate(f"https://api.github.com/users/{owner}/repos?type=owner&per_page=100",
                                 max_pages=settings.get("max_pages", 30))
        if not isinstance(raw_rows, list):
            raise ApiError("Public portfolio listing unavailable")
        rows = []
        for raw in raw_rows:
            row = _owned_row(raw, owner, stamp)
            if row is None or row["repository"].casefold() in private | veto:
                continue
            if row["fork"] and not setting.get("include_forks", True):
                continue
            if row["archived"] and not setting.get("include_archived", True):
                continue
            rows.append(row)
        expected = {row["repository"].casefold(): row["repository"] for row in rows}
        missing = []
        for key, name in external.items():
            if key in private:
                continue
            expected[key] = name
            row = curated.get(key, {})
            if row.get("public") is True:
                rows.append(_external_row(row, name))
            else:
                missing.append(name)
        rows = _dedupe(rows)
        # Numeric-id aliases cannot inflate expected coverage either.
        retained = {row["repository"].casefold() for row in rows} | {name.casefold() for name in missing}
        expected_names = sorted((name for key, name in expected.items() if key in retained), key=str.casefold)
        stale = bool(missing) or any(row["sources"]["metadata"]["stale"] for row in rows)
        result = {"schema_version": 1, "owner": owner, "updated_at": stamp,
                  "available": True, "stale": stale,
                  "error": "Some configured public metadata is unavailable; cached values retained" if stale else None,
                  "repositories": rows, "expected_repositories": expected_names,
                  "missing_repositories": sorted(missing, key=str.casefold),
                  "scope_key": membership_key(expected_names)}
        result["snapshots"] = _snapshots(previous if previous.get("owner", "").casefold() == owner.casefold() else {},
                                          rows, expected_names, config, now, observe=True)
        return result
    except ApiError as error:
        # A partial page set never replaces a complete catalog. Keep only the
        # configured owner/external namespace and redact known private results.
        same_owner = previous.get("owner", "").casefold() == owner.casefold()
        cached = deepcopy(previous) if same_owner else {}
        rows = []
        for row in cached.get("repositories", []):
            name = row.get("repository", "")
            if (not isinstance(name, str) or not NAME.fullmatch(name) or row.get("public") is not True
                    or name.casefold() in private | veto
                    or not (name.split("/")[0].casefold() == owner.casefold() or name.casefold() in external)):
                continue
            if row.get("fork") is True and not setting.get("include_forks", True):
                continue
            if row.get("archived") is True and not setting.get("include_archived", True):
                continue
            source = _metadata_source(row)
            source.update(stale=True, error=str(error))
            # Rebuild the safe schema; don't copy arbitrary cached keys.
            safe = _external_row(row, name)
            safe["sources"] = {"metadata": source}
            rows.append(safe)
        rows = _dedupe(rows)
        eligible = {row["repository"].casefold(): row["repository"] for row in rows}
        for key, name in external.items():
            if key not in private:
                eligible.setdefault(key, name)
        expected_names = sorted(eligible.values(), key=str.casefold)
        missing = [name for key, name in eligible.items() if key not in {row["repository"].casefold() for row in rows}]
        result = {"schema_version": 1, "owner": owner, "updated_at": cached.get("updated_at"),
                  "available": bool(cached.get("available")), "stale": True, "error": str(error),
                  "repositories": rows, "expected_repositories": expected_names,
                  "missing_repositories": sorted(missing, key=str.casefold),
                  "scope_key": membership_key(expected_names)}
        result["snapshots"] = _snapshots(cached, rows, expected_names, config, now, observe=False)
        return result
