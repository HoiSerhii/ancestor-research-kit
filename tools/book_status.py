"""Сторінка «Які книги прочитано» (output/book_status.html) і короткий підсумок (output/status.md).

Запуск з кореня проєкту:  python tools/book_status.py
Джерела: data/book_registry.csv, data/open_questions.csv, ймовірні зв'язки з data/tree.json.
Стан бере з колонок «стан» і «хто_читав» (значення — в AGENTS.md). Рядки однієї справи зводить в одну книгу.
"""
import collections
import csv
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import BASE, TEMPLATES  # noqa: E402
from model import birth_families, registry_problems  # noqa: E402

REG = os.path.join(BASE, "data", "book_registry.csv")
TPL = os.path.join(TEMPLATES, "book_status.html")
OUT = os.path.join(BASE, "output", "book_status.html")
QUESTIONS = os.path.join(BASE, "data", "open_questions.csv")
TREE = os.path.join(BASE, "data", "tree.json")
MD = os.path.join(BASE, "output", "status.md")
Q_STATES = ["відкрите", "відкладено", "онлайн вичерпано", "закрито"]
STATES = ["повністю", "наше село", "частково", "вибірково", "не читано", "не знайдено", "не потрібно"]


def access(rows):
    """Де книгу можна прочитати: найпростіший з відомих способів."""
    where = " ".join(r["де_онлайн"] for r in rows if "лише картки" not in r["де_онлайн"])
    if "Архіум" in where:
        return "Архіум"
    if "Szukaj" in where or "AGAD" in where:
        return "польські архіви"
    if "FamilySearch" in where:
        return "FamilySearch"
    if any(r["доступ"].lower().startswith("онлайн") for r in rows):
        return "інше онлайн"
    if any(r["доступ"].lower() == "лише запит" for r in rows):
        return "запит в архів"
    if any(r["доступ"].lower() == "не знайдено" for r in rows):
        return "книгу не знайдено"
    return "невідомо"


def book_state(parts):
    st = {p["st"] for p in parts}
    if st == {"не потрібно"}:
        return "не потрібно"
    st.discard("не потрібно")
    if st == {"не знайдено"}:
        return "не знайдено"
    if st == {"повністю"}:
        return "повністю"
    if st <= {"повністю", "наше село"}:
        return "наше село"
    if st & {"повністю", "наше село", "частково"}:
        return "частково"
    return "вибірково" if "вибірково" in st else "не читано"


