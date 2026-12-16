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
            os.chmod(temporary, 0o644)
            staged.append((Path(temporary), target))
        for temporary, target in staged:
            os.replace(temporary, target)
        return len(staged)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
