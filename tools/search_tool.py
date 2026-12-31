#!/usr/bin/env python3
"""Інструмент «Що ще можна знайти»: для кожної відсутньої події прямого предка
(народження, шлюб, смерть) — чи є книга онлайн, лише за запитом, чи книг немає.

Дані: data/tree.json (compute — оцінка, де й коли шукати)
      + data/book_registry.csv (довідник книг).
Результат: output/what_to_find.html. Викликається з build.py.
"""
import collections
import csv
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import BASE  # noqa: E402
from model import LIFESPAN, NOW, OFFICE_YEARS, birth_date, birth_families, book_kind, book_kinds  # noqa: E402

DATA = os.path.join(BASE, "data", "tree.json")

REG = os.path.join(BASE, "data", "book_registry.csv")
OUT = os.path.join(BASE, "output", "what_to_find.html")

TYPE = {"b": "народжені", "m": "шлюби", "d": "померлі"}
EVN = {"b": "Народження", "m": "Шлюб", "d": "Смерть"}
# назва місця в базі -> назва села в довіднику
# (заповнює set_places із places[назва].registry і places[назва].aliases)
PLACE_ALIAS = {}
WIDE = 40  # ширші вікна — «широка оцінка»


def set_places(d):
    """Назва місця чи її варіант -> назва села в довіднику книг (за замовчуванням та сама)."""
    PLACE_ALIAS.clear()
    for name, v in (d.get("places") or {}).items():
        for x in [name] + (v.get("aliases") or []):
            PLACE_ALIAS[x] = v.get("registry") or name


def yr(s):
    m = re.search(r"\d{4}", s or "")
    return int(m.group()) if m else None


# ---- оцінка, чого бракує кожному прямому предку і де приблизно шукати (колишній dashboard.py)
ARCHIVE_UNTIL = NOW - OFFICE_YEARS        # новіші записи ще в РАЦС
DEATH_NEEDED_BEFORE = NOW - LIFESPAN      # без дати смерті, але живим уже бути не може



def book_type(s):
    # тип — за полем book; назву джерела беремо лише якщо book порожнє
    # («позашлюбна» в назві не повинна робити метрику народження шлюбною)
    b = s.get("book") or (s.get("title") or "")[:80]
    if re.match(r"свідоцтв", b, re.I):  # РАЦС: тип — у назві («про народження»)
        b = (s.get("title") or "")[:40]
    return book_kind(b)


def span(date):
    """Роки пошуку навколо відомої дати й ширина похибки."""
    ys = [int(y) for y in re.findall(r"\d{4}", date)]
    w = 3 if date[:1] in "~<>" else 1
    return ys[0] - w, ys[-1] + w, w


