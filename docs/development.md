# Develop and preview

Open this repository in its [development container](../.devcontainer/devcontainer.json).
It supplies Python 3.12 and the pinned runtime dependency. Existing media-stack
containers and production services are not needed or modified.

```bash
python -m scripts.main --refresh
python -m scripts.main --render-only
python -m scripts.main --validate
python -m unittest discover -s tests -v
```

For an isolated local environment outside VS Code, install Python 3.12+, create a
virtual environment, then install `requirements.txt`. No dependency is installed
into the system Python:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Refresh may use an optional environment token; offline rendering and validation
never need network access. Data JSON and SVGs are generated outputs. Edit the
configuration, template, or renderer instead of hand-editing those files.

## Preview at actual widths

After render-only, serve the repository root locally:

```bash
python -m http.server 8765 --bind 0.0.0.0
```

Open `http://localhost:8765/preview/index.html` through the forwarded port. The
preview offers light/dark and desktop/mobile inspection. Expand the dashboard
screenshot and inspect animation/reduced-motion behavior. The ignored preview is
a development tool; it is not hosted, and GitHub does not execute its JavaScript.

Use desktop and phone widths to inspect full cards, overflow, long release tags,
legible muted text, attribution, and both themes. Review the static/reduced-motion
state as well as animation. Browser evidence establishes local preview behavior,
not final GitHub Camo behavior; review native GitHub rendering after authorized
publication. GitHub may cache images and delay visible refreshes.

## Automation and review boundary

The six-hour workflow runs tests, refreshes data, checks deterministic rendering,
and uploads a seven-day preview artifact. It commits generated changes only on
the repository default branch. It uses the Actions bot identity only for those
automated commits. Local contributor identity is never overwritten.

The validation matrix covers Python 3.12, 3.13, and 3.14 in hosted CI. Local
qualification is explicitly limited to the runtimes actually run. Actions are
pinned to full commit SHAs; update pins deliberately and review their upstream
release references.

The first implementation stays on the development branch for rendered-preview
review. Creating the matching public repository and publishing a root README on
its default branch activates the GitHub profile. Do not do that before approval.

## Failure recovery

- For API outages, rerun refresh later. Never reset valid metrics to zero.
- For offline generated drift, run render-only and validate, then inspect the diff.
- For a corrupt JSON file, restore its last reviewed Git version; do not silently
  discard history. Validation intentionally fails closed.
- For an interrupted multi-file write, rerun render-only from the recorded data.
- For a denied Actions push, inspect this repository's workflow permission/rules;
  do not broaden a token to unrelated repositories.
- For missing year-over-year history, keep collecting. No extrapolated counts are
  substituted for missing observations.

## Optional reproducible browser acceptance

The renderer has no browser dependency. For real browser screenshots and layout
checks, install optional tooling into a separate environment:

```bash
python -m venv /tmp/profile-preview-tools
/tmp/profile-preview-tools/bin/pip install -r requirements-preview.txt
/tmp/profile-preview-tools/bin/playwright install --with-deps chromium
/tmp/profile-preview-tools/bin/python -m scripts.review_preview
```

Run the local HTTP server first. Browser system dependencies may require root
inside your development container; this never requires changes to production.
The review checks actual 1100-, 390-, and 320-pixel viewports, both themes,
image loading, overflow, screenshot expansion, pause handling, reduced motion,
and real SVG text bounds. Screenshots and a machine-readable report are written
under the ignored preview directory. Review those screenshots manually too.
