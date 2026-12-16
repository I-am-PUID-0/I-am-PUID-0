# First-version verification

Local qualification on **2026-12-16**, in this project's Python 3.12 development
container as its unprivileged development user.

## Verified

- 67 automated tests cover public API collection, privacy, pagination, bounded
  retries, outages, stale data, daily history, comparisons, attribution,
  deterministic Markdown/SVG rendering, themes, text bounds/collisions, workflow
  permissions/recursion, screenshot provenance, and atomic output preparation.
- Live public GitHub collection succeeded for all four featured and three
  archived repositories. Docker Hub counters succeeded for all three configured
  images. A year of public authored commit data was collected with private
  repositories and the profile repository excluded.
- Generated files pass schema, SVG-safety, and deterministic drift validation.
- Real Chromium inspection at 1100px in dark/light, 390px in dark/light, and
  320px in light found no horizontal page overflow, missing images, browser
  exceptions, or hero text outside its SVG canvas.
- Expanded public dashboard assets load in both themes. Pause controls use valid
  static SVG images without corrupting WebP assets. The animated hero switches
  from its travel animation to no animation under reduced-motion emulation.
- Desktop and phone screenshots were manually inspected. Compact-card overlap
  and undersized mobile metric labels found during review were corrected.
- The supplied original branding files were copied unchanged. Their circuit
  geometry drives the custom hero; the account avatar itself was not changed.

The generated [summary](../data/summary.json) includes source coverage and all
7/30/90/365-day comparisons. At bootstrap, null adoption comparisons are expected:
only one daily observation exists. Reconstructed retained-stargazer history is
identified separately and is never substituted for observed net star totals.

## Publication checks

The rendered preview was approved and published on **2026-12-16** at
[github.com/I-am-PUID-0](https://github.com/I-am-PUID-0), from the matching public
[profile repository](https://github.com/I-am-PUID-0/I-am-PUID-0).

- [Hosted validation](https://github.com/I-am-PUID-0/I-am-PUID-0/actions/runs/49925890219)
  passed all 67 tests and deterministic rendering checks on Python 3.12, 3.13,
  and 3.14.
- The [first automatic refresh](https://github.com/I-am-PUID-0/I-am-PUID-0/actions/runs/49925890123)
  succeeded using only the built-in GitHub token and committed its generated
  update as the GitHub Actions bot. All seven GitHub repository sources, all
  three Docker counters, and public commit history were fresh with no errors.
  No personal token or additional infrastructure was needed.
- The actual public GitHub profile was inspected in Chromium at 1440px and
  390px, in both themes. All ten profile images loaded, GitHub retained the
  picture sources, and the expected dark/light and desktop/mobile assets were
  selected. No horizontal page overflow was detected; native screenshots were
  manually inspected.

Scheduled refreshes are enabled at `17 */6 * * *` UTC. GitHub can cache images or
delay scheduled jobs; manual dispatch remains available.

No featured repository, DUMB runtime, frontend, product documentation, native
Proxmox installer, Sponsors page, account setting, or pinned repository was
modified. There is no native Proxmox behavioral impact.
