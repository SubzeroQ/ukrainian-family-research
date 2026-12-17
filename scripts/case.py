#!/usr/bin/env python3
"""Записи родинної справи: створити, дописати, зберегти доказ, перевірити.

  case.py list    [--root ~/rodyna]                             які справи вже є на цьому комп'ютері
  case.py init    --dir D --question "..."                     нова справа
  case.py add     --dir D --to lyudy колонка=значення ...        новий рядок, номер дається сам
  case.py save    --dir D --file F --person "Хто" --what "Що це" --from "хто це знав"   копія доказу в sources/
  case.py set     --dir D Л-2 колонка=значення ...           змінити наявний рядок
  case.py columns                                               які є таблиці й колонки
  case.py check   --dir D                                       помилки й підозрілі місця
  case.py moments --dir D                                       живі моменти з даних: вік на весіллі, дитина після весілля, річниці…
  case.py convert --from СТАРА --dir НОВА                        перенести справу зі скілу ex-ussr-kinship-research

Таблиці: lyudy (люди), dokazy (докази), fakty (факти), zvyazky (хто кому ким), poshuk (де шукали).
Кілька чатів можуть писати водночас: номер береться під замком.
"""
import argparse, contextlib, csv, hashlib, os, re, shutil, sys, time
from datetime import datetime
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ASSETS = Path(__file__).resolve().parent.parent / "assets"
# таблиця: (літера номера, колонки після «номер»)
TABLES = {
    "lyudy": ("Л", ["хто", "інші написання", "стать", "народження", "смерть", "живе", "місця", "заняття", "нотатки"]),
    "dokazy": ("Д", ["що це", "вид", "звідки знає", "про кого", "дата документа", "що написано", "шифр", "посилання", "файл", "відбиток", "додано", "зауваги"]),
    "fakty": ("Ф", ["про кого", "подія", "коли", "де", "факт", "докази", "проти", "певність", "чому так"]),
    "zvyazky": ("З", ["хто", "ким є", "кому", "рід зв'язку", "докази", "проти", "певність", "чому так"]),
    "poshuk": ("П", ["коли", "кого", "де", "що переглянуто", "написання", "результат", "докази", "далі"]),
}
SURE = ("доведено", "одне джерело", "здогад", "суперечка", "спростовано")
KINDS = ("документ", "спогад", "база", "книга", "фото", "пам'ятник", "чуже дерево")
WEAK = {"спогад", "чуже дерево"}  # самі по собі нічого не доводять
ROLES = {"батько": ("parent", "ч"), "мати": ("parent", "ж"), "син": ("child", "ч"), "дочка": ("child", "ж"),
         "чоловік": ("spouse", "ч"), "дружина": ("spouse", "ж"), "один із батьків": ("parent", ""), "дитина": ("child", ""),
         "подружжя": ("spouse", ""), "брат": ("other", "ч"), "сестра": ("other", "ж"), "брат або сестра": ("other", ""), "інше": ("other", "")}
RESULTS = ("знайдено", "не знайдено", "чекає на людину", "недоступно", "не дочитано")
LIVES = ("так", "ні", "невідомо")
CHOICES = {("fakty", "певність"): SURE, ("zvyazky", "певність"): SURE, ("dokazy", "вид"): KINDS, ("zvyazky", "ким є"): ROLES,
           ("poshuk", "результат"): RESULTS, ("lyudy", "живе"): LIVES, ("lyudy", "стать"): ("ч", "ж", "")}
REF = re.compile(r"\b([ЛДФЗП])-(\d+)\b")
LINKS = {"про кого", "докази", "проти", "хто", "кому", "кого"}  # лише тут номери: «П-7» деінде може бути фондом
APOS = str.maketrans("’ʼ`", "'''")


def die(msg):
    sys.exit("Помилка: " + msg)


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def table(case, t):
    p = Path(case) / f"{t}.csv"
    if not p.exists():
        old = (Path(case) / "person-register.csv").exists()
        die("це справа в старому форматі; перенесіть її: case.py convert --from … --dir …" if old else f"немає {p}")
    return [{k: (v or "") if k else v for k, v in r.items()} for r in read(p)[1]]


