#!/usr/bin/env python3
"""Дерево у форматі GEDCOM 5.5.1 для Gramps, MyHeritage, Ancestry тощо.

  gedcom.py --dir D --out rodyna.ged [--with-hypotheses] [--names-of-living]
За замовчуванням: лише доведені зв'язки й ті, що мають одне джерело; живі (і невідомо чи живі) записані як «Жива людина».
Читає zvyazky.csv: батько, мати, син, дочка, чоловік, дружина. Файл створюється на диску, нікуди не надсилається.
"""
import argparse, re, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from case import ROLES, die, family, table  # noqa: E402

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def lines(level, tag, text):
    """Довгий текст ділимо: рядок GEDCOM має межу довжини."""
    out = []
    for i, para in enumerate(str(text).splitlines() or [""]):
        parts = [para[j:j + 180] for j in range(0, len(para), 180)] or [""]
        for k, p in enumerate(parts):
            p = p.replace("@", "@@")
            if i == 0 and k == 0:
                out.append(f"{level} {tag} {p}".rstrip())
            else:
                out.append(f"{level + 1} {'CONC' if k else 'CONT'} {p}")
    return out


MALE = re.compile(r"(ович|евич|йович|ьович|ич)$", re.I)
FEMALE = re.compile(r"(івна|ївна|овна|евна|инична|ична)$", re.I)
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def clean(r):
    return re.sub(r"\s*\(.*?\)", "", r["хто"]).replace("/", "-").strip()


def sex(r):
    """Записана стать, інакше за по батькові, інакше невідома."""
    if r["стать"]:
        return {"ч": "M", "ж": "F"}.get(r["стать"], "U")
    ws = clean(r).split()
    if any(FEMALE.search(w) for w in ws[1:]):
        return "F"
    return "M" if any(MALE.search(w) for w in (ws[1:2] if len(ws) < 3 else ws[1:3])) and len(ws) > 1 else "U"


def name(r):
    """Прізвище виділяємо, лише коли по батькові показує порядок слів."""
    ws = clean(r).split()
    if len(ws) == 3:
        if MALE.search(ws[2]) or FEMALE.search(ws[2]):
            return f"{ws[1]} {ws[2]} /{ws[0]}/"
        if MALE.search(ws[1]) or FEMALE.search(ws[1]):
            return f"{ws[0]} {ws[1]} /{ws[2]}/"
    return " ".join(ws)


def date(v):
    m = re.fullmatch(r"(\d\d?)\.(\d\d?)\.(\d{4})", v)
    if m and 1 <= int(m[2]) <= 12:
        return f"{int(m[1])} {MONTHS[int(m[2]) - 1]} {m[3]}"
    m = re.fullmatch(r"(бл\.?\s*|~)?(1[5-9]\d\d|20\d\d)", v)
    return f"{'ABT ' if m[1] else ''}{m[2]}" if m else None


def gid(p):
    return "I" + p.split("-")[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--with-hypotheses", action="store_true")
    ap.add_argument("--names-of-living", action="store_true")
    a = ap.parse_args()
    case = Path(a.dir).expanduser()
    people = {r["номер"]: r for r in table(case, "lyudy")}
    ok = {"одне джерело", "доведено"} | ({"здогад"} if a.with_hypotheses else set())
    rows = table(case, "zvyazky")
    for r in rows:  # «батько», «дружина» теж кажуть про стать
        who = people.get(r["хто"].strip())
        if who and not who["стать"]:
            who["стать"] = ROLES.get(r["ким є"], ("", ""))[1]
    par, pairs = family(rows)
    parents, couples, stat, taken = defaultdict(set), set(), {}, 0
    for (x, y, r), isp in [(t, True) for t in par] + [(t, False) for t in pairs]:
        if r["певність"] not in ok:
            continue
        taken += 1
        if x not in people or y not in people:
            die(f"{r['номер']}: немає такої людини в lyudy.csv")
        if isp:
            parents[y].add(x)
        else:
            couples.add(frozenset((x, y)))
        stat[(x, y)] = stat[(y, x)] = f"{r['номер']}: {r['певність']}"
    skipped = len(rows) - taken
    fam = defaultdict(list)
    for c in couples:
        fam[c]
    for ch, ps in parents.items():
        if len(ps) > 2:
            die(f"{ch}: більше двох батьків ({', '.join(sorted(ps))}). Розберіться, хто з них названий, а хто прийомний")
        fam[frozenset(ps)].append(ch)
    used = sorted({p for f, cs in fam.items() for p in [*f, *cs]})
    if not used:
        die("у zvyazky.csv немає жодного зв'язку з потрібною певністю")
    ids = {f: f"F{i}" for i, f in enumerate(sorted(fam, key=sorted), 1)}
    o = ["0 HEAD", "1 SOUR ukrainian-family-research", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8", "1 SUBM @U1@", "0 @U1@ SUBM", "1 NAME family researcher"]
    hidden = 0
    for p in used:
        r = people[p]
        dead = r["живе"] == "ні"
        o.append(f"0 @{gid(p)}@ INDI")
        if not dead and not a.names_of_living:
            o.append("1 NAME Жива людина //")
            hidden += 1
        else:
            o += lines(1, "NAME", name(r)) + [f"1 SEX {sex(r)}"]
        if dead:
            for ev, col in (("BIRT", "народження"), ("DEAT", "смерть")):
                v = (r.get(col) or "").strip()
                if v:
                    o.append(f"1 {ev}")
                    d = date(v)
                    o += [f"2 DATE {d}"] if d else lines(2, "NOTE", v)
                elif ev == "DEAT":
                    o.append("1 DEAT Y")
            if r["місця"]:
                o += lines(1, "NOTE", "Місця: " + r["місця"])
        for f, cs in fam.items():
            if p in cs:
                o.append(f"1 FAMC @{ids[f]}@")
            if p in f:
                o.append(f"1 FAMS @{ids[f]}@")
    for f, cs in fam.items():
        o.append(f"0 @{ids[f]}@ FAM")
        # стать відома не завжди: хто точно жінка, той WIFE, решта за порядком
        pair = sorted(f, key=lambda p: ("MUF".index(sex(people[p])), p))
        for tag, p in zip(("WIFE",) if len(pair) == 1 and sex(people[pair[0]]) == "F" else ("HUSB", "WIFE"), pair):
            o.append(f"1 {tag} @{gid(p)}@")
        for c in sorted(cs):
            o.append(f"1 CHIL @{gid(c)}@")
        note = sorted({stat[(p, q)] for p in [*f, *cs] for q in [*f, *cs] if (p, q) in stat})
        o += lines(1, "NOTE", "Певність: " + "; ".join(note))
    out = Path(a.out).expanduser()
    if out.exists():
        die(f"{out} вже є; вкажіть інше ім'я")
    out.write_text("\n".join(o + ["0 TRLR"]) + "\n", encoding="utf-8-sig")
    print(f"{out}: людей {len(used)}, родин {len(fam)}; приховано живих {hidden}; не взято зв'язків {skipped}")


if __name__ == "__main__":
    main()
