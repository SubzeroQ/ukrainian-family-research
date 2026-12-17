import os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def run(script, *args, ok=True):
    """Запустити скрипт скіла; ok=True вимагає успіху."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=env)
    if ok and r.returncode != 0:
        raise AssertionError(f"{script} {args}: {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def new_case(tmp):
    d = Path(tmp) / "case"
    run("case.py", "init", "--dir", d, "--question", "Хто були предки?")
    return d