def compute(d):
    P = {p["id"]: p for p in d["people"]}
    S = {s["id"]: s for s in d["sources"]}
    PL = d.get("places", {})
    par, fams = birth_families(d), collections.defaultdict(list)
    for f in d["families"]:
        for k in ("husband", "wife"):
            if f.get(k):
                fams[f[k]].append(f)

    # аненталь: корінь 1, батько 2n, мати 2n+1
    root = d["project"]["root"]
    num, order, child_in_tree = {root: 1}, [root], {}
    for x in order:
        f = par.get(x)
        if not f:
            continue
        for k, add in (("husband", 0), ("wife", 1)):
            a = f.get(k)
            if a and a not in num and a in P:
                num[a] = 2 * num[x] + add
                order.append(a)
                child_in_tree[a] = x

    def gen(n):
        return n.bit_length() - 1

    line_of_num = {}
    for n in (4, 5, 6, 7):
        a = next((i for i, v in num.items() if v == n), None)
        if a:
            line_of_num[n] = P[a].get("surname") or "?"
    LINES = [line_of_num[n] for n in (4, 5, 6, 7) if n in line_of_num]

    def line(n):
        g = gen(n)
        return line_of_num.get(n >> (g - 2)) if g >= 2 else None

    def place_name(k):
        return k or ""

    def state(sids, want):
        best = None
        for sid in sids or []:
            s = S.get(sid)
            if not s:
                continue
            bt = book_type(s)
            if bt not in (want, None):
                continue
            if bt is None and s.get("book"):
                continue  # список виборців, перепис тощо — не метрика цієї події
            rank = {"archive": 3, "index": 2, "monument": 1, "photo": 1, "family": 1}.get(s["kind"], 0)
            if not best or rank > best[0]:
                best = (rank, s)
        if not best:
            return None
        s = best[1]
        st = {3: "found", 2: "index", 1: "family"}[best[0]]
        return {"st": st, "src": s["id"], "title": s.get("title", ""), "url": s.get("url", ""), "y": yr(s.get("year"))}

    def kids_years(pid):
        out = []
        for f in fams[pid]:
            for c in f.get("children", []):
                y = yr(birth_date(P.get(c, {})))
                if y:
                    out.append((y, (P[c].get("birth") or {}).get("place")))
        return sorted(out, key=lambda x: x[0])

    def residence(p):
        b = (p.get("birth") or {}).get("place")
        ky = kids_years(p["id"])
        kp = next((pl for _, pl in ky if pl), None)
        return kp or b

    rows = []
    for a in order:
        p = P[a]
        n = num[a]
        g = gen(n)
        b = p.get("birth") or {}
        dth = p.get("death") or {}
        by = yr(birth_date(p))
        ky = kids_years(a)
        fc = ky[0][0] if ky else None
        lc = ky[-1][0] if ky else None
        res = residence(p)
        fem = p.get("sex") == "F"
        # родина, через яку предок у дереві (подружжя-предки)
        cfam = par.get(child_in_tree.get(a)) if a in child_in_tree else None

        # народження
        ev = {}
        if by and by > ARCHIVE_UNTIL:
            ev["b"] = {"st": "na"}
        else:
            s = state(b.get("sources"), "b")
            e = s or {"st": "miss"}
            if e["st"] != "found":
                if by:
                    lo, hi, w = span(birth_date(p))
                    e["est"] = {"place": b.get("place") or res, "lo": lo, "hi": hi, "basis": ("приблизна дата: " if w > 1 else "дата відома: ") + birth_date(p)}
                elif fc:
                    e["est"] = {"place": b.get("place") or ((cfam or {}).get("marriage") or {}).get("place") if fem else (b.get("place") or res),
                                "lo": fc - (40 if fem else 45), "hi": fc - (16 if fem else 18), "basis": f"за першою дитиною ({fc})"}
                    if not e["est"]["place"]:
                        e["est"]["place"] = res
            ev["b"] = e
        by_est = by if by else ((fc - 28) if fc else None)

        # шлюб подружжя-предків
        if not cfam:
            ev["m"] = {"st": "na"}
        else:
            m = cfam.get("marriage") or {}
            my = yr(m.get("date"))
            fk = sorted(yr(birth_date(P.get(c, {}))) or 9999 for c in cfam.get("children", []) if c in P)
            fk = fk[0] if fk and fk[0] < 9999 else None
            if (my and my > ARCHIVE_UNTIL) or (not my and fk and fk > ARCHIVE_UNTIL):
                ev["m"] = {"st": "na"}
            else:
                s = state(m.get("sources"), "m")
                e = s or {"st": "miss"}
                if e["st"] != "found":
                    wife = P.get(cfam.get("wife") or "", {})
                    mpl = m.get("place") or (wife.get("birth") or {}).get("place") or res
                    if my:
                        lo, hi, _ = span(m["date"])
                        e["est"] = {"place": mpl, "lo": lo, "hi": hi, "basis": "дата відома"}
                    elif fk:
                        e["est"] = {"place": mpl, "lo": fk - 10, "hi": fk, "basis": f"за першою дитиною ({fk})"}
                ev["m"] = e
            ev["m"]["fam"] = cfam["id"]

        # смерть
        dy = yr(dth.get("date"))
        if (dy and dy > ARCHIVE_UNTIL) or (not dy and not (by_est and (by_est < DEATH_NEEDED_BEFORE or "death" in p))):
            ev["d"] = {"st": "na"}
        else:
            s = state(dth.get("sources"), "d")
            e = s or {"st": "miss"}
            if e["st"] != "found":
                if dy:
                    lo, hi, w = span(dth["date"])
                    e["est"] = {"place": dth.get("place") or res, "lo": lo, "hi": hi, "basis": ("приблизна дата: " if w > 1 else "дата відома: ") + (dth.get("date") or "")}
                elif by_est:
                    lo = max(lc or by_est + 20, by_est + 20)
                    e["est"] = {"place": dth.get("place") or res, "lo": lo, "hi": by_est + 90, "basis": "широка оцінка: після останньої дитини", "wide": True}
            ev["d"] = e

        parents_known = a in par and bool(par[a].get("husband") or par[a].get("wife"))
        cl = (par.get(child_in_tree.get(a)) or {}).get("child_links", {}).get(child_in_tree.get(a)) if a in child_in_tree else None
        rows.append({
            "id": a, "n": n, "g": g, "line": line(n),
            "name": " ".join(x for x in [p.get("surname"), p.get("given"), p.get("patronymic")] if x),
            "sex": p.get("sex"),
            "rite": p.get("rite") or "",
            "life": (str(by) if by else ("бл. " + str(by_est) if by_est else "?")) + ("–" + str(dy) if dy else ""),
            "res": res or "",
            "parents": parents_known,
            "prob": bool(cl and cl.get("probable")),
            "ev": ev,
        })

    # підсумки за поколіннями
    gens = collections.OrderedDict()
    for r in rows:
        G = gens.setdefault(r["g"], {"g": r["g"], "n": 0, "max": 2 ** r["g"], "b": [0, 0], "m": [0, 0], "d": [0, 0], "ends": 0})
        G["n"] += 1
        for k in "bmd":
            e = r["ev"][k]
            if e["st"] != "na":
                G[k][1] += 1
                if e["st"] == "found":
                    G[k][0] += 1
        if not r["parents"]:
            G["ends"] += 1

    # знайдені архівні записи за селом і роком (для смуги «села × роки»)
    found_pts = collections.defaultdict(set)
    def add_found(ev_):
        if not ev_ or not ev_.get("place"):
            return
        for sid in ev_.get("sources", []):
            s = S.get(sid)
            y = yr(ev_.get("date")) or yr((s or {}).get("year"))
            if s and s["kind"] == "archive" and y:
                found_pts[ev_["place"]].add(y)
                return
    for p in d["people"]:
        add_found(p.get("birth"))
        add_found(p.get("death"))
    for f in d["families"]:
        add_found(f.get("marriage"))

    return {
        "root": root, "rows": rows, "gens": list(gens.values()), "lines": LINES,
        "found": {k: sorted(v) for k, v in found_pts.items()},
        "updated": datetime.date.fromtimestamp(os.path.getmtime(DATA)).isoformat(),
    }


