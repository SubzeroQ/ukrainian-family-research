import csv, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from helpers import ROOT, new_case, run


def rows(case, t):
    with open(Path(case) / f"{t}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.case = new_case(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, t, *vals, ok=True):
        return run("case.py", "add", "--dir", self.case, "--to", t, *vals, ok=ok)

    def test_init_makes_tables_and_refuses_second(self):
        for t in ("lyudy", "dokazy", "fakty", "zvyazky", "poshuk"):
            self.assertTrue((self.case / f"{t}.csv").exists())
        self.assertTrue((self.case / "stan.md").exists())
        r = run("case.py", "init", "--dir", self.case, "--question", "x", ok=False)
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_case_inside_skill(self):
        r = run("case.py", "init", "--dir", ROOT / "tmp-case", "--question", "x", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((ROOT / "tmp-case").exists())

    def test_numbers_and_choices(self):
        self.assertEqual(self.add("lyudy", "хто=Петро Вигаданий", "живе=ні").stdout.strip(), "Л-1")
        self.assertEqual(self.add("lyudy", "хто=Ганна").stdout.strip(), "Л-2")
        bad = self.add("fakty", "про кого=Л-1", "певність=точно", ok=False)
        self.assertNotEqual(bad.returncode, 0)
        bad = self.add("lyudy", "колір=синій", ok=False)
        self.assertNotEqual(bad.returncode, 0)

    def test_parallel_adds_get_unique_numbers(self):
        with ThreadPoolExecutor(8) as ex:
            out = list(ex.map(lambda i: self.add("poshuk", f"кого=Л-{i}", "результат=не знайдено").stdout.strip(), range(12)))
        self.assertEqual(len(set(out)), 12)
        self.assertEqual(len(rows(self.case, "poshuk")), 12)

    def test_set_and_add_mode(self):
        self.add("lyudy", "хто=Петро")
        run("case.py", "set", "--dir", self.case, "Л-1", "нотатки=перше")
        run("case.py", "set", "--dir", self.case, "Л-1", "нотатки=друге", "--add")
        self.assertEqual(rows(self.case, "lyudy")[0]["нотатки"], "перше; друге")

    def test_save_copies_once(self):
        src = Path(self.tmp.name) / "akt.jpg"
        src.write_bytes(b"scan")
        a = run("case.py", "save", "--dir", self.case, "--file", src, "--what", "акт", "--from", "ЗАГС 1926").stdout
        b = run("case.py", "save", "--dir", self.case, "--file", src, "--what", "акт").stdout
        self.assertIn("Д-1", a)
        self.assertIn("уже збережено", b)
        self.assertEqual(len(rows(self.case, "dokazy")), 1)
        self.assertTrue((self.case / "sources" / "akt.jpg").exists())

    def test_check_catches_weak_proof_and_loops(self):
        self.add("lyudy", "хто=Петро", "народження=1900")
        self.add("lyudy", "хто=Іван", "народження=1925")
        self.add("dokazy", "що це=розповідь мами", "вид=спогад", "звідки знає=мама")
        self.add("zvyazky", "хто=Л-1", "ким є=батько", "кому=Л-2", "докази=Д-1", "певність=доведено")
        self.add("zvyazky", "хто=Л-2", "ким є=батько", "кому=Л-1", "певність=здогад")
        r = run("case.py", "check", "--dir", self.case, ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("одного джерела", r.stdout)
        self.assertIn("предком самої себе", r.stdout)

    def test_check_clean_case_passes(self):
        self.add("lyudy", "хто=Петро", "народження=1900")
        r = run("case.py", "check", "--dir", self.case)
        self.assertIn("Помилок: 0", r.stdout)

    def test_check_detects_changed_file(self):
        src = Path(self.tmp.name) / "akt.jpg"
        src.write_bytes(b"scan")
        run("case.py", "save", "--dir", self.case, "--file", src, "--what", "акт", "--from", "ЗАГС")
        (self.case / "sources" / "akt.jpg").write_bytes(b"changed")
        self.assertIn("змінено", run("case.py", "check", "--dir", self.case, ok=False).stdout)

    def test_convert_old_case(self):
        old = Path(self.tmp.name) / "old"
        old.mkdir()
        (old / "person-register.csv").write_text("person_id,preferred_label,living_status\nP-1,Petro,deceased\nP-2,Ivan,deceased\n", encoding="utf-8")
        (old / "relationship-register.csv").write_text(
            "relationship_id,person_a_id,relationship_type,person_b_id,status\nR-1,P-1,father,P-2,single-source\n", encoding="utf-8")
        new = Path(self.tmp.name) / "new"
        run("case.py", "convert", "--from", old, "--dir", new)
        z = rows(new, "zvyazky")[0]
        self.assertEqual((z["номер"], z["хто"], z["ким є"], z["певність"]), ("З-1", "Л-1", "батько", "одне джерело"))


if __name__ == "__main__":
    unittest.main()


class ListCases(unittest.TestCase):
    def test_list_finds_cases_with_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rodyna"
            run("case.py", "init", "--dir", root / "mosiny", "--question", "Хто батьки Костянтина?")
            out = run("case.py", "list", "--root", root).stdout
            self.assertIn("mosiny", out)
            self.assertIn("Хто батьки Костянтина?", out)

    def test_list_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("справ немає", run("case.py", "list", "--root", Path(tmp) / "nema").stdout)

    def test_init_prints_full_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = run("case.py", "init", "--dir", Path(tmp) / "a", "--question", "x").stdout
            self.assertIn(str((Path(tmp) / "a").resolve()), out)


class Moments(unittest.TestCase):
    def test_moments_from_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = new_case(tmp)
            add = lambda *v: run("case.py", "add", "--dir", c, "--to", *v)
            add("lyudy", "хто=Іван Степанович Вигаданий", "стать=ч", "народження=12.05.1878", "живе=ні")
            add("lyudy", "хто=Марія Онисимівна Вигадана", "стать=ж", "народження=03.01.1880", "живе=ні")
            add("lyudy", "хто=Петро Іванович Вигаданий", "стать=ч", "живе=ні")
            add("lyudy", "хто=Іван Петрович Вигаданий", "стать=ч", "живе=ні")
            add("lyudy", "хто=Тезка Петро", "нотатки=не наш: інший батько")
            add("fakty", "про кого=Л-1; Л-2", "подія=шлюб", "коли=02.02.1899", "певність=одне джерело")
            add("fakty", "про кого=Л-3", "подія=народження", "коли=12.06.1899", "певність=одне джерело")
            add("zvyazky", "хто=Л-1", "ким є=чоловік", "кому=Л-2", "певність=одне джерело")
            add("zvyazky", "хто=Л-1", "ким є=батько", "кому=Л-3", "певність=одне джерело")
            add("zvyazky", "хто=Л-2", "ким є=мати", "кому=Л-3", "певність=одне джерело")
            add("zvyazky", "хто=Л-3", "ким є=батько", "кому=Л-4", "певність=одне джерело")
            out = run("case.py", "moments", "--dir", c).stdout
            self.assertIn("вийшла заміж у 19 р.", out)
            self.assertIn("за 4 міс. після весілля", out)
            self.assertIn("делікатно", out)
            self.assertIn("Ім'я Іван пройшло через покоління", out)
            self.assertNotIn("Тезка", out)

    def test_no_moments_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("Поки моментів немає", run("case.py", "moments", "--dir", new_case(tmp)).stdout)
