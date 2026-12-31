#!/usr/bin/env python3
"""Будує output/tree.html, output/tree.ged і output/what_to_find.html з data/tree.json.

Запуск з кореня проєкту:   python tools/build.py
Потрібен лише Python 3 (без додаткових бібліотек).
"""
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import BASE, TEMPLATES  # noqa: E402
from model import birth_families, check, link_type, registry_problems  # noqa: E402

DATA = os.path.join(BASE, "data", "tree.json")
REG = os.path.join(BASE, "data", "book_registry.csv")
OUT_DIR = os.path.join(BASE, "output")
OUT_HTML = os.path.join(OUT_DIR, "tree.html")
OUT_GED = os.path.join(OUT_DIR, "tree.ged")

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


# ---------------------------------------------------------------- dates
def ged_date(s, calendar=None):
    """'1908-06-11' -> '11 JUN 1908'; '~1874' -> 'ABT 1874'; '1902..1905' -> 'BET 1902 AND 1905'."""
    if not s:
        return None
    s = s.strip()
    if ".." in s:
        a, b = s.split("..", 1)
        return f"BET {ged_date(a, calendar)} AND {ged_date(b, calendar)}"
    prefix = ""
    if s[0] == "~":
        prefix, s = "ABT ", s[1:]
    elif s[0] == "<":
        prefix, s = "BEF ", s[1:]
    elif s[0] == ">":
        prefix, s = "AFT ", s[1:]
    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", s)
    if not m or m[2] and not 1 <= int(m[2]) <= 12:
        return f"({s})"   # незрозумілу дату GEDCOM дозволяє лише як фразу в дужках
    if calendar == "julian":
        prefix += "@#DJULIAN@ "
    y, mo, dd = m.groups()
    parts = []
    if dd:
        parts.append(str(int(dd)))
    if mo:
        parts.append(MONTHS[int(mo) - 1])
    parts.append(y)
    return prefix + " ".join(parts)


# ---------------------------------------------------------------- gedcom
def ged_lines(level, tag, value=None):
    """Рядок GEDCOM з розбиттям довгого тексту на CONC/CONT."""
    out = []
    if value is None or value == "":
        return [f"{level} {tag}"]
    chunks = str(value).split("\n")
    first = True
    for chunk in chunks:
        pieces = [chunk[i:i + 200] for i in range(0, len(chunk), 200)] or [""]
        for j, piece in enumerate(pieces):
            if first:
                out.append(f"{level} {tag} {piece}")
                first = False
            elif j == 0:
                out.append(f"{level + 1} CONT {piece}")
            else:
                out.append(f"{level + 1} CONC {piece}")
    return out


QUAY = {"archive": 3, "index": 2, "monument": 2, "photo": 1, "family": 1}   # надійність джерела за GEDCOM
PEDI = {"birth": "birth", "adopted": "adopted", "foster": "foster"}
WHO = {"both": "з батьками", True: "з батьками", "father": "з батьком", "mother": "з матір'ю"}


