#!/usr/bin/env python3
"""Зібрати ukrainian-family-research.skill: лише те, що потрібно скілу.

  python3 tools/build.py [--out ПАПКА]
Беруться SKILL.md, LICENSE, VERSION, assets/, references/, scripts/. Без .git, тестів, перевірок і кешу.
"""
import argparse, re, sys, zipfile
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parent.parent
NAME = "ukrainian-family-research"
KEEP = ["SKILL.md", "LICENSE", "VERSION", "assets", "references", "scripts"]


def files():
    for k in KEEP:
        p = ROOT / k
        for f in ([p] if p.is_file() else sorted(p.rglob("*"))):
            if f.is_file() and "__pycache__" not in f.parts and not f.name.startswith(".") and f.suffix != ".pyc":
                yield f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT.parent))
    a = ap.parse_args()
    desc = re.search(r"^description: (.+)$", (ROOT / "SKILL.md").read_text(encoding="utf-8"), re.M)
    if not desc or len(desc[1]) > 1024:
        sys.exit("опис у SKILL.md відсутній або довший за 1024 знаки")
    out = Path(a.out).expanduser() / f"{NAME}.skill"
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files():
            z.write(f, f"{NAME}/{f.relative_to(ROOT).as_posix()}")
            n += 1
    print(f"{out}: файлів {n}, {out.stat().st_size // 1024} КБ")


if __name__ == "__main__":
    main()
