#!/usr/bin/env python3
"""Родинна сторінка: дерево + карта + текст → один файл HTML, який відкривається без інтернету.

  page.py --dir D [--title "Родина …"]
Читає D/web-report/tree.json, map.json, report.md; пише D/web-report/index.html.
Формат даних — references/page.md. Файл лише створюється на диску, нічого не публікується.
"""
import argparse, base64, json, math, mimetypes, re, sys
from html import escape
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows-консоль інакше не друкує українські літери
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

GUESS = ("здогад", "hypothesis")  # пунктир
COL = {"father": "#b4592a", "mother": "#2b6a8a", "own": "#3a6b4a"}
CW, GAP, VGAP, SIDE = 264, 26, 64, 18
FULL_DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b|\b\d{4}-\d{2}-\d{2}\b")


def stop(m):
    sys.exit("Помилка: " + m)


def wrap(s, n):
    out, cur = [], ""
    for w in s.split():
        if cur and len(cur) + 1 + len(w) > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return out + [cur] if cur else out or [""]


# ---------- дерево ----------
def tree_svg(t):
    cards = {c["id"]: c for c in t["cards"]}
    if len(cards) != len(t["cards"]):
        stop("у tree.json повторюється id картки")
    if t["root"] not in cards:
        stop("root у tree.json не знайдено серед cards")

    def get(i, where):
        if i not in cards:
            stop(f"{where}: немає картки «{i}»")
        return cards[i]

    for c in cards.values():
        body = []
        for p in c.get("people", []):
            if p.get("living") and FULL_DATE.search(p["name"] + " " + p.get("sub", "")):
                stop(f"{p['name']}: повну дату живої людини на сторінку не виносимо")
            body.append(("p", p, wrap(p["name"], 27), wrap(p.get("sub", ""), 37)))
        c["_body"] = body
        c["_notes"] = [l for n in c.get("notes", []) for l in wrap(n, 38)]
        c["_title"] = wrap(c["title"], 27) if c.get("title") else []
        c["_h"] = 14 + 18 * len(c["_title"]) + sum(10 + 18 * len(b[2]) + 15 * len(b[3]) for b in body) + \
            (6 + 15 * len(c["_notes"]) if c["_notes"] else 0)
    seen = set()

    def visit(c):
        if c["id"] in seen:
            stop(f"картка «{c['id']}» трапляється в дереві двічі")
        seen.add(c["id"])
        c["_side"] = [get(i, c["id"]) for i in c.get("side", [])]
        for s in c["_side"]:
            if s["id"] in seen:
                stop(f"картка «{s['id']}» трапляється в дереві двічі")
            seen.add(s["id"])

    def own(c):
        return CW + len(c["_side"]) * (CW + SIDE)

    def up(c, depth):
        visit(c)
        c["_g"] = -depth
        c["_up"] = [(k, p, get(p["parents"], p["name"])) for k, p in enumerate(c.get("people", [])) if p.get("parents")]
        for _, _, q in c["_up"]:
            up(q, depth + 1)
        c["_w"] = max(own(c), sum(q["_w"] for _, _, q in c["_up"]) + GAP * max(0, len(c["_up"]) - 1))

    def down(c, depth):
        if depth:
            visit(c)
            c["_g"] = depth
        c["_dn"] = []
        for k in c.get("children", []):
            k = k if isinstance(k, dict) else {"id": k}
            q = get(k["id"], c["id"])
            down(q, depth + 1)
            c["_dn"].append((k.get("status", ""), q))
        c["_dw"] = max(own(c), sum(q["_dw"] for _, q in c["_dn"]) + GAP * max(0, len(c["_dn"]) - 1))

    root = cards[t["root"]]
    up(root, 0)
    down(root, 0)
    lost = set(cards) - seen
    if lost:
        stop("картки не під'єднано до дерева: " + ", ".join(sorted(lost)))

    def place(c, x, w, outer):
        """Картка посередині ділянки; бічні картки (брати, сестри) — зовні від прямої лінії."""
        o = own(c)
        x0 = x + (w - o) / 2
        side = c["_side"]
        if outer == "left":
            for i, s in enumerate(side):
                s["_x"] = x0 + i * (CW + SIDE)
            c["_x"] = x0 + len(side) * (CW + SIDE)
        else:
            c["_x"] = x0
            for i, s in enumerate(side):
                s["_x"] = x0 + (i + 1) * (CW + SIDE)
        for s in side:
            s["_g"] = c["_g"]

    def lay_up(c, x, w, outer):
        place(c, x, w, outer)
        tot = sum(q["_w"] for _, _, q in c["_up"]) + GAP * max(0, len(c["_up"]) - 1)
        cx = x + (w - tot) / 2
        for k, _, q in c["_up"]:
            lay_up(q, cx, q["_w"], "left" if (outer == "left" or (c is root and k == 0)) else "right")
            cx += q["_w"] + GAP

    def lay_dn(c, x, w):
        if c is not root:
            place(c, x, w, "right")
        tot = sum(q["_dw"] for _, q in c["_dn"]) + GAP * max(0, len(c["_dn"]) - 1)
        cx = x + (w - tot) / 2
        for _, q in c["_dn"]:
            lay_dn(q, cx, q["_dw"])
            cx += q["_dw"] + GAP

    left = 132
    W0 = max(root["_w"], root["_dw"])
    lay_up(root, left + (W0 - root["_w"]) / 2, root["_w"], "right")
    lay_dn(root, root["_x"] + CW / 2 - root["_dw"] / 2, root["_dw"])
    allc = [cards[i] for i in seen]
    shift = left - min(c["_x"] for c in allc)
    for c in allc:
        c["_x"] += max(0, shift)
    W = max(c["_x"] for c in allc) + CW + 24
    gens = sorted({c["_g"] for c in allc})
    y, Y = 34, {}
    for g in gens:
        Y[g] = y
        y += max(c["_h"] for c in allc if c["_g"] == g) + VGAP
    H = y - VGAP + 24
    o = [f'<svg class="tree" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" role="img" aria-label="Родинне дерево">',
         f'<rect width="{W:.0f}" height="{H:.0f}" rx="18" fill="#fbfaf6"/>',
         f'<path d="M112 24V{H - 18:.0f}" stroke="#a9b88f" stroke-width="3"/>']
    for g in gens:
        lab = t.get("generations", {}).get(str(g), {})
        o.append(f'<circle cx="112" cy="{Y[g] + 24}" r="6" fill="#fff" stroke="#5f7d45" stroke-width="2.4"/>'
                 f'<text x="100" y="{Y[g] + 22}" text-anchor="end" class="yr">{escape(lab.get("years", ""))}</text>'
                 f'<text x="100" y="{Y[g] + 38}" text-anchor="end" class="gl">{escape(lab.get("label", ""))}</text>')

    def link(a, b, bx, hyp):
        sx, sy, ey = a["_x"] + CW / 2, Y[a["_g"]] + a["_h"], Y[b["_g"]]
        o.append(f'<path d="M{sx:.0f} {sy}V{ey - 22}H{bx:.0f}V{ey}" fill="none" stroke="#6f5a45" stroke-width="3" '
                 f'stroke-linejoin="round"{DASH if hyp else ""}/>')
    DASH = ' stroke-dasharray="3 8" stroke-linecap="round"'
    for c in allc:
        n = max(1, len(c.get("people", [])))
        for k, p, q in c.get("_up", []):
            link(q, c, c["_x"] + CW * (k + .5) / n, p.get("parents_status") in GUESS)
        for st, q in c.get("_dn", []):
            link(c, q, q["_x"] + CW / (2 * max(1, len(q.get("people", [])))), st in GUESS)
    for c in allc:
        x, y0, hyp = c["_x"], Y[c["_g"]], c.get("status") in GUESS
        tag = "a" if c.get("href") else "g"
        o.append(f'<{tag}' + (f' href="{escape(c["href"], True)}"' if tag == "a" else "") + '>'
                 f'<rect x="{x:.0f}" y="{y0}" width="{CW}" height="{c["_h"]}" rx="12" fill="{"#fffdf4" if hyp else "#fff"}" '
                 f'stroke="{"#b9a77a" if hyp else "#cfc8b8"}" stroke-width="1.6"{DASH2 if hyp else ""}/>')
        cy, base = y0 + 8, COL.get(c.get("line", "own"), COL["own"])
        for l in c["_title"]:
            cy += 18
            o.append(f'<text x="{x + 18:.0f}" y="{cy}" class="nm">{escape(l)}</text>')
        for _, p, nm, sub in c["_body"]:
            col = COL.get(p.get("line") or c.get("line", "own"), base)
            h = 18 * len(nm) + 15 * len(sub)
            o.append(f'<rect x="{x + 6:.0f}" y="{cy + 4}" width="5" height="{h}" rx="2" fill="{col}"/>')
            for l in nm:
                cy += 18
                o.append(f'<text x="{x + 18:.0f}" y="{cy}" class="nm">{escape(l)}</text>')
            for l in sub:
                cy += 15
                o.append(f'<text x="{x + 18:.0f}" y="{cy}" class="sb">{escape(l)}</text>')
            cy += 10
        for l in c["_notes"]:
            cy += 15
            o.append(f'<text x="{x + 18:.0f}" y="{cy}" class="sb">{escape(l)}</text>')
        o.append(f"</{tag}>")
    return "".join(o) + "</svg>"


