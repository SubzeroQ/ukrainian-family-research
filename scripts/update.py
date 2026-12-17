#!/usr/bin/env python3
"""Перевірка нової версії скіла на GitHub.

  update.py            — раз на добу дивиться останній реліз; якщо є новіший, друкує один рядок.
                         Без мережі чи при помилці мовчить. Нічого не надсилає, крім запиту до GitHub.
  update.py --apply    — оновлює скіл: git pull, якщо це клон; інакше завантажує файл .skill
                         з останнього релізу й замінює папку скіла (стара лишається поруч як резервна копія).
  update.py --version  — друкує встановлену версію.
"""
import argparse, io, json, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path

REPO = "SubzeroQ/ukrainian-family-research"
NAME = "ukrainian-family-research"
HOME = Path(__file__).resolve().parent.parent
CACHE = Path.home() / ".cache" / NAME / "last_check.json"


def local():
    try:
        return (HOME / "VERSION").read_text().strip()
    except OSError:
        return "0"


def key(v):
    return tuple(int(x) for x in v.lstrip("vV").split(".") if x.isdigit())


def latest(timeout=5):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": NAME})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    url = next((a["browser_download_url"] for a in d.get("assets", []) if a["name"].endswith(".skill")), None)
    return d["tag_name"].lstrip("vV"), url


def check():
    try:
        c = json.loads(CACHE.read_text())
        if time.time() - c.get("t", 0) < 86400:
            new = c.get("v")
        else:
            raise ValueError
    except Exception:
        try:
            new, _ = latest()
        except Exception:
            return
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps({"t": time.time(), "v": new}))
        except OSError:
            pass
    if new and key(new) > key(local()):
        print(f"Є нова версія скіла: {new} (встановлено {local()}). Оновити: python3 {HOME}/scripts/update.py --apply")


def apply():
    if (HOME / ".git").exists():
        r = subprocess.run(["git", "-C", str(HOME), "pull", "--ff-only"], capture_output=True, text=True)
        print(r.stdout or r.stderr)
        print(f"Тепер версія {local()}. Відкрийте новий чат, щоб Claude побачив оновлення.")
        return
    try:
        new, url = latest(timeout=20)
    except Exception as e:
        sys.exit(f"Не вдалося дізнатися останню версію: {e}")
    if key(new) <= key(local()):
        print(f"Уже остання версія: {local()}.")
        return
    if not url:
        sys.exit(f"У релізі немає файлу .skill. Завантажте вручну: https://github.com/{REPO}/releases/latest")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": NAME}), timeout=60) as r:
        data = r.read()
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    if f"{NAME}/SKILL.md" not in names or any(n.startswith("/") or ".." in Path(n).parts or not n.startswith(NAME + "/") for n in names):
        sys.exit("Завантажений файл не схожий на цей скіл — нічого не змінено.")
    tmp = Path(tempfile.mkdtemp(prefix=NAME + "-"))
    z.extractall(tmp)
    backup = HOME.with_name(f"{NAME}.old-{local()}")
    if backup.exists():
        shutil.rmtree(backup)
    HOME.rename(backup)
    shutil.move(str(tmp / NAME), str(HOME))
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        CACHE.unlink()
    except OSError:
        pass
    print(f"Оновлено до {new}. Попередня версія лежить у {backup}. Відкрийте новий чат, щоб Claude побачив оновлення.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--version", action="store_true")
    a = ap.parse_args()
    if a.version:
        print(local())
    elif a.apply:
        apply()
    else:
        check()


if __name__ == "__main__":
    main()
