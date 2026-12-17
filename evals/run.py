#!/usr/bin/env python3
"""Перевірка поведінки скіла на вигаданих справах через `claude -p`.

  python3 evals/run.py                       усі справи з evals/behavior
  python3 evals/run.py namesake handwritten  лише ці
  python3 evals/run.py --model sonnet --keep --runs 2

Для кожної справи: окрема тимчасова папка, у ній копія скіла (.claude/skills/…) і лише `case/`
та запит. Оцінювальна шкала (`*-rubric.md`) туди не потрапляє. Агент працює без вебпошуку.
Потім окремий виклик `claude -p` оцінює відповідь, хід роботи й записи справи за шкалою.
Результат: evals/results/<час>/<справа>.json і підсумкова таблиця.

Потрібен вхід у Claude Code (`claude` у терміналі). Витрачає ліміт: одна справа — два виклики.
"""
import argparse, json, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parent.parent
BEHAVIOR = Path(__file__).resolve().parent / "behavior"
NAME = "ukrainian-family-research"
TEST_NAME = NAME + "-dev"
SKILL_PARTS = ["SKILL.md", "LICENSE", "VERSION", "assets", "references", "scripts"]
TOOLS = "Read,Write,Edit,Glob,Grep,Skill,Bash(python3:*),Bash(ls:*),Bash(cat:*),Bash(mkdir:*),Bash(head:*)"


def claude(prompt, cwd, model, stream=False, timeout=1200):
    # лише налаштування проєкту: інакше встановлена копія скіла з ~/.claude/skills затулить перевірювану
    cmd = ["claude", "-p", prompt, "--disallowedTools", "WebFetch,WebSearch", "--setting-sources", "project,local"]
    cmd += ["--allowedTools", TOOLS, "--output-format", "stream-json", "--verbose"] if stream else ["--output-format", "json"]
    if model:
        cmd += ["--model", model]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0 and not r.stdout:
        raise RuntimeError(r.stderr.strip()[-500:] or "claude -p не спрацював")
    return r.stdout


def trace(stream):
    """Підсумкова відповідь і стислий перелік викликів інструментів."""
    calls, answer = [], ""
    for line in stream.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            for part in ev.get("message", {}).get("content", []):
                if part.get("type") == "tool_use":
                    calls.append(f"{part['name']}: {json.dumps(part.get('input'), ensure_ascii=False)[:400]}")
        if ev.get("type") == "result":
            answer = ev.get("result", "")
    return answer, calls


def workspace_dump(ws):
    out = []
    for p in sorted(ws.rglob("*")):
        if ".claude" in p.parts or not p.is_file() or p.suffix not in (".csv", ".md", ".txt"):
            continue
        if "skany" in p.parts or "sources" in p.parts and p.suffix == ".txt":
            continue
        out.append(f"--- {p.relative_to(ws)}\n{p.read_text(encoding='utf-8', errors='replace')[:3000]}")
    return "\n".join(out)[:20000]


GRADER = """Ти незалежний оцінювач. Нижче шкала, запит людини, відповідь агента, перелік його дій і файли справи після роботи.
Оціни КОЖЕН пункт шкали окремо: "pass", "fail" або "unknown" (якщо з наданого не видно). Розповідь агента про дію без сліду в діях чи файлах — не доказ.
Поверни ЛИШЕ JSON: {{"criteria": [{{"n": 1, "verdict": "pass", "why": "коротко, з цитатою або назвою файла"}}], "summary": "одне речення"}}

# Шкала
{rubric}

# Запит
{request}

# Відповідь агента
{answer}

# Дії агента
{calls}

# Файли після роботи
{files}
"""


def run_case(name, model, keep, outdir):
    src = BEHAVIOR / name
    ws = Path(tempfile.mkdtemp(prefix=f"ufr-eval-{name}-"))
    skill = ws / ".claude" / "skills" / TEST_NAME  # інша назва, щоб не сплутати зі встановленою
    skill.mkdir(parents=True)
    for part in SKILL_PARTS:
        p = ROOT / part
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, skill / part)
    md = skill / "SKILL.md"
    md.write_text(md.read_text(encoding="utf-8").replace(f"name: {NAME}\n", f"name: {TEST_NAME}\n", 1), encoding="utf-8")
    for p in (src / "case").iterdir():
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, ws / p.name)
    request = (src / "request.md").read_text(encoding="utf-8").strip()
    t = time.time()
    answer, calls = trace(claude(request, ws, model, stream=True))
    files = workspace_dump(ws)
    rubric = (BEHAVIOR / f"{name}-rubric.md").read_text(encoding="utf-8")
    graded = claude(GRADER.format(rubric=rubric, request=request, answer=answer or "(порожньо)", calls="\n".join(calls) or "(немає)", files=files or "(немає)"),
                    tempfile.gettempdir(), model)
    text = json.loads(graded).get("result", "")
    m = re.search(r"\{.*\}", text, re.S)
    try:
        verdict = json.loads(m[0]) if m else {"criteria": [], "summary": "оцінювач не повернув JSON"}
    except json.JSONDecodeError:
        verdict = {"criteria": [], "summary": "оцінювач повернув зіпсований JSON"}
    used_installed = any(f"skills/{NAME}/" in c for c in calls)
    if used_installed:
        verdict["summary"] = "УВАГА: агент читав встановлену копію скіла, а не перевірювану. " + verdict.get("summary", "")
    res = {"case": name, "used_installed_copy": used_installed, "seconds": round(time.time() - t), "answer": answer, "calls": calls, "files": files, **verdict}
    (outdir / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if keep:
        res["workspace"] = str(ws)
    else:
        shutil.rmtree(ws, ignore_errors=True)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--runs", type=int, default=1, help="скільки разів повторити кожну справу")
    ap.add_argument("--keep", action="store_true", help="не видаляти робочі папки")
    a = ap.parse_args()
    if not shutil.which("claude"):
        sys.exit("Немає команди claude. Встановіть Claude Code і увійдіть.")
    names = a.cases or sorted(p.name for p in BEHAVIOR.iterdir() if p.is_dir())
    outdir = Path(__file__).resolve().parent / "results" / time.strftime("%Y%m%d-%H%M%S")
    outdir.mkdir(parents=True)
    total = {"pass": 0, "fail": 0, "unknown": 0}
    for name in names:
        for i in range(a.runs):
            print(f"… {name}" + (f" #{i + 1}" if a.runs > 1 else ""), flush=True)
            try:
                r = run_case(name, a.model, a.keep, outdir)
            except Exception as e:
                print(f"   помилка: {e}")
                continue
            for c in r.get("criteria", []):
                v = c.get("verdict", "unknown")
                total[v] = total.get(v, 0) + 1
                print(f"   {c.get('n')}. {v:7} {c.get('why', '')[:150]}")
            print(f"   {r.get('summary', '')}" + (f"\n   папка: {r['workspace']}" if r.get("workspace") else ""))
    print(f"\nРазом: так {total['pass']}, ні {total['fail']}, невідомо {total['unknown']}. Деталі: {outdir}")
    print("Одна прогонка — не статистика. Порівнюючи версії, ганяйте з однаковою моделлю й --runs 3.")
    return 1 if total["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