DASH2 = ' stroke-dasharray="6 4"'

# ---------- карта (контури спрощені; Україна в кордонах 1991 року) ----------
UA = [(23.6,51.6),(25.3,51.95),(27.2,51.6),(29.3,51.4),(30.6,51.3),(30.95,52.05),(32.2,52.1),(33.8,52.35),(34.4,51.8),(35.1,51.2),(35.6,50.4),(37.4,50.4),(38.0,49.9),(39.2,49.85),(40.1,49.6),(39.7,49.0),(40.0,48.3),(39.7,47.85),(38.8,47.85),(38.2,47.1),(37.0,46.85),(35.9,46.65),(35.0,46.1),(35.4,45.3),(36.6,45.45),(36.4,45.05),(35.4,45.0),(34.4,44.75),(33.7,44.4),(33.4,44.6),(33.6,45.1),(32.5,45.35),(33.7,45.95),(33.6,46.1),(31.8,46.25),(32.0,46.6),(31.0,46.6),(30.2,45.85),(29.65,45.2),(28.2,45.45),(28.5,45.55),(29.0,46.0),(29.95,46.4),(29.9,46.8),(29.15,47.45),(29.2,47.95),(27.6,48.45),(26.6,48.25),(25.0,47.75),(22.9,47.95),(22.15,48.4),(22.6,49.1),(22.7,49.6),(24.1,50.85)]
BLACK = [(28,45.2),(29.7,45.3),(30.7,46.5),(31.6,46.6),(33.6,46.1),(32.5,45.4),(33.6,44.5),(35.4,45),(36.5,45.3),(37.8,44.7),(39.7,43.6),(41.6,41.7),(38,40.9),(35,42),(31,41.2),(29,41.2),(28,42)]
AZOV = [(34.9,46.2),(36.8,46.8),(38.2,47.1),(39.3,47.1),(38,46.1),(37.4,45.4),(36.5,45.4),(35.4,45.3)]
DNIPRO = [(30.6,51.5),(30.5,50.4),(32,49.4),(33.5,49),(35.05,48.46),(35.2,47.8),(33.4,46.8),(32,46.6)]
CITIES = [("Київ",30.52,50.45),("Львів",24.03,49.84),("Одеса",30.73,46.48),("Харків",36.23,49.99),("Дніпро",35.05,48.46),("Чернівці",25.94,48.29)]


