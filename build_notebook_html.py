# -*- coding: utf-8 -*-
"""Генерация HTML-страниц «как ipynb» с пересчётом через Pyodide (WebAssembly).

Страница выглядит как ноутбук: кодовые ячейки свёрнуты по умолчанию, подписаны
«ячейка [i]», внутри — нумерация строк с 0 и подсветка синтаксиса; выводы
(текст/таблицы/картинки) стоят после своей ячейки, картинки на всю ширину,
таблицы с прокруткой.

Сверху — зелёная треугольная кнопка ▶: по нажатию Pyodide исполняет КОД ЯЧЕЕК
НОУТБУКА прямо в браузере (без сервера) и подставляет свежие выводы вместо
сохранённых. Если в ноутбуке есть ячейка с вводом данных (виджеты), она на
странице отображается рабочей формой — там же, где в ipynb.

Запуск:  python build_notebook_html.py [--no-run]
"""
import html as html_mod
import json
import os
import sys

import markdown
import nbformat
from nbclient import NotebookClient

BASE = os.path.dirname(os.path.abspath(__file__))

JOBS = [
    ("1_2 page.ipynb",         "1_2_page.html"),
    ("3 page_evolv.ipynb",     "3_page_evolv.html"),
    ("3 page_planetary.ipynb", "3_page_planetary.html"),
    ("4 page.ipynb",           "4_page.html"),
]

MECH_OPTIONS = [
    "Измерительные колеса", "Редукторы турбин и турбомашин",
    "Станки металло режущие", "Пассажирский ж.-д. подвижный состав",
    "Товарный ж.-д. подвижный состав", "Легковые автомобили",
    "Грузовые автомобили", "Тракторы", "Редукторы общего назначения",
    "Зубчатые колеса прокатных станов", "Шахтные лебедки",
    "Крановые механизмы", "Сельскохозяйственные машины",
]

# Подстановка вместо ячейки ввода виджетов: параметры приходят из формы.
WIDGET_STUB = '''# (на странице эта ячейка заменена рабочей формой ввода)
Z1 = int(_P["z1"]); Z2 = int(_P["z2"]); M = float(_P["m"]); N_RPM = float(_P["n"])
ALF = float(_P["alf"]); KIND = _P["kind"]; PURPOSE = _P["purpose"]
MECH = _P["mech"]; BETA_IN = float(_P["beta"]); P4 = float(_P["p4"])
if P4 <= 0:
    raise ValueError("Подача стола P4 должна быть больше 0")
display(Markdown(
    f"**Ввод:** z1={Z1}, z2={Z2}, m={M}, n={N_RPM} об/мин, "
    f"угол зацепления {ALF}°; вид: {KIND.lower()}; "
    f"назначение: {PURPOSE}; механизм: {MECH}; подача = {P4} мм/об"))
'''

PRELUDE = '''
import sys, io, json, base64, types
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

class Markdown:
    def __init__(self, text):
        self.text = text

class HTML:
    def __init__(self, data):
        self.data = data

_OUTS = []

def display(obj):
    if isinstance(obj, Markdown):
        _OUTS.append({"kind": "md", "text": obj.text})
    elif isinstance(obj, HTML):
        _OUTS.append({"kind": "html", "text": obj.data})
    elif isinstance(obj, pd.Styler):
        _OUTS.append({"kind": "html", "text": obj.to_html()})
    elif isinstance(obj, pd.DataFrame):
        _OUTS.append({"kind": "html", "text": obj.to_html()})
    elif isinstance(obj, str):
        _OUTS.append({"kind": "text", "text": obj})
    else:
        _OUTS.append({"kind": "text", "text": repr(obj)})

_ipy = types.ModuleType("IPython")
_ipyd = types.ModuleType("IPython.display")
_ipyd.display = display
_ipyd.Markdown = Markdown
_ipy.display = _ipyd
sys.modules["IPython"] = _ipy
sys.modules["IPython.display"] = _ipyd

def run_all(cells_json, params_json):
    g = globals()
    g["_P"] = json.loads(params_json)
    results = []
    for cell in json.loads(cells_json):
        outs = []
        buf = io.StringIO()
        fig_before = set(plt.get_fignums())
        old = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = buf, buf
        _OUTS.clear()
        err = None
        try:
            exec(cell["src"], g)
        except Exception as e:
            err = type(e).__name__ + ": " + str(e)
        finally:
            sys.stdout, sys.stderr = old
        text = buf.getvalue()
        if text.strip():
            outs.append({"kind": "text", "text": text})
        outs.extend(_OUTS)
        for f in [f for f in plt.get_fignums() if f not in fig_before]:
            b = io.BytesIO()
            plt.figure(f).savefig(b, format="png", dpi=110, bbox_inches="tight")
            outs.append({"kind": "png", "b64": base64.b64encode(b.getvalue()).decode()})
        results.append({"idx": cell["idx"], "outs": outs, "err": err})
        if err:
            break
    return json.dumps(results)
'''

