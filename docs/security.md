# Repository security

The profile is public to display on GitHub. Public visibility does not grant
write access: repository access remains limited to its owner and authorized
GitHub automation. No collaborators, pending invitations, deploy keys, webhooks,
repository Actions secrets, or self-hosted runners were present at the
2026-12-16 hardening review.

## Enforced controls

- An active default-branch ruleset blocks branch deletion and force-pushes, with
  no bypass actors. Normal fast-forward refresh commits remain permitted.
- Repository-level Actions policy allows only `actions/checkout@*`,
  `actions/setup-python@*`, and `actions/upload-artifact@*`. Full commit-SHA
  pinning is required; blanket GitHub-owned and verified-publisher allowances
  are disabled. New action dependencies need an explicit policy update.
- Default workflow permissions are read-only. Actions cannot approve PR reviews.
- Every external contributor's fork workflow requires maintainer approval.
- Secret scanning and push protection are enabled.
- New local output files keep the owner-only permissions supplied by `mkstemp`.
  Publishing their public contents to GitHub does not require making local files
  readable by other operating-system users.
- Dependabot alerts and automatic security-update PRs are enabled.
- Managed CodeQL default setup scans Python and GitHub Actions using the
  extended query suite on GitHub-hosted runners. GitHub manages this workflow
  separately from the repository's action allowlist.

The [refresh workflow](../.github/workflows/refresh-profile.yml) grants write
permissions only to its default-branch job. Branch pushes or manual dispatches
against other refs cannot run that job. Checkout does not persist credentials;
the publish step passes its short-lived token to Git through process environment,
not a stored credential or remote URL. Only generated paths are staged.

The [validation workflow](../.github/workflows/validate.yml) is read-only, does
not persist checkout credentials, and never receives a repository secret or a
publication credential for fork PRs. There is no `pull_request_target` trigger.

## Direct updates and stronger review gates

`main` is **not PR-only**. Requiring a PR or CI checks on every update would block
the existing unattended generated commits: pushes made with `GITHUB_TOKEN` do
not start new validation workflows. The token's `contents: write` permission is
repository-wide, not an access-control rule limited to generated paths.

A fully PR-gated source branch with unattended direct generated updates needs a
separate, deliberately scoped publisher identity or a different publication
layout. This repository does not create a personal token, private app key, or
broad branch-protection bypass merely to evade that tradeoff. Review this policy
before granting another collaborator write access.

## Verification and maintenance

The initial hardening review verified the settings through GitHub's API. CodeQL
completed Python and Actions analyses successfully. The normal refresh must also
complete after workflow/policy changes, proving that ordinary generated updates
still work under branch-history and Actions restrictions.

After changing permissions, action dependencies, branch rules, or publishing
identity, verify the effective rules and security settings, rerun hosted CI and
refresh, and inspect actual source freshness. A green refresh can retain cached
data by design, so success alone does not prove every API source was available.

Settings are repository-scoped; no Sponsors, avatar, account-wide security,
pinned repositories, or other project settings are modified by this generator.
