# Configuration

Edit [config.yaml](../config.yaml), then run refresh, tests, and validate in the
project development container. Adding a project normally needs only a registry
entry; no new renderer is required.

| Setting | Meaning |
| --- | --- |
| `profile` | Public account name, documentation, Sponsors, and verified Discord links |
| `overview.scope` | `public_owned_plus_configured` totals all public repositories owned by the profile account, plus explicitly included shared projects; `configured` totals only opted-in registry entries |
| `overview.include_archived`, `overview.include_forks` | Include archived repositories and forks in the owned public portfolio; both are enabled |
| `projects` | Ordered explicit allowlist of active projects; ownership is preserved |
| `legacy_projects` | Archived context, included in configured project metrics when opted in |
| `slug` | Unique lower-case asset filename identifier |
| `display_name`, `description`, `role` | Reviewed copy, independent of changing repository descriptions |
| `featured`, `flagship` | Card visibility and DUMB emphasis |
| `include_in_metrics` | Whether this repository contributes to project aggregates |
| `upstream`, `upstream_name`, `attribution` | Explicit fork attribution; do not infer original authorship |
| `related_to` | Frontend/flagship relationship |
| `docker_repository` | Optional public Docker Hub counter |
| `successor`, `relationship`, `relationship_source` | Evidence-backed legacy successor, not invented code ancestry |
| `refresh` | Timeout, bounded retries, page cap, and cron mirror |
| `history` | Daily retention and optional timestamped-star reconstruction |
| `releases` | Prerelease inclusion and feed length |
| `animation` | Enabled state and cycle duration (8–120 seconds) |
| `themes` | Six-digit hexadecimal dark/light palette values |
| `sections` | Overview, projects, releases, activity, history, support, footer visibility |
| `screenshot` | Optional mirrored public example dashboard and provenance |

Repository entries require `repository`, `slug`, `display_name`, `role`, and
`description`. Registry order controls card order. An external-owner repository
is supported. Featured projects already in the owned inventory count only once.

The overview is separate from featured cards: stars/forks cover the complete
public portfolio, while cards remain the four explicitly featured projects.
Forks contribute their own repository counters, never their upstream's totals.
Docker pulls cover configured images; contributor counts cover opted-in detailed
projects, including the three archived projects. Compact tile labels show those
narrower scopes. No new explanatory paragraphs are added to the profile.

[data/portfolio.json](../data/portfolio.json) records the public catalog, source
freshness, and independent daily star/fork observations. Successful complete
enumeration removes repositories that are no longer public or owned by the
account; collection failures retain the prior catalog as cached data. Portfolio
comparisons require the same repository membership, so expanding the displayed
scope is not reported as stars gained.

GitHub schedules are static workflow metadata: when changing refresh frequency,
update both `refresh.cron` and the schedule in
[refresh-profile.yml](../.github/workflows/refresh-profile.yml). The default is
`17 */6 * * *` (UTC). GitHub may delay scheduled jobs and may disable schedules in
inactive public repositories; manual dispatch can restart collection. Schedule
and dispatch use the default branch. Refresh jobs are restricted to that branch,
including manual dispatch. Development branches use read-only validation and
local previews.

## Credentials

Actions uses its built-in `GITHUB_TOKEN`; no personal token is required. It can
read public repositories and write only this profile repository. The validation
workflow has read-only permissions and exposes no token to pull-request code.

Locally, an optional `GITHUB_TOKEN` or `GH_TOKEN` increases REST rate limits and
enables authenticated public-only GraphQL commit history. Never put a token in
configuration, generated JSON, an image, shell history, or Git. If you elect to
use a separate token, use public read access only (classic `public_repo` is
broader than needed; avoid private `repo` scope). No additional token is needed
for Actions writes. Cross-repository GraphQL permissions may vary for the
built-in token: optional activity degrades visibly rather than requiring a PAT.

## Historical coverage

Keep at least 366 days of snapshots for 365-day comparisons (default 400). A
new installation does not have past daily Docker counts. Timestamped stargazers
can provide a separately identified reconstruction, subject to page limits and
remaining-stargazer bias. Preserve the history file across refreshes. Delete or
edit recorded history only as a deliberate operator action, not to repair an
API outage.

## Screenshot changes

Only the reviewed public DUMB documentation showcase path is accepted. Replacing
it with a private deployment URL is intentionally unsupported. If public docs
change their screenshot content, visually review it before accepting the new
asset. Unavailable images keep the last known bytes and a stale provenance flag.

Calculated portfolio coverage and 7/30/90/365-day comparisons are exposed in
[data/summary.json](../data/summary.json). A null comparison means an adequate
observed baseline or fresh current value does not exist. These are net observed
counter changes, not a claim that every new star or every departed stargazer has
been recovered. Card sparklines label reconstructed retained stars separately.