NO_BOOK = ("невідомо", "не знайдено")  # книги на ці роки немає або доступ не з'ясовано


def load_registry():
    rows = []
    with open(REG, encoding="utf-8-sig") as fh:
        for i, r in enumerate(csv.DictReader(fh, delimiter=";")):
            try:
                r["y0"], r["y1"] = int(r["роки_від"]), int(r["роки_до"])
            except ValueError:
                continue
            r["i"] = i
            r["доступ"] = r["доступ"].lower()
            r["kinds"] = book_kinds(r["тип_книги"])
            rows.append(r)
    return rows


def book_label(r):
    parts = [r["село_в_базі"]]
    if r["парафія"] and r["парафія"] not in r["село_в_базі"] and r["село_в_базі"].split(" (")[0] not in r["парафія"]:
        parts.append(r["парафія"])
    shifr = " ".join(x for x in [r["архів"], "-".join(y for y in [r["фонд"], r["опис"], r["справа"]] if y)] if x)
    return {
        "title": f'{r["тип_книги"].capitalize()}, {r["y0"]}–{r["y1"]}' if r["y0"] != r["y1"] else f'{r["тип_книги"].capitalize()}, {r["y0"]}',
        "where": ", ".join(parts),
        "rite": r["обряд"],
        "shifr": shifr,
        "link": r["посилання"],
        "online": r["де_онлайн"],
        "seen": r["переглянуто"],
        "checked": r["перевірено"],
        "note": r["примітка"],
        "archive": r["архів"] or "архів не встановлено",
        "y0": r["y0"], "y1": r["y1"],
    }


