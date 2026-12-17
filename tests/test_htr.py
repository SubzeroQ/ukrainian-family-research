import subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import htr  # noqa: E402


class Match(unittest.TestCase):
    def test_old_spelling_and_cases(self):
        for term, word in (("бутенко", "Бутенка"), ("бутенко", "Бутенковъ"), ("иаков", "Іаковъ"), ("марфа", "Марѳы"), ("бутенко", "Бутеико")):
            self.assertIsNotNone(htr.match(htr.cyr(term), htr.cyr(word)), word)

    def test_latin_twins(self):
        self.assertEqual(htr.cyr("Бутенкa"), htr.cyr("Бутенка"))

    def test_unrelated(self):
        self.assertIsNone(htr.match(htr.cyr("бутенко"), htr.cyr("Коваленко")))

    def test_variants(self):
        v = htr.variants("Вишневський", female=True)
        self.assertIn("Вишневский", v["кирилиця"])
        self.assertIn("Вишневська", v["кирилиця"])
        self.assertNotIn("Ованенко", htr.variants("Іваненко")["кирилиця"])


class Find(unittest.TestCase):
    def test_hyphen_and_xml(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p1.txt").write_text("родился Іаковъ\nсынъ Петра Бу-\nтенка\n", encoding="utf-8")
            (d / "p2.txt").write_text("Іоаннъ Коваленко\n", encoding="utf-8")
            (d / "p3.xml").write_text('<PcGts xmlns="x"><Page><TextLine><TextEquiv><Unicode>Яковъ Бутенковъ</Unicode></TextEquiv></TextLine></Page></PcGts>', encoding="utf-8")
            res = htr.find(d, [htr.Term("Бутенко"), htr.Term("Яків|Иаков")], 4)
            self.assertEqual({r[1] for r in res}, {"p1", "p3"})

    def test_cli_empty_folder(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(ROOT / "scripts/htr.py"), "find", "--in", d, "--term", "Бутенко"], capture_output=True, text=True, encoding="utf-8")
            self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
