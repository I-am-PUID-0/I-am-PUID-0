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

The rendered preview was approved for publication on **2026-12-16**. Hosted
Actions, native GitHub rendering, and the Python 3.13/3.14 CI matrix are the
publication checks to complete after the initial push. Results will be recorded
here once verified. GitHub may cache images or delay scheduled jobs.

No featured repository, DUMB runtime, frontend, product documentation, native
Proxmox installer, Sponsors page, account setting, or pinned repository was
modified. There is no native Proxmox behavioral impact.