def km(a, b):
    p, q = math.radians(a["lat"]), math.radians(b["lat"])
    c = math.sin(p) * math.sin(q) + math.cos(p) * math.cos(q) * math.cos(math.radians(a["lon"] - b["lon"]))
    d = 6371 * math.acos(max(-1, min(1, c)))
    return round(d, -2 if d > 600 else -1)


def map_svg(m):
    W, H, m0 = 986, 667, 30
    x0, x1, y0, y1 = 21.5, 44.5, 43.8, 53.8
    pr = lambda lo, la: ((lo - x0) / (x1 - x0) * W, (y1 - la) / (y1 - y0) * H)
    poly = lambda l: " ".join("%.0f,%.0f" % pr(*q) for q in l)
    pt = {p["id"]: p for p in m["points"]}
    for p in pt.values():
        x, y = pr(p["lon"], p["lat"])
        p["_far"] = not (0 <= x <= W and 0 <= y <= H)
        p["_x"], p["_y"] = min(W - m0, max(m0, x)), min(H - 46, max(m0 + 30, y))
    far = sorted((p for p in pt.values() if p["_far"]), key=lambda p: p["_y"])
    for a, b in zip(far, far[1:]):  # далекі місця одного краю не накладаються
        if abs(a["_x"] - b["_x"]) < 150 and b["_y"] - a["_y"] < 60:
            b["_y"] = a["_y"] + 60
    txt = lambda x, y, s, c, an="middle": f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{an}" class="{c}">{escape(s)}</text>'
    o = [f'<svg class="map" viewBox="0 0 {W} {H}" role="img" aria-label="Карта переїздів родини"><defs>']
    for k, c in COL.items():
        o.append(f'<marker id="m-{k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>')
    o.append(f'</defs><rect width="{W}" height="{H}" fill="#f3eee4"/>')
    for s in (BLACK, AZOV):
        o.append(f'<polygon points="{poly(s)}" fill="#c5dbe8" stroke="#8fb8d0"/>')
    o.append(f'<polygon points="{poly(UA)}" fill="#fbf3cf" stroke="#8a7a4a" stroke-width="2" stroke-linejoin="round"/>'
             f'<polyline points="{poly(DNIPRO)}" fill="none" stroke="#8fb8d0" stroke-width="2.5"/>')
    o.append(txt(*pr(28, 49.35), "Україна", "big"))
    for n, lo, la in CITIES:
        if all(math.dist(pr(lo, la), (p["_x"], p["_y"])) > 34 for p in pt.values()):
            x, y = pr(lo, la)
            o.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="3" fill="#625d5a"/>' + txt(x, y - 8, n, "ct"))
    lst, used = [], []
    for n, v in enumerate(m["moves"], 1):
        for e in ("from", "to"):
            if v[e] not in pt:
                stop(f"map.json: немає точки «{v[e]}»")
        a, b, k = pt[v["from"]], pt[v["to"]], v.get("line", "own")
        dx, dy = b["_x"] - a["_x"], b["_y"] - a["_y"]
        d = math.hypot(dx, dy) or 1
        ux, uy, bend = dx / d, dy / d, v.get("bend", 30)
        sx, sy, ex, ey = a["_x"] + ux * 9, a["_y"] + uy * 9, b["_x"] - ux * 12, b["_y"] - uy * 12
        qx, qy = (sx + ex) / 2 - uy * bend, (sy + ey) / 2 + ux * bend
        hyp = v.get("status") in GUESS
        o.append(f'<path d="M{sx:.0f} {sy:.0f}Q{qx:.0f} {qy:.0f} {ex:.0f} {ey:.0f}" fill="none" stroke="{COL[k]}" stroke-width="3" marker-end="url(#m-{k})"{" stroke-dasharray=%s" % chr(34) + "8 6" + chr(34) if hyp else ""}/>')
        for u in (.5, .38, .62, .28, .72):  # номер стрілки там, де не накриває інший номер чи точку
            nx = (1 - u) ** 2 * sx + 2 * u * (1 - u) * qx + u * u * ex
            ny = (1 - u) ** 2 * sy + 2 * u * (1 - u) * qy + u * u * ey
            if d < 100:  # коротка стрілка: номер поруч, а не поверх неї
                nx, ny = nx - uy * 20, ny + ux * 20
            if all(math.dist((nx, ny), z) > 27 for z in used + [(p["_x"], p["_y"]) for p in pt.values()]):
                break
        used.append((nx, ny))
        o.append(f'<circle cx="{nx:.0f}" cy="{ny:.0f}" r="12" fill="{COL[k]}"/><text x="{nx:.0f}" y="{ny + 5:.0f}" text-anchor="middle" font-size="14" font-weight="700" fill="#fff">{n}</text>')
        lst.append(f'<li><b>{escape(v["who"])}</b>: {escape(a["name"])} → {escape(b["name"])}, {escape(v.get("when", "рік невідомий"))}'
                   f' (≈ {km(a, b):.0f} км по прямій){" — <i>імовірно</i>" if hyp else ""}. {escape(v.get("note", ""))}</li>')
    for p in pt.values():
        x, y = p["_x"], p["_y"]
        an = p.get("anchor") or ("end" if x > W - 150 else "start" if x < 150 else "middle")
        tx = x + {"end": -12, "start": 12, "middle": 0}[an]
        near = [q for q in pt.values() if q is not p and abs(q["_x"] - x) < 110 and 0 <= q["_y"] - y < 70]
        if p["_far"] or near:  # підпис над точкою: знизу інше місце або стрілка
            ty, tx = y + p.get("dy", -28 if p.get("sub") else -13), (x if an == "middle" else x + (14 if an == "end" else -14))
        else:
            ty = y + (p.get("dy", 26) if an == "middle" else p.get("dy", -2))
        o.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="6" fill="{COL[p.get("line", "own")]}" stroke="#fff" stroke-width="2"/>'
                 + txt(tx, ty, p["name"] + (" (за краєм карти)" if p["_far"] else ""), "pn", an) + (txt(tx, ty + 15, p["sub"], "ct", an) if p.get("sub") else ""))
    return "".join(o) + "</svg>", "<ol>" + "".join(lst) + "</ol>"


