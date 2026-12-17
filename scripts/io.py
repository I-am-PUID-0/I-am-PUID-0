"""Strict generated-data checks and prepare-before-replace atomic output writes."""
import json
import os
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: expected JSON object; refusing to discard data")
    return value


def json_text(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def validate_portfolio(portfolio: dict, config: dict) -> None:
    """Only publish the configured owner's public catalog and explicit additions."""
    from datetime import date
    from scripts.config import REPOSITORY

    if not portfolio:
        return
    owner = config["profile"]["username"]
    if portfolio.get("schema_version") != 1 or portfolio.get("owner") != owner:
        raise ValueError("portfolio: owner or schema mismatch")
    explicit = {p["repository"].lower() for p in config["projects"] if p.get("include_in_metrics", True)}
    explicit.update(p["repository"].lower() for p in config.get("legacy_projects", []) if p.get("include_in_metrics", False))
    expected = portfolio.get("expected_repositories", [])
    if not isinstance(expected, list) or any(not isinstance(repo, str) for repo in expected):
        raise ValueError("portfolio: expected repository names")
    identities = set()
    for repo in expected:
        if not REPOSITORY.fullmatch(repo) or repo.lower() in identities:
            raise ValueError("portfolio: malformed or duplicate repository")
        if repo.split("/")[0].lower() != owner.lower() and repo.lower() not in explicit:
            raise ValueError("portfolio: repository outside configured public scope")
        identities.add(repo.lower())
    def metric(number):
        if number is not None and (type(number) is not int or number < 0):
            raise ValueError("portfolio: invalid public counter")
    rows = portfolio.get("repositories", [])
    if not isinstance(rows, list):
        raise ValueError("portfolio: expected public repository list")
    seen = set()
    seen_ids = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("repository"), str):
            raise ValueError("portfolio: malformed repository row")
        repo = row.get("repository", "")
        if repo.lower() not in identities or repo.lower() in seen or row.get("public") is not True:
            raise ValueError("portfolio: unexpected, duplicate or non-public repository")
        seen.add(repo.lower())
        identifier = row.get("id")
        if identifier is not None:
            if type(identifier) is not int or identifier < 1 or identifier in seen_ids:
                raise ValueError("portfolio: invalid or duplicate repository identity")
            seen_ids.add(identifier)
        for key in ("stars", "forks"):
            metric(row.get(key))
        for key in ("fork", "archived"):
            if row.get(key) is not None and type(row[key]) is not bool:
                raise ValueError("portfolio: invalid repository status")
    missing = portfolio.get("missing_repositories", [])
    if not isinstance(missing, list) or any(not isinstance(repo, str) or repo.lower() not in identities or repo.lower() in seen for repo in missing):
        raise ValueError("portfolio: invalid missing-repository coverage")
    for field in ("available", "stale"):
        if type(portfolio.get(field)) is not bool:
            raise ValueError("portfolio: invalid collection status")
    days = set()
    for snapshot in portfolio.get("snapshots", []):
        date.fromisoformat(snapshot["date"])
        if snapshot["date"] in days:
            raise ValueError("portfolio: duplicate daily observation")
        days.add(snapshot["date"])
        for repo in snapshot.get("members", []):
            if repo.lower() not in identities:
                raise ValueError("portfolio: historical member outside current public scope")
        for repo, values in snapshot.get("repositories", {}).items():
            if repo.lower() not in identities:
                raise ValueError("portfolio: historical repository outside current public scope")
            metric(values.get("stars"))
            metric(values.get("forks"))