def build_gedcom(d):
    people = {p["id"]: p for p in d["people"]}
    sources = {s["id"]: s for s in d["sources"]}
    places = d.get("places", {})
    fams = d["families"]

    def place(name):
        return places.get(name, {}).get("full", name)

    def cite(level, sid):
        s = sources.get(sid)
        if not s:
            return []
        L = [f"{level} SOUR @{sid}@"]
        page = []
        if s.get("entry"):
            page.append(f"запис № {s['entry']}")
        if s.get("image_no"):
            page.append(f"FamilySearch, зображення {s['image_no']}")
        if page:
            L.append(f"{level + 1} PAGE {', '.join(page)}")
        if s.get("kind") in QUAY:
            L.append(f"{level + 1} QUAY {QUAY[s['kind']]}")
        return L

    def event(tag, ev, extra_date_key=None):
        L = [f"1 {tag}" if ev.get("date") or ev.get("place") else f"1 {tag} Y"]   # Y — подія була, подробиць немає
        if ev.get("date"):
            L.append(f"2 DATE {ged_date(ev['date'], ev.get('calendar'))}")
        if ev.get("place"):
            L.append(f"2 PLAC {place(ev['place'])}")
        if ev.get("house"):
            L.append(f"2 ADDR хата № {ev['house']}")
        if ev.get("cause"):
            L.append(f"2 CAUS {ev['cause']}")
        if ev.get("age"):
            L += ged_lines(2, "NOTE", f"Вік: {ev['age']}")
        if ev.get("note"):
            L += ged_lines(2, "NOTE", ev["note"])
        for sid in ev.get("sources", []):
            L += cite(2, sid)
        return L

    def family_links(pid):
        L = [f"1 FAMS @{f['id']}@" for f in fams if pid in (f.get("husband"), f.get("wife"))]
        for f in fams:
            if pid not in f.get("children", []):
                continue
            link, kind = (f.get("child_links") or {}).get(pid) or {}, link_type(f, pid)
            L.append(f"1 FAMC @{f['id']}@")
            if kind in PEDI:
                L.append(f"2 PEDI {PEDI[kind]}")
            else:
                L.append("2 NOTE Вітчим або мачуха")
            if link.get("probable"):
                L.append("2 STAT challenged")
                # окрема примітка людини: частина програм відкидає підрядки FAMC
                why = f": {link['note']}" if link.get("note") else ""
                L += ged_lines(1, "NOTE", f"ЙМОВІРНО, НЕ ДОВЕДЕНО: зв'язок {WHO[link['probable']]} ({f['id']}){why}")
        return L

    out = [
        "0 HEAD",
        "1 SOUR RODOVID_BUILD",
        "2 NAME build.py",
        "1 GEDC",
        "2 VERS 5.5.1",
        "2 FORM LINEAGE-LINKED",
        "1 CHAR UTF-8",
        "1 LANG Ukrainian",
        "1 SUBM @U1@",
        "0 @U1@ SUBM",
        "1 NAME Родовід",
    ]

    for p in d["people"]:
        pid = p["id"]
        out.append(f"0 @{pid}@ INDI")
        given = " ".join(x for x in [p.get("given", ""), p.get("patronymic", "")] if x)
        out.append(f"1 NAME {given} /{p.get('surname', '')}/")
        if p.get("given"):
            out.append(f"2 GIVN {p['given']}")
        if p.get("surname"):
            out.append(f"2 SURN {p['surname']}")
        if p.get("latin"):
            out.append(f"1 NAME {p['latin']}")
            out.append("2 TYPE aka")
        if p.get("alias_surname"):
            out.append(f"1 NAME {given} /{p['alias_surname']}/")
            out.append("2 TYPE aka")
        for mn in p.get("married_names", []):
            out.append(f"1 NAME {p.get('given', '')} /{mn}/")
            out.append("2 TYPE married")
        out.append(f"1 SEX {p.get('sex', 'U')}")
        b = p.get("birth")
        if b:
            out += event("BIRT", b)
            if b.get("baptism"):
                out += event("CHR", {"date": b["baptism"], "calendar": b.get("calendar"), "place": b.get("place"), "sources": b.get("sources", [])})
        dth = p.get("death")
        if dth is not None:
            out += event("DEAT", dth)
            if dth.get("burial"):
                out += event("BURI", {"date": dth["burial"], "calendar": dth.get("calendar"), "place": dth.get("place"), "sources": dth.get("sources", [])})
        if p.get("occupation"):
            out.append(f"1 OCCU {p['occupation']}")
        for n in p.get("notes", []):
            out += ged_lines(1, "NOTE", n)
        for sid in p.get("sources", []):
            out += cite(1, sid)
        out += family_links(pid)

    for f in fams:
        out.append(f"0 @{f['id']}@ FAM")
        if f.get("husband"):
            out.append(f"1 HUSB @{f['husband']}@")
        if f.get("wife"):
            out.append(f"1 WIFE @{f['wife']}@")
        for c in f.get("children", []):
            out.append(f"1 CHIL @{c}@")
        m = f.get("marriage")
        if m:
            out += event("MARR", m)
        for sid in f.get("sources", []):
            out += cite(1, sid)

    for s in d["sources"]:
        out.append(f"0 @{s['id']}@ SOUR")
        out += ged_lines(1, "TITL", s["title"])
        note = []
        if s.get("url"):
            note.append(s["url"])
        if s.get("image_no"):
            note.append(f"FamilySearch, зображення {s['image_no']}")
        if s.get("transcription"):
            note.append(f"Розшифровка: {s['transcription']}")
        if s.get("note"):
            note.append(s["note"])
        if note:
            out += ged_lines(1, "NOTE", "\n".join(note))
        for img in s.get("images", []):
            out.append("1 OBJE")
            out.append(f"2 FILE ../{img}")   # шлях від output/ до кореня проєкту
            out.append(f"3 FORM {os.path.splitext(img)[1].lstrip('.').lower() or 'png'}")

    out.append("0 TRLR")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- html