def match(e, k, reg_by_village, rite=""):
    """Стан однієї відсутньої події за довідником.

    Якщо обряд людини відомий, спершу її книги, а книги іншого обряду — запасні (rim_*).
    Невідомий — усі книги села рівноправні.
    """
    est = e.get("est") or {}
    place, lo, hi = est.get("place"), est.get("lo"), est.get("hi")
    if not place or not lo:
        return {"st": "unknown", "why": "немає оцінки місця чи року"}
    if lo > ARCHIVE_UNTIL:
        return {"st": "office", "place": place, "lo": lo, "hi": hi}
    hi = max(lo, min(hi, ARCHIVE_UNTIL))
    village = PLACE_ALIAS.get(place, place)
    rows = [r for r in reg_by_village.get(village, []) if k in r["kinds"] and r["y0"] <= hi and r["y1"] >= lo]
    if not reg_by_village.get(village):
        return {"st": "unknown", "why": f"села «{place}» немає в довіднику", "place": place, "lo": lo, "hi": hi}
    own = lambda r: not rite or not r["обряд"] or rite in r["обряд"] or "цивільн" in r["обряд"]
    prim = [r for r in rows if own(r)]
    rim = [r for r in rows if not own(r)]
    on = [r for r in prim if r["доступ"].startswith("онлайн")]
    req = [r for r in prim if r["доступ"] == "лише запит"]
    gap = [r for r in prim if r["доступ"] in NO_BOOK]
    rim_on = [r for r in rim if r["доступ"].startswith("онлайн")]
    rim_req = [r for r in rim if r["доступ"] == "лише запит"]
    # частка років вікна, покрита онлайн-книгами основного обряду
    years = set(range(lo, hi + 1))
    cov = set()
    for r in on:
        cov |= set(range(max(lo, r["y0"]), min(hi, r["y1"]) + 1))
    share = len(cov) / len(years)
    base = {"place": place, "lo": lo, "hi": hi, "share": round(share, 2),
            "on": [r["i"] for r in on], "req": [r["i"] for r in req], "gap": [r["i"] for r in gap],
            "rim_on": [r["i"] for r in rim_on], "rim_req": [r["i"] for r in rim_req]}
    if on and (hi - lo > WIDE or est.get("wide")):
        st = "online_wide"
    elif on:
        st = "online"
    elif req:
        st = "request"
    elif rim_on:
        st = "online_rim"
    elif rim_req:
        st = "request"
    elif gap:
        st = "limit"
    else:
        # книг на ці роки в довіднику немає: якщо вікно цілком раніше за найранішу книгу — межа
        same = [r for r in reg_by_village[village] if k in r["kinds"] and r["доступ"] not in NO_BOOK]
        first = min((r["y0"] for r in same), default=None)
        st = "limit" if first and hi < first else "unknown"
        if st == "limit":
            base["why"] = f"найраніша відома книга — {first}"
        else:
            base["why"] = "у довіднику немає книги на ці роки"
    base["st"] = st
    return base


ORDER = ["online", "online_rim", "request", "online_wide", "unknown", "office", "limit"]


