#!/usr/bin/env python3
"""Перевіряє, чи є на Архіумі ЦДІАЛ скани справ фонду 201, опис 4А (греко-католицькі метрики).

Запуск:  python tools/archium_check.py 224 1513      (номери справ)
Картку справи знаходить за номером і звіряє з її заголовком. Скани є, якщо переглядач показує кадри.
"""
import re
import sys
import time
import urllib.request

BASE = "https://archium.tsdial.archives.gov.ua"
OFFSET = 137273  # id картки = номер справи + зсув; зсув трохи різний у різних частинах опису


def get(path):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(BASE + path, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5)


def card(card_id):
    """(номер справи як текст, заголовок) з картки; (None, "") якщо це не фонд 201 опис 4а."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", get(f"/files/{card_id}/")))
    m = re.search(r"Фонд 201 Опис 4[аА] Справа (\S+)(.*?)(?:Замовити|©)", text)
    return (m.group(1), m.group(2).strip()) if m else (None, "")


def find(case):
    """id картки справи: рухаємося від здогаду на різницю номерів, доки не збіжиться."""
    card_id = case + OFFSET
    for _ in range(8):
        number, title = card(card_id)
        if number == str(case):
            return card_id, title
        digits = re.match(r"\d+", number or "")
        if not digits:
            return None, ""
        card_id += (case - int(digits.group())) or 1
        time.sleep(0.5)
    return None, ""


def main():
    if len(sys.argv) < 2 or not all(x.isdigit() for x in sys.argv[1:]):
        raise SystemExit("Вкажіть номери справ: python tools/archium_check.py 224 1513")
    found = 0
    for case in map(int, sys.argv[1:]):
        card_id, title = find(case)
        if card_id is None:
            print(f"{case}\tКАРТКУ НЕ ЗНАЙДЕНО")
            continue
        frames = get(f"/file-viewer/{card_id}").count("data-observe-src")
        found += frames > 0
        print(f"{case}\t{'Є СКАНИ: ' + str(frames) if frames else 'немає'}\t{BASE}/files/{card_id}/\t{title[:110]}", flush=True)
        time.sleep(0.5)
    print(f"Справ зі сканами: {found}")


if __name__ == "__main__":
    main()