def build_html(d):
    template_path = os.path.join(TEMPLATES, "tree.html")
    with open(template_path, encoding="utf-8") as fh:
        tpl = fh.read()
    import datetime
    d = dict(d); d["project"] = dict(d["project"])
    d["project"]["updated"] = datetime.date.fromtimestamp(os.path.getmtime(DATA)).isoformat()
    payload = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("/*__DATA__*/null", payload).replace("__TITLE__", d["project"].get("title", "Родовід"))


def validate(d):
    problems = check(d)
    # пряма лінія: «імовірно» в примітках дитини без рішення щодо зв'язку з батьками
    rx = re.compile(r"імовірн|ймовірн|ототож|не доведено", re.I)
    pf = birth_families(d)
    P = {p["id"]: p for p in d["people"]}
    anc, st = set(), [d["project"].get("root")]
    while st:
        x = st.pop()
        if not x or x in anc:
            continue
        anc.add(x)
        f = pf.get(x)
        if f:
            st += [f.get("husband"), f.get("wife")]
    for c in sorted(anc - {d["project"].get("root")}):
        f = pf.get(c)
        if f and c in P and rx.search(" ".join(P[c].get("notes", []))) and "probable" not in ((f.get("child_links") or {}).get(c) or {}):
            problems.append(f"{c}: у примітках «імовірно/ототожнення», а зв'язок із батьками ({f['id']}) не оцінено — child_links: probable або false з поясненням")
    for s in d["sources"]:
        for img in s.get("images", []):
            if not os.path.exists(os.path.join(BASE, img)):
                problems.append(f"{s['id']}: немає файлу {img}")
    if os.path.exists(REG):
        with open(REG, encoding="utf-8-sig", newline="") as fh:
            problems += registry_problems(csv.DictReader(fh, delimiter=";"))
    return problems


def main():
    try:
        with open(DATA, encoding="utf-8") as fh:
            d = json.load(fh)
    except json.JSONDecodeError as e:
        raise SystemExit(f"УВАГА: data/tree.json не читається: рядок {e.lineno}, стовпчик {e.colno}. Найчастіше там зайва або пропущена кома чи лапка.")
    problems = validate(d)
    for pr in problems:
        print("УВАГА:", pr, file=sys.stderr)
    if any("власним предком" in x or "невідома " in x or "project.root" in x for x in problems):
        raise SystemExit("Дерево не зібрано: спершу виправ помилки вище.")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_GED, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(build_gedcom(d))
    with open(OUT_HTML, "w", encoding="utf-8") as fh:
        fh.write(build_html(d))
    from search_tool import write as write_search
    out_dash = write_search()
    print(f"Готово: осіб {len(d['people'])}, родин {len(d['families'])}, джерел {len(d['sources'])}.")
    print(f"  {OUT_HTML}\n  {OUT_GED}\n  {out_dash}")


if __name__ == "__main__":
    main()
