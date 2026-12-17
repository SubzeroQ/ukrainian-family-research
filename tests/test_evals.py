"""Вигадані справи для перевірки поведінки цілі й мають шкали."""
import unittest

from helpers import ROOT, run

B = ROOT / "evals" / "behavior"


class Fixtures(unittest.TestCase):
    def test_every_case_complete(self):
        cases = [p for p in B.iterdir() if p.is_dir()]
        self.assertGreaterEqual(len(cases), 4)
        for c in cases:
            self.assertTrue((c / "request.md").read_text(encoding="utf-8").strip(), c.name)
            self.assertTrue((c / "case").is_dir(), c.name)
            rubric = (B / f"{c.name}-rubric.md").read_text(encoding="utf-8")
            self.assertRegex(rubric, r"\n1\. ", c.name)
            self.assertFalse(list(c.rglob("*rubric*")), f"{c.name}: шкала не має лежати в папці агента")

    def test_handwritten_fixture_is_findable(self):
        d = B / "handwritten" / "case" / "skany"
        out = run("htr.py", "find", "--in", d, "--term", "Бутенко", "--term", "Яків|Иаков", "--term", "Марфа|Марѳа").stdout
        self.assertLess(out.index("p0007"), out.index("p0009") if "p0009" in out else len(out))
        self.assertIn("без тексту: 2", run("htr.py", "status", "--in", d).stdout)


if __name__ == "__main__":
    unittest.main()
