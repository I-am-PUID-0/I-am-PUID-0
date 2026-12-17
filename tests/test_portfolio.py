"""Public overview discovery stays separate from attribution and featured cards."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import Mock, patch

from scripts.http_client import ApiError
from scripts.metrics import apply_portfolio
from scripts.portfolio import collect_portfolio, membership_key, SCOPE

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
CORE, EXTERNAL = "example/core", "other/frontend"
CONFIG = {"profile": {"username": "example"},
          "projects": [{"repository": CORE, "include_in_metrics": True},
                       {"repository": EXTERNAL, "include_in_metrics": True}],
          "legacy_projects": [], "overview": {"scope": SCOPE, "include_forks": True, "include_archived": True},
          "refresh": {"max_pages": 4}, "history": {"retention_days": 400}}


def owned(name=CORE, *, identifier=1, stars=10, forks=2, private=False, fork=False, archived=False):
    return {"id": identifier, "full_name": name, "owner": {"login": name.split("/")[0]},
            "private": private, "fork": fork, "archived": archived,
            "stargazers_count": stars, "forks_count": forks}


def projects(now=NOW, **changes):
    row = {"repository": EXTERNAL, "public": True, "stars": 7, "forks": 3,
           "archived": False, "updated_at": now.isoformat(),
           "sources": {"metadata": {"fetched_at": now.isoformat(), "stale": False, "error": None}}}
    row.update(changes)
    return {"schema_version": 1, "projects": [row]}


def collect(rows=None, previous=None, project_doc=None, config=None, now=NOW, error=None):
    http = Mock()
    if error:
        http.paginate.side_effect = error
    else:
        http.paginate.return_value = rows if rows is not None else [owned()]
    result = collect_portfolio(config or CONFIG, project_doc if project_doc is not None else projects(now),
                               previous or {}, now, http=http)
    return result, http


class PortfolioCollectionTests(unittest.TestCase):
    def test_full_owned_archive_fork_and_explicit_external_without_expensive_discovery(self):
        rows = [owned(), owned("example/legacy", identifier=2, stars=20, archived=True),
                owned("example/fork", identifier=3, stars=1, fork=True)]
        rows[2]["parent"] = {"full_name": "upstream/original", "stargazers_count": 999999}
        result, http = collect(rows)
        self.assertEqual(len(result["repositories"]), 4)
        self.assertEqual(sum(row["stars"] for row in result["repositories"]), 38)
        self.assertIn(EXTERNAL, result["expected_repositories"])
        self.assertNotIn("upstream/original", json.dumps(result))
        self.assertFalse(result["stale"])
        http.paginate.assert_called_once_with("https://api.github.com/users/example/repos?type=owner&per_page=100", max_pages=4)
        self.assertEqual(len(http.method_calls), 1, "No release/CI/contributor/stargazer requests for discovered repos")

    def test_discovery_deduplicates_ids_and_case_not_distinct_names(self):
        rows = [owned(), owned("EXAMPLE/CORE", identifier=1), owned("example/renamed", identifier=1),
                owned("example/DMB_Docs", identifier=2, stars=1), owned("example/DUMB_docs", identifier=3, stars=2)]
        result, _ = collect(rows)
        self.assertEqual(len(result["repositories"]), 4)  # three owned identities + external
        self.assertEqual(sum(row["stars"] for row in result["repositories"]), 20)
        self.assertEqual(len(result["expected_repositories"]), 4)

    def test_positive_private_objects_never_serialized(self):
        result, _ = collect([owned(), owned("example/private-secret", identifier=9, stars=999999, private=True)])
        text = json.dumps(result)
        self.assertNotIn("private-secret", text)
        self.assertNotIn("999999", text)

    def test_unknown_owner_or_schema_invalidates_entire_page_set(self):
        previous, _ = collect()
        for row in (owned("unconfigured/repository"), dict(owned(), stargazers_count=-1),
                    dict(owned(), private="false"), dict(owned(), fork=None)):
            with self.subTest(row=row):
                result, _ = collect([owned(stars=9000), row], previous=previous)
                self.assertTrue(result["stale"])
                self.assertEqual([(r["repository"], r["stars"], r["forks"]) for r in result["repositories"]],
                                 [(r["repository"], r["stars"], r["forks"]) for r in previous["repositories"]])
                self.assertTrue(all(r["sources"]["metadata"]["stale"] for r in result["repositories"]))
                self.assertNotIn("9000", json.dumps(result))

    def test_schema_and_pagination_failures_preserve_entire_last_complete_catalog(self):
        previous, _ = collect()
        for error in (ApiError("offline"), ApiError("Pagination limit reached")):
            with self.subTest(error=error):
                result, _ = collect(previous=previous, now=NOW + timedelta(days=1), error=error)
                self.assertEqual(result["updated_at"], previous["updated_at"])
                self.assertEqual(result["expected_repositories"], previous["expected_repositories"])
                self.assertEqual(result["snapshots"], previous["snapshots"])
                self.assertTrue(result["available"])
                self.assertTrue(all(row["sources"]["metadata"]["stale"] for row in result["repositories"]))
                self.assertEqual([row["stars"] for row in result["repositories"]], [row["stars"] for row in previous["repositories"]])

    def test_successful_complete_listing_removes_vanished_owned_and_redacts_old_snapshot(self):
        baseline, _ = collect([owned(), owned("example/vanished", identifier=2)], now=NOW - timedelta(days=7))
        old_key = baseline["snapshots"][0]["scope_key"]
        current, _ = collect(previous=baseline)
        self.assertNotIn("example/vanished", json.dumps(current))
        self.assertEqual(current["snapshots"][0]["scope_key"], old_key)
        self.assertNotEqual(old_key, current["scope_key"])
        result = apply_portfolio({}, current, CONFIG, NOW)
        self.assertIsNone(result["deltas"]["7"]["stars"])

    def test_positive_private_curated_result_overrides_even_stale_catalog(self):
        baseline, _ = collect()
        project_doc = {"projects": [{"repository": CORE, "public": False},
                                     {"repository": EXTERNAL, "public": False}]}
        result, _ = collect(previous=baseline, project_doc=project_doc, error=ApiError("offline"))
        self.assertEqual(result["repositories"], [])
        self.assertEqual(result["expected_repositories"], [])
        self.assertTrue(all(not s["repositories"] and not s["members"] for s in result["snapshots"]))

    def test_explicit_unknown_external_is_partial_without_false_public_assertion(self):
        result, _ = collect(project_doc={"projects": []})
        self.assertEqual(result["missing_repositories"], [EXTERNAL])
        self.assertEqual([r["repository"] for r in result["repositories"]], [CORE])
        result = apply_portfolio({}, result, CONFIG, NOW)
        self.assertEqual(result["stars"], 10)
        self.assertFalse(result["coverage"]["stars"]["complete"])
        self.assertEqual(result["coverage"]["stars"]["expected"], 2)

    def test_external_values_with_unknown_provenance_are_cached_not_fresh_observations(self):
        project_doc = projects()
        project_doc["projects"][0].pop("sources")
        result, _ = collect(project_doc=project_doc)
        external = next(row for row in result["repositories"] if row["repository"] == EXTERNAL)
        self.assertTrue(external["sources"]["metadata"]["stale"])
        self.assertIsNone(external["sources"]["metadata"]["fetched_at"])
        self.assertNotIn(EXTERNAL, result["snapshots"][0]["repositories"])

    def test_explicit_include_exclude_and_discovery_flags(self):
        config = deepcopy(CONFIG)
        config["overview"].update(include_forks=False, include_archived=False)
        config["projects"].append({"repository": "example/veto", "include_in_metrics": False})
        rows = [owned(), owned("example/fork", identifier=2, fork=True),
                owned("example/legacy", identifier=3, archived=True), owned("example/veto", identifier=4)]
        result, _ = collect(rows, config=config)
        self.assertEqual(result["expected_repositories"], [CORE, EXTERNAL])

    def test_cached_namespace_poison_and_arbitrary_keys_are_not_carried_forward(self):
        previous, _ = collect()
        previous["repositories"].append({"repository": "private-owner/poison", "public": True, "stars": 999})
        previous["repositories"][0]["token"] = "must-not-serialize"
        previous["arbitrary_secret"] = "also-must-not-serialize"
        result, _ = collect(previous=previous, error=ApiError("offline"))
        self.assertNotIn("must-not-serialize", json.dumps(result))
        self.assertNotIn("private-owner", json.dumps(result))
        previous["owner"] = "different-account"
        result, _ = collect(previous=previous, error=ApiError("offline"))
        self.assertFalse(result["available"])
        self.assertEqual(result["repositories"], [])

    def test_default_transport_is_anonymous(self):
        http = Mock()
        http.paginate.return_value = [owned()]
        with patch("scripts.portfolio.HttpClient", return_value=http) as client:
            result = collect_portfolio(CONFIG, projects(), {}, NOW)
        self.assertTrue(result["available"])
        self.assertEqual(client.call_args.kwargs["token"], "")

    def test_configured_mode_has_no_discovery(self):
        config = deepcopy(CONFIG)
        config.pop("overview")
        http = Mock()
        result = collect_portfolio(config, projects(), {}, NOW, http=http)
        self.assertFalse(result["available"])
        http.paginate.assert_not_called()
        summary = {"stars": 20}
        self.assertEqual(apply_portfolio(summary, result, config, NOW), summary)


class PortfolioHistoryMetricTests(unittest.TestCase):
    def test_first_outage_does_not_fall_back_to_featured_totals(self):
        portfolio, _ = collect(error=ApiError("offline"))
        selected = {"stars": 655, "forks": 42, "docker_pulls": 123456,
                    "unique_contributors": 20, "deltas": {"7": {"stars": 100}}}
        result = apply_portfolio(selected, portfolio, CONFIG, NOW)
        self.assertIsNone(result["stars"])
        self.assertIsNone(result["forks"])
        self.assertIsNone(result["repository_count"])
        self.assertIsNone(result["deltas"]["7"]["stars"])
        self.assertEqual(result["docker_pulls"], 123456)
        self.assertEqual(result["unique_contributors"], 20)
        self.assertEqual(selected["stars"], 655, "input selected summary must not mutate")

    def test_daily_observations_idempotent_and_stale_external_not_invented(self):
        first, _ = collect()
        repeated, _ = collect(previous=first)
        self.assertEqual(first["snapshots"], repeated["snapshots"])
        project_doc = projects()
        project_doc["projects"][0]["sources"]["metadata"]["stale"] = True
        second, _ = collect(previous=first, project_doc=project_doc, now=NOW + timedelta(days=1))
        observations = second["snapshots"][-1]["repositories"]
        self.assertIn(CORE, observations)
        self.assertNotIn(EXTERNAL, observations)

    def test_exact_matching_scope_actual_baseline_comparison(self):
        baseline, _ = collect([owned(stars=5, forks=1)], now=NOW - timedelta(days=30))
        current, _ = collect([owned(stars=10, forks=2)], previous=baseline)
        result = apply_portfolio({"docker_pulls": 100}, current, CONFIG, NOW)
        self.assertEqual(result["stars"], 17)
        self.assertEqual(result["forks"], 5)
        self.assertEqual(result["repository_count"], 2)
        self.assertEqual(result["deltas"]["30"]["stars"], 5)
        self.assertEqual(result["deltas"]["30"]["forks"], 1)
        self.assertIsNone(result["deltas"]["7"]["stars"])

    def test_stale_catalog_never_produces_current_delta_or_new_snapshot(self):
        baseline, _ = collect([owned(stars=5)], now=NOW - timedelta(days=7))
        stale, _ = collect(previous=baseline, error=ApiError("offline"))
        result = apply_portfolio({}, stale, CONFIG, NOW)
        self.assertEqual(result["stars"], 12)
        self.assertEqual(result["coverage"]["stars"]["stale"], 2)
        self.assertIsNone(result["deltas"]["7"]["stars"])
        self.assertEqual(len(stale["snapshots"]), 1)

    def test_new_scope_never_reuses_selected_project_baseline(self):
        portfolio, _ = collect()
        result = apply_portfolio({"deltas": {"30": {"stars": 999, "docker_pulls": 8}}}, portfolio, CONFIG, NOW)
        self.assertIsNone(result["deltas"]["30"]["stars"])
        self.assertEqual(result["deltas"]["30"]["docker_pulls"], 8)
        self.assertEqual(portfolio["scope_key"], membership_key([CORE, EXTERNAL]))

    def test_retention_prunes_old_observations(self):
        previous, _ = collect(now=NOW - timedelta(days=500))
        current, _ = collect(previous=previous)
        self.assertEqual(len(current["snapshots"]), 1)


if __name__ == "__main__":
    unittest.main()
