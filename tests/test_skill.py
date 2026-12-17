"""Сам скіл: опис, посилання, приватність."""
import re, unittest

from helpers import ROOT

SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")


class Skill(unittest.TestCase):
    def test_frontmatter(self):
        m = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", SKILL)
        self.assertTrue(m)
        self.assertEqual(m[1], "ukrainian-family-research")
        self.assertLessEqual(len(m[2]), 1024)
        self.assertNotRegex(m[2], "[<>]")

    def test_links_resolve(self):
        for f in [ROOT / "SKILL.md", *sorted((ROOT / "references").glob("*.md"))]:
            for link in re.findall(r"\]\(([^)#]+?\.md)(?:#[^)]*)?\)", f.read_text(encoding="utf-8")):
                if "://" not in link:
                    self.assertTrue((f.parent / link).exists(), f"{f.name}: {link}")

    def test_every_reference_is_reachable(self):
        text = SKILL + "".join(p.read_text(encoding="utf-8") for p in (ROOT / "references").glob("*.md"))
        for p in (ROOT / "references").glob("*.md"):
            self.assertIn(p.name, text, p.name)

    def test_scripts_mentioned_exist(self):
        for s in set(re.findall(r"scripts/(\w+\.py)", SKILL)):
            self.assertTrue((ROOT / "scripts" / s).exists(), s)

    def test_version(self):
        self.assertRegex((ROOT / "VERSION").read_text().strip(), r"^\d+\.\d+(\.\d+)?$")

    def test_no_personal_case_data(self):
        shipped = [ROOT / "SKILL.md", *(ROOT / "references").glob("*"), *(ROOT / "assets").glob("*"), *(ROOT / "scripts").glob("*.py")]
        for p in shipped:
            t = p.read_text(encoding="utf-8", errors="ignore")
            for word in ("Shiryaev", "Ширяев", "Ширяєв", "/Users/vova"):
                self.assertNotIn(word, t, f"{p.name}: {word}")

    def test_scripts_stdlib_only(self):
        allowed_optional = {"PIL"}
        for p in (ROOT / "scripts").glob("*.py"):
            for mod in re.findall(r"^\s*(?:import|from) (\w+)", p.read_text(encoding="utf-8"), re.M):
                self.assertNotIn(mod, {"requests", "numpy", "pandas", "lxml", "bs4"} - allowed_optional, p.name)


if __name__ == "__main__":
    unittest.main()