def refs(text, letter):
    return [f"{a}-{n}" for a, n in REF.findall(text or "") if a == letter]


@contextlib.contextmanager
def lock(case):
    p, end = case / ".case.lock", time.time() + 20
    while True:
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            if time.time() > end:
                die(f"справу зайнято іншим процесом; якщо це не так, приберіть {p}")
            time.sleep(0.1)
    try:
        yield
    finally:
        p.unlink(missing_ok=True)


def append(case, t, vals):
    """Дописати рядок; викликати лише під замком."""
    letter, cols = TABLES[t]
    rows = table(case, t)
    vals = {k.translate(APOS): v for k, v in vals.items()}
    bad = [k for k in vals if k not in cols]
    if bad:
        die(f"у {t} немає колонок: {', '.join(bad)}. Є: {', '.join(cols)}")
    for k in cols:
        ok = CHOICES.get((t, k))
        if ok and (k in vals or k in ("певність", "ким є", "результат")):
            vals[k] = vals.get(k, "").strip().lower().translate(APOS)
            if vals[k] not in ok:
                die(f"«{k}» має бути одним із: " + ", ".join(x for x in ok if x))
    nums = [int(m[1]) for r in rows if (m := re.fullmatch(letter + r"-(\d+)", r["номер"].strip()))]
    num = f"{letter}-{max(nums, default=0) + 1}"
    path = case / f"{t}.csv"
    tail = path.read_bytes()[-1:]
    with open(path, "a", encoding="utf-8", newline="") as f:
        if tail and tail != b"\n":
            f.write("\n")
        csv.writer(f, lineterminator="\n").writerow([num] + [vals.get(k, "") for k in cols])
    return num


