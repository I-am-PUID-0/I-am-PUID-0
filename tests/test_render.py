"""Renderer contracts: accuracy, safe native SVGs and readable theme variants."""
import itertools
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.render import palette, render, safe_url


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "profile": {"username": "I-am-PUID-0", "sponsors_url": "https://github.com/sponsors/I-am-PUID-0", "website": "https://dumbarr.com/", "discord_url": "https://discord.gg/example"},
            "projects": [
                {"repository": "example/bridge", "display_name": "Bridge", "role": "Creator and maintainer", "flagship": True, "featured": True, "include_in_metrics": True, "docker_repository": "example/bridge", "description": "An orchestration project for self-hosted services."},
                {"repository": "other/dashboard", "display_name": "Dashboard", "role": "Primary developer", "description": "A dashboard frontend.", "related_to": "example/bridge", "featured": True, "include_in_metrics": True},
                {"repository": "example/fork", "display_name": "Maintained fork", "role": "Fork maintainer and developer", "description": "A maintained fork of upstream software.", "featured": True, "upstream": "https://github.com/upstream/project", "attribution": "Fork of upstream/project.", "include_in_metrics": True},
            ],
            "legacy_projects": [{"repository": "example/old", "display_name": "Old", "relationship": "Recommended successor, not direct ancestry."}],
            "animation": {"enabled": True, "period_seconds": 14},
            "releases": {"include_prereleases": True, "limit": 5},
        }
        self.projects = {"updated_at": "2026-12-16T00:00:00Z", "projects": []}
        for i, item in enumerate(self.config["projects"]):
            self.projects["projects"].append({"repository": item["repository"], "public": True, "stars": i+10, "forks": i+3, "language": "Python", "docker_pulls": 123456, "contributors": ["alice", "bob"], "activity_30d": 7, "build": {"status": "success"}, "releases": [{"tag_name": "v1.0", "published_at": "2026-12-15T00:00:00Z", "html_url": "https://github.com/example/bridge/releases/tag/v1.0", "prerelease": False}], "sources": {"github": {"stale": False}}})
        self.contributions = {"available": True, "days": [{"date": "2026-01-01", "count": 3}, {"date": "2026-12-15", "count": 12}], "source": "Public authored commits", "total": 15, "partial": False}
        self.history = {"snapshots": [{"date": "2026-12-15", "projects": {"example/bridge": {"stars": 8}}}, {"date": "2026-12-16", "projects": {"example/bridge": {"stars": 10}}}]}
        self.root = Path(tempfile.gettempdir()) / "profile-render-test-no-destination"

    def outputs(self):
        return render(self.config,self.projects,self.contributions,self.history,getattr(self,"summary",{}),self.root)

    def test_native_svg_and_both_mobile_themes(self):
        outputs = self.outputs()
        svgs = {name: value for name,value in outputs.items() if name.endswith(".svg")}
        self.assertEqual(32,len(svgs))
        for name, source in svgs.items():
            with self.subTest(name=name):
                root=ET.fromstring(source)
                self.assertEqual("{http://www.w3.org/2000/svg}svg",root.tag)
                self.assertIn("prefers-reduced-motion",source)
                self.assertNotIn("<script",source)
                self.assertNotIn("<foreignObject",source)
                self.assertNotIn("<image",source)
                self.assertNotIn("url(http",source)
                self.assertIsNotNone(root.find("{http://www.w3.org/2000/svg}title"))
                self.assertEqual("480" if "-mobile" in name else "900",root.attrib["width"])

    def test_deterministic_and_pure(self):
        self.assertEqual(self.outputs(),self.outputs())
        self.assertFalse(self.root.exists())

    def test_primary_developer_owns_repository(self):
        self.config["profile"]["username"] = "Other"
        readme = self.outputs()["README.md"]
        self.assertIn("https://github.com/other/dashboard", readme)
        self.assertNotIn("Owned by other", readme)

    def test_links_and_attribution_outside_images(self):
        readme=self.outputs()["README.md"]
        self.assertIn("Owned by other",readme)
        self.assertIn("https://github.com/upstream/project",readme)
        self.assertIn("Fork of upstream/project",readme)
        self.assertIn("## Open-source overview",readme)
        self.assertIn("## Development activity",readme)
        self.assertIn("prefers-color-scheme: dark) and (max-width: 600px)",readme)

    def test_unavailable_optional_data_and_cold_outage(self):
        for record in self.projects["projects"]:
            for key in ("stars","forks","language","contributors","docker_pulls","build","activity_30d","releases"):
                record[key]=None
        self.contributions={"available":False,"source":"Unavailable"}
        outputs=self.outputs()
        self.assertIn("No public releases available",outputs["README.md"])
        self.assertIn("STAR HISTORY / COLLECTING",outputs["assets/dark/project-fork.svg"])
        self.assertIn("AWAITING PUBLIC ACTIVITY DATA",outputs["assets/dark/activity.svg"])
        self.assertNotIn(">0<",outputs["assets/dark/overview.svg"])

    def test_long_external_strings_are_escaped_and_wrapped(self):
        record=self.projects["projects"][0]
        record["description"]='<script>alert("unsafe")</script> '+"longword"*70
        self.config["projects"][0]["description"]=record["description"]
        record["releases"][0]["tag_name"]='<img src=x onerror=alert(1)> [long] '+"a"*150
        outputs=self.outputs()
        self.assertNotIn("<script>alert",outputs["assets/dark/project-bridge.svg"])
        self.assertNotIn("<img src=x",outputs["README.md"])
        self.assertIn("&lt;img",outputs["README.md"])
        for name,source in outputs.items():
            if name.endswith(".svg"):
                ET.fromstring(source)

    def test_release_channels_and_missing_releases(self):
        self.projects["projects"][0]["releases"].append({"tag_name":"v2-beta", "published_at":"2026-12-16T00:00:00Z", "html_url":"https://github.com/example/bridge/releases/tag/v2-beta", "prerelease":True})
        self.assertIn("v2-beta",self.outputs()["README.md"])
        self.config["releases"]["include_prereleases"]=False
        self.assertNotIn("v2-beta",self.outputs()["README.md"])

    def test_stale_activity_and_metrics_are_explicit(self):
        self.contributions.update(stale=True,updated_at="2026-12-12T00:00:00Z")
        self.projects["projects"][0]["sources"]["github"]["stale"]=True
        outputs=self.outputs()
        self.assertIn("CACHED / 2026-12-12",outputs["assets/dark/activity.svg"])
        self.assertIn("CACHED DATA",outputs["assets/dark/project-bridge.svg"])

    def test_reconstructed_star_history_is_labeled(self):
        self.history={"snapshots":[],"reconstructed_stars":{"example/bridge":{"complete":True,"points":[{"date":"2026-10-01","stars":3},{"date":"2026-12-01","stars":10}]}}}
        outputs=self.outputs()
        self.assertIn("RETAINED STARS / RECONSTRUCTED",outputs["assets/dark/project-bridge.svg"])
        self.assertNotIn("RETAINED STARS / RECONSTRUCTED",outputs["assets/dark/project-fork.svg"])

    def test_private_confirmation_redacts_cached_public_values(self):
        self.projects["projects"][0].update(public=False,stars=777777,forks=888888)
        outputs=self.outputs()
        self.assertNotIn("777",outputs["assets/dark/project-bridge.svg"])
        self.assertNotIn("888",outputs["assets/dark/project-bridge.svg"])
        self.assertIn("STAR HISTORY / COLLECTING",outputs["assets/dark/project-bridge.svg"])

    def test_text_has_sufficient_horizontal_bounds(self):
        for name,source in self.outputs().items():
            if not name.endswith(".svg"):
                continue
            root=ET.fromstring(source)
            width=int(root.attrib["width"])
            for node in root.iter("{http://www.w3.org/2000/svg}text"):
                x=float(node.attrib["x"])
                self.assertGreaterEqual(x,8,name)
                self.assertLessEqual(x,width-8,name)
                if node.attrib.get("text-anchor") in ("end","middle"):
                    continue
                size=int(node.attrib["font-size"])
                estimated_width=len(node.text or "")*size*.64
                self.assertLessEqual(x+estimated_width,width-6,f"{name}: {node.text}")

    def test_text_blocks_do_not_overlap(self):
        for name, source in self.outputs().items():
            if not name.endswith(".svg"):
                continue
            boxes=[]
            for node in ET.fromstring(source).iter("{http://www.w3.org/2000/svg}text"):
                x=float(node.attrib["x"])
                y=float(node.attrib["y"])
                size=int(node.attrib["font-size"])
                content=node.text or ""
                width=len(content)*size*.6
                if node.attrib.get("text-anchor")=="end":
                    x-=width
                elif node.attrib.get("text-anchor")=="middle":
                    x-=width/2
                boxes.append((x,y-size,width,size,content))
            for a,b in itertools.combinations(boxes,2):
                horizontal=min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0])
                vertical=min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1])
                self.assertFalse(horizontal>2 and vertical>2,f"{name}: {a[4]} overlaps {b[4]}")

    def test_disallowed_links_are_not_rendered(self):
        for url in ("javascript:alert(1)","http://example.com","https://user:secret@example.com","https://example.com/\nattack"):
            self.assertEqual("",safe_url(url))
        self.assertEqual("https://example.com/a%22%3C%3E%28x%29",safe_url('https://example.com/a"<>(x)'))

    def test_disabled_sections_and_animation(self):
        self.config["sections"]={"releases":False,"history":False,"support":False,"footer":False}
        self.config["animation"]["enabled"]=False
        outputs=self.outputs()
        self.assertNotIn("## Latest releases",outputs["README.md"])
        self.assertNotIn("## Project history",outputs["README.md"])
        self.assertIn("animation:none!important",outputs["assets/dark/hero.svg"])

    def test_partial_overview_coverage_and_cached_values_are_explicit(self):
        summary={"stars":13,"coverage":{"stars":{"complete":False,"covered":2,"expected":3,"stale":1}}}
        outputs=render(self.config,self.projects,self.contributions,self.history,summary,self.root)
        overview=outputs["assets/dark/overview.svg"]
        self.assertIn(">13+<",overview)
        self.assertIn("2/3 repos · partial · 1 cached",overview)

    def test_only_opted_in_archives_enter_project_registry_totals(self):
        self.assertIn("3 PROJECTS",self.outputs()["assets/dark/overview.svg"])
        self.config["legacy_projects"][0]["include_in_metrics"]=True
        self.assertIn("4 PROJECTS",self.outputs()["assets/dark/overview.svg"])

    def test_generic_projects_are_not_misrepresented_as_dumb_or_forks(self):
        self.config["projects"][0]["flagship"]=False
        outputs=self.outputs()
        self.assertIn("OPEN-SOURCE PROJECT",outputs["assets/dark/project-bridge.svg"])
        self.assertNotIn("MAINTAINED FORK",outputs["assets/dark/project-bridge.svg"])
        self.assertNotIn("DUMB FRONTEND",outputs["assets/dark/project-dashboard.svg"])
        self.config["projects"][1]["related_to"]="I-am-PUID-0/DUMB"
        self.assertIn("COMPANION / DUMB FRONTEND",self.outputs()["assets/dark/project-dashboard.svg"])

    def test_secondary_palette_mapping_and_actual_activity_signal(self):
        self.config["themes"]={"dark":{"secondary":"#123456"}}
        self.assertEqual("#123456",palette(self.config,"dark")["surface"])
        activity=ET.fromstring(self.outputs()["assets/dark/activity.svg"])
        paths=[node for node in activity.iter("{http://www.w3.org/2000/svg}path") if "signal" in node.attrib.get("class","")]
        self.assertEqual(1,len(paths))
        self.assertIn("L ",paths[0].attrib["d"])

    def test_public_portfolio_totals_keep_selected_metrics_scoped(self):
        self.summary={"portfolio_scope":"public_owned_plus_configured","repository_count":33,
                      "stars":1292,"forks":87,"docker_pulls":123456,"unique_contributors":11,
                      "coverage":{"docker_pulls":{"expected":3,"covered":3,"complete":True},
                                  "unique_contributors":{"expected":7,"covered":7,"complete":True}}}
        outputs=self.outputs()
        panel=outputs["assets/dark/overview.svg"]
        for content in ("33 PUBLIC REPOS",">1,292<",">87<","DOCKER PULLS","3 images","PROJECT CONTRIBUTORS","7 projects"):
            self.assertIn(content,panel)
        self.assertIn(">10<",outputs["assets/dark/project-bridge.svg"])
        self.assertEqual(3,sum(name.startswith("assets/dark/project-") and "-mobile" not in name for name in outputs))

    def test_missing_public_portfolio_totals_never_fall_back_to_selected_totals(self):
        self.config["overview"]={"scope":"public_owned_plus_configured"}
        panel=self.outputs()["assets/dark/overview.svg"]
        self.assertIn("PUBLIC PORTFOLIO",panel)
        self.assertNotIn(">33<",panel)  # selected stars must not masquerade as portfolio stars
        self.assertNotIn(">12<",panel)  # likewise selected forks
        root=ET.fromstring(panel)
        values=[node.text for node in root.iter("{http://www.w3.org/2000/svg}text") if node.attrib.get("font-size")=="29"]
        self.assertEqual(["—","—"],values[:2])

    def test_configured_overview_scope_is_unchanged(self):
        self.config["overview"]={"scope":"configured"}
        panel=self.outputs()["assets/dark/overview.svg"]
        self.assertIn("3 PROJECTS",panel)
        self.assertNotIn("PUBLIC REPOS",panel)
        self.assertIn(">33<",panel)
        self.assertIn(">12<",panel)
        self.assertIn("1 image",panel)
        self.assertIn("3 projects",panel)

    def test_portfolio_mobile_scope_labels_and_wrapped_status_fit(self):
        self.summary={"portfolio_scope":"public_owned_plus_configured","repository_count":33,
                      "stars":1292,"forks":87,"docker_pulls":123456,"unique_contributors":11,
                      "coverage":{"docker_pulls":{"expected":3,"covered":2,"complete":False,"stale":1},
                                  "unique_contributors":{"expected":7,"covered":6,"complete":False,"stale":2}}}
        self.test_text_has_sufficient_horizontal_bounds()
        self.test_text_blocks_do_not_overlap()
        for theme in ("dark","light"):
            panel=self.outputs()[f"assets/{theme}/overview-mobile.svg"]
            self.assertIn("2/3 images",panel)
            self.assertIn("6/7 projects",panel)
            self.assertIn("partial · cached",panel)


if __name__ == "__main__":
    unittest.main()
