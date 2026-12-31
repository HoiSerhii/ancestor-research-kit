"""Пошук і підрахунок людей у дереві. Лише читає data/tree.json, нічого не записує.

Запуск з кореня проєкту:
    python tools/people.py Ганна                        — ім'я з усіма варіантами (Ганна, Анна)
    python tools/people.py --surname Калинюк --place Вигадівка --born 1800-1850
    python tools/people.py Іван --line                  — лише прямі предки
    python tools/people.py --id I3                      — одна людина: дані й спорідненість
Інше: --exact (без варіантів імені), --patronymic, --sex M|F, --died, --count (лише підсумок), --all (без обмеження списку).

Апостроф і регістр байдужі. Підсумок завжди каже, які написання враховано і скількох людей
не можна було перевірити через порожнє поле: число без цього рядка не повне.
Спорідненість — до кореня (project.root у базі); «імовірно» — якщо на шляху є ймовірний зв'язок (child_links).
"""
import argparse
import collections
import heapq
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import BASE  # noqa: E402
from model import birth_date, link_type  # noqa: E402

TREE = os.path.join(BASE, "data", "tree.json")
LIMIT = 60

# Написання одного імені. Нове написання дописувати в наявний рядок.
NAMES = """
Дем'ян Дам'ян Даміан Damianus
Юрій Георгій Georgius Jerzy
Василь Basilius Bazyli Wasyl
Петро Petrus Piotr
Павло Paulus Paweł
Михайло Michael Michał
Григорій Gregorius Grzegorz Hryń
Андрій Andreas Andrzej
Яків Jacobus Jakub
Марія Maria
Катерина Catharina Katarzyna
Розалія Rosalia Rozalia
Микола Миколай Николай Nicolaus Mikołaj
Стефан Степан Stephanus Szczepan
Теодор Федір Феодор Theodorus Fedko
Теодора Федора Феодора
Теодозія Теодосія Феодосія
Теодозій Феодосій
Параскева Пракседа Праксида
Анна Ганна Anna Hanna
Іван Іоан Joannes Johannes Ioannes Jan
Йосиф Йосип Josephus Józef
Йосифа Йозефа
Олексій Алексій Олекса
Олександр Александр
Олександра Александра Одарка
Євдокія Явдоха Доська
Єфросинія Євфросинія Єфросина Євфросина Фрузина
Анастасія Настасія Анастазія
Симеон Семен Симон
Антоній Антон
Антоніна Антонія
Данило Даниїл
Пилип Филип
Магдалина Магдалена
Дмитро Димитрій
Константин Костянтин
Яким Йоаким Йоахим
Кіндрат Кондрат
Прокопій Прокіп
Ілля Ілько
Микита Никита
Тимофій Тимотей
Атанасій Афанасій Панас
Варфоломій Вартоломій Бартоломей Бартко
Ігнатій Гнат
Євстахій Євстафій Остап
Ісаак Ісак
Юліанна Юліана Юлянна Юліанія Уляна
Павліна Павлина Пауліна
Емілія Омелія
Омелян Еміліян
Матій Матвій
Матрона Мотря
Агафія Агата
Агнета Агнеса Агнешка Агнія
Амвросій Амброзій
Войтех Войцех Адальберт
Вукол Вакула
Олена Гелена
Софія Зофія
Станіслав Стах
Томаш Хома
Франц Францішок Франциск
Франциска Францішка
Людвик Людвік
Єва Ева
Акилина Акуліна
Євген Євгеній
Ірина Ірена
"""


def norm(s):
    return re.sub(r"['’ʼ`‘´]", "", s or "").lower().strip()


def words(s):
    return re.findall(r"[^\W\d_]+", norm(s))


GROUPS = {}
for _line in NAMES.strip().splitlines():
    _g = {norm(x) for x in _line.split()}
    for _x in _g:
        if _x in GROUPS:
            raise SystemExit(f"NAMES: «{_x}» є у двох рядках")
        GROUPS[_x] = _g


def surname_forms(s):
    """Прізвище в чоловічій і жіночій формі: Вербівський / Вербівська."""
    s = norm(s).rstrip("?").strip()
    out = {s}
    if s.endswith("ий"):
        out.add(s[:-2] + "а")
    elif s.endswith("а"):
        out.add(s[:-1] + "ий")
    return out