def validate_data(projects: dict, contributions: dict, history: dict, config: dict) -> None:
    allowlist = {p["repository"] for p in config["projects"] + config.get("legacy_projects", [])}
    rows = projects.get("projects", [])
    if not isinstance(rows, list):
        raise ValueError("projects: expected list")
    seen = set()
    for row in rows:
        repo = row.get("repository")
        if repo not in allowlist or repo in seen:
            raise ValueError("projects: unknown or duplicate repository")
        seen.add(repo)
        if row.get("private") is True or row.get("public") is False:
            if set(row) - {"repository", "public", "private", "sources", "updated_at"}:
                raise ValueError("projects: private repository data must not be persisted")
        for metric in ("stars", "forks", "docker_pulls", "contributor_count", "activity_30d"):
            number = row.get(metric)
            if number is not None and (not isinstance(number, int) or isinstance(number, bool) or number < 0):
                raise ValueError(f"projects: {metric} must be a nonnegative integer or null")
        for release in row.get("releases") or []:
            if release.get("draft"):
                raise ValueError("projects: draft release in public data")
            expected = f"https://github.com/{repo}/releases/"
            if not release.get("html_url", "").startswith(expected):
                raise ValueError("projects: unexpected release URL")
    contribution_dates = set()
    for day in contributions.get("days", []):
        import datetime
        datetime.date.fromisoformat(day["date"])
        if day["date"] in contribution_dates:
            raise ValueError("contributions: duplicate date")
        contribution_dates.add(day["date"])
        if type(day.get("count")) is not int or day["count"] < 0:
            raise ValueError("contributions: invalid day count")
    if contributions.get("available") and contributions.get("total") != sum(d["count"] for d in contributions.get("days", [])):
        raise ValueError("contributions: total differs from recorded public days")
    private = {row["repository"] for row in rows if row.get("public") is False}
    def check_observation(repo, values):
        if repo not in allowlist or repo in private:
            raise ValueError("history: unallowlisted or private repository")
        for metric, number in values.items():
            if number is not None and (type(number) is not int or number < 0):
                raise ValueError("history: invalid observation")
    for snapshot in history.get("snapshots", []):
        import datetime
        datetime.date.fromisoformat(snapshot["date"])
        for repo, values in snapshot.get("projects", {}).items():
            check_observation(repo, values)
    for repo, series in history.get("reconstructed_stars", {}).items():
        for point in series.get("points", []):
            import datetime
            datetime.date.fromisoformat(point["date"])
            check_observation(repo, {"stars": point["stars"]})
    for doc in (projects, contributions, history):
        if doc and doc.get("schema_version") != 1:
            raise ValueError("generated data: unsupported schema version")


def validate_outputs(outputs: dict[str, str | bytes]) -> None:
    for name, content in outputs.items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError("unsafe generated output path")
        if not (name in {"README.md", "preview/index.html"} or name.startswith(("assets/", "data/"))):
            raise ValueError("output is outside generated paths")
        if name.endswith(".svg"):
            root = ET.fromstring(content)
            if root.tag != "{http://www.w3.org/2000/svg}svg":
                raise ValueError("invalid SVG root")
            for node in root.iter():
                if node.tag.split("}")[-1] in {"script", "foreignObject", "image", "iframe"}:
                    raise ValueError("unsupported or external SVG content")
                for attr, val in node.attrib.items():
                    if attr.lower().startswith("on") or (attr.endswith("href") and not val.startswith("#")):
                        raise ValueError("unsafe SVG attribute")
        if name.endswith(".json"):
            json.loads(content)


def atomic_write(root: Path, outputs: dict[str, str | bytes]) -> int:
    """Validate ALL outputs, stage ALL bytes, then atomically replace changed files.

    Each file is atomic; a process crash between replacements is recoverable by
    render-only. CI validates the complete tree before committing any output.
    """
    validate_outputs(outputs)
    staged = []
    try:
        for name, content in sorted(outputs.items()):
            target = root / name
            data = content.encode("utf-8") if isinstance(content, str) else content
            if target.is_symlink() or any(p.is_symlink() for p in target.parents if p != root.parent):
                raise ValueError("refusing output through a symlink")
            if target.exists() and target.read_bytes() == data:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix=".profile-", suffix=".tmp", dir=target.parent)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            staged.append((Path(temporary), target))
        for temporary, target in staged:
            os.replace(temporary, target)
        return len(staged)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