def make(case, question, examples=True):
    if ASSETS.parent in case.resolve().parents or case.resolve() == ASSETS.parent:
        die("тримайте справу поза папкою скіла")
    if any((case / f"{t}.csv").exists() for t in TABLES) or (case / "person-register.csv").exists():
        die("тут уже є справа. Продовжуйте її, а не створюйте нову")
    for d in ("sources", "rozmovy", "web-report/img"):
        (case / d).mkdir(parents=True, exist_ok=True)
    os.chmod(case, 0o700)
    for t, (_, cols) in TABLES.items():
        with open(case / f"{t}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerow(["номер"] + cols)
    for src, dst in (("stan.template.md", "stan.md"), ("report.template.md", "web-report/report.md"),
                     ("tree.example.json", "web-report/tree.json"), ("map.example.json", "web-report/map.json"),
                     ("sources-readme.template.md", "sources/README.md")):
        if not (case / dst).exists() and (examples or not dst.startswith("web-report/")):
            s = (ASSETS / src).read_text(encoding="utf-8")
            (case / dst).write_text(s.replace("{{QUESTION}}", question).replace("{{DATE}}", today()), encoding="utf-8")


def today():
    return datetime.now().strftime("%Y-%m-%d")


def cmd_init(a):
    case = Path(a.dir).expanduser().resolve()
    make(case, a.question)
    print(f"Справу створено: {case}\nСкажи людині одним реченням, що всі знахідки лежатимуть у цій папці.\n"
          "Почни зі stan.md; tree.json і map.json поки що містять вигаданий приклад.")


def cmd_list(a):
    root = Path(a.root).expanduser()
    found = sorted({p.parent for pat in ("*/lyudy.csv", "*/*/lyudy.csv", "*/person-register.csv") for p in root.glob(pat)}) if root.is_dir() else []
    if not found:
        print(f"У {root} справ немає. Нову заводь там: case.py init --dir {root / '<прізвище>'} --question …")
        return
    for c in sorted(found, key=lambda c: -max(f.stat().st_mtime for f in c.rglob("*") if f.is_file())):
        last = max(f.stat().st_mtime for f in c.rglob("*") if f.is_file())
        st = c / "stan.md"
        q = ""
        if st.exists():
            m = re.search(r"\*\*Питання:\*\*\s*(.+)", st.read_text(encoding="utf-8", errors="replace"))
            q = m[1].strip() if m else ""
        n = len(table(c, "lyudy")) if (c / "lyudy.csv").exists() else "старий формат"
        print(f"{c}\n    змінено {datetime.fromtimestamp(last):%Y-%m-%d}; людей: {n}" + (f"; питання: {q[:120]}" if q else ""))


def cmd_columns(a):
    for t, (letter, cols) in TABLES.items():
        print(f"{t} ({letter}-…): " + ", ".join(cols))
        for k in cols:
            if (t, k) in CHOICES:
                print(f"    {k}: " + " | ".join(x for x in CHOICES[(t, k)] if x))


def cmd_add(a):
    case, vals = Path(a.dir).expanduser(), {}
    for p in a.values:
        if "=" not in p:
            die(f"очікую колонка=значення, отримала «{p}»")
        k, v = p.split("=", 1)
        vals[k.strip()] = v.strip()
    day = {"poshuk": "коли", "dokazy": "додано"}.get(a.to)
    if day:
        vals.setdefault(day, today())
    with lock(case):
        print(append(case, a.to, vals))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cmd_save(a):
    case, src = Path(a.dir).expanduser(), Path(a.file).expanduser()
    if not src.is_file():
        die(f"немає файла {src}")
    digest = sha(src)
    with lock(case):
        for r in table(case, "dokazy"):
            if digest in r["відбиток"]:
                print(f"{r['номер']} (цей файл уже збережено: {r['файл']})")
                return
        (case / "sources").mkdir(exist_ok=True)
        name = src.name
        if re.fullmatch(r"p\d+", src.stem):  # сторінка зі scans.py: додати назву книги
            name = f"{src.parent.name}_{src.name}"
        dst, n = case / "sources" / name, 2
        while dst.exists() and sha(dst) != digest:
            dst = case / "sources" / f"{src.stem}-{n}{src.suffix}"
            n += 1
        rel = dst.relative_to(case).as_posix()
        num = append(case, "dokazy", {"що це": a.what, "вид": a.kind, "звідки знає": a.source, "про кого": a.person, "шифр": a.ref,
                                      "посилання": a.url, "файл": rel, "відбиток": digest, "додано": today()})
        if not dst.exists():
            shutil.copy2(src, dst)
        cell = lambda s: (s or "—").replace("|", "/").replace("\n", " ")
        with open(case / "sources" / "README.md", "a", encoding="utf-8") as f:
            f.write(f"| {num} | [{dst.name}](<{dst.name}>) | {cell(a.person)} | {cell(a.what)} | {cell(a.ref)} |\n")
    print(num, rel)


def cmd_set(a):
    case, m = Path(a.dir).expanduser(), re.fullmatch(r"([ЛДФЗП])-\d+", a.id.strip())
    if not m:
        die(f"номер має бути на кшталт Л-2, а не «{a.id}»")
    t = next(t for t, (l, _) in TABLES.items() if l == m[1])
    cols, vals = TABLES[t][1], {}
    for p in a.values:
        if "=" not in p:
            die(f"очікую колонка=значення, отримала «{p}»")
        k, v = p.split("=", 1)
        vals[k.strip().translate(APOS)] = v.strip()
    bad = [k for k in vals if k not in cols]
    if bad:
        die(f"у {t} немає колонок: {', '.join(bad)}. Є: {', '.join(cols)}")
    for k, v in vals.items():
        ok = CHOICES.get((t, k))
        if ok and v.lower() not in ok:
            die(f"«{k}» має бути одним із: " + ", ".join(x for x in ok if x))
    with lock(case):
        path = case / f"{t}.csv"
        fields, rows = read(path)
        hit = [r for r in rows if r["номер"].strip() == a.id.strip()]
        if not hit:
            die(f"немає рядка {a.id}")
        for k, v in vals.items():
            old = hit[0].get(k) or ""
            hit[0][k] = f"{old}; {v}" if a.add and old else (v.lower() if (t, k) in CHOICES else v)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, path)
    print(a.id, "оновлено")