CSS = """
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
         background: #f9f9f9; color: #191919; margin: 0; padding: 20px 14px; }
  .wrap { max-width: 1150px; margin: 0 auto; }
  h1 { font-size: 20px; margin: 0 0 10px; }
  .topbar { display: flex; gap: 10px; align-items: center; background: #fff;
      border: 1px solid rgba(11,11,11,.10); border-radius: 12px;
      padding: 10px 14px; margin: 0 0 16px; }
  .run { background: #1a7f37; color: #fff; border: 0; border-radius: 8px;
      width: 44px; height: 34px; font-size: 15px; cursor: pointer; }
  .run:disabled { background: #9bc7a5; cursor: wait; }
  #status { font-size: 12px; color: #666; }
  .cell { background: #fff; border: 1px solid rgba(11,11,11,.10);
      border-radius: 10px; padding: 8px 14px; margin: 0 0 12px; }
  .cell > summary { cursor: pointer; color: #257de0; font-size: 13px;
      user-select: none; }
  .codebox { display: flex; font-family: ui-monospace, Consolas, monospace;
      font-size: 12.5px; line-height: 1.5; margin-top: 6px; }
  .gutter { text-align: right; padding: 0 10px 0 2px; color: #999;
      user-select: none; white-space: pre; }
  pre.code { margin: 0; overflow-x: auto; flex: 1; background: transparent; }
  .outputs { margin-top: 8px; }
  .outputs img { max-width: 100%; height: auto; }
  .outputs .tblwrap, table { max-width: 100%; }
  .tblwrap { overflow-x: auto; }
  pre.out { background: #f6f8fa; border-radius: 6px; padding: 8px 10px;
      font-size: 12.5px; overflow-x: auto; }
  pre.out.err { color: #b3261e; }
  .md { font-size: 14px; }
  table { border-collapse: collapse; font-size: 12.5px; }
  td, th { border: 1px solid #e0e0e0; padding: 3px 7px; text-align: right; }
  th { background: #f3f4f6; }
  .form { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .field { display: flex; flex-direction: column; font-size: 11px; color: #666; }
  .field input, .field select { font-size: 13px; padding: 4px 6px;
      border: 1px solid #c2c2c2; border-radius: 6px; min-width: 70px; }
"""