def person_state(evs):
    if all(e["st"] == "na" for e in evs.values()):
        return "na"
    sts = [e["st"] for e in evs.values() if e["st"] not in ("found", "na")]
    if not sts:
        return "done"
    for s in ORDER:
        if s in sts:
            return s
    return "done"


def parish_key(s):
    s = (s or "").strip()
    if not s:
        return None
    if s in PLACE_ALIAS:
        return s
    return s.split(" (")[0]


def fallbacks(d):
    """Місце (найчастіша парафія джерел людини) і рік народження (за нащадками) для людей без оцінки."""
    P = {p["id"]: p for p in d["people"]}
    S = {s["id"]: s for s in d["sources"]}
    kids = collections.defaultdict(list)
    birth_families_ = birth_families(d)
    for f in d["families"]:
        for k in ("husband", "wife"):
            if f.get(k):
                kids[f[k]] += [c for c in f.get("children", []) if birth_families_.get(c) is f]
                my = yr((f.get("marriage") or {}).get("date"))
                if my:
                    kids[f[k] + "#m"].append(my)

    def own_year(pid):
        p = P[pid]
        y = yr(birth_date(p))
        if y:
            return y
        my = kids.get(pid + "#m")
        if my:
            return min(my) - 24
        return None

    def est_birth(pid, depth=0):
        y = own_year(pid)
        if y or depth > 3:
            return y
        ys = [est_birth(c, depth + 1) for c in kids.get(pid, [])]
        ys = [v for v in ys if v]
        return min(ys) - 28 if ys else None

    place, birth = {}, {}
    for p in d["people"]:
        c = collections.Counter(parish_key(S[x].get("parish")) for x in p.get("sources", []) if x in S and S[x].get("kind") == "archive")
        c.pop(None, None)
        if c:
            place[p["id"]] = c.most_common(1)[0][0]
        birth[p["id"]] = est_birth(p["id"])
    return place, birth