# ---------- текст ----------
def inline(s, base):
    s = escape(s, quote=False)

    def img(m):
        f = (base / m[2]).resolve()
        if base.resolve() not in f.parents or not f.is_file():
            stop(f"зображення «{m[2]}» має лежати в папці web-report")
        mt = mimetypes.guess_type(f.name)[0] or "image/jpeg"
        return (f'<figure><img src="data:{mt};base64,{base64.b64encode(f.read_bytes()).decode()}" alt="{escape(m[1], True)}">'
                f"<figcaption>{m[1]}</figcaption></figure>")
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", img, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|#[^)\s]+)\)", lambda m: f'<a href="{escape(m[2].replace("&amp;", "&"), True)}">{m[1]}</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    for k, t in (("доведено", "ok"), ("одне джерело", "one"), ("імовірно", "may"), ("суперечить", "no")):
        s = s.replace(f"[{k}]", f'<span class="st {t}">{k}</span>')
    return s


def md(text, base):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    out, toc, buf, mode, n = [], [], [], None, 0

    def flush():
        nonlocal buf, mode
        if mode == "p":
            t = inline(" ".join(buf), base)
            out.append(t if t.startswith("<figure") else f"<p>{t}</p>")
        elif mode == "q":
            out.append(f'<p class="detail"><b class="dl">Деталь</b>{inline(" ".join(buf), base)}</p>')
        elif mode in ("ul", "ol"):
            out.append(f"<{mode}>" + "".join(f"<li>{inline(b, base)}</li>" for b in buf) + f"</{mode}>")
        elif mode == "t":
            rows = [[inline(c.strip(), base) for c in r.strip().strip("|").split("|")] for r in buf if not re.fullmatch(r"[\s|:\-]+", r)]
            if rows:
                out.append('<div class="tw"><table><tr>' + "".join(f"<th>{c}</th>" for c in rows[0]) + "</tr>" +
                           "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows[1:]) + "</table></div>")
        buf, mode = [], None

    for line in text.splitlines() + [""]:
        h = re.match(r"(#{1,3})\s+(.*?)(?:\s*\{#([\w-]+)\})?\s*$", line)
        li = re.match(r"\s*(?:([-*])|\d+[.)])\s+(.*)", line)
        q = re.match(r"\s*>\s?(?:Деталь:\s*)?(.*)", line)
        new = "h" if h else "q" if q else "t" if line.lstrip().startswith("|") else ("ul" if li[1] else "ol") if li else "p" if line.strip() else None
        if new != mode or new in ("h", None):
            flush()
        if new == "h":
            n += 1
            lv, hid = len(h[1]) + 1, h[3] or f"s{n}"
            out.append(f'<h{lv} id="{hid}">{inline(h[2], base)}</h{lv}>')
            if lv == 2:
                toc.append(f'<li><a href="#{hid}">{escape(h[2])}</a></li>')
        elif new:
            mode = new
            buf.append(q[1].strip() if new == "q" else li[2] if li else line.strip())
    return "\n".join(out), "".join(toc)


CSS = """:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#eeeae6;color:#242323;font:17px/1.7 Georgia,"Times New Roman","Noto Serif",serif}
main{max-width:1080px;margin:24px auto;background:#fff;padding:36px 44px;border-top:7px solid #242323}h1{font-weight:400;font-size:clamp(2rem,5vw,3.4rem);line-height:1.1;margin:0 0 12px}
h2{font-weight:400;font-size:1.7rem;margin:2.2em 0 .5em;border-bottom:1px solid #d5cfca;padding-bottom:.25em}h3{font-size:1.2rem;margin:1.6em 0 .3em}h4{margin:1.2em 0 .2em}
a{color:#812f34;text-underline-offset:3px}figure{margin:1.2em 0}figure img{max-width:100%;max-height:620px;border:1px solid #d5cfca}figcaption,.key{font:14px/1.6 system-ui,sans-serif;color:#625d5a}
.scroll,.tw{overflow-x:auto;-webkit-overflow-scrolling:touch}.tree{display:block;font-family:system-ui,sans-serif;max-width:none}.map{display:block;width:100%;height:auto;border:1px solid #d5cfca;border-radius:10px;font-family:system-ui,sans-serif}
svg a{text-decoration:none}.nm{font-size:15px;font-weight:700;fill:#23221f}.sb,.gl,.ct{font-size:12px;fill:#625d5a}.yr{font-size:14px;font-weight:700;fill:#3b552b}.big{font-size:20px;fill:#a49a8a}.pn{font-size:14px;font-weight:700;fill:#242323}
.pn,.ct{stroke:#fff;stroke-width:3.5px;paint-order:stroke}table{border-collapse:collapse;width:100%;font:15px/1.5 system-ui,sans-serif}th,td{border-bottom:1px solid #d5cfca;padding:8px 10px;text-align:left;vertical-align:top}
.st{font:600 12px/1 system-ui,sans-serif;padding:3px 7px;border-radius:9px;white-space:nowrap}.ok{background:#eaf2e9;color:#285d39}.one{background:#eaf0f7;color:#344f70}.may{background:#faf0d9;color:#725011}.no{background:#f8e9e7;color:#842f34}
.detail{margin:14px 0 18px;padding:10px 14px;border-left:3px solid #812f34;background:#f8efed;border-radius:0 8px 8px 0}.dl{display:block;font:600 12px/1.4 system-ui,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:#812f34}
@media(max-width:640px){main{margin:0;padding:22px 16px}}@media print{body{background:#fff}main{margin:0;padding:0;border:0}.tree{width:100%;height:auto}h2,h3{break-after:avoid}figure,tr{break-inside:avoid}}"""


def browser():
    import shutil
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if Path(p).exists():
            return p
    for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge", "chrome"):
        if shutil.which(n):
            return shutil.which(n)
    return None


def pdf(html):
    """Друк сторінки в PDF через браузер без вікна; нічого не надсилає в мережу."""
    import subprocess, tempfile
    b = browser()
    if not b:
        stop("для PDF потрібен Chrome, Chromium або Edge; без нього відкрийте index.html і натисніть «Друк → Зберегти як PDF»")
    out = html.with_name("rodyna.pdf")
    with tempfile.TemporaryDirectory() as prof:
        r = subprocess.run([b, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer",
                            "--print-to-pdf-no-header", f"--print-to-pdf={out}", html.resolve().as_uri()],
                           capture_output=True, text=True, timeout=180)
    if not out.exists() or out.stat().st_size < 2000:
        stop("PDF не вийшов: " + (r.stderr or "")[-300:])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--title")
    ap.add_argument("--force", action="store_true", help="затерти index.html, зроблений не цим скриптом")
    ap.add_argument("--pdf", action="store_true", help="ще й PDF для друку (потрібен Chrome, Chromium або Edge)")
    a = ap.parse_args()
    w = Path(a.dir).expanduser() / "web-report"
    try:
        tree = json.loads((w / "tree.json").read_text(encoding="utf-8"))
        mp = json.loads((w / "map.json").read_text(encoding="utf-8")) if (w / "map.json").exists() else None
        rep = (w / "report.md").read_text(encoding="utf-8")
    except FileNotFoundError as e:
        stop(f"немає {e.filename}")
    except json.JSONDecodeError as e:
        stop(f"зіпсований JSON: {e}")
    body, toc = md(rep, w)
    title = a.title or tree.get("title", "Наша родина")
    s = [f'<!doctype html><html lang="{escape(tree.get("lang", "uk"))}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><meta name="generator" content="ukrainian-family-research page.py">'
         f"<title>{escape(title)}</title><style>{CSS}</style></head><body><main><h1>{escape(title)}</h1>",
         '<h2 id="tree">Родинне дерево</h2><div class="scroll" tabindex="0">' + tree_svg(tree) + '</div><p class="key">Згори предки, внизу діти. '
         'Ліворуч лінія батька (теракотова), праворуч лінія матері (синя). Суцільна лінія: є документ або свідчення родини. Пунктир: імовірно, ще не доведено. Роки ліворуч приблизні.</p>']
    if mp and mp.get("moves"):
        svg, lst = map_svg(mp)
        s.append('<h2 id="map">Хто, коли й звідки приїхав</h2><figure>' + svg + "<figcaption>Україна в кордонах 1991 року, контури спрощено. "
                 "Стрілки: теракотові — лінія батька, сині — лінія матері.</figcaption></figure>" + lst)
    if toc:
        s.append('<nav><h2 id="toc">Зміст</h2><ol>' + toc + "</ol></nav>")
    s.append(body + "</main><script>document.querySelectorAll('.scroll').forEach(e=>{e.scrollLeft=(e.scrollWidth-e.clientWidth)/2})</script></body></html>")
    out = w / "index.html"
    if out.exists() and "ukrainian-family-research page.py" not in out.read_text(encoding="utf-8", errors="ignore")[:3000] and not a.force:
        stop(f"{out} зроблено не цим скриптом (вручну чи іншим скілом). Щоб не затерти, перейменуйте його або запустіть із --force")
    out.write_text("\n".join(s), encoding="utf-8")
    if a.pdf:
        print(pdf(out))
    print(out)
    if "вигаданий приклад" in rep or tree.get("example"):
        print("УВАГА: на сторінці ще є вигаданий приклад із шаблону.")


if __name__ == "__main__":
    main()