JS = """
const $ = (id) => document.getElementById(id);
const setStatus = (t) => { $("status").textContent = t; };
let py = null, kernel = false;

function mdToHtml(text) {
  // лёгкий рендер: **bold**, списки, переносы
  let h = text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
              .replace(/\\*\\*(.+?)\\*\\*/g, "<b>$1</b>");
  h = h.split("\\n").map(line => {
    const t = line.trim();
    if (t.startsWith("* ") || t.startsWith("- "))
      return "<div>• " + t.slice(2) + "</div>";
    return "<div>" + t + "</div>";
  }).join("");
  return h;
}

function renderOutputs(div, res) {
  let h = "";
  for (const o of res.outs) {
    if (o.kind === "png") h += `<img alt="" src="data:image/png;base64,${o.b64}">`;
    else if (o.kind === "html") h += `<div class="tblwrap">${o.text}</div>`;
    else if (o.kind === "md") h += `<div class="md">${mdToHtml(o.text)}</div>`;
    else h += `<pre class="out">${o.text.replace(/&/g,"&amp;").replace(/</g,"&lt;")}</pre>`;
  }
  if (res.err) h += `<pre class="out err">${res.err}</pre>`;
  div.innerHTML = h || "";
}

function readForm() {
  const g = (id, d) => { const el = $(id); return el ? el.value : d; };
  return { z1: +g("f_z1", 14), z2: +g("f_z2", 28), m: +g("f_m", 10),
           n: +g("f_n", 2000), alf: +g("f_alf", 20), kind: g("f_kind", "Цилиндрическая"),
           purpose: g("f_purpose", "Скоростные"), mech: g("f_mech", "Шахтные лебедки"),
           beta: +g("f_beta", 20), p4: +g("f_p4", 1) };
}

async function ensurePy() {
  if (py) return;
  setStatus("Загрузка Python в браузер (первый раз ~30–60 с)…");
  if (!window.loadPyodide) {
    await new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.js";
      s.onload = res; s.onerror = rej;
      document.head.appendChild(s);
    });
  }
  py = await loadPyodide({indexURL: "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/"});
  setStatus("Загрузка пакетов…");
  await py.loadPackage(NEEDED);
  py.runPython(PRELUDE);
  kernel = true;
}

$("go").addEventListener("click", async () => {
  const btn = $("go"); btn.disabled = true;
  try {
    await ensurePy();
    setStatus("Пересчёт (исполняется код ноутбука)…");
    py.globals.set("CELLS", CELLS);
    py.globals.set("PARAMS_JSON", JSON.stringify(readForm()));
    const out = py.runPython("run_all(CELLS, PARAMS_JSON)");
    const results = JSON.parse(out);
    for (const r of results) {
      const div = document.querySelector(`[data-cell="${r.idx}"]`);
      if (div) renderOutputs(div, r);
      if (r.err) setStatus("Ошибка в ячейке " + r.idx + ": " + r.err);
    }
    if (!results.some(r => r.err)) setStatus("Готово.");
  } catch (e) {
    setStatus("Ошибка: " + e);
    console.error(e);
  } finally {
    btn.disabled = false;
  }
});
"""


def code_block(source):
    lines = source.splitlines()
    gutter = "\n".join(str(i) for i in range(len(lines)))
    return (f'<div class="codebox"><div class="gutter">{gutter}</div>'
            f'<pre class="code"><code class="language-python">'
            f'{html_mod.escape(source)}</code></pre></div>')


def output_html(o):
    if o["output_type"] == "stream":
        txt = "".join(o.get("text", []))
        return f'<pre class="out">{html_mod.escape(txt)}</pre>'
    if o["output_type"] == "error":
        txt = f'{o.get("ename", "")}: {o.get("evalue", "")}'
        return f'<pre class="out err">{html_mod.escape(txt)}</pre>'
    data = o.get("data", {})
    if "text/html" in data:
        return f'<div class="tblwrap">{"".join(data["text/html"])}</div>'
    if "image/png" in data:
        return f'<img alt="" src="data:image/png;base64,{"".join(data["image/png"])}">'
    if "text/markdown" in data:
        return (f'<div class="md">'
                f'{markdown.markdown("".join(data["text/markdown"]), extensions=["nl2br"])}</div>')
    if "text/plain" in data:
        txt = "".join(data["text/plain"])
        if txt.startswith("VBox("):
            return ""
        return f'<pre class="out">{html_mod.escape(txt)}</pre>'
    return ""


