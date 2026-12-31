"""Спільне для скриптів: дати, типи книг, батьківські зв'язки, перевірка бази."""
import collections
import datetime
import re

NOW = datetime.date.today().year
LIFESPAN = 110      # народжених раніше без дати смерті вважаємо померлими й шукаємо запис
OFFICE_YEARS = 75   # записи, молодші за це, ще в РАЦС, а не в архіві

KINDS = ("archive", "index", "monument", "photo", "family")
LINK_TYPES = ("birth", "adopted", "foster", "step")
ACCESS = ("онлайн", "лише запит", "не знайдено", "невідомо")
BOOKS = {"b": "народжені", "m": "шлюби", "d": "померлі"}
_BOOK_RX = (("m", r"шлюб|вінч|обшук"), ("d", r"помер|смерт|похов|похор"), ("b", r"народж|хрещ"))
_DAY = r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?"


# ---------------------------------------------------------------- дати
def date_ok(s):
    """YYYY, YYYY-MM, YYYY-MM-DD; '~', '<', '>' попереду; проміжок '1902..1905'."""
    parts = s.split("..") if ".." in s else [s[1:] if s[:1] in "~<>" else s]
    if len(parts) > 2:
        return False
    for x in parts:
        m = re.fullmatch(_DAY, x)
        if not m:
            return False
        try:
            # 29.02.1900 є лише в юліанському календарі
            if (m[2], m[3]) != ("02", "29") or int(m[1]) % 4:
                datetime.date(int(m[1]), int(m[2] or 1), int(m[3] or 1))
        except ValueError:
            return False
    return len(parts) == 1 or parts[0] <= parts[1]


def birth_date(p):
    """Дата народження, а якщо її немає — хрещення."""
    b = p.get("birth") or {}
    return b.get("date") or b.get("baptism")


# ---------------------------------------------------------------- книги
def book_kind(text):
    """b / m / d за назвою книги; хрещення = народжені, вінчання = шлюби, поховання = померлі."""
    text = re.sub(r"позашлюбн\w*", "", text or "", flags=re.I)
    found = [k for k, rx in _BOOK_RX if re.search(rx, text, re.I)]
    return found[0] if found else None


def book_kinds(text):
    """Усі типи в одній книзі: «народжені, шлюби, померлі» -> {b, m, d}."""
    return {k for k, rx in _BOOK_RX if re.search(rx, text or "", re.I)}


# ---------------------------------------------------------------- родини
def link_type(f, child):
    return ((f.get("child_links") or {}).get(child) or {}).get("type", "birth")


def birth_families(d):
    """Дитина -> родина кровних батьків (усиновлення, опіка й вітчим сюди не входять)."""
    out = {}
    for f in d["families"]:
        for c in f.get("children") or []:
            if link_type(f, c) == "birth":
                out.setdefault(c, f)
    return out


# ---------------------------------------------------------------- перевірка
def check(d):
    """Лише те, на чому скрипти падають або мовчки гублять дані: посилання, дати, невідомі значення."""
    err = []
    P, _, S = ({x["id"]: x for x in d[k]} for k in ("people", "families", "sources"))
    for coll in ("people", "families", "sources"):
        for i, n in collections.Counter(x["id"] for x in d[coll]).items():
            if n > 1:
                err.append(f"{i}: повторний ID у {coll}")
    if d["project"].get("root") not in P:
        err.append(f"project.root: немає людини {d['project'].get('root')}")

    def event(owner, name, ev):
        refs(owner, (ev or {}).get("sources"))
        for k in ("date", "baptism", "burial"):
            if (ev or {}).get(k) and not date_ok(str(ev[k])):
                err.append(f"{owner}: {name}: незрозуміла дата «{ev[k]}» (РРРР-ММ-ДД, РРРР-ММ, РРРР, ~РРРР, <РРРР, >РРРР, РРРР..РРРР)")

    def refs(owner, sids):
        for r in sids or []:
            if r not in S:
                err.append(f"{owner}: невідоме джерело {r}")

    for p in d["people"]:
        if "probable" in p:
            err.append(f"{p['id']}: probable в особі не вживати — познач child_links у родині батьків")
        refs(p["id"], p.get("sources"))
        event(p["id"], "народження", p.get("birth"))
        event(p["id"], "смерть", p.get("death"))
    for s in d["sources"]:
        if s.get("kind") not in KINDS:
            err.append(f"{s['id']}: невідомий kind {s.get('kind')!r} ({' / '.join(KINDS)})")

    up = collections.defaultdict(set)
    for f in d["families"]:
        i, kids = f["id"], f.get("children") or []
        refs(i, f.get("sources"))
        event(i, "шлюб", f.get("marriage"))
        if "probable" in f:
            err.append(f"{i}: probable в родині не вживати — познач кожну дитину в child_links")
        for x in (f.get("husband"), f.get("wife")):
            if x and x not in P:
                err.append(f"{i}: невідома особа {x}")
        for c, l in (f.get("child_links") or {}).items():
            if c not in kids:
                err.append(f"{i}: child_links для {c}, якого немає серед дітей")
            if l.get("probable") not in (None, False, True, "both", "father", "mother"):
                err.append(f"{i}/{c}: probable має бути both / father / mother / false")
            if l.get("type", "birth") not in LINK_TYPES:
                err.append(f"{i}/{c}: type має бути {' / '.join(LINK_TYPES)}")
        for c in kids:
            if c not in P:
                err.append(f"{i}: невідома дитина {c}")
            elif link_type(f, c) == "birth":
                up[c] |= {x for x in (f.get("husband"), f.get("wife")) if x in P}
    done, todo = {}, list(up)
    while todo:   # власний предок зациклив би побудову дерева
        x = todo[-1]
        if x not in done:
            done[x] = 1
            for y in up.get(x, ()):
                if done.get(y) == 1:
                    err.append(f"{y}: виходить власним предком (коло в родинах)")
                elif y not in done:
                    todo.append(y)
        else:
            done[x] = 2
            todo.pop()
    return err


def registry_problems(rows):
    """Значення довідника книг, яких скрипти не зрозуміють. rows — рядки csv.DictReader."""
    out = []
    for n, r in enumerate(rows, 2):
        if None in r or None in r.values():
            out.append(f"book_registry.csv, рядок {n}: не та кількість полів (поле з «;» бери в лапки)")
            continue
        if not any((r["доступ"] or "невідомо").lower().startswith(a) for a in ACCESS):
            out.append(f"book_registry.csv, рядок {n}: невідомий доступ «{r['доступ']}» ({' / '.join(ACCESS)})")
        for k in ("роки_від", "роки_до"):
            if r[k] and not re.fullmatch(r"\d{4}", r[k]):
                out.append(f"book_registry.csv, рядок {n}: {k} має бути роком, а не «{r[k]}»")
    return out
