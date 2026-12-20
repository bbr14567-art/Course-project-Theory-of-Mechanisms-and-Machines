# -*- coding: utf-8 -*-
"""Пересборка HTML-страниц из .ipynb.

Для каждой пары (ноутбук, страница):
  1. пытается исполнить ноутбук целиком (nbclient) и сохраняет исполненную
     версию обратно в .ipynb (как «Run All + Save»);
  2. конвертирует в HTML (nbconvert) и навешивает скрипт свёрнутого кода.
Если исполнение упало — страница строится из уже сохранённых выводов.
"""
import os
import subprocess
import sys

import nbformat
from nbclient import NotebookClient

BASE = os.path.dirname(os.path.abspath(__file__))

JOBS = [
    ("1_2 page.ipynb",         "1_2_page.html"),
    ("3 page_evolv.ipynb",     "3_page_evolv.html"),
    ("3 page_planetary.ipynb", "3_page_planetary.html"),
    ("4 page.ipynb",           "4_page.html"),
]

JS = """
<script>
// Код ячеек свёрнут по умолчанию; разворачивается кликом по строке «Показать код».
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".jp-CodeCell .jp-Cell-inputWrapper").forEach((w) => {
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.textContent = "Показать код ячейки";
    s.style.cursor = "pointer";
    s.style.color = "#666";
    s.style.margin = "2px 0 6px 42px";
    w.parentNode.insertBefore(d, w);
    d.appendChild(s);
    d.appendChild(w);
  });
});
</script>
</body>"""


def build_one(src, out):
    path = os.path.join(BASE, src)
    nb = nbformat.read(path, as_version=4)
    try:
        NotebookClient(nb, timeout=300, kernel_name="python3").execute()
        nbformat.write(nb, path)
        print("executed :", src)
    except Exception as e:
        print("exec failed (беру сохранённые выводы):", src, type(e).__name__)
    out_html = os.path.join(BASE, out)
    subprocess.run(
        [sys.executable, "-m", "nbconvert", "--to", "html", path,
         "--output", out[:-len(".html")], "--output-dir", BASE],
        check=True, capture_output=True)
    with open(out_html, encoding="utf-8") as f:
        html = f.read()
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html.replace("</body>", JS, 1))
    print("page     :", out)


if __name__ == "__main__":
    for job in JOBS:
        build_one(*job)
    print("build done")