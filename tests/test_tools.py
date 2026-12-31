"""Скрипти працюють і з порожнім каркасом, і з прикладом."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(script, *args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, os.path.join(ROOT, "tools", script), *args],
                          capture_output=True, text=True, encoding="utf-8", env=env)


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.demo, self.empty = os.path.join(tmp.name, "demo"), os.path.join(tmp.name, "empty")
        shutil.copytree(os.path.join(ROOT, "examples", "demo", "data"), os.path.join(self.demo, "data"))
        shutil.copytree(os.path.join(ROOT, "data"), os.path.join(self.empty, "data"))

    def read(self, name):
        with open(os.path.join(self.demo, "output", name), encoding="utf-8") as fh:
            return fh.read()

    def test_build_without_warnings(self):
        for project in (self.demo, self.empty):
            r = run("build.py", "--project", project)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("1 NAME Іван Степанович /Калинюк/", self.read("tree.ged"))
        self.assertIn("Вигаданий архів 1-1-11", self.read("what_to_find.html"))

    def test_build_reports_broken_link(self):
        path = os.path.join(self.demo, "data", "tree.json")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace('"husband": "I5"', '"husband": "I99"'))
        self.assertIn("невідома особа I99", run("build.py", "--project", self.demo).stderr)

    def build(self, change):
        """Зібрати приклад зі зміненою базою; повернути stderr."""
        path = os.path.join(self.demo, "data", "tree.json")
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        change(d, {x["id"]: x for k in ("people", "families", "sources") for x in d[k]})
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        r = run("build.py", "--project", self.demo)
        self.assertNotIn("Traceback", r.stderr)
        return r.stderr

    def test_probable_link_in_gedcom(self):
        self.build(lambda d, x: None)
        ged = self.read("tree.ged")
        self.assertIn("2 STAT challenged", ged)
        self.assertIn("ЙМОВІРНО, НЕ ДОВЕДЕНО: зв'язок з батьком (F4)", ged)
        self.assertIn("3 QUAY 3", ged)

    def test_sparse_and_odd_data(self):
        def change(d, x):
            for p in d["people"]:
                for k in ("sex", "birth", "death", "patronymic"):
                    p.pop(k, None)
            for f in d["families"]:
                f.pop("marriage", None)
            x["I3"]["death"] = {}
            x["I2"]["birth"] = {"date": "1902..1905", "calendar": "julian"}
        self.assertEqual(self.build(change), "")
        self.assertIn("2 DATE BET @#DJULIAN@ 1902 AND @#DJULIAN@ 1905", self.read("tree.ged"))
        self.assertIn("1 DEAT Y", self.read("tree.ged"))
        self.assertEqual(run("people.py", "--born", "1900-1910", "--project", self.demo).returncode, 0)
        self.assertEqual(run("book_status.py", "--project", self.demo).returncode, 0)

    def test_late_window_and_bad_date(self):
        def change(d, x):
            x["I2"]["birth"]["date"] = "1900-13-01"
            x["I2"].pop("death")
            x["I3"]["birth"]["date"] = "1927"
        self.assertIn("незрозуміла дата «1900-13-01»", self.build(change))

    def test_adoption_keeps_blood_line(self):
        def change(d, x):
            d["families"].insert(0, {"id": "F9", "husband": "I7", "children": ["I2"], "child_links": {"I2": {"type": "adopted"}}})
        self.assertEqual(self.build(change), "")
        self.assertIn("2 PEDI adopted", self.read("tree.ged"))
        self.assertIn("Іван Степанович", self.read("what_to_find.html"))

    def test_rite_puts_own_books_first(self):
        reg = os.path.join(self.demo, "data", "book_registry.csv")
        with open(reg, "a", encoding="utf-8") as fh:
            fh.write("Вигадівка;Вигадівка (Стара Вигадівка);рим.-кат.;хрещені;1866;1880;Вигаданий архів;1;1;99;Онлайн;;https://example.org/99;;;приклад;;не читано;\n")

        def books(rite):
            self.build(lambda d, x: [p.update(rite=rite) for p in d["people"]])
            data = self.read("what_to_find.html")
            return tuple(f'"shifr": "Вигаданий архів 1-1-{n}"' in data for n in (11, 99))
        self.assertEqual(books("рим.-кат."), (False, True))
        self.assertEqual(books(""), (True, True))

    def test_book_status(self):
        for project in (self.demo, self.empty):
            r = run("book_status.py", "--project", project)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
        md = self.read("status.md")
        self.assertIn("прочитано 2 з 6", md)
        self.assertIn("Хто батьки Марії Вербівської?", md)
        self.assertIn("Марія Вербівська (I4)", md)

    def test_people(self):
        r = run("people.py", "Ганна", "--project", self.demo)   # Ганна = Анна
        self.assertIn("I6", r.stdout)
        r = run("people.py", "--place", "Стара Вигадівка", "--count", "--project", self.demo)
        self.assertIn("Знайдено: 8 із 8", r.stdout)


if __name__ == "__main__":
    unittest.main()
