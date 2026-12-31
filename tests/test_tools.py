"""Скрипти працюють і з порожнім каркасом, і з прикладом."""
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