def years(date):
    """Межі років із дати бази: '1838-11-13', '~1784', '<1929', '>1930'."""
    m = re.search(r"\d{4}", date or "")
    if not m:
        return None
    y = int(m.group())
    if ".." in date:
        return y, int(re.findall(r"\d{4}", date)[-1])
    return (0, y) if date.startswith("<") else (y, 9999) if date.startswith(">") else (y, y)


def span(s):
    m = re.fullmatch(r"(\d{4})?(-)?(\d{4})?", s)
    if not m or not (m[1] or m[3]):
        raise argparse.ArgumentTypeError("рік або проміжок: 1838, 1800-1850, 1800-, -1850")
    a = int(m[1] or 0)
    return (a, int(m[3])) if m[3] else (a, 9999 if m[2] else a)


class Tree:
    def __init__(self, path=TREE):
        with open(path, encoding="utf-8") as f:
            t = json.load(f)
        self.root = t["project"]["root"]
        # одне місце під різними назвами: places[назва].aliases
        self.places = [[k] + (v.get("aliases") or []) for k, v in (t.get("places") or {}).items()]
        self.P = {p["id"]: p for p in t["people"]}
        self.S = {s["id"]: s for s in t["sources"]}
        self.parents = collections.defaultdict(list)   # дитина -> [(хто, ймовірно)]
        self.children = collections.defaultdict(list)
        self.spouses = collections.defaultdict(list)
        self.wedding = collections.defaultdict(list)   # місця шлюбу
        for f in t["families"]:
            h, w = f.get("husband"), f.get("wife")
            if h and w:
                self.spouses[h].append(w)
                self.spouses[w].append(h)
            for x in (h, w):
                if x and (f.get("marriage") or {}).get("place"):
                    self.wedding[x].append(f["marriage"]["place"])
            for c in f.get("children") or []:
                if link_type(f, c) != "birth":
                    continue
                pr = ((f.get("child_links") or {}).get(c) or {}).get("probable")
                for x, side in ((h, "father"), (w, "mother")):
                    if x:
                        self.parents[c].append((x, pr in ("both", True, side)))
                        self.children[x].append((c, pr in ("both", True, side)))
        self.up = self._ancestors(self.root)
        self._kin()

    def _ancestors(self, start):
        """Предки: {id: (ймовірних зв'язків, поколінь, дитина на шляху)}; найнадійніший шлях."""
        best, heap = {}, [(0, 0, start, None)]
        while heap:
            pr, g, i, via = heapq.heappop(heap)
            if i in best:
                continue
            best[i] = (pr, g, via)
            for x, p in self.parents[i]:
                heapq.heappush(heap, (pr + p, g + 1, x, i))
        return best

    def _kin(self):
        """Кровні родичі кореня, далі — ланцюжок до найближчого з них."""
        self.blood = {}
        for i in self.P:
            down = self._ancestors(i)
            common = down.keys() & self.up.keys()
            if common:
                a = min(common, key=lambda x: (down[x][0] + self.up[x][0], down[x][1] + self.up[x][1], x))
                self.blood[i] = (a, self.up[a][1], down[a][1], down[a][0] + self.up[a][0])
        self.hop = {i: None for i in self.blood}
        queue = collections.deque(self.blood)
        while queue:
            i = queue.popleft()
            steps = [(x, False, "S") for x in self.spouses[i]]
            steps += [(x, p, "P") for x, p in self.parents[i]] + [(x, p, "C") for x, p in self.children[i]]
            for x, p, kind in steps:
                if x not in self.hop:
                    self.hop[x] = (i, p, kind)
                    queue.append(x)

    def name(self, i):
        p = self.P[i]
        return " ".join(x for x in (p.get("given"), p.get("patronymic"), p.get("surname") or "(без прізвища)") if x)

    def at(self, a, g):
        """Предок кореня в поколінні g на шляху до предка a."""
        while self.up[a][1] > g:
            a = self.up[a][2]
        return a

    def relation(self, i):
        root = self.P[self.root]["given"]
        male = self.P[i].get("sex") == "M"
        if i == self.root:
            return f"{root}, корінь дерева"
        if i in self.blood:
            a, g, h, pr = self.blood[i]
            tail = ", імовірно" if pr else ""
            if h == 0:
                if g == 1:
                    r = "батько" if male else "мати"
                else:
                    r = "пра" * (g - 2) + ("дід" if male else "баба")
                return f"прямий предок: {r} ({g}-те покоління){tail}"
            if g == 0:
                return f"нащадок, {h}-те покоління{tail}"
            n = min(g, h)
            word = {1: "", 2: "двоюрідн", 3: "троюрідн", 4: "чотириюрідн"}.get(n, f"{n}-юрідн")
            word = word and word + ("ий " if h <= g and male else "а " if h <= g else "ий ")
            if h > g:
                return f"кровна рідня: нащадок ({h - g} пок.) {n}-юрідного брата чи сестри{tail}" if n > 1 \
                    else f"кровна рідня: нащадок ({h - g} пок.) брата чи сестри{tail}"
            who = word + ("брат" if male else "сестра")
            if g == h:
                return f"{who}{tail}"
            z = self.at(a, g - h)
            return f"кровна рідня: {who} предка ({self.name(z)}, {z}, {g - h}-те покоління){tail}"
        if i not in self.hop:
            return "зв'язку з коренем у дереві немає"
        chain, pr, x = [], False, i
        while self.hop[x]:
            y, p, kind = self.hop[x]
            m = self.P[x].get("sex") == "M"
            chain.append({"S": ("чоловік", "дружина"), "P": ("батько", "мати"), "C": ("син", "дочка")}[kind][0 if m else 1])
            pr, x = pr or p, y
        path = " → ".join(chain)
        return f"через шлюб: {path} → {self.name(x)} ({x}; {self.relation(x)})" + (", імовірно" if pr else "")


