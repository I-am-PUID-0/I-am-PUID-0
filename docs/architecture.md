# How the profile works

The root [README](../README.md) is the GitHub profile. Every graphic is a locally
generated SVG committed beside it. There is no statistics rendering service,
database, paid API, or always-on server.

## Pipeline

1. Validate the explicit [project registry](../config.yaml).
2. Read public GitHub metadata, releases, contributors, public development signals,
   timestamped stargazers, and Docker Hub repository pull counters.
3. Merge independently fetched metrics with last-known-good values.
4. Record daily observations and retention-bounded history.
5. Calculate accurately scoped aggregates and comparisons.
6. Render dark/light SVGs, native Markdown, and a local-only HTML preview.
7. Validate the entire generated result before staging atomic file replacements.
8. Actions tests and validates before committing only generated paths.

Collection and rendering are separate. Offline rendering is deterministic: the
same configuration and recorded data produce the same bytes. Individual files
are atomically replaced after all outputs have been rendered and checked. A
process crash between file replacements can leave a mixed working tree; rerun
render-only to recover. Actions never commits a tree that fails validation.

## Meaning of metrics

- Overview stars/forks describe **all public repositories owned by the profile
  account**, including archived work and forks, plus explicitly included shared
  projects such as `nicocapalbo/dmbdb`. Fork counters come from the fork itself,
  not its upstream. Featured cards remain an independent explicit registry.
- Contributors and Docker pulls describe configured projects/images; their
  narrower scopes are labeled on the overview tiles.
- Docker pulls count registry downloads, **not people, users, or installations**.
- Account activity is separately labeled with its actual measured scope. The
  commit contribution view excludes private repository groups and this profile
  repository. It is not a replacement for GitHub's complete contribution graph.
- Recent project commits describe repository development, not personal work.
- Unique contributors are de-duplicated account names, with bots excluded where
  observable. API pagination caps and incomplete responses remain explicit.
- Missing metrics are unknown, never zero. Source age/staleness survives outages.
- Archived repositories contribute to portfolio adoption totals. Their stars and
  forks are current observations, not counts at their archival date.

Daily snapshots are observations. Timestamped stargazers reconstruct the arrival
of **current remaining stargazers**, not past net counts or users who unstarred.
Reconstruction is identified separately from collected history. No historical
Docker counter is inferred. Comparisons require adequate dated observations;
the first refresh does not create a year's worth of adoption history.
Full-portfolio observations are stored separately from curated per-project
history. Star/fork comparisons require unchanged repository membership; adding
old work to the displayed scope does not manufacture recent star growth.

## Trust and privacy boundaries

The registry is operator-owned; external API data is untrusted. Repository names
are validated, API hosts are fixed, redirects are refused, release links are
scoped to the allowlisted repository, and external text is escaped for SVG and
Markdown. Portfolio discovery is restricted to the configured account's public
owner endpoint; external-owner additions must be explicitly registered. Only
public repositories are persisted; a positively private result must revoke cached
publication data. No personal deployment endpoint is queried.

Tokens come from the environment, are never persisted, and are not sent to
Docker Hub or screenshot hosts. Public-source failures do not serialize response
bodies or credentials. A bounded retry policy respects rate-limit information
without keeping Actions alive indefinitely.

The mirrored dashboard is a reviewed **public documentation example**, not a
screenshot of an installation. See [provenance](sources.md). SVGs contain no
scripts, external images, foreign objects, or external font dependencies.
Reduced-motion styles leave complete static artwork visible.

## GitHub rendering

The profile keeps methodology here rather than repeating it beneath each panel.
The circuit footer is branding, not a live service-health indicator.

GitHub native Markdown plus `<picture>`, `<source>`, `<img>`, and `<details>`
provide theme switching and optional detail. All working links are ordinary
Markdown links outside the graphics. Browser controls and JavaScript exist only
in the ignored development preview, never in the profile README. SVG animation
is progressive enhancement; static artwork communicates the same information.

No other project repository, Sponsors page, avatar, pinned project, or account
setting is modified by this generator.

## Development environment

The optional browser-review tool is isolated from the generator's one runtime
library. Refresh and validation require only Python and PyYAML. Playwright and
its browser are optional tooling, not profile infrastructure. Pinned CI runtime
versions are exercised by the repository workflows after authorized publication;
local qualification is recorded separately.
