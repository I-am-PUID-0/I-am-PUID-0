"""Self-contained circuit graphics and GitHub-native profile composition.

Rendering is pure: callers validate every result before atomic publication.
SVG images never fetch fonts, scripts, stylesheets, or remote resources.
"""
from __future__ import annotations

import calendar
import html
import re
import textwrap
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from scripts.metrics import metric_is_stale

PALETTES = {
    "dark": {"background": "#0D1117", "surface": "#161B22", "border": "#30363D", "text": "#E6EDF3", "muted": "#8B949E", "cyan": "#00D4FF", "green": "#39D353", "amber": "#D29922", "red": "#F85149"},
    "light": {"background": "#FFFFFF", "surface": "#F6F8FA", "border": "#D0D7DE", "text": "#1F2328", "muted": "#57606A", "cyan": "#007F9C", "green": "#1A7F37", "amber": "#9A6700", "red": "#CF222E"},
}
ROLES = {"creator": "Creator & maintainer", "primary_developer": "Primary developer", "fork_maintainer": "Fork maintainer & developer"}
INTRO = "I build things, usually because I can't find something that does exactly what I want, and occasionally because I underestimate how much work it will take to build it myself.\n\nMost of my projects revolve around self-hosting, automation, infrastructure, and making independently developed software play nicely together."
SUPPORT = "If something I've built has saved you time, simplified your setup, or prevented you from spending another weekend troubleshooting YAML, consider supporting its continued development.\n\nSponsorship is entirely optional. Contributions, bug reports, testing, documentation, and helping other users are equally appreciated.\n\nPlease consider supporting the upstream developers whose projects make much of this possible, too."


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def safe_url(value: Any) -> str:
    value = str(value or "")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return ""
    try:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return ""
    except ValueError:
        return ""
    return quote(value, safe="/:?#@!$&+,;=%~.-_")


def clean(value: Any, limit: int = 100) -> str:
    value = " ".join(str(value or "").split())
    value = "".join(c for c in value if ord(c) >= 32)
    return value if len(value) <= limit else value[: max(0, limit - 1)].rstrip() + "…"


def number(value: Any) -> str:
    if value is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        return "—"
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if value >= 10_000:
        return f"{value / 1_000:.1f}k"
    return f"{value:,}"


