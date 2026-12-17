import json, tempfile, unittest
from pathlib import Path

from helpers import ROOT, new_case, run


class Gedcom(unittest.TestCase):
    def test_hides_living_and_hypotheses(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = new_case(tmp)
            add = lambda *v: run("case.py", "add", "--dir", c, "--to", *v)
            add("lyudy", "хто=Вигаданий Петро Іванович", "живе=ні", "народження=1900")
            add("lyudy", "хто=Вигадана Оксана Петрівна", "живе=так")
            add("lyudy", "хто=Вигаданий Панас", "живе=ні")
            add("dokazy", "що це=акт", "звідки знає=ЗАГС")
            add("zvyazky", "хто=Л-1", "ким є=батько", "кому=Л-2", "докази=Д-1", "певність=одне джерело")
            add("zvyazky", "хто=Л-3", "ким є=батько", "кому=Л-1", "певність=здогад")
            out = Path(tmp) / "r.ged"
            run("gedcom.py", "--dir", c, "--out", out)
            g = out.read_text(encoding="utf-8-sig")
            self.assertIn("Жива людина", g)
            self.assertNotIn("Оксана", g)
            self.assertNotIn("Панас", g)
            self.assertIn("/Вигаданий/", g)
            self.assertIn("1 DATE 1900".replace("1 ", "2 "), g)
            self.assertTrue(g.rstrip().endswith("0 TRLR"))
            self.assertNotEqual(run("gedcom.py", "--dir", c, "--out", out, ok=False).returncode, 0)  # не затирає


class Page(unittest.TestCase):
    def test_example_page_is_offline_and_flags_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = new_case(tmp)
            r = run("page.py", "--dir", c)
            html = (c / "web-report" / "index.html").read_text(encoding="utf-8")
            self.assertIn("<svg", html)
            self.assertIn("вигаданий приклад", r.stdout)
            self.assertNotRegex(html, r'(src|href)="https?://')

    def test_detail_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = new_case(tmp)
            (c / "web-report" / "report.md").write_text("# Розділ\n\nТекст.\n\n> Деталь: підпис **прадіда**, 1926\n> рік.\n\nДалі.\n", encoding="utf-8")
            run("page.py", "--dir", c)
            html = (c / "web-report" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<p class="detail"><b class="dl">Деталь</b>підпис <b>прадіда</b>, 1926 рік.</p>', html)
            self.assertIn("<p>Далі.</p>", html)

    def test_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = new_case(tmp)
            (c / "web-report" / "tree.json").write_text("{", encoding="utf-8")
            self.assertNotEqual(run("page.py", "--dir", c, ok=False).returncode, 0)

    def test_examples_parse(self):
        for f in ("tree.example.json", "map.example.json"):
            self.assertTrue(json.loads((ROOT / "assets" / f).read_text(encoding="utf-8")))


class Update(unittest.TestCase):
    def test_version_compare(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import update
        self.assertGreater(update.key("v1.10"), update.key("1.9"))
        self.assertEqual(update.key("1.3"), update.key("v1.3"))
        self.assertEqual(run("update.py", "--version").stdout.strip(), (ROOT / "VERSION").read_text().strip())


if __name__ == "__main__":
    unittest.main()


class Scans(unittest.TestCase):
    def test_sheet_without_tools_explains_choice(self):
        import importlib.util, os, subprocess, sys
        if importlib.util.find_spec("PIL"):
            self.skipTest("Pillow встановлено")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "book"
            src.mkdir()
            (src / "p0001.jpg").write_bytes(b"x")
            env = dict(os.environ, PATH=tmp)  # без ffmpeg
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "scans.py"), "sheet", "--in", str(src), "--out", str(Path(tmp) / "sh")],
                               capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("pip install --user pillow", r.stderr)
            self.assertIn("scans.py pdf", r.stderr)

    def test_help_lists_pdf(self):
        self.assertIn("pdf", run("scans.py", "--help").stdout)