def ancestors(p, up):
    seen, todo = set(), [p]
    while todo:
        for q in up.get(todo.pop(), ()):
            if q not in seen:
                seen.add(q)
                todo.append(q)
    return seen


def family(rows):
    """Зі зв'язків: (батько/мати, дитина, рядок) і (подружжя, подружжя, рядок)."""
    par, pair = [], []
    for r in rows:
        k = ROLES.get(r["ким є"].strip().lower().translate(APOS), ("other",))[0]
        x, y = r["хто"].strip(), r["кому"].strip()
        if k == "spouse":
            pair.append((x, y, r))
        elif k != "other":
            par.append((x, y, r) if k == "parent" else (y, x, r))
    return par, pair


def cmd_check(a):
    case, err, warn = Path(a.dir).expanduser(), [], []
    rows = {t: table(case, t) for t in TABLES}
    ids = {}
    for t, (letter, cols) in TABLES.items():
        seen = [r["номер"].strip() for r in rows[t]]
        ids[letter] = set(seen)
        for d in sorted({i for i in seen if seen.count(i) > 1 or not re.fullmatch(letter + r"-\d+", i)}):
            err.append(f"{t}: номер «{d}» повторюється або записаний не так")
        for r in rows[t]:
            if r.get(None):
                err.append(f"{r['номер']}: зайві колонки (кома без лапок?)")
            for k in cols:
                ok = CHOICES.get((t, k))
                if ok and r[k] not in ok and (r[k] or k in ("певність", "ким є")):
                    err.append(f"{r['номер']}: «{k}» = «{r[k]}», такого значення немає")
    for t in TABLES:
        for r in rows[t]:
            for k, v in r.items():
                for l, n in REF.findall(v or "") if k in LINKS else ():
                    if f"{l}-{n}" not in ids[l]:
                        err.append(f"{r['номер']}: посилання на {l}-{n}, якого немає («{k}»)")
    origin = {r["номер"]: r["звідки знає"].strip().lower() for r in rows["dokazy"]}
    kind = {r["номер"]: r["вид"] for r in rows["dokazy"]}
    for r in rows["fakty"] + rows["zvyazky"]:
        d, st = refs(r["докази"], "Д"), r["певність"]
        if st in ("доведено", "одне джерело") and not d:
            err.append(f"{r['номер']}: «{st}» без жодного доказу")
        if st == "доведено" and d:
            if len({origin.get(x) or x for x in d}) < 2:
                err.append(f"{r['номер']}: «доведено», але все йде від одного джерела знання")
            if all(kind.get(x) in WEAK for x in d):
                err.append(f"{r['номер']}: «доведено» лише спогадами чи чужими деревами")
        if st in ("доведено", "одне джерело") and r["проти"].strip():
            warn.append(f"{r['номер']}: є доказ проти; поясніть у «чому так» або поставте «суперечка»") if not r["чому так"].strip() else None
    born = {}
    for r in rows["lyudy"]:
        ys = [int(y) for y in re.findall(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", r["народження"])]
        if ys:
            born[r["номер"]] = (min(ys), max(ys))
    up, sure = {}, {}
    for x, y, r in family(rows["zvyazky"])[0]:
        if r["певність"] == "спростовано":
            continue
        up.setdefault(y, set()).add(x)
        if r["певність"] in ("доведено", "одне джерело"):
            sure.setdefault(y, set()).add(x)
        if x in born and y in born and (born[y][1] - born[x][0] < 14 or born[y][0] - born[x][1] > 70):
            warn.append(f"{r['номер']}: {x} ({born[x][0]}) і дитина {y} ({born[y][0]}) — неправдоподібна різниця віку")
    for p in sorted(up):
        if len(sure.get(p, ())) > 2:
            warn.append(f"{p}: більше двох батьків — {', '.join(sorted(sure[p]))}")
        if p in ancestors(p, up):
            err.append(f"{p}: людина виходить предком самої себе")
    for r in rows["dokazy"]:
        files = [x.strip() for x in r["файл"].split(";") if x.strip()]
        for x in files:
            if not (case / x).is_file():
                err.append(f"{r['номер']}: файл зник — {x}")
        sums = set(re.findall(r"\b[0-9a-f]{64}\b", r["відбиток"].lower()))
        if sums and all((case / x).is_file() for x in files) and not sums <= {sha(case / x) for x in files}:
            err.append(f"{r['номер']}: файл змінено після збереження")
        if not origin[r["номер"]]:
            warn.append(f"{r['номер']}: не записано, звідки це знали")
    for m in err:
        print("ПОМИЛКА ", m)
    for m in warn:
        print("УВАГА   ", m)
    print(f"Помилок: {len(err)}, зауважень: {len(warn)}. " + ", ".join(f"{t}: {len(v)}" for t, v in rows.items()))
    return 1 if err else 0


# ---- живі моменти ----
PATRON = re.compile(r"(ович|евич|йович|ьович|ич|івна|ївна|овна|евна|инична|ична)$", re.I)
WEDDING = re.compile(r"шлюб|вінчан|весілл|одруж", re.I)
BIRTH = re.compile(r"народж|хрещ", re.I)
DEATH = re.compile(r"смерт|помер|похов", re.I)
RANK = {"доведено": 3, "одне джерело": 2, "здогад": 1, "суперечка": 0, "спростовано": -1}


def when(text):
    """(рік, місяць, день, точно?) з «12.03.1899», «1899-03-12», «бл. 1866», «1910»."""
    t = text or ""
    m = re.search(r"(?<!\d)(\d\d?)\.(\d\d?)\.(1[5-9]\d\d|20\d\d)(?!\d)", t)
    if m and 1 <= int(m[2]) <= 12:
        return int(m[3]), int(m[2]), int(m[1]), True
    m = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)-(\d\d)-(\d\d)(?!\d)", t)
    if m and 1 <= int(m[2]) <= 12:
        return int(m[1]), int(m[2]), int(m[3]), True
    m = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", t)
    return (int(m[1]), None, None, False) if m else None


def given(name):
    ws = re.sub(r"\(.*?\)", "", name).split()
    for i, w in enumerate(ws):
        if PATRON.search(w) and i > 0:
            return ws[i - 1].lower()
    return None


def cmd_moments(a):
    case = Path(a.dir).expanduser()
    people = {r["номер"]: r for r in table(case, "lyudy") if not r["нотатки"].lower().startswith("не наш")}
    facts = table(case, "fakty")
    links = [r for r in table(case, "zvyazky") if r["певність"] != "спростовано"]
    born_word = lambda p: {"ж": "народилася", "ч": "народився"}.get(people.get(p, {}).get("стать", ""), "народився(лася)")
    name = lambda p: re.sub(r"\s*\(.*?\)", "", people[p]["хто"]).strip() if p in people else p
    out = []

    def say(text, sure, *ids, gentle=False):
        out.append((RANK.get(sure, 0), text, sure, ids, gentle))

    born, wed, died = {}, {}, {}
    for p, r in people.items():
        d = when(r["народження"])
        if d:
            born[p] = (d, "одне джерело", "")
    for f in facts:
        if f["певність"] in ("спростовано", "суперечка"):
            continue
        d = when(f["коли"])
        if not d:
            continue
        for p in refs(f["про кого"], "Л"):
            if p not in people:
                continue
            if BIRTH.search(f["подія"]) and (p not in born or d[3] >= born[p][0][3]):
                born[p] = (d, f["певність"], f["номер"])
            elif WEDDING.search(f["подія"]):
                wed[p] = (d, f["певність"], f["номер"])
            elif DEATH.search(f["подія"]):
                died[p] = (d, f["певність"], f["номер"])
    par, pairs = family(links)
    kids = {}
    for x, y, r in par:
        if x in people and y in people:
            kids.setdefault(x, []).append((y, r["певність"]))
    worst = lambda *s: min(s, key=lambda v: RANK.get(v, 0))
    # весілля → перша дитина; вік на весіллі
    for x, y, r in pairs:
        w = wed.get(x) or wed.get(y)
        if not w:
            continue
        for p in (x, y):
            if p in born and p in people:
                age = w[0][0] - born[p][0][0]
                if 14 <= age <= 70:
                    say(f"{name(p)} {'вийшла заміж' if people[p]['стать'] == 'ж' else 'одружився'} {'' if born[p][0][3] and w[0][3] else 'приблизно '}у {age} р.",
                        worst(w[1], born[p][1], r["певність"]), p, w[2])
        common = sorted({c for c, _ in kids.get(x, [])} & {c for c, _ in kids.get(y, [])}, key=lambda c: born.get(c, ((9999,),))[0])
        first = next((c for c in common if c in born), None)
        if first:
            b = born[first][0]
            if b[3] and w[0][3]:
                months = (b[0] - w[0][0]) * 12 + (b[1] - w[0][1]) + (b[2] - w[0][2]) / 30
                if 0 < months < 8.5:
                    say(f"{name(first)} {born_word(first)} за {months:.0f} міс. після весілля батьків", worst(w[1], born[first][1]), first, w[2], gentle=True)
                elif 0 < months <= 36:
                    say(f"{name(first)} {born_word(first)} через {months:.0f} міс. після весілля батьків — перша дитина в записах", worst(w[1], born[first][1]), first, w[2])
            elif 0 <= b[0] - w[0][0] <= 3:
                say(f"{name(first)} {born_word(first)} десь через {b[0] - w[0][0] or 'менше ніж'} {'рік' if b[0] - w[0][0] <= 1 else 'роки'} після весілля батьків",
                    worst(w[1], born[first][1]), first, w[2])
    # вік батьків, багато дітей, ім'я через покоління
    for x, cs in kids.items():
        if len(cs) >= 5:
            say(f"У {name(x)} щонайменше {len(cs)} дітей за записами", worst(*[s for _, s in cs]), x)
        for c, s in cs:
            if x in born and c in born:
                age = born[c][0][0] - born[x][0][0]
                if 14 <= age <= 19 or age >= 42:
                    say(f"{name(x)} мав(ла) {'лише ' if age < 20 else ''}{age} р., коли {born_word(c)} {name(c)}", worst(s, born[x][1], born[c][1]), x, c)
            g, gx = given(name(c)), None
            for gc, s2 in kids.get(c, []):
                if g and given(name(gc)) == given(name(x)) and given(name(x)):
                    say(f"Ім'я {given(name(x)).capitalize()} пройшло через покоління: {name(x)} → онук(а) {name(gc)}", worst(s, s2), x, gc)
    # старі документи й річниці
    today = datetime.now()
    for r in table(case, "dokazy"):
        d = when(r["дата документа"]) or when(r["що це"])
        if d and today.year - d[0] >= 80 and r["вид"] not in WEAK:
            say(f"Документу {r['номер']} ({r['що це'][:60]}) {today.year - d[0]} років", "доведено", r["номер"])
    for kind, src in (("народження", born), ("весілля", wed), ("смерті", died)):
        for p, (d, sure, f) in src.items():
            if d[3]:
                try:
                    nxt = datetime(today.year, d[1], d[2])
                except ValueError:
                    continue
                days = (nxt.date() - today.date()).days
                if 0 <= days <= 21:
                    say(f"{'Сьогодні' if days == 0 else f'Через {days} дн.'} — {today.year - d[0]} років від {kind}: {name(p)} ({d[2]:02d}.{d[1]:02d}.{d[0]})"
                        + (" — дата за старим стилем" if "ст. ст" in (people[p]["народження"] if kind == "народження" else "") else ""), sure, p, f)
    if not out:
        print("Поки моментів немає: бракує точних дат народження, шлюбу чи зв'язків. Вони з'являться разом зі знахідками.")
        return
    for rank, text, sure, ids, gentle in sorted(out, key=lambda o: -o[0]):
        tag = "делікатно: лише фактом, без жартів і без сторінки без згоди" if gentle else ("лише як «можливо»" if rank < 2 else sure)
        print(f"• {text}  [{tag}; {', '.join(i for i in ids if i)}]")
    print("\nКажи людині щонайбільше один момент за раз, лише з певних даних, її мовою й тепло. Див. references/moments.md.")


# Лише для читання чужого формату: стара колонка → наша
OLD = {
    "lyudy": ("person-register.csv", "person_id", {"preferred_label": "хто", "names_as_written": "інші написання", "birth_estimate": "народження",
              "death_estimate": "смерть", "living_status": "живе", "places": "місця", "occupation_or_status": "заняття"}),
    "dokazy": ("artifact-register.csv", "artifact_id", {"source_title": "що це", "independence_group": "звідки знає", "person_ids": "про кого",
               "record_date": "дата документа", "summary": "що написано", "archival_reference": "шифр", "source_url_or_path": "файл",
               "sha256": "відбиток", "captured_at": "додано"}),
    "fakty": ("claims-register.csv", "claim_id", {"subject_person_ids": "про кого", "claim_type": "подія", "claim_text": "факт", "artifact_ids": "докази",
              "contradicting_artifact_ids": "проти", "status": "певність", "rationale": "чому так"}),
    "zvyazky": ("relationship-register.csv", "relationship_id", {"person_a_id": "хто", "relationship_type": "ким є", "person_b_id": "кому",
                "biological_legal_household": "рід зв'язку", "supporting_artifact_ids": "докази", "contradicting_artifact_ids": "проти",
                "status": "певність", "rationale": "чому так"}),
    "poshuk": ("search-log.csv", "search_id", {"timestamp": "коли", "target_person_ids": "кого", "source_or_domain": "де", "research_goal": "що переглянуто",
               "query": "написання", "result_status": "результат", "artifact_ids": "докази", "next_step": "далі"}),
}
OLD_SURE = {"hypothesis": "здогад", "single-source": "одне джерело", "corroborated": "доведено", "strongly-corroborated": "доведено",
            "contradicted": "спростовано", "unresolved": "суперечка"}
OLD_LETTER = dict(zip("PACRS", "ЛДФЗП"))


def old_role(s):
    s = re.sub(r"[-_ ]", "", s.lower())
    for k, v in (("stepor", "брат або сестра"), ("father", "батько"), ("mother", "мати"), ("parent", "один із батьків"), ("child", "дитина"),
                 ("son", "син"), ("daughter", "дочка"), ("spouse", "подружжя"), ("marri", "подружжя"), ("husband", "чоловік"), ("wife", "дружина"),
                 ("sibling", "брат або сестра")):
        if s.startswith(k):
            return v
    return "інше"


def cmd_convert(a):
    src, dst = Path(a.source).expanduser(), Path(a.dir).expanduser()
    if not (src / OLD["lyudy"][0]).exists():
        die(f"у {src} немає {OLD['lyudy'][0]}")
    make(dst, "перенесено зі старої справи", examples=False)
    known = {r[key].strip() for name, key, _ in OLD.values() if (src / name).exists() for r in read(src / name)[1]}
    # лише справжні номери рядків: «R-7915» у шифрі фонду не чіпаємо
    renum = lambda v: re.sub(r"\b([PACRS])-0*(\d+)\b", lambda m: f"{OLD_LETTER[m[1]]}-{m[2]}" if m[0] in known else m[0], v or "")
    missing = 0
    for t, (name, key, names) in OLD.items():
        out = []
        for r in read(src / name)[1] if (src / name).exists() else []:
            new = dict.fromkeys(["номер"] + TABLES[t][1], "")
            new["номер"], rest = renum(r.pop(key)), []
            for k, v in r.items():
                v = v if isinstance(v, str) else "; ".join(v or [])
                v = (v if k == "source_url_or_path" else renum(v)).strip()
                if not v:
                    continue
                if k in names:
                    new[names[k]] = v
                else:
                    rest.append(f"{k}: {v}")
            if t == "lyudy":
                s = new["живе"].lower()
                new["живе"] = "ні" if s.startswith(("deceased", "dead", "помер")) else "так" if s.startswith("living") else "невідомо"
                rest += [f"стан у старій справі: {s}"] if s not in ("deceased", "living", "unknown", "") else []
            if t in ("fakty", "zvyazky"):
                new["певність"] = OLD_SURE.get(new["певність"], "здогад")
            if t == "zvyazky":
                was, new["ким є"] = new["ким є"], old_role(new["ким є"])
                rest += [f"було: {was}"] if new["ким є"] == "інше" or was.startswith("step") else []
            if t == "poshuk":
                s = new["результат"].lower()
                new["результат"] = ("не знайдено" if re.search(r"no[-_ ]|not[-_ ]found|none|negative", s) else "недоступно" if re.search(r"block|access|unavail|error", s)
                                    else "не дочитано" if re.search(r"partial|progress|pending", s) else "знайдено" if re.search(r"found|match|success|positive", s) else "")
                rest.append(f"результат у старій справі: {s}")
            if t == "dokazy":
                parts, files, other = [x.strip() for x in new["файл"].split(";") if x.strip()], [], []
                for x in parts:
                    if "://" not in x and (src / x).is_file() and src.resolve() in (src / x).resolve().parents:
                        files.append(x)
                        (dst / x).parent.mkdir(parents=True, exist_ok=True)
                        if not (dst / x).exists() or x.endswith("README.md"):
                            shutil.copy2(src / x, dst / x)
                    else:
                        other.append(x)
                        missing += "://" not in x and bool(re.search(r"^\S+\.\w{2,4}$", x))
                new["файл"], new["посилання"] = "; ".join(files), "; ".join(other)
                if not files:
                    rest += [f"відбиток: {new['відбиток']}"] if new["відбиток"] else []
                    new["відбиток"] = ""
            last = TABLES[t][1][-1]  # решту не губимо: вона йде в останню колонку
            new[last] = " • ".join(x for x in [new[last]] + rest if x)
            out.append(new)
        with open(dst / f"{t}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["номер"] + TABLES[t][1], lineterminator="\n")
            w.writeheader()
            w.writerows(out)
        print(f"{t}: {len(out)}")
    if (src / "rozmovy").is_dir():
        shutil.copytree(src / "rozmovy", dst / "rozmovy", dirs_exist_ok=True)
    for x in ("sources/README.md",):  # свій покажчик доказів важливіший за порожній шаблон
        if (src / x).is_file():
            shutil.copy2(src / x, dst / x)
    if (src / "web-report").is_dir():
        shutil.copytree(src / "web-report", dst / "web-report", dirs_exist_ok=True)
    print(f"Готово: {dst}. Стару справу не змінено. Не знайдено файлів: {missing}. Нотатки про хід пошуку перенесіть у stan.md самі.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("list", "init", "add", "set", "save", "columns", "check", "moments", "convert"):
        p = sub.add_parser(c)
        if c == "list":
            p.add_argument("--root", default="~/rodyna", help="де шукати справи")
            continue
        p.add_argument("--dir", required=(c != "columns"), help=None if c != "columns" else "не потрібен")
        if c == "init":
            p.add_argument("--question", required=True)
        if c == "add":
            p.add_argument("--to", required=True, choices=TABLES)
            p.add_argument("values", nargs="+")
        if c == "set":
            p.add_argument("id")
            p.add_argument("values", nargs="+")
            p.add_argument("--add", action="store_true", help="дописати до наявного, а не замінити")
        if c == "convert":
            p.add_argument("--from", dest="source", required=True)
        if c == "save":
            p.add_argument("--file", required=True)
            p.add_argument("--person", default="")
            p.add_argument("--what", required=True)
            p.add_argument("--kind", default="документ", choices=KINDS)
            p.add_argument("--from", dest="source", default="", help="хто це знав: «наречений сам, 1936», «мама, спогад»")
            p.add_argument("--ref", default="", help="архівний шифр")
            p.add_argument("--url", default="", help="звідки взято")
    a = ap.parse_args()
    if a.cmd in ("add", "set", "save", "check", "moments") and not Path(a.dir).expanduser().is_dir():
        die(f"немає папки {a.dir}")
    return globals()["cmd_" + a.cmd](a) or 0


if __name__ == "__main__":
    raise SystemExit(main())