def build():
    d = json.load(open(DATA, encoding="utf-8"))
    set_places(d)
    base = compute(d)
    fb_place, fb_birth = fallbacks(d)
    reg = load_registry()
    global REGI
    REGI = {r["i"]: r for r in reg}
    by_v = collections.defaultdict(list)
    for r in reg:
        by_v[r["село_в_базі"]].append(r)

    PP = {p["id"]: p for p in d["people"]}
    parf = birth_families(d)
    spf = collections.defaultdict(list)
    for f in d["families"]:
        for k in ("husband", "wife"):
            if f.get(k):
                spf[f[k]].append(f)

    def nm(pid):
        q = PP.get(pid) or {}
        return " ".join(x for x in [q.get("given"), q.get("surname")] if x)

    def hints(pid):
        p = PP[pid]
        h = {}
        sp = [x for x in [p.get("latin")] + p.get("variants", []) if x]
        if p.get("alias_surname"):
            sp.append("також " + p["alias_surname"])
        if p.get("married_names"):
            sp.append("у шлюбі: " + ", ".join(p["married_names"]))
        if sp:
            h["spell"] = "; ".join(sp)
        houses = set()
        for k in ("birth", "death"):
            if (p.get(k) or {}).get("house"):
                houses.add((p[k]["house"], {"birth": "нар.", "death": "смерть"}[k]))
        for f in spf[pid]:
            if (f.get("marriage") or {}).get("house"):
                houses.add((f["marriage"]["house"], "шлюб"))
            for c in f.get("children", []):
                cb = (PP.get(c, {}).get("birth") or {})
                if cb.get("house"):
                    houses.add((cb["house"], "діти " + (yr(cb.get("date")) and str(yr(cb.get("date"))) or "")))
        if houses:
            by = collections.OrderedDict()
            for hs, w in sorted(houses, key=lambda x: x[1]):
                by.setdefault(hs, []).append(w.strip())
            h["house"] = "; ".join(f"{hs} ({', '.join(dict.fromkeys(ws))})" for hs, ws in by.items())
        f = parf.get(pid)
        if f:
            pr = [nm(f.get("husband")), nm(f.get("wife"))]
            pr = [x for x in pr if x]
            if pr:
                h["parents"] = " і ".join(pr)
        sps = [nm(f.get("wife") if f.get("husband") == pid else f.get("husband")) for f in spf[pid]]
        sps = [x for x in sps if x]
        if sps:
            h["spouse"] = ", ".join(sps)
        return h

    people, books_q, req_q = [], collections.defaultdict(list), collections.defaultdict(list)
    for row in base["rows"]:
        if row["g"] == 0:
            continue
        evs = {}
        for k in "bmd":
            e = row["ev"][k]
            if e["st"] == "na":
                evs[k] = {"st": "na"}
                continue
            if e["st"] == "found":
                evs[k] = {"st": "found", "y": e.get("y"), "url": e.get("url"), "title": e.get("title")}
                continue
            est = dict(e.get("est") or {})
            if not est.get("place") and fb_place.get(row["id"]):
                est["place"] = fb_place[row["id"]]
                est["basis"] = (est.get("basis", "") + "; село — за парафією згадок").strip("; ")
            if not est.get("lo") and fb_birth.get(row["id"]) and k in "bm":
                eb = fb_birth[row["id"]]
                est["lo"], est["hi"] = (eb - 10, eb + 10) if k == "b" else (eb + 16, eb + 35)
                est["basis"] = (est.get("basis", "") + "; рік — оцінка за нащадками").strip("; ")
            e = dict(e, est=est)
            m = match(e, k, by_v, row["rite"])
            m["basis"] = est.get("basis", "")
            m["was"] = e["st"]  # miss / index / family
            def opts(ids):
                out = []
                for i in ids:
                    r = REGI[i]
                    lab = f'{r["село_в_базі"].split(" (")[0]}, {TYPE[k][:3]}. {r["y0"]}–{r["y1"]}' + (f' ({r["обряд"]})' if r["обряд"] else "")
                    sh = "-".join(x for x in [r["фонд"], r["опис"], r["справа"]] if x)
                    out.append({"label": lab, "link": r["посилання"], "shifr": (r["архів"] + " " + sh).strip(),
                                "cov": min(m.get("hi", 0), r["y1"]) - max(m.get("lo", 0), r["y0"])})
                out.sort(key=lambda o: (-o["cov"], not o["link"]))
                return out[:4]
            m["books"] = opts(m.get("on") or m.get("rim_on") or [])
            m["reqb"] = opts(m.get("req") or m.get("rim_req") or [])
            evs[k] = m
            wide = m["st"] == "online_wide" or (m.get("hi") or 0) - (m.get("lo") or 0) > WIDE
            # черга й запити: шлюб — один раз на пару (беремо чоловіка)
            if k == "m" and row["sex"] == "F":
                continue
            item = {"id": row["id"], "n": row["n"], "name": row["name"], "k": k, "lo": m.get("lo"), "hi": m.get("hi"),
                    "wide": wide, "end": not row["parents"] and k == "b", "g": row["g"]}
            if m["st"] in ("online", "online_rim", "online_wide"):
                for i in (m["on"] or m["rim_on"]):
                    books_q[i].append(item)
            if m["st"] == "request":
                for i in (m["req"] or m["rim_req"]):
                    req_q[i].append(item)
        people.append({"id": row["id"], "n": row["n"], "g": row["g"], "name": row["name"], "life": row["life"],
                       "line": row["line"], "res": row["res"], "parents": row["parents"], "ev": evs,
                       "st": person_state(evs), "hints": hints(row["id"])})

    books = []
    for i, items in books_q.items():
        r = reg[[x["i"] for x in reg].index(i)]
        b = book_label(r)
        b["items"] = sorted(items, key=lambda x: (x["wide"], -x["g"]))
        b["score"] = sum(0.3 if x["wide"] else (1.5 if x["end"] else 1) for x in items)
        books.append(b)
    books.sort(key=lambda b: -b["score"])
    reqs = collections.defaultdict(list)
    for i, items in req_q.items():
        r = reg[[x["i"] for x in reg].index(i)]
        b = book_label(r)
        b["items"] = items
        reqs[b["archive"]].append(b)
    reqs = [{"archive": a, "books": sorted(bs, key=lambda b: -len(b["items"]))} for a, bs in sorted(reqs.items(), key=lambda x: -sum(len(b["items"]) for b in x[1]))]

    return {"people": people, "books": books, "reqs": reqs, "lines": base["lines"], "root": base["root"],
            "updated": datetime.date.today().isoformat(), "reg_n": len(reg)}


