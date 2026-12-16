"""Offline transport and privacy regression tests; no credentials or live APIs."""
import io
import json
import unittest
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from unittest.mock import Mock

from scripts.collect import collect
from scripts.docker_client import DockerClient
from scripts.github_client import GitHubClient, PrivateRepository
from scripts.http_client import ApiError, HttpClient
from scripts.history import update_history
from scripts.metrics import summarize

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
REPO = "example/project"
CONFIG = {"profile": {"username": "example"}, "projects": [
    {"repository": REPO, "docker_repository": "example/project", "include_in_metrics": True}],
    "legacy_projects": [], "history": {"reconstruct_stars": False}}


class Response(io.BytesIO):
    def __init__(self, body, headers=None):
        super().__init__(json.dumps(body).encode())
        self.headers = headers or {}


class TransportTests(unittest.TestCase):
    def test_token_is_only_sent_to_github(self):
        opener = Mock()
        opener.open.side_effect = [Response({}), Response({})]
        client = HttpClient(token="never-serialize-this", opener=opener)
        client.get_json("https://api.github.com/repos/example/project")
        client.get_json("https://hub.docker.com/v2/repositories/example/project/")
        first, second = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual(first.get_header("Authorization"), "Bearer never-serialize-this")
        self.assertIsNone(second.get_header("Authorization"))

    def test_destinations_are_strictly_allowlisted(self):
        for url in ("http://api.github.com/a", "https://api.github.com.evil.example/a",
                    "https://user@api.github.com/a", "https://api.github.com:444/a", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ApiError):
                HttpClient.check_url(url)

    def test_rate_limit_retries_are_bounded(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://api.github.com/a", 429, "limited", {"Retry-After": "2"}, None)
        sleeps = []
        client = HttpClient(opener=opener, sleep=sleeps.append, retries=3)
        with self.assertRaisesRegex(ApiError, "HTTP 429"):
            client.get_json("https://api.github.com/a")
        self.assertEqual(sleeps, [2, 2])
        self.assertEqual(opener.open.call_count, 3)

    def test_long_rate_reset_does_not_hang_workflow(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://api.github.com/a", 403, "limited", {
            "Retry-After": "300", "X-RateLimit-Remaining": "0"}, None)
        sleeps = []
        with self.assertRaises(ApiError):
            HttpClient(opener=opener, sleep=sleeps.append).get_json("https://api.github.com/a")
        self.assertEqual(sleeps, [])

    def test_transient_failure_recovers(self):
        opener = Mock()
        opener.open.side_effect = [URLError("network"), Response({"value": 12})]
        sleeps = []
        self.assertEqual(HttpClient(opener=opener, sleep=sleeps.append).get_json("https://api.github.com/a"), {"value": 12})
        self.assertEqual(sleeps, [1])

    def test_pagination_complete_and_cap(self):
        client = HttpClient(token="")
        client.request_json = Mock(side_effect=[([1], {"Link": '<https://api.github.com/a?page=2>; rel="next"'}), ([2], {})])
        self.assertEqual(client.paginate("https://api.github.com/a"), [1, 2])
        client.request_json = Mock(return_value=([1], {"Link": '<https://api.github.com/a?page=2>; rel="next"'}))
        with self.assertRaisesRegex(ApiError, "Pagination limit"):
            client.paginate("https://api.github.com/a", max_pages=1)

    def test_invalid_payload_and_redirect_do_not_leak_credentials(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://api.github.com/a", 302, "redirect", {"Location": "https://evil.example"}, None)
        with self.assertRaisesRegex(ApiError, "HTTP 302"):
            HttpClient(opener=opener).get_json("https://api.github.com/a")
        self.assertEqual(opener.open.call_count, 1)


class ClientTests(unittest.TestCase):
    def test_unregistered_and_private_repositories_rejected(self):
        http = Mock()
        github = GitHubClient([REPO], http)
        with self.assertRaises(ApiError):
            github.metadata("example/unregistered")
        http.get_json.return_value = {"private": True, "full_name": REPO}
        with self.assertRaises(PrivateRepository):
            github.metadata(REPO)

    def test_release_drafts_excluded_and_prereleases_retained(self):
        http = Mock()
        base = {"tag_name": "v2.0.0-rc.1", "published_at": NOW.isoformat(),
                "html_url": f"https://github.com/{REPO}/releases/tag/v2.0.0-rc.1", "name": "Release", "prerelease": True}
        http.paginate.return_value = [dict(base, draft=True), dict(base, draft=False)]
        self.assertEqual(GitHubClient([REPO], http).releases(REPO), [base])

    def test_contributors_are_deduplicated_and_bots_excluded(self):
        http = Mock()
        http.paginate.return_value = [{"login": "human", "type": "User"}, {"login": "human", "type": "User"},
                                     {"login": "dependabot[bot]", "type": "Bot"}]
        self.assertEqual(GitHubClient([REPO], http).contributors(REPO), ["human"])

    def test_configured_pagination_budget_applies_to_each_collection(self):
        http = Mock()
        http.paginate.return_value = []
        github = GitHubClient([REPO], http, max_pages=2)
        github.contributors(REPO)
        github.releases(REPO)
        github.recent_activity(REPO, NOW, "example/example")
        self.assertEqual([call.kwargs["max_pages"] for call in http.paginate.call_args_list], [2, 2, 2])

    def test_malformed_optional_api_payloads_are_not_false_zeroes(self):
        http = Mock()
        github = GitHubClient([REPO], http)
        http.paginate.return_value = [{"unexpected": "schema"}]
        with self.assertRaisesRegex(ApiError, "contributor"):
            github.contributors(REPO)
        http.paginate.return_value = [None]
        with self.assertRaisesRegex(ApiError, "release"):
            github.releases(REPO)
        http.get_json.return_value = {"workflow_runs": [None]}
        with self.assertRaisesRegex(ApiError, "workflow"):
            github.build(REPO)

    def test_docker_schema_and_privacy(self):
        http = Mock()
        docker = DockerClient(http)
        for value in (-1, True, None, "100"):
            http.get_json.return_value = {"pull_count": value, "is_private": False}
            with self.subTest(value=value), self.assertRaises(ApiError):
                docker.pulls(REPO)
        http.get_json.return_value = {"pull_count": 100, "is_private": True}
        with self.assertRaises(ApiError):
            docker.pulls(REPO)
        http.get_json.return_value = {"pull_count": 100, "is_private": False}
        self.assertEqual(docker.pulls(REPO), 100)

    def test_build_filters_ci_workflow_and_default_branch(self):
        http = Mock()
        http.get_json.return_value = {"workflow_runs": [{"conclusion": "success", "name": "CI",
            "head_branch": "dev", "head_sha": "abc", "updated_at": NOW.isoformat(),
            "html_url": f"https://github.com/{REPO}/actions/runs/123"}]}
        result = GitHubClient([REPO], http).build(REPO, workflow="ci.yml", branch="dev")
        url = http.get_json.call_args.args[0]
        self.assertIn("/actions/workflows/ci.yml/runs?", url)
        self.assertIn("branch=dev", url)
        self.assertEqual(result["name"], "CI")
        self.assertEqual(result["scope"], "Configured CI workflow")

    def test_public_activity_omits_private_profile_and_bot_authorship(self):
        http = Mock(token="test")
        def response(url, *, payload):
            date = payload["variables"]["from"]
            def group(name, private, count):
                return {"repository": {"nameWithOwner": name, "isPrivate": private},
                        "contributions": {"nodes": [{"occurredAt": date, "commitCount": count}],
                                          "pageInfo": {"hasNextPage": False}}}
            return {"data": {"user": {"contributionsCollection": {"commitContributionsByRepository": [
                group(REPO, False, 2), group("example/private-secret", True, 999),
                group("example/example", False, 500)]}}}}
        http.get_json.side_effect = response
        data = GitHubClient([REPO], http).public_commits("example", NOW)
        self.assertEqual(len(data["days"]), 365)
        self.assertEqual(data["total"], 2 * http.get_json.call_count)
        self.assertNotIn("private-secret", json.dumps(data))
        self.assertFalse(data["partial"])
        self.assertFalse(GitHubClient.human_commit({"author": {"login": "dependabot[bot]", "type": "Bot"}}))


class CollectionTests(unittest.TestCase):
    def fake_github(self):
        github = Mock()
        github.metadata.return_value = {"private": False, "stargazers_count": 20, "forks_count": 4,
                                       "language": "Python", "description": "Public project", "archived": False}
        github.releases.return_value = []
        github.contributors.return_value = ["human"]
        github.build.return_value = None
        github.recent_activity.return_value = 5
        github.public_commits.side_effect = ApiError("history unavailable")
        return github

    def test_outage_retains_metrics_not_zero_and_preserves_input(self):
        github = self.fake_github()
        github.metadata.side_effect = ApiError("offline")
        previous = {"projects": [{"repository": REPO, "public": True, "stars": 100, "docker_pulls": 200}]}
        rows, _ = collect(CONFIG, previous, {}, NOW, github=github, docker=Mock())
        self.assertEqual(rows["projects"][0]["stars"], 100)
        self.assertEqual(rows["projects"][0]["docker_pulls"], 200)
        self.assertTrue(rows["projects"][0]["sources"]["github"]["stale"])
        self.assertNotIn("sources", previous["projects"][0])
        github.releases.assert_not_called()

    def test_optional_failure_preserves_its_last_known_good(self):
        github = self.fake_github()
        github.contributors.side_effect = ApiError("contributors failed")
        docker = Mock()
        docker.pulls.side_effect = ApiError("Docker offline")
        previous = {"projects": [{"repository": REPO, "contributors": ["kept"], "contributor_count": 1, "docker_pulls": 300}]}
        projects, activity = collect(CONFIG, previous, {}, NOW, github=github, docker=docker)
        row = projects["projects"][0]
        self.assertEqual(row["stars"], 20)
        self.assertEqual(row["contributors"], ["kept"])
        self.assertEqual(row["docker_pulls"], 300)
        self.assertTrue(row["sources"]["docker"]["stale"])
        self.assertFalse(activity["available"])
        self.assertIsNone(activity["total"])

    def test_positive_private_result_purges_previous_values(self):
        github = self.fake_github()
        github.metadata.side_effect = PrivateRepository("private")
        previous = {"projects": [{"repository": REPO, "stars": 100, "description": "Must not survive"}]}
        projects, _ = collect(CONFIG, previous, {}, NOW, github=github, docker=Mock())
        row = projects["projects"][0]
        self.assertFalse(row["public"])
        self.assertNotIn("stars", row)
        self.assertNotIn("Must not survive", json.dumps(projects))

    def test_contribution_failure_preserves_last_valid_days(self):
        previous = {"schema_version": 1, "available": True, "total": 3,
                    "days": [{"date": "2026-12-15", "count": 3}], "updated_at": "2026-12-15T00:00:00+00:00"}
        _, activity = collect(CONFIG, {}, previous, NOW, github=self.fake_github(), docker=Mock())
        self.assertEqual(activity["total"], 3)
        self.assertTrue(activity["stale"])
        self.assertEqual(activity["updated_at"], previous["updated_at"])

    def test_cold_optional_failures_generate_unknown_not_crash_history(self):
        github = self.fake_github()
        github.releases.side_effect = ApiError("releases offline")
        github.contributors.side_effect = ApiError("contributors offline")
        docker = Mock()
        docker.pulls.side_effect = ApiError("Docker offline")
        projects, _ = collect(CONFIG, {}, {}, NOW, github=github, docker=docker)
        history = update_history({}, projects, CONFIG, NOW)
        values = history["snapshots"][0]["projects"][REPO]
        self.assertEqual(values["stars"], 20)
        self.assertIsNone(values["docker_pulls"])
        self.assertIsNone(values["release_count"])
        self.assertIsNone(values["contributor_count"])

    def test_metadata_outage_invalidates_previous_metadata_freshness_for_delta(self):
        github = self.fake_github()
        docker = Mock()
        docker.pulls.return_value = 100
        previous, _ = collect(CONFIG, {}, {}, NOW, github=github, docker=docker)
        github.metadata.side_effect = ApiError("metadata offline")
        projects, _ = collect(CONFIG, previous, {}, NOW, github=github, docker=docker)
        self.assertTrue(projects["projects"][0]["sources"]["metadata"]["stale"])
        baseline = {"snapshots": [{"date": "2026-11-16", "projects": {REPO: {"stars": 10}}}]}
        self.assertIsNone(summarize(projects, baseline, {}, CONFIG, NOW)["deltas"]["30"]["stars"])


if __name__ == "__main__":
    unittest.main()
