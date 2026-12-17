"""Publication-boundary checks independent of live APIs or credentials."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import yaml

from scripts.config import load_config, validate_config, validate_url
from scripts.io import atomic_write, read_json, validate_data, validate_outputs, validate_portfolio

ROOT = Path(__file__).resolve().parents[1]


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config.yaml")

    def test_external_owner_is_explicitly_included(self):
        row = next(p for p in self.config["projects"] if p["repository"] == "nicocapalbo/dmbdb")
        self.assertTrue(row["include_in_metrics"])
        self.assertEqual(row["role"], "Primary developer")

    def test_registry_and_safe_output_slug(self):
        for change in ({"repository": "../private"}, {"slug": "../../token"}):
            config = deepcopy(self.config)
            config["projects"][0].update(change)
            with self.assertRaises(ValueError):
                validate_config(config)

    def test_duplicates_and_unsafe_theme_rejected(self):
        config = deepcopy(self.config)
        config["projects"].append(config["projects"][0])
        with self.assertRaises(ValueError):
            validate_config(config)
        config = deepcopy(self.config)
        config["themes"]["dark"]["text"] = 'red;}</style><script>'
        with self.assertRaises(ValueError):
            validate_config(config)

    def test_url_credentials_and_local_screenshot_rejected(self):
        for value in ("http://example.org", "https://user:password@example.org", "https://example.org:8443"):
            with self.assertRaises(ValueError):
                validate_url(value)
        with self.assertRaises(ValueError):
            validate_url("https://localhost/secret", {"dumbarr.com"})

    def test_overview_scope_is_explicit_and_typed(self):
        config = deepcopy(self.config)
        for overview in ({"scope": "all_private"}, {"scope": "public_owned_plus_configured", "include_forks": "yes"}):
            config["overview"] = overview
            with self.assertRaises(ValueError):
                validate_config(config)

    def test_workflow_schedule_matches_configuration_and_is_nonrecursive(self):
        # BaseLoader avoids YAML 1.1 interpreting the GitHub 'on' key as boolean.
        workflow = yaml.load((ROOT / ".github/workflows/refresh-profile.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(workflow["on"]["schedule"][0]["cron"], self.config["refresh"]["cron"])
        paths = workflow["on"]["push"]["paths"]
        self.assertNotIn("README.md", paths)
        self.assertFalse(any(path.startswith(("data/", "assets/")) for path in paths))
        self.assertIn("github-actions[bot]", workflow["jobs"]["refresh"]["if"])
        self.assertIn("github.ref == format('refs/heads/{0}', github.event.repository.default_branch)", workflow["jobs"]["refresh"]["if"])
        checkout = workflow["jobs"]["refresh"]["steps"][0]
        self.assertEqual(checkout["with"]["persist-credentials"], "false")
        commit = workflow["jobs"]["refresh"]["steps"][-1]
        self.assertIn("default_branch", commit["if"])
        self.assertIn("git add -- README.md assets data", commit["run"])
        self.assertNotIn("git add .", commit["run"])

    def test_workflows_pinned_and_pull_requests_read_only(self):
        import re
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
            for job in workflow["jobs"].values():
                for step in job["steps"]:
                    if "uses" in step:
                        self.assertRegex(step["uses"], r"@([0-9a-f]{40})$")
            if "pull_request" in workflow["on"]:
                self.assertEqual(workflow["permissions"], {"contents": "read"})
                self.assertNotIn("GITHUB_TOKEN", path.read_text())


class OutputTests(unittest.TestCase):
    def test_portfolio_validator_limits_owner_and_explicit_external_scope(self):
        config = load_config(ROOT / "config.yaml")
        config["profile"]["username"] = "example"
        portfolio = {"schema_version": 1, "owner": "example", "available": True, "stale": False,
                     "expected_repositories": ["example/public", "nicocapalbo/dmbdb"],
                     "missing_repositories": ["nicocapalbo/dmbdb"],
                     "repositories": [{"repository": "example/public", "public": True, "stars": 12, "forks": 2}],
                     "snapshots": [{"date": "2026-12-17", "members": ["example/public"],
                                    "repositories": {"example/public": {"stars": 12, "forks": 2}}}]}
        validate_portfolio(portfolio, config)
        for change in ("wrong_owner", "private", "unconfigured_external", "old_private_history"):
            bad = deepcopy(portfolio)
            if change == "wrong_owner":
                bad["owner"] = "someone-else"
            elif change == "private":
                bad["repositories"][0]["public"] = False
            elif change == "unconfigured_external":
                bad["expected_repositories"].append("someone-else/private")
            else:
                bad["snapshots"][0]["repositories"]["example/no-longer-public"] = {"stars": 30, "forks": 4}
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_portfolio(bad, config)

    def test_atomic_writer_validates_everything_before_mutating(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text("original")
            with self.assertRaises(ValueError):
                atomic_write(root, {"README.md": "replacement", "../escape": "bad"})
            self.assertEqual((root / "README.md").read_text(), "original")
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_atomic_unchanged_is_noop_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(atomic_write(root, {"README.md": "hello"}), 1)
            self.assertEqual((root / "README.md").stat().st_mode & 0o077, 0,
                             "local generated files must remain private to their owner")
            self.assertEqual(atomic_write(root, {"README.md": "hello"}), 0)
            (root / "assets").symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError):
                atomic_write(root, {"assets/escape.txt": "no"})

    def test_svg_rejects_embedded_code_and_remote_resources(self):
        for content in ('<script/>', '<image href="https://example.org/logo"/>', '<rect onclick="bad()"/>'):
            with self.assertRaises(ValueError):
                validate_outputs({"assets/test.svg": f'<svg xmlns="http://www.w3.org/2000/svg">{content}</svg>'})

    def test_corrupt_data_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            path.write_text("not json")
            with self.assertRaises(ValueError):
                read_json(path)

    def test_unavailable_releases_valid_and_private_data_rejected(self):
        config = load_config(ROOT / "config.yaml")
        row = {"repository": config["projects"][0]["repository"], "releases": None, "stars": None}
        doc = {"schema_version": 1, "projects": [row]}
        validate_data(doc, {}, {}, config)
        row.update(public=False, stars=25)
        with self.assertRaises(ValueError):
            validate_data(doc, {}, {}, config)


if __name__ == "__main__":
    unittest.main()