HTML = r"""<!doctype html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Що ще можна знайти — родовід</title>
<style>
:root { --bg:#f4efe4; --paper:#fbf8f1; --ink:#2b2620; --muted:#7a6f60; --line:#d9cdb6; --accent:#8a3b20; --ok:#3d7a4a; --okbg:#e3efe2; --req:#9a6a12; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1a17; --paper:#26231f; --ink:#ece4d6; --muted:#a59a88; --line:#4d463c; --accent:#d98a62; --ok:#8cc996; --okbg:#2a3a2c; --req:#e0b45e; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 Georgia, serif; }
header { padding:20px 24px 4px; } h1 { margin:0 0 2px; font-size:24px; }
.sub, .note, .filters { color:var(--muted); font:13px/1.5 system-ui, sans-serif; }
.sub a { color:var(--accent); }
main { padding:6px 24px 40px; }
.filters { display:flex; gap:14px; align-items:center; margin:8px 0; color:var(--ink); }
.filters select { font:inherit; padding:3px 6px; border:1px solid var(--line); border-radius:5px; background:var(--paper); color:var(--ink); }
.tw { border:1px solid var(--line); border-radius:10px; overflow:auto; max-height:82vh; background:var(--paper); }
table { border-collapse:collapse; width:100%; font:13px/1.4 system-ui, sans-serif; }
th, td { border-bottom:1px solid var(--line); padding:7px 9px; text-align:left; vertical-align:top; }
th { position:sticky; top:0; background:var(--paper); color:var(--muted); font-weight:600; z-index:1; }
td.n { text-align:right; color:var(--muted); font-variant-numeric:tabular-nums; }
td.ev { width:22%; } td.hint { font-size:12px; color:var(--muted); min-width:180px; } td.hint b { color:var(--ink); font-weight:600; }
a.p { color:var(--ink); text-decoration:none; border-bottom:1px dotted var(--muted); } a.p:hover { color:var(--accent); }
.y { color:var(--muted); font-size:12px; }
.ok { color:var(--ok); } .no { color:var(--muted); }
.find b { font-weight:600; }
.find a { color:var(--accent); text-decoration:none; } .find a:hover { text-decoration:underline; }
.req { color:var(--req); }
.end { color:#9a3a2a; font-size:11px; font-weight:600; }
</style>
</head>
<body>
<header>
  <h1>Що ще можна знайти</h1>
  <div class="sub" id="sub"></div>
</header>
<main>
  <p class="note">Прямі предки, у яких чогось бракує, а книга, де це може бути, є онлайн (або відомо, що лише за запитом). У клітинці: роки, які шукати, і книга. «Є» — запис уже знайдено; «—» — не шукаємо: людина може бути живою або запис ще в РАЦС (там зберігають книги до 75 років). Для народжених у 1880–1930 перевірте також списки загиблих, репресованих і жертв Голодомору. Ім'я відкриває людину в дереві.</p>
  <div class="filters"><label>Лінія <select id="fl"><option value="">усі</option></select></label><label><input type="checkbox" id="fw"> показувати й смерті з дуже приблизним роком</label><span id="cnt"></span></div>
  <div class="tw"><table id="t"></table></div>
</main>
<script>
const D = /*__DATA__*/null;
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const win = (lo, hi) => lo === hi ? lo : `${lo}–${hi}`;
document.getElementById("sub").innerHTML = `Довідник книг: ${D.reg_n} рядків · станом на ${D.updated.split("-").reverse().join(".")} · <a href="tree.html">дерево</a>`;
const fl = document.getElementById("fl"), fw = document.getElementById("fw");
D.lines.forEach(l => fl.insertAdjacentHTML("beforeend", `<option>${esc(l)}</option>`));
const FIND = ["online", "online_rim", "online_wide"];
function cell(e, wide, isEnd) {
  if (!e || e.st === "na") return `<span class="no">—</span>`;
  if (e.st === "office") return `<span class="no">найімовірніше, ще в РАЦС</span>`;
  if (e.st === "found") return `<span class="ok">є${e.y ? " (" + e.y + ")" : ""}</span>`;
  if (FIND.includes(e.st) && (wide || e.st !== "online_wide")) {
    const bk = e.books.map(b => b.link ? `<a href="${esc(b.link)}" target="_blank" rel="noopener" title="${esc(b.shifr)}">${esc(b.label)}</a>` : `${esc(b.label)} <span class="y">(${esc(b.shifr)}, посилання немає)</span>`).join("<br>");
    return `<div class="find"><b>шукати ${win(e.lo, e.hi)}</b>${e.st === "online_wide" ? ' <span class="y">(рік дуже приблизний)</span>' : ""}${e.st === "online_rim" ? ' <span class="y">(книга іншого обряду)</span>' : ""}${isEnd ? ' <span class="end">· назве батьків</span>' : ""}<br>${bk}</div>`;
  }
  if (e.st === "online_wide") return `<span class="no">рік невідомий — увімкніть «дуже приблизні»</span>`;
  if (e.st === "request") return `<span class="req">лише запит: ${e.reqb.map(b => esc(b.shifr)).join(", ")}</span>`;
  if (e.st === "limit") return `<span class="no">книг на ці роки немає</span>`;
  return `<span class="no">не знайдено, де шукати</span>`;
}
function hintHTML(h) {
  const L = [];
  if (h.spell) L.push(`<b>у метриках:</b> ${esc(h.spell)}`);
  if (h.house) L.push(`<b>хата:</b> ${esc(h.house)}`);
  if (h.parents) L.push(`<b>батьки:</b> ${esc(h.parents)}`);
  if (h.spouse) L.push(`<b>подружжя:</b> ${esc(h.spouse)}`);
  return L.join("<br>");
}
function draw() {
  const L = fl.value, wide = fw.checked;
  const ok = e => e && (FIND.includes(e.st) && (wide || e.st !== "online_wide") || e.st === "request");
  const list = D.people.filter(p => (!L || p.line === L) && "bmd".split("").some(k => ok(p.ev[k]))).sort((a, b) => a.n - b.n);
  document.getElementById("t").innerHTML = `<tr><th>№</th><th>Предок</th><th>Народження</th><th>Шлюб</th><th>Смерть</th><th>Підказки</th></tr>` +
    list.map(p => `<tr><td class="n">${p.n}</td><td><a class="p" href="tree.html#${p.id}" target="_blank">${esc(p.name)}</a><br><span class="y">${esc(p.life)} · ${esc(p.res || "")}</span></td>` +
      "bmd".split("").map(k => `<td class="ev">${cell(p.ev[k], wide, k === "b" && !p.parents)}</td>`).join("") + `<td class="hint">${hintHTML(p.hints)}</td></tr>`).join("");
  document.getElementById("cnt").textContent = `${list.length} предків`;
}
fl.onchange = draw; fw.onchange = draw; draw();
</script>
</body>
</html>
"""


def write():
    data = build()
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(HTML.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
    return OUT


if __name__ == "__main__":
    print(write())
