"""Collect public sources, render offline, and validate before committing output."""
import argparse
import logging
from datetime import datetime, timezone
from copy import deepcopy
from pathlib import Path
import sys

from scripts.config import load_config
from scripts.io import atomic_write, json_text, read_json, validate_data, validate_outputs, validate_portfolio


ROOT = Path(__file__).resolve().parents[1]


def run(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    config = load_config(root / "config.yaml")
    projects = read_json(root / "data/projects.json")
    contributions = read_json(root / "data/contributions.json")
    history = read_json(root / "data/history.json")
    outputs = {}
    if args.refresh:
        from scripts.collect import collect
        from scripts.history import update_history
        from scripts.screenshot import collect_screenshots
        now = datetime.now(timezone.utc).replace(microsecond=0)
        projects, contributions = collect(config, projects, contributions, now)
        history = update_history(history, projects, config, now)
        outputs.update(collect_screenshots(config, read_json(root / "data/screenshot.json")))
        outputs.update({"data/projects.json": json_text(projects),
                        "data/contributions.json": json_text(contributions),
                        "data/history.json": json_text(history)})
    elif not projects:
        raise ValueError("no collected data yet; run --refresh before offline rendering")
    portfolio = {}
    if config.get("overview", {}).get("scope") == "public_owned_plus_configured":
        from scripts.portfolio import collect_portfolio
        portfolio = read_json(root / "data/portfolio.json")
        if args.refresh:
            portfolio = collect_portfolio(config, projects, portfolio, now)
        validate_portfolio(portfolio, config)
        outputs["data/portfolio.json"] = json_text(portfolio)
    validate_data(projects, contributions, history, config)
    from scripts.metrics import summarize
    from scripts.render import render
    stamp = projects.get("updated_at")
    now = datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else datetime.now(timezone.utc)
    summary = summarize(projects, history, contributions, config, now)
    if config.get("overview", {}).get("scope") == "public_owned_plus_configured":
        from scripts.metrics import apply_portfolio
        summary = apply_portfolio(summary, portfolio, config, now)
    outputs["data/summary.json"] = json_text({"schema_version": 1, "updated_at": stamp, **summary})
    render_config = deepcopy(config)
    screenshot = render_config.get("screenshot", {})
    screenshot["enabled"] = bool(screenshot.get("enabled") and all(
        f"assets/static/dashboard-{theme}.webp" in outputs or (root / f"assets/static/dashboard-{theme}.webp").is_file()
        for theme in ("dark", "light")))
    outputs.update(render(render_config, projects, contributions, history, summary, root))
    validate_outputs(outputs)
    if args.validate:
        mismatches = []
        for name, expected in outputs.items():
            if name.startswith("preview/"):
                continue  # preview is intentionally untracked
            path = root / name
            blob = expected.encode() if isinstance(expected, str) else expected
            if not path.exists() or path.read_bytes() != blob:
                mismatches.append(name)
        if mismatches:
            raise ValueError("generated output drift; run --render-only: " + ", ".join(mismatches))
        print(f"Validated schemas, SVG safety, and deterministic output ({len(outputs)} files).")
    else:
        changed = atomic_write(root, outputs)
        print(f"{'Refreshed public data and rendered' if args.refresh else 'Rendered offline'}; {changed} files changed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--refresh", action="store_true", help="Collect allowlisted public data, preserve LKG on failures")
    mode.add_argument("--render-only", action="store_true", help="Deterministic, offline rendering of recorded data")
    mode.add_argument("--validate", action="store_true", help="Validate schemas and detect generated-file drift offline")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        return run(args)
    except (ValueError, KeyError, TypeError, OSError) as error:
        # Controlled errors contain no response bodies or credentials.
        print(f"Profile generation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
