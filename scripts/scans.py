#!/usr/bin/env python3
"""Скани українських архівів на Вікісховищі: знайти справу, взяти сторінки, зробити аркуші для перегляду.

  scans.py acts  "Полтавська"                       райони й описи ЗАГС 1917–1950 за областю
  scans.py wiki  "Архів:ДАПО/Р-9126/4" [--grep С]   рядки опису з Вікіджерел
  scans.py list  "ДАХО Р-6531-100-" [--grep 1926]   файли за початком назви
  scans.py info  "ДАХО Р-6531-100-81 ….pdf"         сторінки, розмір
  scans.py pages "файл.pdf" --pages 1-40 --out D [--width 1920]
  scans.py pdf   "файл.pdf" --out D [--yes]               уся книга одним файлом (сотні МБ; лише за згодою людини)
  scans.py sheet --in D --out S [--crop X,Y,W,H] [--cols 2] [--per 12]
  scans.py done  --in D --sheet S/s001.jpg          позначити аркуш прочитаним

Беруться окремі сторінки, а не весь PDF на сотні мегабайтів. Уже взяте не береться вдруге.
Сторінки беруться без додаткових програм; аркуші потребують Pillow або ffmpeg. Запити йдуть через curl з паузами.
"""
import argparse, hashlib, json, re, shutil, subprocess, sys, tempfile, time, urllib.parse
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

UA = "family-history-research/1.0 (personal, low volume)"
WIKI = "https://uk.wikisource.org/w/index.php"
API = "https://commons.wikimedia.org/w/api.php"
ACTS = "Архів:Акти цивільного стану в Україні (1917-1950)"


