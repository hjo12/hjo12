from io import BytesIO
from pathlib import Path
import re
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from scripts import collect, render

SAMPLE = {"repos": 2, "counts": {"Swift": 1, "TypeScript": 1_609_562}}
TEMPLATE = "before\n" + render.START + "\n" + render.END + "\nafter"


class Profile(unittest.TestCase):
    def test_snapshot(self):
        text = Path("README.md").read_text()
        rows = re.findall(r"^\| ([^|]+?) \| ([\d,]+) \| [^|]+% \|", text, re.M)
        counts = {name: int(n.replace(",", "")) for name, n in rows}
        repos = int(re.search(r"(\d+) Repos with code", text)[1])
        for path, expected in render.render({"repos": repos, "counts": counts}, text).items():
            self.assertEqual(Path(path).read_text(), expected, path)
        self.assertEqual(text.count("<details>"), 2)
        for path in set(re.findall(r'(assets/[\w.-]+\.svg)', text)):
            ET.parse(path)
        self.assertIn("Additional technologies · 19 tools and integrations", text)
        for name, n in [("technologies", 42), ("additional", 19)]:
            expected_labels = None
            for variant in render.VARIANTS:
                svg = ET.parse(f"assets/{name}-{variant}.svg")
                self.assertEqual(len(svg.findall("./{*}g")), n)
                labels = [t.text for t in svg.findall("./{*}text[@text-anchor='middle']")]
                self.assertEqual(len(set(labels)), n)
                if expected_labels is None:
                    expected_labels = labels
                else:
                    self.assertEqual(labels, expected_labels)
                size = "34" if variant == "mobile" else "30"
                self.assertEqual([i.get("width") for i in svg.findall("./{*}g/{*}svg")], [size] * n)

    def test_github_fixed_theme_keeps_phone_art_narrow(self):
        # GitHub can replace a color-scheme query with an unconditional match.
        for sources in re.findall(r"<picture>(.*?)</picture>", Path("README.md").read_text(), re.S):
            mobile, dark = re.findall(r'<source media="([^"]+)" srcset="([^"]+)">', sources)
            self.assertEqual(mobile[0], "(max-width: 560px)")
            self.assertTrue(mobile[1].endswith("-mobile.svg"))
            self.assertEqual(dark[0], "(prefers-color-scheme: dark)")
            self.assertEqual(ET.parse(dark[1]).getroot().get("viewBox").split()[2], "880")
            self.assertIn('width="880"', sources)

    def test_small_shares_and_rounding(self):
        text = render.render(SAMPLE, TEMPLATE)["README.md"]
        for phrase in ("1.6M", "1,609,563", "&lt;0.01%", "before", "after"):
            self.assertIn(phrase, text)
        self.assertNotIn("more", text)
        self.assertEqual(render.compact(30000), "30,000")

    def test_new_languages(self):
        counts = {"Rust": 600, "F#": 150, "Objective-C": 110, "Scala": 100,
                  "Dart": 30, "Vuejs Component": 10}
        files = render.render({"repos": 3, "counts": counts}, TEMPLATE)
        text = files["README.md"]
        self.assertIn("View all 6 languages and formats", text)
        self.assertIn("| Rust | 600 | 60.00% |", text)
        self.assertIn("| Vuejs Component | 10 | 1.00% |", text)
        self.assertIn("2 more 4.0%", text)
        for variant in render.VARIANTS:
            root = ET.fromstring(files[f"assets/overview-{variant}.svg"])
            self.assertEqual(len({c.get("fill") for c in root.findall("./{*}circle")}), 5)
            self.assertIn("Rust", "".join(root.itertext()))
        for owner in ("hjo12", "gaia-framework", "kanban-tasker"):
            self.assertIn(f"](https://github.com/{owner})", text)

    def test_reject_unsafe_updates(self):
        for bad in (TEMPLATE * 2, render.END + render.START, "", render.START):
            with self.assertRaises(ValueError):
                render.render(SAMPLE, bad)
        for counts in ({}, {"Swift": -1}, {"C": True}, {"bad|row": 1}, {"<img>": 1}, {"Rust\n": 1}, {"": 1}):
            with self.assertRaises(ValueError):
                render.render(dict(SAMPLE, counts=counts), TEMPLATE)
        with self.assertRaises(ValueError):
            render.render(dict(SAMPLE, counts={"Swift": 50}), Path("README.md").read_text())

    def test_inventory(self):
        base = dict(id=1, full_name="hjo12/test", visibility="public", private=False,
                    fork=False, archived=True, disabled=False, default_branch="main")
        second = [dict(base, id=2, fork=True), dict(base, id=3, private=True),
                  dict(base, id=4, full_name="hjo12/hjo12"), dict(base, id=5)]
        gaia = dict(base, id=6, full_name="gaia-framework/example")
        kanban = dict(base, id=7, full_name="kanban-tasker/kanban-tasker-uwp")
        private = dict(kanban, id=8, full_name="kanban-tasker/private", private=True, visibility="private")
        sha = {"sha": "a"*40}
        replies = [[base]*100, sha, second, sha, [gaia], sha, [kanban, private], sha]
        with patch.object(collect, "api", side_effect=replies) as api:
            self.assertEqual([r[0] for r in collect.discover()], ["1", "5", "6", "7"])
            api.assert_any_call("orgs/kanban-tasker/repos?type=public&per_page=100&page=1")
            self.assertFalse(any("/private/commits/" in call.args[0] for call in api.call_args_list))

    def test_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = BytesIO()
            with tarfile.open(fileobj=data, mode="w:gz", pax_headers={"comment": "abc"}) as t:
                for name in ("repo/tool.ts", "repo/Vendor/skip.h", "../escape"):
                    t.addfile(tarfile.TarInfo(name))
            with self.assertRaises(ValueError):
                collect.unpack(data.getvalue(), "abc", tmp)
            self.assertTrue(Path(tmp, "repo/tool.ts").is_file())
            self.assertFalse(Path(tmp, "repo/Vendor/skip.h").exists())

    def test_failed_download(self):
        with patch.object(collect, "build_opener") as opener, patch.object(collect.time, "sleep"):
            opener.return_value.open.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                collect.fetch("https://example.org/test")
            self.assertEqual(opener.return_value.open.call_count, 4)
