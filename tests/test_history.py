import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from scripts.history import update_history
from scripts.metrics import summarize

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
REPO = "example/project"
OTHER = "another/frontend"
CONFIG = {"projects": [{"repository": REPO, "include_in_metrics": True, "docker_repository": REPO},
                       {"repository": OTHER, "include_in_metrics": True}],
          "legacy_projects": [{"repository": "example/legacy", "include_in_metrics": False}],
          "history": {"retention_days": 400}}


def row(name=REPO, **changes):
    data = {"repository": name, "public": True, "archived": False, "stars": 10, "forks": 2,
            "docker_pulls": 100, "contributors": ["one", "shared"], "contributor_count": 2,
            "releases": [], "sources": {"github": {"fetched_at": NOW.isoformat(), "stale": False},
                                          "docker": {"fetched_at": NOW.isoformat(), "stale": False}}}
    data.update(changes)
    return data


class HistoryTests(unittest.TestCase):
    def test_daily_snapshot_idempotent_retention_and_outage(self):
        projects = {"projects": [row()]}
        first = update_history({}, projects, CONFIG, NOW)
        self.assertEqual(first, update_history(first, projects, CONFIG, NOW))
        projects["projects"][0]["sources"]["github"]["stale"] = True
        projects["projects"][0]["stars"] = None
        repeated = update_history(first, projects, CONFIG, NOW)
        self.assertEqual(repeated["snapshots"][0]["projects"][REPO]["stars"], 10)
        old = deepcopy(first)
        old["snapshots"].append({"date": "2000-01-01", "projects": {}})
        self.assertEqual(len(update_history(old, projects, CONFIG, NOW)["snapshots"]), 1)

    def test_private_repository_purged_from_all_historical_series(self):
        previous = {"snapshots": [{"date": NOW.date().isoformat(), "projects": {REPO: {"stars": 99}}}],
                    "reconstructed_stars": {REPO: {"points": [{"date": "2026-12-01", "stars": 90}]}}}
        data = update_history(previous, {"projects": [{"repository": REPO, "public": False}]}, CONFIG, NOW)
        self.assertNotIn(REPO, data["snapshots"][0]["projects"])
        self.assertNotIn(REPO, data["reconstructed_stars"])

    def test_reconstruction_is_explicitly_surviving_stars_not_net_history(self):
        projects = {"projects": [row(star_reconstruction={"timestamps": ["2026-12-01T00:00:00Z", "2026-12-01T01:00:00Z"],
                                                                    "complete": True, "collected_at": NOW.isoformat()})]}
        data = update_history({}, projects, CONFIG, NOW)
        reconstructed = data["reconstructed_stars"][REPO]
        self.assertEqual(reconstructed["points"], [{"date": "2026-12-01", "stars": 2}])
        self.assertIn("excludes unstars", reconstructed["method"])

    def test_stale_values_are_not_fabricated_new_observations(self):
        stale = row()
        stale["sources"]["github"]["stale"] = True
        stale["sources"]["docker"]["stale"] = True
        history = update_history({}, {"projects": [stale]}, CONFIG, NOW)
        self.assertIsNone(history["snapshots"][0]["projects"][REPO]["stars"])
        self.assertIsNone(history["snapshots"][0]["projects"][REPO]["docker_pulls"])


class MetricTests(unittest.TestCase):
    def test_registry_includes_external_owner_excludes_legacy_and_deduplicates_people(self):
        projects = {"projects": [row(), row(OTHER, stars=7, contributors=["two", "shared"]),
                                 row("example/legacy", stars=9999)]}
        data = summarize(projects, {}, {}, CONFIG, NOW)
        self.assertEqual(data["stars"], 17)
        self.assertEqual(data["docker_pulls"], 100)
        self.assertEqual(data["unique_contributors"], 3)
        self.assertEqual(data["active_projects"], 2)

    def test_missing_metric_is_not_a_fabricated_zero(self):
        projects = {"projects": [row(stars=None), row(OTHER, stars=None)]}
        data = summarize(projects, {}, {}, CONFIG, NOW)
        self.assertIsNone(data["stars"])
        self.assertEqual(data["coverage"]["stars"]["covered"], 0)
        self.assertFalse(data["coverage"]["stars"]["complete"])
        self.assertIsNone(data["deltas"]["30"]["stars"])

    def test_legacy_metric_opt_in_is_honored(self):
        config = deepcopy(CONFIG)
        config["legacy_projects"][0]["include_in_metrics"] = True
        projects = {"projects": [row(), row(OTHER, stars=7), row("example/legacy", archived=True, stars=9)]}
        data = summarize(projects, {}, {}, config, NOW)
        self.assertEqual(data["stars"], 26)
        self.assertEqual(data["active_projects"], 2)

    def test_unknown_active_projects_are_not_reported_as_zero(self):
        data = summarize({"projects": []}, {}, {}, CONFIG, NOW)
        self.assertIsNone(data["active_projects"])
        self.assertFalse(data["coverage"]["active_projects"]["complete"])

    def test_stale_current_values_do_not_produce_current_deltas(self):
        current = row()
        current["sources"]["github"]["stale"] = True
        baseline = {"snapshots": [{"date": (NOW.date() - timedelta(days=30)).isoformat(),
                                    "projects": {REPO: {"stars": 5}, OTHER: {"stars": 15}}}]}
        result = summarize({"projects": [current, row(OTHER, stars=20)]}, baseline, {}, CONFIG, NOW)
        self.assertIsNone(result["deltas"]["30"]["stars"])
        self.assertEqual(result["coverage"]["stars"]["stale"], 1)

    def test_true_baseline_delta_and_no_mislabelled_partial_baseline(self):
        projects = {"projects": [row(), row(OTHER, stars=20)]}
        baseline = {"snapshots": [{"date": (NOW.date() - timedelta(days=30)).isoformat(),
                                    "projects": {REPO: {"stars": 5}, OTHER: {"stars": 15}}}]}
        data = summarize(projects, baseline, {}, CONFIG, NOW)
        self.assertEqual(data["deltas"]["30"]["stars"], 10)
        self.assertIsNone(data["deltas"]["7"]["stars"])
        del baseline["snapshots"][0]["projects"][OTHER]
        self.assertIsNone(summarize(projects, baseline, {}, CONFIG, NOW)["deltas"]["30"]["stars"])

    def test_reconstructed_and_observed_series_are_never_spliced(self):
        history = {"snapshots": [{"date": "2026-12-16", "projects": {REPO: {"stars": 100}}}],
                   "reconstructed_stars": {REPO: {"points": [{"date": "2026-12-01", "stars": 50}]}}}
        data = summarize({"projects": [row()]}, history, {}, CONFIG, NOW)
        points = data["star_sparklines"][REPO]
        self.assertEqual({p["source"] for p in points}, {"reconstructed-retained"})
        self.assertEqual(points[0]["stars"], 50)


if __name__ == "__main__":
    unittest.main()