def curl(url, out=None, tries=4):
    """Повертає текст або пише файл. На 429/503 чекає; обмеження сервера не обходить."""
    for k in range(tries):
        with tempfile.NamedTemporaryFile(delete=False) as t:
            tmp = Path(t.name)
        r = subprocess.run(["curl", "-sSL", "--max-time", "90", "-A", UA, "-o", str(tmp), "-w", "%{http_code}", url],
                           capture_output=True, text=True)
        code = r.stdout.strip()
        if code == "200" and tmp.stat().st_size:
            if out:
                shutil.move(str(tmp), out)
                return True
            s = tmp.read_text(encoding="utf-8", errors="replace")
            tmp.unlink()
            return s
        tmp.unlink(missing_ok=True)
        if code not in ("429", "500", "502", "503", "504", "000"):
            raise RuntimeError(f"HTTP {code}: {urllib.parse.unquote(url)[:160]}")
        if k < tries - 1:
            wait = 20 * (k + 1)
            print(f"HTTP {code}, чекаю {wait} с", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("сервер обмежує або не відповідає; продовжте пізніше, уже взяте збережено")


def api(**q):
    return json.loads(curl(API + "?" + urllib.parse.urlencode({**q, "format": "json"})))


def raw(title):
    return curl(WIKI + "?" + urllib.parse.urlencode({"title": title, "action": "raw"}))


def cmd_acts(a):
    n = re.sub(r"\s*область$", "", a.oblast.strip())
    t = raw(f"{ACTS}/{n} область")
    for line in t.splitlines():
        if line.startswith("="):
            print("\n" + line.strip("= "))
        for page, label in re.findall(r"\[\[(Архів:[^]|]+)\|([^]]+)\]\]", line):
            print(f"  {label}  →  {page}")


def cmd_wiki(a):
    t = raw(a.title)
    base = a.title.rstrip("/")
    n = 0
    for row in re.split(r"\n\|-[^\n]*", t):
        s = re.sub(r"\s+", " ", row.replace("[[/", f"[[{base}/")).strip(" |")
        if s and (not a.grep or re.search(a.grep, s, re.I)):
            cells = [c.strip() for c in s.split("||")]
            if len(cells) > 3:  # шифр, вид, роки, сторінки — уперед; довгий перелік сільрад — у кінець
                tail = [c for c in cells[1:] if "<br" in c or len(c) > 90]
                s = " || ".join([cells[0]] + [c for c in cells[1:] if c not in tail] + tail)
            print("-", s[:700])
            n += 1
    print(f"рядків: {n}")


def cmd_list(a):
    pre, cont, n = a.prefix.replace("_", " "), None, 0
    while True:
        q = dict(action="query", list="allpages", apnamespace=6, apprefix=pre, aplimit=500)
        if cont:
            q["apcontinue"] = cont
        d = api(**q)
        for p in d["query"]["allpages"]:
            t = p["title"].split(":", 1)[1]
            if not a.grep or re.search(a.grep, t, re.I):
                print(t)
                n += 1
        cont = d.get("continue", {}).get("apcontinue")
        if not cont:
            break
        time.sleep(1)
    print(f"файлів: {n}", file=sys.stderr)


def info(name):
    p = next(iter(api(action="query", prop="imageinfo", iiprop="size|url", titles="File:" + name)["query"]["pages"].values()))
    if "imageinfo" not in p:
        sys.exit(f"Немає файла «{name}». Точну назву дає команда list.")
    return p["imageinfo"][0]


def cmd_info(a):
    i = info(a.file)
    print(f"сторінок: {i.get('pagecount', 1)}; {i['size'] / 1e6:.0f} МБ; {i['descriptionurl']}")


def parse_pages(s, last):
    out = []
    for part in s.split(","):
        x, _, y = part.partition("-")
        lo, hi = int(x), int(y) if y else (last if _ else int(x))
        out += range(lo, min(hi, last) + 1)
    return out


def cmd_pages(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    i = info(a.file)
    f = a.file.replace(" ", "_")
    f = f[0].upper() + f[1:]
    meta = out / "book.json"
    if meta.exists() and json.loads(meta.read_text(encoding="utf-8"))["file"] != f:
        sys.exit(f"У {out} уже лежить інша книга. Для кожної книги беріть окрему папку.")
    meta.write_text(json.dumps({"file": f, "pages": i.get("pagecount", 1), "url": i["descriptionurl"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    h, q = hashlib.md5(f.encode()).hexdigest(), urllib.parse.quote(f)
    got = 0
    for p in parse_pages(a.pages, i.get("pagecount", 1)):
        dst = out / f"p{p:04d}.jpg"
        if dst.exists():
            continue
        curl(f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{q}/page{p}-{a.width}px-{q}.jpg", dst)
        got += 1
        time.sleep(a.pause)
    print(f"взято {got}; у папці {len(list(out.glob('p*.jpg')))} з {i.get('pagecount', 1)} сторінок")


NO_SHEET_TOOLS = """Для аркушів потрібен Pillow або ffmpeg, а їх тут немає. Сторінки (pages) працюють і без них.
Спитай людину, як краще (один раз):
  1. Поставити Pillow, ≈ 3 МБ, хвилина:  python -m pip install --user pillow   (на Mac/Linux: python3 -m pip …)
  2. Читати сторінки по одній без аркушів: повільніше, нічого не треба ставити.
  3. Завантажити всю книгу одним файлом: scans.py pdf "<файл>" --out <папка> --yes  (розмір покаже scans.py info)."""


def make_sheet(files, dst, crop, cols, cw):
    """Один аркуш; підпис порядку — у текстовому файлі поруч."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        if not shutil.which("ffmpeg"):
            sys.exit(NO_SHEET_TOOLS)
        cmd, flt = ["ffmpeg", "-loglevel", "error", "-y"], ""
        for n, f in enumerate(files):
            cmd += ["-i", str(f)]
            c = f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}," if crop else ""
            flt += f"[{n}:v]{c}scale={cw}:-2,setsar=1,pad=iw+8:ih+8:4:4:red[v{n}];"
        # ряди однакової висоти: доповнюємо до найбільшої кратної сітки
        rows = [list(range(i, min(i + cols, len(files)))) for i in range(0, len(files), cols)]
        outs = []
        for k, r in enumerate(rows):
            if len(r) == 1:
                flt += f"[v{r[0]}]null[r{k}];"
            else:
                flt += "".join(f"[v{n}]" for n in r) + "xstack=inputs=" + str(len(r)) + ":fill=white:layout=" + \
                       "|".join(("+".join(f"w{j}" for j in range(m)) or "0") + "_0" for m in range(len(r))) + f"[r{k}];"
            outs.append(f"[r{k}]")
        if len(outs) == 1:
            flt += "[r0]null[o]"
        else:
            flt += "".join(outs) + f"xstack=inputs={len(outs)}:fill=white:layout=" + \
                   "|".join("0_" + ("+".join(f"h{j}" for j in range(m)) or "0") for m in range(len(outs))) + "[o]"
        subprocess.run(cmd + ["-filter_complex", flt, "-map", "[o]", "-frames:v", "1", "-q:v", "3", str(dst)], check=True)
        return
    ims = []
    for f in files:
        im = Image.open(f).convert("RGB")
        if crop:
            im = im.crop((crop[0], crop[1], min(crop[0] + crop[2], im.width), min(crop[1] + crop[3], im.height)))
        im = im.resize((cw, max(1, im.height * cw // im.width)))
        ImageDraw.Draw(im).text((6, 4), f.stem, fill=(200, 0, 0))
        ims.append(im)
    rows = [ims[i:i + cols] for i in range(0, len(ims), cols)]
    H = sum(max(i.height for i in r) + 8 for r in rows)
    sheet, y = Image.new("RGB", (cols * (cw + 8), H), "white"), 0
    for r in rows:
        for c, im in enumerate(r):
            sheet.paste(im, (c * (cw + 8), y))
        y += max(i.height for i in r) + 8
    sheet.save(dst, quality=88)


def cmd_sheet(a):
    src, out = Path(a.src), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    crop = [int(x) for x in a.crop.split(",")] if a.crop else None
    if crop and (len(crop) != 4 or min(crop[2:]) < 1):
        sys.exit("--crop X,Y,ширина,висота у пікселях сторінки")
    made = {p for f in out.glob("s*.txt") for p in f.read_text().split()}
    want = None
    if a.pages:
        want = set()
        for part in a.pages.split(","):
            x, _, y = part.partition("-")
            want |= set(range(int(x), int(y or x) + 1))
    files = [f for f in sorted(src.glob("p*.jpg")) if f.stem not in made and (want is None or int(f.stem[1:]) in want)]
    k = len(list(out.glob("s*.txt")))
    for i in range(0, len(files), a.per):
        part, k = files[i:i + a.per], k + 1
        dst = out / f"s{k:03d}.jpg"
        make_sheet(part, dst, crop, a.cols, a.cell)
        (out / f"s{k:03d}.txt").write_text(" ".join(f.stem for f in part))
        print(dst, "←", " ".join(f.stem for f in part), "(зліва направо, згори вниз)")
    if not files:
        print("нових сторінок немає")


def cmd_pdf(a):
    """Уся книга: лише коли людина погодилась на розмір. Обірване завантаження продовжується."""
    i = info(a.file)
    mb = i["size"] / 1e6
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dst = out / a.file.replace(" ", "_")
    print(f"{a.file}: {mb:.0f} МБ, сторінок {i.get('pagecount', '?')}")
    if mb > 50 and not a.yes:
        sys.exit("Це велика книга. Спитай людину, чи качати її цілком (або дати потрібні сторінки через pages), і повтори з --yes.")
    r = subprocess.run(["curl", "-L", "-C", "-", "--retry", "3", "--retry-delay", "20", "-A", UA, "-o", str(dst), i["url"]])
    if r.returncode not in (0, 33):  # 33: файл уже повний
        sys.exit(f"Завантаження обірвалось (curl {r.returncode}). Повтори ту саму команду: продовжить з місця зупинки.")
    print(f"{dst} ({dst.stat().st_size / 1e6:.0f} МБ). Сторінки читай частинами, по 10–20.")


def cmd_done(a):
    src, t = Path(a.src), Path(a.sheet).with_suffix(".txt")
    f = src / "read.txt"
    old = set(f.read_text().split()) if f.exists() else set()
    new = old | set(t.read_text().split())
    f.write_text("\n".join(sorted(new)))
    total = json.loads((src / "book.json").read_text(encoding="utf-8")).get("pages") if (src / "book.json").exists() else None
    have = len(list(src.glob("p*.jpg")))
    print(f"прочитано сторінок: {len(new)}; завантажено: {have}" + (f"; у книзі: {total}" if total else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("acts"); p.add_argument("oblast")
    p = s.add_parser("wiki"); p.add_argument("title"); p.add_argument("--grep")
    p = s.add_parser("list"); p.add_argument("prefix"); p.add_argument("--grep")
    p = s.add_parser("info"); p.add_argument("file")
    p = s.add_parser("pages"); p.add_argument("file"); p.add_argument("--pages", required=True); p.add_argument("--out", required=True)
    p.add_argument("--width", type=int, default=1920, choices=(500, 960, 1280, 1920, 3840)); p.add_argument("--pause", type=float, default=3)
    p = s.add_parser("pdf"); p.add_argument("file"); p.add_argument("--out", required=True); p.add_argument("--yes", action="store_true", help="людина погодилась на розмір")
    p = s.add_parser("sheet"); p.add_argument("--in", dest="src", required=True); p.add_argument("--out", required=True)
    p.add_argument("--crop"); p.add_argument("--cols", type=int, default=2); p.add_argument("--per", type=int, default=12); p.add_argument("--cell", type=int, default=900)
    p.add_argument("--pages", help="лише ці сторінки: 316-396 або 3,10-12")
    p = s.add_parser("done"); p.add_argument("--in", dest="src", required=True); p.add_argument("--sheet", required=True)
    a = ap.parse_args()
    try:
        globals()["cmd_" + a.cmd](a)
    except RuntimeError as e:
        sys.exit("Помилка: " + str(e))


if __name__ == "__main__":
    main()