def place_match(places, q, value):
    ws = {norm(x) for g in places if norm(q) in {norm(x) for x in g} for x in g} or {norm(q)}
    v = norm(value)
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", v) for w in ws)


def mentions(tree, wanted, surname):
    """Нотатки, де згадано ім'я в будь-якому відмінку: там бувають люди без власного запису."""
    stems = {re.sub(r"[аяійоь]$", "", w) for w in wanted}
    rx = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, stems))})(?:а|я|у|ю|о|е|є|і|ї|и|й|ій|ія|ію|ії|ом|ем|єм|ою|ею|єю|ові|еві|єві)?(?!\w)")
    sur = norm(surname or "")
    sur = re.sub(r"(ий|а|о)$", "", sur)
    for p in tree.P.values():
        for n in p.get("notes") or []:
            t = norm(n)
            if rx.search(t) and sur in t:
                yield p["id"], n


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Пошук людей у data/tree.json (лише читання)")
    ap.add_argument("given", nargs="?", help="ім'я")
    ap.add_argument("--surname", help="прізвище: дівоче, у шлюбі, друге чи інше написання")
    ap.add_argument("--patronymic", help="по батькові або його початок")
    ap.add_argument("--place", help="село: народження, смерть, шлюб або парафія джерел")
    ap.add_argument("--born", type=span, help="рік народження: 1838, 1800-1850, 1800-, -1850")
    ap.add_argument("--died", type=span, help="рік смерті")
    ap.add_argument("--sex", choices=["M", "F"])
    ap.add_argument("--line", action="store_true", help="лише прямі предки кореня")
    ap.add_argument("--exact", action="store_true", help="без варіантів імені")
    ap.add_argument("--notes", action="store_true", help="показати згадки імені в нотатках")
    ap.add_argument("--count", action="store_true", help="лише підсумок")
    ap.add_argument("--all", action="store_true", help=f"показати всіх, а не перші {LIMIT}")
    ap.add_argument("--id", help="одна людина за номером")
    a = ap.parse_args()
    if not any([a.given, a.surname, a.patronymic, a.place, a.born, a.died, a.sex, a.line, a.id]):
        ap.error("потрібна хоча б одна умова")
    tree = Tree()
    if a.id and a.id not in tree.P:
        ap.error(f"людини {a.id} немає")
    wanted = set()
    if a.given:
        q = norm(a.given)
        wanted = {q} if a.exact else GROUPS.get(q, {q})

    hits, unknown, how = [], collections.Counter(), collections.Counter()
    for i, p in tree.P.items():
        marks = []
        if a.id and i != a.id or a.sex and p.get("sex") != a.sex or a.line and (i not in tree.up or i == tree.root):
            continue
        if a.given:
            if not wanted & set(words(p.get("given"))):
                if a.exact or not any(wanted & set(words(re.sub(r"\(.*?\)", "", v))) for v in (p.get("variants") or []) + [p.get("latin") or ""]):
                    continue
                marks.append("лише в «інших написаннях»")
        if a.patronymic and not norm(p.get("patronymic")).startswith(norm(a.patronymic)):
            continue
        if a.surname:
            q = surname_forms(a.surname)
            has = lambda vals: any(q & set(words(v)) for v in vals if v)
            if has([p.get("surname")]):
                pass
            elif has([p.get("alias_surname")]):
                marks.append("друге прізвище")
            elif has(re.sub(r"\(.*?\)", "", v) for v in (p.get("variants") or []) + (p.get("surname_variants") or [])):
                marks.append("інше написання")
            elif has(p.get("married_names") or []):
                marks.append("прізвище в шлюбі")
            else:
                continue
        b, d = p.get("birth") or {}, p.get("death") or {}
        if a.place and not place_match(tree.places, a.place, b.get("place")):
            if any(place_match(tree.places, a.place, x) for x in [d.get("place")] + tree.wedding[i]):
                marks.append("місце смерті чи шлюбу")
            elif any(place_match(tree.places, a.place, tree.S[s].get("parish")) for s in (p.get("sources") or []) if s in tree.S):
                marks.append("місце лише за парафією джерел")
            else:
                if not (b.get("place") or d.get("place") or tree.wedding[i] or any(tree.S[s].get("parish") for s in (p.get("sources") or []) if s in tree.S)):
                    unknown["місця"] += 1
                continue
        skip = False
        for rng, ev, label in ((a.born, birth_date(p), "народження"), (a.died, d.get("date"), "смерті")):
            if rng:
                y = years(ev)
                if not y:
                    unknown[label] += 1
                if not y or y[1] < rng[0] or y[0] > rng[1]:
                    skip = True
        if skip:
            continue
        hits.append((years(birth_date(p)) or (9999,), i, marks))
        how.update(marks)

    hits.sort(key=lambda h: (h[0], int(h[1][1:])))
    kinds = collections.Counter()
    rows = []
    for _, i, marks in hits:
        p, r = tree.P[i], tree.relation(i)
        k = "корінь" if i == tree.root else "прямі предки" if i in tree.up else "кровна рідня" if i in tree.blood else \
            "через шлюб" if i in tree.hop else "без зв'язку"
        kinds[k] += 1
        b, d = p.get("birth") or {}, p.get("death") or {}
        life = f"{birth_date(p) or '?'} – {d.get('date') or '?'}"
        where = b.get("place") or d.get("place") or ""
        rows.append(f"{i}  {tree.name(i)}, {life}{', ' + where if where else ''}\n      {r}" + (f"  [{'; '.join(marks)}]" if marks else ""))
    if not a.count:
        shown = rows if a.all else rows[:LIMIT]
        print("\n".join(shown))
        if len(rows) > len(shown):
            print(f"… ще {len(rows) - len(shown)}; усі: --all")
        print()
    print(f"Знайдено: {len(hits)} із {len(tree.P)}" + (" (" + ", ".join(f"{k} {n}" for k, n in kinds.most_common()) + ")" if hits else ""))
    if a.given:
        c = collections.Counter(tree.P[i].get("given") or "?" for _, i, _ in hits)
        print("Написання імені: " + (", ".join(f"{k} {n}" for k, n in c.most_common()) or "немає"))
        if not a.exact and norm(a.given) not in GROUPS:
            print("Варіантів цього імені в списку NAMES немає: шукано лише таке написання.")
        notes = list(mentions(tree, wanted, a.surname))
        if notes:
            print(f"Згадки в нотатках: {len(notes)}; там можуть бути люди без власного запису" + ("" if a.notes else " (показати: --notes)"))
            if a.notes:
                for i, n in notes:
                    print(f"  {i} {tree.name(i)}: {n}")
    for k, n in how.items():
        print(f"З них {k}: {n}")
    for k, n in unknown.items():
        print(f"Не враховано, бо немає {'' if k == 'місця' else 'дати '}{k}: {n}")
    prob = sum("імовірно" in r for r in rows)
    if prob:
        print(f"Спорідненість стоїть на ймовірному зв'язку: {prob}")


if __name__ == "__main__":
    main()