def load():
    with open(REG, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    for x in registry_problems(rows):
        print("УВАГА:", x, file=sys.stderr)
    rows = [r for r in rows if None not in r and None not in r.values()]
    groups = collections.OrderedDict()
    for i, r in enumerate(rows):
        if r["стан"] not in STATES:
            raise SystemExit(f"УВАГА: рядок {i + 2}: невідомий стан «{r['стан']}»")
        key = (r["архів"], r["фонд"], r["опис"], r["справа"]) if r["справа"] else i
        groups.setdefault(key, []).append(r)
    books = []
    for rs in groups.values():
        parts = {}
        for r in rs:
            p = parts.setdefault((r["тип_книги"], r["село_в_базі"], r["стан"], r["переглянуто"]), {
                "t": r["тип_книги"], "v": r["село_в_базі"] or r["парафія"], "a": r["роки_від"], "b": r["роки_до"],
                "st": r["стан"], "who": r["хто_читав"], "seen": r["переглянуто"], "note": r["примітка"]})
            p["a"], p["b"] = min(p["a"], r["роки_від"]), max(p["b"], r["роки_до"])
        parts = list(parts.values())
        who = []
        for p in parts:
            who += [w for w in p["who"].split(", ") if w and w not in who]
        f = rs[0]
        years = [y for p in parts for y in (p["a"], p["b"]) if y.isdigit()]
        books.append({
            "code": " ".join(x for x in (f["архів"], "-".join(x for x in (f["фонд"], f["опис"], f["справа"]) if x)) if x)
                    or ("книгу не знайдено" if f["стан"] == "не знайдено" else "шифр невідомий"),
            "url": next((r["посилання"] for r in rs if r["посилання"].startswith("http")), ""),
            "vs": sorted({p["v"] for p in parts}), "rite": f["обряд"],
            "a": min(years, default=""), "b": max(years, default=""),
            "st": book_state(parts), "who": ", ".join(who), "acc": access(rs), "parts": parts})
    return books


def questions():
    with open(QUESTIONS, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    seen = set()
    for r in rows:
        if None in r or None in r.values():
            raise SystemExit(f"УВАГА: open_questions.csv, {r['id']}: не та кількість полів (поле з «;» бери в лапки)")
        if r["стан"] not in Q_STATES:
            raise SystemExit(f"УВАГА: open_questions.csv, {r['id']}: невідомий стан «{r['стан']}»")
        if r["id"] in seen:
            raise SystemExit(f"УВАГА: open_questions.csv: повторний номер {r['id']}")
        seen.add(r["id"])
    return rows


def probable_links():
    """Ймовірні зв'язки прямої лінії: їх веде дерево (child_links), у списку питань не дублюємо."""
    with open(TREE, encoding="utf-8") as fh:
        tree = json.load(fh)
    people = {p["id"]: p for p in tree["people"]}
    parents = birth_families(tree)

    def name(i):
        return " ".join(x for x in (people[i]["given"], people[i].get("surname")) if x) if i in people else "невідомо"

    out, seen, queue = [], set(), [tree["project"]["root"]]
    while queue:
        i = queue.pop(0)
        if i in seen:
            continue
        seen.add(i)
        for f in [parents[i]] if i in parents else []:
            pair = [f.get("husband"), f.get("wife")]
            queue += [x for x in pair if x]
            link = f.get("child_links", {}).get(i, {})
            if link.get("probable"):
                out.append(f"{name(i)} ({i}) — батьки {name(pair[0])} і {name(pair[1])} ({f['id']})")
    return out


def summary(books, qs):
    """Короткий підсумок для чату: по селах, що закрито й що лишилося, та відкриті питання."""
    today = datetime.date.today().strftime("%d.%m.%Y")
    out = [f"# Стан дослідження на {today}", "",
           "Складено автоматично (`python tools/book_status.py`), руками не правити. Книги — з `data/book_registry.csv`, "
           "питання — з `data/open_questions.csv`, ймовірні зв'язки — з `data/tree.json`.", "",
           "Книга «прочитано», якщо про це село в ній прочитано все. Перш ніж пропонувати книгу, перевір, що її тут названо непрочитаною.", "",
           "## Книги по селах", ""]
    villages = collections.defaultdict(lambda: collections.defaultdict(list))
    for b in books:
        per = collections.defaultdict(list)
        for p in b["parts"]:
            per[p["v"]].append(p)
        for v, parts in per.items():
            st = book_state(parts)
            years = [y for p in parts for y in (p["a"], p["b"]) if y.isdigit()]
            line = f"{b['code']} ({min(years, default='?')}–{max(years, default='?')}{', ' + st if st in ('частково', 'вибірково') else ''})"
            if st in ("повністю", "наше село"):
                kind = "done"
            elif st in ("не знайдено", "не потрібно"):
                kind = st
            elif b["acc"] in ("запит в архів", "невідомо"):
                kind = "запит"
            else:
                kind = b["acc"]
            villages[v or "село не вказано"][kind].append(line)
    for v in sorted(villages):
        k = villages[v]
        total = sum(len(x) for s, x in k.items() if s not in ("не знайдено", "не потрібно"))
        out.append(f"- **{v}**: прочитано {len(k['done'])} з {total}.")
        for s in ("Архіум", "FamilySearch", "польські архіви", "інше онлайн"):
            if k[s]:
                out.append(f"  - не дочитано, {s}: {'; '.join(k[s])}")
        if k["запит"]:
            out.append(f"  - лише запит в архів: {'; '.join(k['запит'])}")
        if k["не знайдено"]:
            out.append(f"  - прогалин у каталогах: {len(k['не знайдено'])}")
    for st in Q_STATES:
        rows = [q for q in qs if q["стан"] == st]
        if not rows:
            continue
        out += ["", f"## Питання: {st} ({len(rows)})", ""]
        for q in rows:
            out.append(f"- **{q['id']}. {q['питання']}** ({q['лінія']}) {q['що_відомо']}"
                       + (f" Перевірено: {q['що_перевірено']}" if q["що_перевірено"] else "")
                       + (f" Вирішить: {q['що_вирішить']}" if q["що_вирішить"] else "")
                       + (f" [{q['докладніше']}]" if q["докладніше"] else ""))
    links = probable_links()
    out += ["", f"## Ймовірні зв'язки прямої лінії ({len(links)})", "",
            "Підстави й сумніви — у дереві, `child_links`.", ""] + [f"- {x}" for x in links]
    return "\n".join(out) + "\n"


def main():
    books = load()
    qs = questions()
    data = json.dumps(books, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    with open(TPL, encoding="utf-8") as fh:
        html = fh.read()
    html = html.replace("/*DATA*/[]", data).replace("/*QUESTIONS*/[]", json.dumps(
        [q for q in qs if q["стан"] != "закрито"], ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")).replace("{{DATE}}", datetime.date.today().strftime("%d.%m.%Y"))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(summary(books, qs))
    print(len(books), "книг:", dict(collections.Counter(b["st"] for b in books)))
    left = collections.Counter(b["acc"] for b in books if b["st"] in ("частково", "вибірково", "не читано"))
    print("не завершено, за доступом:", dict(left))
    print(len(qs), "питань:", dict(collections.Counter(q["стан"] for q in qs)))


if __name__ == "__main__":
    main()
