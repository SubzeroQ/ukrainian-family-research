#!/usr/bin/env python3
"""Пошук імен у розпізнаному тексті рукописних книг і варіанти написання прізвища.

  htr.py find     --in D --term "Бутенко|Бутенков" [--term "Яків|Иаков"] [--near 4] [--top 20]
  htr.py variants "Бутенко" [--female]
  htr.py status   --in D

Текст сторінок береться з файлів у D (і підпапках), по одному на сторінку:
  • .txt — твоє власне чорнове прочитання сторінки або вивантаження будь-якого розпізнавача;
  • .xml — PAGE XML (Transkribus, eScriptorium) або ALTO;
  • .json — список рядків, {"lines": [...]}, {"text": "..."} чи {"pages": [{"page": "...", "lines": [...]}]}.
Поруч може лежати зображення з тією самою назвою (p0012.jpg і p0012.txt): тоді його буде показано.

Порівняння терпить помилки розпізнавання й старий правопис: ѣ, і, ї, є, ъ, латинські
двійники літер, схожі в скорописі літери (к/н, п/н, и/н, г/ч, ш/т, о/а), відмінкові закінчення
(Бутенка, Бутенкову, Якова), перенос слова на новий рядок.

Знайдене — лише сторінки, які треба переглянути очима. Це не доказ, а відсутність збігу не означає,
що запису немає: розпізнавання пропускає слова. Скрипт нічого не надсилає в мережу.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

TEXT = (".txt", ".xml", ".json")
IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")
DASHES = "-‐‑–—¬=⸗"

# Латинські літери, що в розпізнаному кириличному тексті стоять замість кириличних.
TWINS = str.maketrans("aeopcxykmthbiu", "аеорсхукмтнвии")
# Старий правопис і українсько-російські відповідники зводимо до одного вигляду.
FOLD = str.maketrans({"ѣ": "е", "є": "е", "э": "е", "ё": "е", "і": "и", "ї": "и", "ы": "и", "й": "и", "ѵ": "и",
                      "ѳ": "ф", "ґ": "г", "ъ": None, "ь": None, "'": None, "’": None, "ʼ": None})
# Пари літер, які плутають у скорописі й розпізнавачі: заміна коштує половину.
LOOKALIKE = {frozenset(p) for p in ("кн", "пн", "ин", "гч", "шт", "оа", "ес", "вб", "лд", "мш", "цщ", "хж")}
LATIN_FOLD = {"ł": "l", "ß": "ss", "æ": "ae", "ø": "o", "œ": "oe"}
CASE_TAIL = 3  # скільки літер закінчення дозволено після основи: Бутенк+ова, Яков+а


def cyr(word: str) -> str:
    """Кириличний вигляд для порівняння."""
    w = unicodedata.normalize("NFKC", word).lower()
    if re.search("[а-яіїєґѣѳѵ]", w):
        w = w.translate(TWINS)
    return re.sub("[^а-я]", "", w.translate(FOLD))


def lat(word: str) -> str:
    """Латинський вигляд: без діакритики, ł→l, ß→ss."""
    w = unicodedata.normalize("NFKC", word).lower()
    w = "".join(LATIN_FOLD.get(c, c) for c in w)
    w = "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c))
    return re.sub("[^a-z]", "", w)


def is_latin(text: str) -> bool:
    letters = [c for c in unicodedata.normalize("NFKC", text) if c.isalpha()]
    latin = sum(unicodedata.name(c, "").startswith("LATIN") for c in letters)
    return latin > len(letters) - latin


def cost(a: str, b: str) -> float:
    """Відстань редагування, де схожі літери коштують 0,5."""
    prev = [float(j) for j in range(len(b) + 1)]
    for i, x in enumerate(a, 1):
        cur = [float(i)]
        for j, y in enumerate(b, 1):
            sub = 0.0 if x == y else 0.5 if frozenset((x, y)) in LOOKALIKE else 1.0
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub))
        prev = cur
    return prev[-1]


def allowed(term: str) -> float:
    n = len(term)
    return 0 if n <= 3 else 1 if n <= 6 else 2


def stem(term: str) -> str:
    """Основа без голосного закінчення: бутенко → бутенк, марфа → марф."""
    return term[:-1] if len(term) > 4 and term[-1] in "аеиоуяю" + "aeiouy" else term


def match(term: str, word: str) -> float | None:
    """Наскільки слово схоже на термін (0 — точно); None — не схоже."""
    if not word or not term:
        return None
    if word == term:
        return 0.0
    best = cost(term, word)
    s = stem(term)
    if len(word) > len(s) and len(word) - len(s) <= CASE_TAIL:  # відмінкове закінчення
        best = min(best, cost(s, word[:len(s)]) + 0.25)
    if len(term) >= 5 and len(word) > len(term) and len(word) - len(term) <= CASE_TAIL:
        best = min(best, cost(term, word[:len(term)]) + 0.25)
    return best if best <= allowed(term) else None


class Term:
    def __init__(self, raw: str):
        self.raw = raw
        self.forms = []
        for f in (x.strip() for x in raw.split("|")):
            if f:
                self.forms.append((lat(f), True) if is_latin(f) else (cyr(f), False))
        self.forms = [(f, l) for f, l in self.forms if f]
        if not self.forms:
            raise ValueError(f"порожній термін: «{raw}»")


# ---- читання сторінок ----

def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def xml_lines(path: Path) -> list[str]:
    root = ET.parse(path).getroot()
    out = []
    for el in root.iter():
        name = local(el.tag)
        if name == "TextLine":
            words = [s.get("CONTENT", "") for s in el.iter() if local(s.tag) == "String"]  # ALTO
            if words:
                out.append(" ".join(words))
                continue
            for eq in el:  # PAGE: власний TextEquiv рядка, не слів
                if local(eq.tag) == "TextEquiv":
                    u = next((u.text for u in eq if local(u.tag) == "Unicode"), None)
                    if u:
                        out.extend(u.splitlines())
                    break
    return out


def json_pages(path: Path) -> list[tuple[str, list[str]]]:
    d = json.loads(path.read_text(encoding="utf-8"))
    as_lines = lambda v: v.splitlines() if isinstance(v, str) else [str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in v]
    if isinstance(d, dict) and isinstance(d.get("pages"), list):
        return [(str(p.get("page") or p.get("name") or i + 1), as_lines(p.get("lines") or p.get("text") or []))
                for i, p in enumerate(d["pages"]) if isinstance(p, dict)]
    if isinstance(d, dict):
        return [(path.stem, as_lines(d.get("lines") or d.get("text") or []))]
    if isinstance(d, list):
        return [(path.stem, as_lines(d))]
    return []


def pages(folder: Path):
    """(назва сторінки, файл, рядки) для кожної сторінки в папці."""
    for p in sorted(x for x in folder.rglob("*") if x.suffix.lower() in TEXT and x.is_file()):
        if p.name.startswith(".") or p.name in ("README.md",) or re.fullmatch(r"s\d+\.txt", p.name):
            continue  # s001.txt — порядок сторінок на аркуші зі scans.py, не текст
        try:
            if p.suffix.lower() == ".xml":
                yield p.stem, p, xml_lines(p)
            elif p.suffix.lower() == ".json":
                for name, lines in json_pages(p):
                    yield name, p, lines
            else:
                yield p.stem, p, p.read_text(encoding="utf-8", errors="replace").splitlines()
        except (ET.ParseError, json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"пропускаю {p}: {e}", file=sys.stderr)


def image_for(p: Path, name: str) -> Path | None:
    for base in (p.with_name(name), p.with_suffix("")):
        for ext in IMAGES:
            if base.with_suffix(ext).exists():
                return base.with_suffix(ext)
    return None


def words(lines: list[str]):
    """(номер рядка, слово як у тексті, кириличний вигляд, латинський) з урахуванням переносів."""
    out = []
    for i, line in enumerate(lines):
        toks = re.findall(r"[^\s,.;:!?()\[\]«»\"„“”/\\]+", line)
        for k, t in enumerate(toks):
            out.append((i, t.strip(DASHES), cyr(t), lat(t)))
        if toks and toks[-1][-1] in DASHES and i + 1 < len(lines):  # перенос: «Бу-» + «тенко»
            nxt = re.findall(r"[^\s,.;:!?()\[\]«»\"„“”/\\]+", lines[i + 1])
            if nxt:
                joined = toks[-1].rstrip(DASHES) + nxt[0]
                out.append((i, joined, cyr(joined), lat(joined)))
    return out


def find(folder: Path, terms: list[Term], near: int):
    results = []
    for name, path, lines in pages(folder):
        ws = words(lines)
        hits = []
        for t in terms:
            best = None
            for i, raw, c, l in ws:
                for form, latin in t.forms:
                    d = match(form, l if latin else c)
                    if d is not None and (best is None or d < best[0]):
                        best = (d, i, raw)
            hits.append(best)
        found = [h for h in hits if h]
        if not found:
            continue
        rows = [h[1] for h in found]
        close = len(found) > 1 and max(rows) - min(rows) <= near
        score = len(found) * 10 + (5 if close else 0) - sum(h[0] for h in found)
        results.append((score, name, path, lines, hits, close))
    results.sort(key=lambda r: (-r[0], str(r[2]), r[1]))
    return results


def cmd_find(a):
    folder = Path(a.inp).expanduser()
    if not folder.is_dir():
        sys.exit(f"Помилка: немає папки {folder}")
    try:
        terms = [Term(t) for t in a.term]
    except ValueError as e:
        sys.exit(f"Помилка: {e}")
    n_pages = sum(1 for _ in pages(folder))
    if not n_pages:
        sys.exit(f"У {folder} немає тексту сторінок (.txt, .xml, .json). Спершу прочитай або розпізнай сторінки.")
    res = find(folder, terms, a.near)
    if a.all:
        res = [r for r in res if all(r[4])] or res
    print(f"Сторінок з текстом: {n_pages}. Збігів: {len(res)}." + ("" if res else " Це не доводить, що запису немає."))
    for score, name, path, lines, hits, close in res[:a.top]:
        got = sum(1 for h in hits if h)
        img = image_for(path, name)
        print(f"\n== {name}  ({got}/{len(hits)} імен{', поруч' if close else ''})  {path}" + (f"\n   зображення: {img}" if img else ""))
        for t, h in zip(terms, hits):
            if h:
                d, i, raw = h
                sure = "точно" if d == 0 else "схоже" if d <= 1 else "далеко"
                print(f"   {t.raw}: «{raw}» ({sure}), рядок {i + 1}: {lines[i].strip()[:160]}")
            else:
                print(f"   {t.raw}: —")
    if res:
        print("\nКожну сторінку перевір очима на зображенні. Збіг у розпізнаному тексті не доказ.")
    return 0


# ---- варіанти написання ----

UK_LAT = {"а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie", "ж": "zh", "з": "z", "и": "y", "і": "i", "ї": "i",
          "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh",
          "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "iu", "я": "ia", "'": "", "ы": "y", "э": "e", "ё": "e", "ъ": ""}
PL = {"а": "a", "б": "b", "в": "w", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "je", "ж": "ż", "з": "z", "и": "y", "і": "i", "ї": "ji",
      "й": "j", "к": "k", "л": "ł", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "ch",
      "ц": "c", "ч": "cz", "ш": "sz", "щ": "szcz", "ь": "", "ю": "ju", "я": "ja", "'": "", "ы": "y", "э": "e", "ё": "jo", "ъ": ""}
DE = {"а": "a", "б": "b", "в": "w", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "je", "ж": "sh", "з": "s", "и": "y", "і": "i", "ї": "ji",
      "й": "j", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "ch",
      "ц": "z", "ч": "tsch", "ш": "sch", "щ": "schtsch", "ь": "", "ю": "ju", "я": "ja", "'": "", "ы": "y", "э": "e", "ё": "jo", "ъ": ""}
RU_LAT = dict(UK_LAT, г="g", и="i", й="y", х="kh", ю="yu", я="ya", є="ye", ы="y")


def translit(word: str, table: dict) -> str:
    out = "".join(table.get(c, c) for c in word.lower())
    return out[:1].upper() + out[1:]


def ru_form(w: str) -> set:
    """Як українське прізвище могли записати російською: і→и (або е, о), ї→и, є→е, ґ→г, без апострофа."""
    base = w.replace("ї", "и").replace("є", "е").replace("ґ", "г").replace("'", "").replace("’", "")
    out = {base.replace("і", "и")}
    if "і" in w:
        out |= {base[:1] + base[1:].replace("і", v) for v in "ео"}  # перша літера лишається: Іваненко ≠ Ованенко
    return out


def uk_form(w: str) -> set:
    """Як російський запис виглядав би українською: ы→и, э→е, ё→о."""
    return {w.replace("ы", "и").replace("э", "е").replace("ё", "о")} if re.search("[ыэёъ]", w) else set()


# закінчення: (як є, чоловічі й відмінкові записи, жіночі)
ENDINGS = [("ський", ["ский", "скій", "скаго", "ского"], ["ська", "ская", "ської"]), ("цький", ["цкий", "цкій", "цкаго"], ["цька", "цкая"]),
           ("ский", ["ський", "скаго"], ["ская", "ська"]), ("енко", ["енков", "енка", "енку"], ["енкова"]),
           ("ук", ["юк", "ука"], []), ("юк", ["ук", "юка"], []), ("ьов", ["ев", "ёв"], ["ьова", "ева"]), ("ьова", ["ева", "ёва"], []),
           ("ов", ["ова", "ів"], ["ова"]), ("ев", ["ева", "єв"], ["ева"]), ("ів", ["ов", "ова"], ["ова", "іва"]),
           ("ин", ["ина", "ін"], ["ина"]), ("ич", ["ича", "евич", "ович"], [])]


def endings(w: str, female: bool) -> set:
    out = {w}
    for end, male, fem in ENDINGS:
        if w.endswith(end):
            base = w[:-len(end)]
            out |= {base + x for x in male + (fem if female else [])}
            break
    return out


def old_spelling(w: str) -> set:
    """Дореформений запис: і перед голосним, ъ у кінці після приголосного."""
    out = set()
    v = re.sub("и(?=[аеиоуюяэ])", "і", w)
    if v != w:
        out.add(v)
    if w[-1:] and w[-1] in "бвгджзклмнпрстфхцчшщ":
        out.add(w + "ъ")
    return out


def variants(name: str, female: bool = False) -> dict:
    w = name.strip().lower()
    cyrillic = set()
    for x in {w} | ru_form(w) | uk_form(w):
        for y in endings(x, female):
            cyrillic.add(y)
            cyrillic |= old_spelling(y)
    cyrillic.discard("")
    ru = sorted(ru_form(w))[0] if re.search("[іїєґ']", w) else w
    slav = re.sub("(с|ц)ь?к(ий|ій|ый)$", r"\1ki", w)  # польське й німецьке -ski
    latin = {translit(w, UK_LAT), translit(ru, RU_LAT), translit(slav, PL), translit(slav, DE)}
    cap = lambda s: s[:1].upper() + s[1:]
    return {"кирилиця": sorted({cap(x) for x in cyrillic}, key=lambda s: (s.lower() != w, len(s), s)),
            "латиниця": sorted(latin, key=lambda s: (len(s), s))}


def cmd_variants(a):
    v = variants(a.name, a.female)
    print("Кирилиця: " + ", ".join(v["кирилиця"]))
    print("Латиниця: " + ", ".join(v["латиниця"]))
    print("Для пошуку: --term \"" + "|".join(v["кирилиця"][:8] + v["латиниця"][:3]) + "\"")
    print("Це лише ймовірні записи. Писар міг написати й інакше: дивись сусідні літери покажчика.")
    return 0


def cmd_status(a):
    folder = Path(a.inp).expanduser()
    if not folder.is_dir():
        sys.exit(f"Помилка: немає папки {folder}")
    imgs = {p.with_suffix("") for p in folder.rglob("*") if p.suffix.lower() in IMAGES and "sh" not in p.parent.name}
    texts = {p.with_suffix("") for p in folder.rglob("*") if p.suffix.lower() in TEXT and not re.fullmatch(r"s\d+", p.stem)}
    todo = sorted(imgs - texts)
    print(f"Зображень: {len(imgs)}, з текстом: {len(imgs & texts)}, без тексту: {len(todo)}")
    for p in todo[:a.top]:
        print("   ", p.relative_to(folder))
    if len(todo) > a.top:
        print(f"    … ще {len(todo) - a.top}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="знайти сторінки з іменами")
    f.add_argument("--in", dest="inp", required=True)
    f.add_argument("--term", action="append", required=True, help="ім'я; варіанти через |")
    f.add_argument("--near", type=int, default=4, help="скільки рядків між іменами вважати одним записом")
    f.add_argument("--top", type=int, default=20)
    f.add_argument("--any", dest="all", action="store_false", help="показувати й сторінки, де знайшлася лише частина імен")
    v = sub.add_parser("variants", help="ймовірні написання прізвища")
    v.add_argument("name")
    v.add_argument("--female", action="store_true", help="додати жіночі форми")
    s = sub.add_parser("status", help="які сторінки ще без тексту")
    s.add_argument("--in", dest="inp", required=True)
    s.add_argument("--top", type=int, default=30)
    a = ap.parse_args()
    return {"find": cmd_find, "variants": cmd_variants, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
