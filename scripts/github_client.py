"""Allowlisted public repository and explicitly public commit collection."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import quote, urlencode

from .http_client import ApiError, HttpClient


class PrivateRepository(ApiError):
    """A positive privacy result invalidates any previously cached public data."""


class GitHubClient:
    def __init__(self, repositories: list[str], http: HttpClient | None = None, *, max_pages: int = 30):
        self.repositories = frozenset(repositories)
        self.max_pages = min(100, max(1, int(max_pages)))
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r) for r in repositories):
            raise ApiError("Invalid GitHub repository")
        self.http = http or HttpClient()

    def endpoint(self, repository: str, suffix: str = "") -> str:
        if repository not in self.repositories:
            raise ApiError("Repository is not allowlisted")
        return f"https://api.github.com/repos/{repository}{suffix}"

    def metadata(self, repository: str) -> dict:
        data = self.http.get_json(self.endpoint(repository))
        if not isinstance(data, dict):
            raise ApiError("Invalid repository metadata")
        if data.get("private") is not False or data.get("visibility", "public") != "public":
            raise PrivateRepository("Repository is not public; cached data removed")
        if data.get("full_name", "").lower() != repository.lower():
            raise ApiError("Repository identity changed; registry requires review")
        for field in ("stargazers_count", "forks_count"):
            if type(data.get(field)) is not int or data[field] < 0:
                raise ApiError(f"Invalid public repository {field}")
        if type(data.get("archived")) is not bool:
            raise ApiError("Invalid public repository archive status")
        if data.get("language") is not None and not isinstance(data["language"], str):
            raise ApiError("Invalid public repository language")
        return data

    def releases(self, repository: str, *, max_pages: int | None = None) -> list[dict]:
        data = self.http.paginate(self.endpoint(repository, "/releases?per_page=100"), max_pages=max_pages or self.max_pages)
        releases = []
        for item in data:
            if not isinstance(item, dict):
                raise ApiError("Invalid release data")
            if item.get("draft"):
                continue
            if not all(isinstance(item.get(f), str) for f in ("tag_name", "published_at", "html_url")):
                raise ApiError("Invalid release data")
            if type(item.get("prerelease")) is not bool:
                raise ApiError("Invalid release channel")
            try:
                datetime.fromisoformat(item["published_at"].replace("Z", "+00:00"))
            except ValueError:
                raise ApiError("Invalid release timestamp") from None
            if not item["html_url"].startswith(f"https://github.com/{repository}/releases/"):
                raise ApiError("Unexpected release destination")
            releases.append({key: item.get(key) for key in
                             ("tag_name", "name", "published_at", "html_url", "prerelease")})
        return sorted(releases, key=lambda r: r["published_at"], reverse=True)

    def contributors(self, repository: str) -> list[str]:
        data = self.http.paginate(self.endpoint(repository, "/contributors?per_page=100"), max_pages=self.max_pages)
        if any(not isinstance(item, dict) or not isinstance(item.get("login"), str) for item in data):
            raise ApiError("Invalid public contributor data")
        return sorted({item["login"] for item in data if isinstance(item, dict)
                       and isinstance(item.get("login"), str) and item.get("type") != "Bot"
                       and not item["login"].endswith("[bot]")}, key=str.lower)

    def recent_activity(self, repository: str, since: datetime, profile_repository: str) -> int:
        if repository.lower() == profile_repository.lower():
            return 0
        query = urlencode({"since": since.isoformat(), "per_page": 100})
        data = self.http.paginate(self.endpoint(repository, f"/commits?{query}"), max_pages=self.max_pages)
        return sum(1 for item in data if self.human_commit(item))

    @staticmethod
    def human_commit(item: dict) -> bool:
        if not isinstance(item, dict) or not isinstance(item.get("author") or {}, dict) or not isinstance(item.get("commit") or {}, dict):
            raise ApiError("Invalid public commit data")
        author = item.get("author") or {}
        login = author.get("login", "")
        message = (item.get("commit", {}).get("message") or "").lower()
        return author.get("type") != "Bot" and not login.endswith("[bot]") and not any(
            marker in message for marker in ("dependabot", "renovate[bot]", "chore(profile): refresh"))

    def build(self, repository: str, workflow: str | None = None, branch: str | None = None) -> dict | None:
        if workflow and not re.fullmatch(r"[A-Za-z0-9_.-]+", workflow):
            raise ApiError("Invalid configured build workflow")
        path = f"/actions/workflows/{quote(workflow)}/runs" if workflow else "/actions/runs"
        query = {"per_page": 1, "status": "completed"}
        if branch:
            query["branch"] = branch
        data = self.http.get_json(self.endpoint(repository, f"{path}?{urlencode(query)}"))
        runs = data.get("workflow_runs") if isinstance(data, dict) else None
        if not isinstance(runs, list):
            raise ApiError("Workflow status unavailable")
        if not runs:
            return None
        run = runs[0]
        if not isinstance(run, dict):
            raise ApiError("Invalid workflow run data")
        url = run.get("html_url", "")
        if not isinstance(url, str) or not url.startswith(f"https://github.com/{repository}/actions/runs/"):
            raise ApiError("Unexpected workflow destination")
        return {"status": run.get("conclusion") or "unknown", "url": url,
                "updated_at": run.get("updated_at"), "name": run.get("name", "Latest workflow"),
                "branch": run.get("head_branch"), "commit": run.get("head_sha"),
                "scope": "Configured CI workflow" if workflow else "Latest completed workflow on default branch"}

    def stargazers(self, repository: str, max_pages: int = 30) -> list[dict]:
        data = self.http.paginate(self.endpoint(repository, "/stargazers?per_page=100"),
                                  max_pages=max_pages, accept="application/vnd.github.star+json")
        result = []
        for item in data:
            when = item.get("starred_at") if isinstance(item, dict) else None
            if not isinstance(when, str):
                raise ApiError("Timestamped stargazers unavailable")
            # No user identities are needed to reconstruct retained-star history.
            result.append({"starred_at": when})
        return result

    def public_commits(self, username: str, now: datetime) -> dict:
        """Authored commit counts only, excluding all private/profile repositories.

        GraphQL exposes private objects to broad local tokens. Those are filtered
        in memory and never serialized. A bounded connection is marked partial,
        never represented as a complete year of all contribution types.
        """
        if not self.http.token:
            raise ApiError("Public commit history requires GitHub GraphQL authentication")
        start = (now - timedelta(days=364)).replace(hour=0, minute=0, second=0, microsecond=0)
        query = '''query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
          contributionsCollection(from:$from,to:$to){commitContributionsByRepository(maxRepositories:100){
            repository{nameWithOwner isPrivate}
            contributions(first:100){nodes{occurredAt commitCount} pageInfo{hasNextPage}}}}}}'''
        # Query 31-day windows, so the per-repository daily connection cannot
        # silently truncate a busy year's 100th active day. Repository caps are
        # still explicitly marked partial.
        groups = []
        cursor = start
        partial = False
        while cursor <= now:
            end = min(cursor + timedelta(days=31) - timedelta(microseconds=1), now)
            data = self.http.get_json("https://api.github.com/graphql", payload={"query": query, "variables": {
                "login": username, "from": cursor.isoformat(), "to": end.isoformat()}})
            if not isinstance(data, dict) or data.get("errors"):
                raise ApiError("GitHub public commit history unavailable")
            try:
                batch = data["data"]["user"]["contributionsCollection"]["commitContributionsByRepository"]
            except (KeyError, TypeError):
                raise ApiError("GitHub public commit history schema unavailable") from None
            if not isinstance(batch, list):
                raise ApiError("Invalid public contribution groups")
            partial |= len(batch) >= 100
            groups.extend(batch)
            cursor += timedelta(days=31)
        counts = defaultdict(int)
        per_project = {}
        for group in groups:
            if not isinstance(group, dict):
                raise ApiError("Invalid public contribution group")
            repo = group.get("repository") or {}
            if not isinstance(repo, dict) or type(repo.get("isPrivate")) is not bool:
                raise ApiError("Contribution repository privacy could not be verified")
            if repo.get("isPrivate") is not False:
                continue
            name = repo.get("nameWithOwner", "")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name):
                raise ApiError("Invalid public contribution repository identity")
            if name.lower() == f"{username}/{username}".lower():
                continue
            conn = group.get("contributions") or {}
            if (not isinstance(conn, dict) or not isinstance(conn.get("nodes"), list)
                    or not isinstance(conn.get("pageInfo"), dict)
                    or type(conn["pageInfo"].get("hasNextPage")) is not bool):
                raise ApiError("Invalid public contribution connection")
            partial |= bool(conn.get("pageInfo", {}).get("hasNextPage"))
            repo_count = 0
            for item in conn.get("nodes") or []:
                if not isinstance(item, dict) or not isinstance(item.get("occurredAt"), str):
                    raise ApiError("Invalid public contribution node")
                date = item["occurredAt"][:10]
                count = item.get("commitCount")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or type(count) is not int or count < 0:
                    raise ApiError("Invalid public commit contribution")
                try:
                    contribution_date = datetime.fromisoformat(date).date()
                except ValueError:
                    raise ApiError("Invalid public commit contribution date") from None
                if not start.date() <= contribution_date <= now.date():
                    raise ApiError("Public contribution date outside requested year")
                counts[date] += count
                repo_count += count
            if name in self.repositories:
                per_project[name] = per_project.get(name, 0) + repo_count
        days = []
        cursor = start.date()
        while cursor <= now.date():
            date = cursor.isoformat()
            days.append({"date": date, "count": counts[date]})
            cursor += timedelta(days=1)
        return {"schema_version": 1, "updated_at": now.isoformat(), "available": True,
                "days": days, "total": sum(item["count"] for item in days),
                "source": "GitHub GraphQL public authored commits (not all contribution types)",
                "partial": partial, "filtered": True,
                "summary": {"by_project": per_project, "profile_commits_excluded": True,
                            "private_repositories_excluded": True,
                            "automation_note": "GitHub account-authored commits; bot-authored commits excluded by attribution. Human-authored automation cannot be identified from aggregate GraphQL data."}}