def widget_form():
    mech = "\n".join(
        f'<option{" selected" if o == "Шахтные лебедки" else ""}>{o}</option>'
        for o in MECH_OPTIONS)
    return f"""<div class="form">
  <label class="field">z1<input id="f_z1" type="number" value="14" style="width:60px"></label>
  <label class="field">z2<input id="f_z2" type="number" value="28" style="width:60px"></label>
  <label class="field">m<input id="f_m" type="number" step="0.1" value="10" style="width:65px"></label>
  <label class="field">n<input id="f_n" type="number" value="2000" style="width:80px"></label>
  <label class="field">угол зацепления<input id="f_alf" type="number" value="20" style="width:60px"></label>
  <label class="field">вид передачи<select id="f_kind"><option>Цилиндрическая</option><option>Коническая</option></select></label>
  <label class="field">назначение зубчатой передачи<select id="f_purpose"><option>Силовые</option><option selected>Скоростные</option><option>Отсчётные</option></select></label>
  <label class="field">назначение механизма<select id="f_mech">{mech}</select></label>
  <label class="field">beta<input id="f_beta" type="number" value="20" style="width:60px"></label>
  <label class="field">подача стола<input id="f_p4" type="number" step="0.5" value="1" style="width:65px"></label>
</div>"""


def is_widget_cell(src):
    return "if WIDGETS:" in src


def render_nb(nb, title, needed_pkgs):
    cells_prog = []
    parts = [f"<!doctype html>\n<html lang=\"ru\">\n<head>\n<meta charset=\"utf-8\">\n"
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
             f"<title>{html_mod.escape(title)}</title>\n"
             "<link rel=\"stylesheet\" href=\"https://cdn.jsdelivr.net/npm/"
             "highlight.js@11.9.0/styles/github.min.css\">\n"
             f"<style>{CSS}</style>\n</head>\n<body>\n<div class=\"wrap\">\n"]
    parts.append(f"""
<h1>{html_mod.escape(title)}</h1>
<div class="topbar">
  <button id="go" class="run" title="Пересчитать: код ноутбука исполняется в браузере (Pyodide)">▶</button>
  <span id="status">Кнопка ▶ Исполнение кода ячеек.</span>
</div>
""")
    for i, cell in enumerate(nb["cells"]):
        if cell["cell_type"] == "markdown":
            txt = "".join(cell["source"])
            parts.append(f'<div class="cell md">{markdown.markdown(txt, extensions=["nl2br"])}</div>')
            continue
        src = "".join(cell["source"])
        if is_widget_cell(src):
            cells_prog.append({"idx": i, "src": WIDGET_STUB})
            parts.append(
                f'<details class="cell"><summary>ячейка [{i}] — ввод данных</summary>'
                + code_block(src) + "</details>"
                + f'<div class="outputs" data-cell="{i}">{widget_form()}</div>')
        else:
            cells_prog.append({"idx": i, "src": src})
            outs = "".join(output_html(o) for o in cell.get("outputs", []))
            parts.append(
                f'<details class="cell"><summary>ячейка [{i}]</summary>'
                + code_block(src) + "</details>"
                + f'<div class="outputs" data-cell="{i}">{outs}</div>')
    parts.append(f"""
<script>
const NEEDED = {json.dumps(needed_pkgs)};
const CELLS = {json.dumps(json.dumps(cells_prog))};
const PRELUDE = {json.dumps(PRELUDE)};
</script>
<script src="https://cdn.jsdelivr.net/npm/highlight.js@11.9.0/lib/core.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/highlight.js@11.9.0/lib/languages/python.min.js"></script>
<script>hljs.highlightAll();</script>
<script>{JS}</script>
</div></body></html>""")
    return "".join(parts)


def main():
    run_nb = "--no-run" not in sys.argv
    for src, out in JOBS:
        path = os.path.join(BASE, src)
        nb = nbformat.read(path, as_version=4)
        if run_nb:
            try:
                NotebookClient(nb, timeout=300, kernel_name="python3").execute()
                nbformat.write(nb, path)
                print("executed:", src)
            except Exception as e:
                print("exec failed (рендерю с сохранёнными выводами):", src, type(e).__name__)
        all_src = "\n".join("".join(c["source"]) for c in nb["cells"])
        needed = ["numpy", "pandas", "matplotlib"]
        if "import sympy" in all_src:
            needed.append("sympy")
        html = render_nb(nb, src[:-len(".ipynb")], needed)
        out_html = os.path.join(BASE, out)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html)
        print("page:", out, os.path.getsize(out_html), "bytes")
    print("build done")


if __name__ == "__main__":
    main()