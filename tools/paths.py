"""Шляхи проєкту, спільні для всіх скриптів.

За замовчуванням проєкт — тека, у якій лежить tools/. Інший проєкт (наприклад, приклад):
    python tools/build.py --project examples/demo
"""
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(TOOLS, "templates")


def _project():
    if "--project" in sys.argv:
        i = sys.argv.index("--project")
        if i + 1 >= len(sys.argv):
            raise SystemExit("--project: вкажіть теку проєкту")
        path = os.path.abspath(sys.argv[i + 1])
        del sys.argv[i:i + 2]
        if not os.path.exists(os.path.join(path, "data", "tree.json")):
            raise SystemExit(f"--project: у {path} немає data/tree.json")
        return path
    return os.path.dirname(TOOLS)


BASE = _project()