def slug(repository: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", repository.split("/")[-1].lower())


def palette(config: dict, theme: str) -> dict[str, str]:
    result = dict(PALETTES[theme])
    for key, value in config.get("themes", {}).get(theme, {}).items():
        key = "surface" if key == "secondary" else key
        if key in result and re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
            result[key] = value
    return result


def svg(width: int, height: int, title: str, body: str, p: dict, config: dict, desc: str = "") -> str:
    animation = config.get("animation", {})
    period = max(8, min(120, float(animation.get("period_seconds", 14))))
    animations = "" if animation.get("enabled", True) else ".signal,.pulse,.reveal{animation:none!important}"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{esc(title)}</title><desc id="desc">{esc(desc or title)}</desc>
<style>
text{{font-family:'JetBrains Mono','SFMono-Regular',Consolas,'Liberation Mono',monospace;fill:{p['text']}}}
.muted{{fill:{p['muted']}}}.cyan{{fill:{p['cyan']}}}.green{{fill:{p['green']}}}.amber{{fill:{p['amber']}}}
.trace{{fill:none;stroke:{p['border']};stroke-width:1.2}}.wire{{fill:none;stroke:{p['cyan']};stroke-width:2;stroke-linecap:round;stroke-linejoin:round}}
.label{{letter-spacing:1.7px}}.small{{font-size:11px}}.body{{font-size:13px}}
.signal{{stroke-dasharray:45 2000;animation:travel {period}s linear infinite}}.pulse{{animation:pulse {period}s ease-in-out infinite}}.reveal{{animation:reveal {period}s ease-in-out infinite}}
@keyframes travel{{0%,8%{{stroke-dashoffset:100;opacity:0}}10%{{stroke-dashoffset:0;opacity:1}}60%{{stroke-dashoffset:-1500;opacity:1}}68%,100%{{stroke-dashoffset:-1500;opacity:0}}}}
@keyframes pulse{{0%,25%,100%{{opacity:.35}}40%,72%{{opacity:1}}}}
@keyframes reveal{{0%,38%,100%{{opacity:.72}}48%,84%{{opacity:1}}}}
@media(prefers-reduced-motion:reduce){{.signal,.pulse,.reveal{{animation:none!important}}.signal{{display:none}}}}
{animations}
</style><rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="12" fill="{p['background']}" stroke="{p['border']}"/>
{body}\n</svg>\n'''


def text(x: float, y: float, value: Any, size: int = 13, cls: str = "", extra: str = "") -> str:
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" class="{cls}" {extra}>{esc(value)}</text>'


def wrapped(x: int, y: int, value: str, width: int, size: int = 13, lines: int = 2, cls: str = "muted") -> str:
    chunks = textwrap.wrap(clean(value, 500), width=width, break_long_words=True, break_on_hyphens=False) or [""]
    if len(chunks) > lines:
        chunks = chunks[:lines]
        chunks[-1] = clean(chunks[-1], max(4, width - 1)).rstrip(".…") + "…"
    return "".join(text(x, y + i * (size + 7), line, size, cls) for i, line in enumerate(chunks))


def pcb(width: int, height: int, p: dict) -> str:
    rows = []
    for index in range(6):
        y = 25 + index * 39
        x = width * 0.53 + (index % 3) * 22
        rows.append(f'<path class="trace" opacity=".48" d="M {x:g} {y} h 46 l 18 18 H {width-30} v 12"/>')
        rows.append(f'<circle cx="{x:g}" cy="{y}" r="2.5" fill="{p["border"]}"/>')
    return '<g aria-hidden="true" class="pulse">' + "".join(rows) + "</g>"


def hero(config: dict, p: dict, mobile: bool) -> str:
    w, h = (480, 334) if mobile else (900, 260)
    x, y, span = (102, 242, 276) if mobile else (578, 118, 258)
    center = x + span / 2
    scale = span / 784
    # Exact supplied brand-source.svg circuit geometry, translated and scaled.
    transform = f"translate({x-120*scale:g} {y-511*scale:g}) scale({scale:g})"
    zig = "M120 511H386l21 -24 42 48 42 -48 42 48 42 -48 42 48 21 -24H904"
    bypass = "M120 511H290V640H734V511H904"
    body = pcb(w, h, p)
    body += text(30, 36, "OPEN SOURCE / CLOSED LOOPS", 10, "muted label")
    body += text(30, 86 if mobile else 98, config.get("profile", {}).get("username", "I-am-PUID-0"), 35 if mobile else 43, extra='font-weight="700" letter-spacing="-1.8"')
    body += text(32, 126 if mobile else 143, "Resistance is futile.", 18 if mobile else 20)
    body += text(32, 157 if mobile else 178, "Automation is inevitable.", 18 if mobile else 20, "cyan reveal")
    body += text(32, 198 if mobile else 225, "SELF-HOSTING  /  INFRASTRUCTURE  /  AUTOMATION", 9 if mobile else 10, "muted")
    body += f'<g transform="{transform}"><path d="{zig}" fill="none" stroke="{p["muted"]}" stroke-width="6" stroke-linejoin="round"/>'
    body += f'<path d="{bypass}" class="wire" style="stroke-width:6" opacity=".65"/><path d="{bypass}" class="wire signal" style="stroke-width:9;stroke-dasharray:110 2200"/>'
    for j in (290, 734):
        body += f'<circle cx="{j}" cy="511" r="14" fill="{p["background"]}" stroke="{p["cyan"]}" stroke-width="6"/>'
    body += "</g>"
    body += text(center, y - 30, "R ≈ 0 Ω", 12, "muted", 'text-anchor="middle"')
    body += text(center, y + 70, "BYPASS ENGAGED", 9, "cyan label pulse", 'text-anchor="middle"')
    return svg(w, h, "I-am-PUID-0 — Resistance is futile. Automation is inevitable.", body, p, config, "A signal takes the short-circuit bypass around a resistor, then connected traces illuminate. The complete design remains visible without animation.")


def overview(config: dict, p: dict, mobile: bool, records: list[dict], summary: dict) -> str:
    active = [r for r in config.get("projects", []) if r.get("include_in_metrics", True)]
    active += [r for r in config.get("legacy_projects", []) if r.get("include_in_metrics", False)]
    by_repo = {r["repository"]: r for r in records}
    scoped = [by_repo.get(r["repository"], {}) for r in active]
    def total(key: str) -> int | None:
        values = [r.get(key) for r in scoped]
        return sum(values) if values and all(isinstance(v, int) for v in values) else None
    contributors = set()
    complete = bool(scoped)
    for r in scoped:
        if not isinstance(r.get("contributors"), list):
            complete = False
        else:
            contributors.update(r["contributors"])
    docker = [by_repo.get(r["repository"], {}).get("docker_pulls") for r in active if r.get("docker_repository")]
    pulls = sum(docker) if docker and all(isinstance(v, int) for v in docker) else None
    portfolio_mode = summary.get("portfolio_scope",config.get("overview",{}).get("scope")) == "public_owned_plus_configured"
    stars = summary.get("stars") if portfolio_mode else summary.get("stars",total("stars"))
    forks = summary.get("forks") if portfolio_mode else summary.get("forks",total("forks"))
    metrics = [("STARS", "stars", stars), ("FORKS", "forks", forks), ("DOCKER PULLS", "docker_pulls", summary.get("docker_pulls", pulls)), ("PROJECT CONTRIBUTORS", "unique_contributors", summary.get("unique_contributors", len(contributors) if complete else None))]
    coverage = summary.get("coverage", {})
    w, h = (480, 246) if mobile else (900, 170)
    body = text(24, 30, "01 / PROJECT SIGNAL", 10, "cyan label")
    repository_count = summary.get("repository_count")
    heading = (f"{repository_count} PUBLIC REPOS" if type(repository_count) is int else "PUBLIC PORTFOLIO") if portfolio_mode else f"{len(active)} PROJECTS"
    body += text(w-24, 30, heading, 9, "muted", 'text-anchor="end"')
    for i, (label, key, value) in enumerate(metrics):
        x = 25 + (i % 2) * 232 if mobile else 26 + i * 221
        y = 83 + (i // 2) * 79 if mobile else 83
        status = dict(coverage.get(key, {}))
        if key == "unique_contributors" and "stale" not in status:
            status["stale"] = sum(metric_is_stale(row,"contributor_count") for row in scoped)
        incomplete = status.get("complete") is False
        display = number(value) + ("+" if incomplete and value is not None else "")
        label_size = (13 if key == "unique_contributors" else 15) if mobile else 9
        body += text(x, y, display, 29, extra='font-weight="600"') + text(x, y + 23, label, label_size, "muted label")
        notes = []
        scope = ""
        if key in ("docker_pulls","unique_contributors"):
            expected = status.get("expected",len(docker) if key == "docker_pulls" else len(active))
            count = f'{status.get("covered",0)}/{expected}' if incomplete else str(expected)
            noun = "image" if key == "docker_pulls" else "project"
            scope = count + " " + noun + ("" if expected == 1 else "s")
            notes.append(scope)
        if incomplete:
            notes.append("partial" if scope else f'{status.get("covered",0)}/{status.get("expected",0)} repos · partial')
        if status.get("stale"):
            notes.append("cached" if scope else f'{status["stale"]} cached')
        if notes:
            note_text = " · ".join(notes)
            if mobile and len(note_text) > 28 and scope:
                body += text(x,y+40,scope,11,"muted")
                body += text(x,y+56," · ".join(notes[1:]),11,"amber")
            else:
                body += text(x,y+40,note_text,11 if mobile else 9,"amber" if incomplete or status.get("stale") else "muted")
        if not mobile and i < 3:
            body += f'<path class="trace" d="M {x+194} 56 v 51"/>'
    return svg(w, h, "Project stars, forks, Docker pulls, and contributors", body, p, config)


def sparkline(repo: str, history: dict, x: int, y: int, w: int, h: int, p: dict) -> str:
    snapshots = history.get("snapshots", [])
    if isinstance(snapshots, dict):
        snapshots = [{"date": day, **value} for day, value in snapshots.items()]
    points = []
    for row in snapshots:
        project_rows = row.get("projects", {})
        if isinstance(project_rows, list):
            project_rows = {r.get("repository"): r for r in project_rows}
        val = project_rows.get(repo, {}).get("stars")
        if isinstance(val, (float, int)):
            points.append((row.get("date", ""), val))
    points = sorted(points)[-90:]
    reconstructed = False
    if len(points) < 2:
        timeline = history.get("reconstructed_stars",{}).get(repo,{})
        if timeline.get("complete"):
            points = [(row["date"],row["stars"]) for row in timeline.get("points",[]) if isinstance(row.get("stars"),int)]
            points = sorted(points)[-90:]
            reconstructed = len(points) >= 2
    if len(points) < 2:
        return text(x, y + h//2, "STAR HISTORY / COLLECTING", 8, "muted")
    vals = [v for _, v in points]
    lower, upper = min(vals), max(vals)
    dates = [date.fromisoformat(day).toordinal() for day,_ in points]
    path = " ".join(f'{"M" if i==0 else "L"} {x+(dates[i]-dates[0])*w/max(1,dates[-1]-dates[0]):.1f} {y+h-((v-lower)/max(1,upper-lower))*h:.1f}' for i, v in enumerate(vals))
    label = "RETAINED STARS / RECONSTRUCTED" if reconstructed else f"STARS / {len(points)} DAILY SAMPLES"
    return f'<path d="{path}" class="wire" stroke-width="1.6"/>' + text(x, y+h+17, label, 8, "muted")


def project_card(config: dict, item: dict, record: dict, p: dict, mobile: bool, history: dict) -> str:
    flagship = bool(item.get("flagship"))
    w, h = ((480, 342) if flagship else (480, 304)) if mobile else ((900, 254) if flagship else (900, 240))
    name = item.get("display_name", item["repository"].split("/")[-1])
    role = ROLES.get(item.get("role"), item.get("role_label", item.get("role", "Contributor")))
    is_companion = item.get("role") == "primary_developer" or "primary developer" in str(item.get("role", "")).lower()
    dumb_companion = is_companion and item.get("related_to") == "I-am-PUID-0/DUMB"
    fork = bool(item.get("upstream") or item.get("upstream_repository") or "fork" in str(item.get("role", "")).lower())
    role = role or "Contributor"
    body = f'<path d="M 1 35 v {h-70}" stroke="{p["cyan"]}" stroke-width="3"/>' if flagship else ""
    badge = "02 / FLAGSHIP" if flagship else ("COMPANION / DUMB FRONTEND" if dumb_companion else ("MAINTAINED FORK" if fork else "OPEN-SOURCE PROJECT"))
    body += text(26, 29, badge, 9, "cyan label")
    body += text(26, 66, name, 31 if flagship else 25, extra='font-weight="650" letter-spacing="-.9"')
    body += text(26, 92, role, 15 if mobile else 12, "muted")
    desc = item.get("description") or record.get("description") or "Public project information is temporarily unavailable."
    body += wrapped(26, 125, desc, 46 if mobile else 79, 15 if mobile else 12, 3 if flagship and mobile else 2)
    metric_y = (219 if flagship else 183) if mobile else (197 if flagship else 183)
    fields = [("STARS", record.get("stars")), ("FORKS", record.get("forks"))]
    if item.get("docker_repository"):
        fields.append(("PULLS", record.get("docker_pulls")))
    x_positions = [26, 166, 306] if mobile else [26, 160, 294]
    for (label, val), x in zip(fields, x_positions):
        body += text(x, metric_y, number(val), 25 if mobile else 22, extra='font-weight="600"') + text(x, metric_y+21, label, 15 if mobile else 8, "muted label")
    lang = clean(record.get("language") or "Language unavailable", 25)
    body += text(w-26, 29, lang, 13 if mobile else 10, "muted", 'text-anchor="end"')
    releases = record.get("releases") or []
    stable = next((r for r in releases if not r.get("prerelease") and not r.get("draft")), None)
    release_y = h-45 if mobile else (118 if flagship else 116)
    rx = 26 if mobile else 664
    body += text(rx, release_y, "STABLE RELEASE", 12 if mobile else 8, "muted label")
    body += text(rx, release_y+19, clean(stable.get("tag_name"), 32 if mobile else 24) if stable else ("Release unavailable" if record.get("releases") is None else "No stable release"), 15 if mobile else 11)
    date = clean(stable.get("published_at", "")[:10], 10) if stable else ""
    if date and not mobile:
        body += text(872, release_y+19, date, 9, "muted", 'text-anchor="end"')
    if mobile:
        body += text(454, release_y+19, date, 12, "muted", 'text-anchor="end"')
    else:
        body += sparkline(item["repository"], history, 664, 179 if flagship else 160, 207, 25 if flagship else 20, p)
    upstream = item.get("upstream") or item.get("upstream_repository")
    if isinstance(upstream, dict):
        upstream = upstream.get("repository") or upstream.get("url", "")
    if upstream:
        upstream = str(upstream).removeprefix("https://github.com/")
        body += text(26, h-13, "UPSTREAM / " + clean(upstream, 56 if mobile else 80), 8, "muted")
    elif is_companion:
        body += text(26, h-13, "REPOSITORY / " + item["repository"], 8, "muted")
    else:
        body += text(26, h-13, "Distributed Unlimited Media Bridge" if flagship else item["repository"], 8, "muted")
    sources = record.get("sources", {})
    stale = any(isinstance(s, dict) and s.get("stale") for s in sources.values())
    build = record.get("build") or {}
    build_status = str(build.get("status", ""))
    if stale:
        body += text(w-26, 92, "CACHED DATA", 9, "amber", 'text-anchor="end"')
    elif build_status:
        body += text(w-26, 92, "LAST CI / " + clean(build_status, 18).upper(), 9, "green" if build_status in ("success", "passing") else "muted", 'text-anchor="end"')
    development = record.get("activity_30d")
    if not mobile:
        body += text(438, metric_y-2, number(development), 20)
        body += text(438, metric_y+19, "PROJECT COMMITS / 30D", 8, "muted")
    prerelease = next((r for r in releases if r.get("prerelease") and not r.get("draft")), None)
    if prerelease and not mobile:
        body += text(rx, release_y+40, "PRE / " + clean(prerelease.get("tag_name"), 23), 8, "muted")
    return svg(w, h, f"{name}: {role}. {desc}", body, p, config, f"{name}: stars, forks, releases, and recent development.")


def activity(config: dict, contributions: dict, p: dict, mobile: bool) -> str:
    w, h = (480, 271) if mobile else (900, 216)
    body = text(24, 30, "03 / PUBLIC DEVELOPMENT", 10, "cyan label")
    days = contributions.get("days") or []
    months: dict[str, int] = defaultdict(int)
    for day in days:
        if isinstance(day, dict) and isinstance(day.get("count"), int):
            months[str(day.get("date", ""))[:7]] += day["count"]
    available = bool(contributions.get("available") and days)
    total = sum(months.values()) if available else None
    body += text(24, 80, number(total), 33, extra='font-weight="650"')
    source = clean(contributions.get("source") or "Public contribution data unavailable", 96)
    heading = "PUBLIC COMMITS" if "commit" in source.lower() else "PUBLIC CONTRIBUTIONS"
    body += text(24, 105, heading if available else "AWAITING PUBLIC ACTIVITY DATA", 15 if mobile else 9, "muted label")
    body += text(24, 129, "Trailing 12 months" + (" · partial coverage" if contributions.get("partial") else ""), 15 if mobile else 11, "muted")
    if contributions.get("stale"):
        body += text(w-24,30,"CACHED / "+str(contributions.get("updated_at", "unknown"))[:10],8,"amber",'text-anchor="end"')
    if available:
        pairs = sorted(months.items())[-13:]
        max_count = max(1, max(v for _, v in pairs))
        x0, y0, step, amplitude = (32, 200, 410/max(1,len(pairs)-1), 43) if mobile else (358, 134, 510/max(1,len(pairs)-1), 62)
        coords = []
        for i, (month, count) in enumerate(pairs):
            x = x0+i*step
            y = y0 - count/max_count*amplitude
            coords.append((x,y))
            body += f'<path class="trace" d="M {x} {y0+10} V {y:.1f}"/>'
            body += f'<circle cx="{x}" cy="{y:.1f}" r="{3.5+2.5*count/max_count:.1f}" fill="{p["green"]}" opacity="{.4+.6*count/max_count:.2f}"/>'
            label = calendar.month_abbr[int(month[-2:])][:1] if re.fullmatch(r"\d{4}-\d{2}",month) else "?"
            body += text(x, y0+29, label, 13 if mobile else 9, "muted", 'text-anchor="middle"')
        if coords:
            path = " ".join(f'{"M" if i==0 else "L"} {x} {y:.1f}' for i,(x,y) in enumerate(coords))
            body = f'<path d="{path}" class="wire" opacity=".4"/><path d="{path}" class="wire signal" opacity=".7"/>' + body
    else:
        body += wrapped(24 if mobile else 360, 177 if mobile else 86, "Public activity data is unavailable.", 53 if mobile else 57, 11, 3)
    return svg(w, h, "Public development activity by month", body, p, config)


def history_panel(config: dict, records: list[dict], p: dict, mobile: bool) -> str:
    legacy = config.get("legacy_projects", [])
    by_repo = {r.get("repository"):r for r in records}
    w, h = (480, 287) if mobile else (900, 195)
    body = text(24,30,"04 / PROJECT ARCHIVE",10,"muted label")
    for i,item in enumerate(legacy):
        x,y = (26,74+i*55) if mobile else (28+i*225,77)
        name=item.get("display_name") or item["repository"].split("/")[-1]
        record=by_repo.get(item["repository"],{})
        body += f'<circle cx="{x+4}" cy="{y-5}" r="4" fill="{p["border"]}"/>'
        body += text(x+20,y,name,19 if mobile else 17,"muted")
        body += text(x+20,y+21,f'{number(record.get("stars"))} stars · {number(record.get("forks"))} forks',13 if mobile else 9,"muted")
        if item.get("successor") == "I-am-PUID-0/DUMB":
            if mobile:
                body += f'<path class="trace" d="M 235 {y-5} H 272 V 198 H 340"/>'
            else:
                body += f'<path class="trace" d="M {x+4} {y+34} V 132 H 772 V 102"/>'
    dx,dy=(369,199) if mobile else (788,82)
    body+=f'<circle cx="{dx}" cy="{dy-6}" r="5" fill="{p["green"]}" class="pulse"/>'
    body+=text(dx+14,dy,"DUMB",17,"cyan")
    return svg(w,h,"Archived projects",body,p,config,"Archived project stars and forks.")


def footer(config: dict, p: dict, mobile: bool) -> str:
    w,h=(480,68) if mobile else (900,57)
    body=f'<path d="M 24 {h-15} H {w-24}" class="trace"/><path d="M 24 {h-15} H {w-24}" class="wire signal" opacity=".5"/>'
    body+=text(w/2,27,"SYSTEM ONLINE · AUTOMATION ENABLED · RESISTANCE BYPASSED",8 if mobile else 10,"muted",'text-anchor="middle" letter-spacing=".8"')
    return svg(w,h,"System online. Automation enabled. Resistance bypassed.",body,p,config)


def picture(name: str, alt: str) -> str:
    return f'''<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="assets/dark/{name}-mobile.svg">
  <source media="(prefers-color-scheme: light) and (max-width: 600px)" srcset="assets/light/{name}-mobile.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/light/{name}.svg">
  <img src="assets/dark/{name}.svg" alt="{esc(alt)}" width="100%">
</picture>'''


def link(label: str, url: str) -> str:
    url = safe_url(url)
    label = html.escape(clean(label), quote=False)
    label = re.sub(r"([\\`*_{}\[\]#|])", r"\\\1", label)
    return f"[{label}]({url})" if url else ""


def inline_markdown(value: str) -> str:
    escaped = esc(value)
    escaped = re.sub(r"\[([^\]]+)\]\((https://[^\s)]+|#[^\s)]+|docs/[^\s)]+)\)",r'<a href="\2">\1</a>',escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*",r'<strong>\1</strong>',escaped)
    escaped = re.sub(r"`([^`]+)`",r'<code>\1</code>',escaped)
    escaped = re.sub(r"\\([\\`*_{}\[\]#|])",r"\1",escaped)
    escaped = escaped.replace('href="docs/','href="../docs/')
    return escaped


def markdown_preview(markdown: str) -> str:
    """Render only our deliberately small generated Markdown subset, not arbitrary HTML."""
    blocks=[]
    for block in re.split(r"\n\s*\n",markdown.strip()):
        if block.startswith("<picture>") or block.startswith("<details>"):
            blocks.append(block.replace('"assets/','"../assets/'))
        elif block.startswith("<!--"):
            continue
        elif block.startswith("#"):
            line=block.splitlines()[0]
            level=len(line)-len(line.lstrip("#"))
            title=line[level:].strip()
            anchor=re.sub(r"[^a-z0-9 -]","",title.lower()).replace(" ","-")
            blocks.append(f'<h{level} id="{anchor}">{inline_markdown(title)}</h{level}>')
        elif block.startswith("|"):
            lines=block.splitlines()
            heads=[c.strip() for c in lines[0].strip("|").split("|")]
            rows=[]
            for line in lines[2:]:
                rows.append("<tr>"+"".join(f"<td>{inline_markdown(c.strip())}</td>" for c in line.strip("|").split("|"))+"</tr>")
            blocks.append('<div class="table-scroll"><table><thead><tr>'+"".join(f"<th>{inline_markdown(c)}</th>" for c in heads)+"</tr></thead><tbody>"+"".join(rows)+"</tbody></table></div>")
        else:
            blocks.append("<p>"+inline_markdown(" ".join(block.splitlines()))+"</p>")
    return "\n".join(blocks)


def render(config: dict, projects_doc: dict, contributions_doc: dict, history_doc: dict, summary: dict, output_dir: Path) -> dict[str,str|bytes]:
    """Return generated relative paths and contents; never mutate the destination."""
    output: dict[str,str|bytes]={}
    records=[r for r in projects_doc.get("projects",[]) if r.get("public") is not False]
    private_repositories={r["repository"] for r in projects_doc.get("projects",[]) if r.get("public") is False}
    if private_repositories:
        history_doc={**history_doc,"snapshots":[{**s,"projects":{k:v for k,v in s.get("projects",{}).items() if k not in private_repositories}} for s in history_doc.get("snapshots",[])]}
    by_repo={r.get("repository"):r for r in records}
    featured=[p for p in config.get("projects",[]) if p.get("featured",True)]
    sections=config.get("sections",{})
    for theme in ("dark","light"):
        p=palette(config,theme)
        for mobile in (False,True):
            suffix="-mobile" if mobile else ""
            base=f"assets/{theme}/"
            output[base+"hero"+suffix+".svg"]=hero(config,p,mobile)
            output[base+"overview"+suffix+".svg"]=overview(config,p,mobile,records,summary)
            output[base+"activity"+suffix+".svg"]=activity(config,contributions_doc,p,mobile)
            output[base+"history"+suffix+".svg"]=history_panel(config,records,p,mobile)
            output[base+"footer"+suffix+".svg"]=footer(config,p,mobile)
            for item in featured:
                output[base+"project-"+item.get("slug",slug(item["repository"]))+suffix+".svg"]=project_card(config,item,by_repo.get(item["repository"],{}),p,mobile,history_doc)
    profile=config.get("profile",{})
    sponsors=profile.get("sponsors_url","https://github.com/sponsors/I-am-PUID-0")
    nav=[link("Sponsor",sponsors),link("DUMB documentation",profile.get("website","https://dumbarr.com/")),link("Discord",profile.get("discord_url","")),"[Featured projects](#featured-projects)"]
    introduction=INTRO+"\n\n"+" · ".join(n for n in nav if n)
    cards=[]
    for item in featured:
        repo=item["repository"]
        cards.append(picture("project-"+item.get("slug",slug(repo)),item.get("display_name",repo)+" — "+ROLES.get(item.get("role"),item.get("role",""))))
        links=[link("Repository",f"https://github.com/{repo}"),link("Releases",f"https://github.com/{repo}/releases")]
        if item.get("website") or item.get("documentation"):
            links.append(link("Documentation",item.get("documentation") or item.get("website")))
        if item.get("docker_repository"):
            links.append(link("Docker Hub",f'https://hub.docker.com/r/{item["docker_repository"]}'))
        build=by_repo.get(repo,{}).get("build") or {}
        if build.get("url"):
            links.append(link("Last completed CI",build["url"]))
        upstream=item.get("upstream") or item.get("upstream_repository")
        if isinstance(upstream,dict):
            upstream=upstream.get("repository") or upstream.get("url")
        if upstream:
            links.append(link("Upstream",upstream if str(upstream).startswith("https://") else f"https://github.com/{upstream}"))
        if item.get("role")=="primary_developer" or "primary developer" in str(item.get("role","")).lower():
            owner=repo.split("/")[0]
            if owner.casefold() != profile.get("username", "").casefold():
                links.append(link("Owned by "+owner,"https://github.com/"+owner))
        cards.append(" · ".join(l for l in links if l))
        if item.get("attribution"):
            cards.append(clean(item["attribution"],220))
        if item.get("flagship") and config.get("screenshot",{}).get("enabled"):
            caption=esc(clean(config["screenshot"].get("caption","DUMB dashboard — public documentation example"),180))
            cards.append('<details>\n<summary>Inside DUMB — dashboard preview</summary>\n<picture>\n<source media="(prefers-color-scheme: dark)" srcset="assets/static/dashboard-dark.webp">\n<source media="(prefers-color-scheme: light)" srcset="assets/static/dashboard-light.webp">\n<img src="assets/static/dashboard-dark.webp" width="100%" alt="'+caption+'">\n</picture>\n<p>'+caption+'</p>\n</details>')
    release_config=config.get("releases",{})
    feed=[]
    for item in config.get("projects",[]):
        for release in by_repo.get(item["repository"],{}).get("releases") or []:
            if release.get("draft") or (release.get("prerelease") and not release_config.get("include_prereleases",True)):
                continue
            feed.append((release.get("published_at",""),item,release))
    feed.sort(key=lambda r:r[0],reverse=True)
    limit=int(release_config.get("limit",release_config.get("max_items",5)))
    release_lines=["| Project | Release | Date | Channel |","| :-- | :-- | :-- | :-- |"]
    for date,item,r in feed[:limit]:
        name=clean(item.get("display_name",item["repository"]),28).replace("|","/")
        tag=clean(r.get("tag_name") or r.get("name"),40).replace("|","/")
        release_lines.append(f'| {name} | {link(tag,r.get("html_url","")) or "Unavailable"} | {date[:10]} | {"Prerelease" if r.get("prerelease") else "Stable"} |')
    release_text="\n".join(release_lines) if feed else "No public releases available in the current snapshot."
    history_notes=[]
    for item in config.get("legacy_projects",[]):
        entry=link(item.get("display_name",item["repository"].split("/")[-1]),f'https://github.com/{item["repository"]}')
        history_notes.append(entry)
    updated=str(projects_doc.get("updated_at") or "Not yet collected")[:16].replace("T"," ")
    substitutions={
      "hero":picture("hero","I-am-PUID-0 — Resistance is futile. Automation is inevitable."),
      "introduction":introduction if sections.get("introduction",True) else "",
      "overview":("## Open-source overview\n\n"+picture("overview","Project stars, forks, Docker pulls, and contributors")) if sections.get("overview",True) else "",
      "projects":("## Featured projects\n\n"+"\n\n".join(cards)) if sections.get("projects",True) else "",
      "releases":("## Latest releases\n\n"+release_text) if sections.get("releases",True) else "",
      "activity":("## Development activity\n\n"+picture("activity","Public development activity by month")) if sections.get("activity",True) else "",
      "history":("## Project history\n\n"+picture("history","Archived pdrcrd, pd_zurg and DMB projects")+"\n\n"+" · ".join(history_notes)) if sections.get("history",True) else "",
      "support":("## Support open source\n\n"+SUPPORT+"\n\n"+link("Support continued development →",sponsors)) if sections.get("support",True) else "",
      "footer":(picture("footer","System online. Automation enabled. Resistance bypassed.")+f"\n\nUpdated **{clean(updated,30)} UTC** · [How this profile works](docs/architecture.md)") if sections.get("footer",True) else "",
    }
    template_path=output_dir/"README.template.md"
    template=template_path.read_text() if template_path.exists() else "\n\n".join("{{"+k+"}}" for k in substitutions)
    readme=template
    for key,value in substitutions.items():
        readme=readme.replace("{{"+key+"}}",value)
    readme=re.sub(r"\n{3,}","\n\n",readme).strip()+"\n"
    output["README.md"]=readme
    preview_path=output_dir/"templates/preview.html"
    if preview_path.exists():
        preview_template=preview_path.read_text()
    else:
        preview_template='<!doctype html><html><body>{{body}}</body></html>'
    output["preview/index.html"]=preview_template.replace("{{body}}",markdown_preview(readme))
    return output
