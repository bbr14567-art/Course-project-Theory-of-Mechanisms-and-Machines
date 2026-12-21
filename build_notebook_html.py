# -*- coding: utf-8 -*-
"""Генерация HTML-страниц «как ipynb» с пересчётом через Pyodide (WebAssembly).

Страница выглядит как ноутбук: кодовые ячейки свёрнуты по умолчанию, подписаны
«ячейка [i]», внутри — нумерация строк с 0 и подсветка синтаксиса; выводы
стоят после своей ячейки. Ячейки с виджетами ipywidgets на странице
превращаются в рабочую HTML-форму в том же месте, а при пересчёте ▶ код
исполняется в браузере (Pyodide) с параметрами из формы.

Запуск:  python build_notebook_html.py [--no-run]
"""
import ast
import html as html_mod
import json
import os
import re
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

WIDGET_TYPES = {
    "IntText": "int", "IntSlider": "int",
    "FloatText": "float", "FloatSlider": "float",
    "Text": "str", "Checkbox": "bool",
    "Dropdown": "select", "Select": "select", "ToggleButtons": "select",
}

WIDGET_RE = re.compile(
    r"(\w+)\s*=\s*W\.(" + "|".join(WIDGET_TYPES) + r")\((.*?)\)", re.S)


def _split_args(s):
    parts, depth, cur, quote = [], 0, "", None
    for ch in s:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            cur += ch
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    if cur.strip():
        parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def _parse_kwargs(s):
    out = {}
    for p in _split_args(s):
        if "=" in p:
            k, v = p.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _resolve_var(src, expr):
    for var in re.findall(r"\w+", expr):
        m = re.search(rf"\b{var}\s*=\s*(\[.*?\]|\{{.*?\}})\n", src, re.S)
        if not m:
            continue
        try:
            val = ast.literal_eval(m.group(1))
        except Exception:
            continue
        if isinstance(val, dict):
            return list(val.keys())
        return val
    return None


def _widget_defs(src):
    defs = []
    for m in WIDGET_RE.finditer(src):
        name, wtype, args = m.groups()
        kw = _parse_kwargs(args)
        desc = ""
        if "description" in kw:
            try:
                desc = ast.literal_eval(kw["description"])
            except Exception:
                desc = kw["description"]
        default = None
        if "value" in kw:
            try:
                default = ast.literal_eval(kw["value"])
            except Exception:
                default = kw["value"]
        options = None
        if "options" in kw:
            try:
                options = ast.literal_eval(kw["options"])
            except Exception:
                options = _resolve_var(src, kw["options"])
        defs.append({"name": name, "type": WIDGET_TYPES[wtype],
                     "desc": str(desc or name), "default": default,
                     "options": options})
    return defs


def _transform_cell(src):
    def _rep(m):
        name, args = m.group(1), m.group(3)
        return f'{name} = _MK("{name}")({args})'
    return WIDGET_RE.sub(_rep, src)


def _field_html(w):
    name, wid = w["name"], f'w_{w["name"]}'
    label = html_mod.escape(w["desc"])
    t = w["type"]
    if t == "bool":
        checked = " checked" if w["default"] else ""
        return (f'<label class="field">{label}'
                f'<input type="checkbox" id="{wid}" data-w="{name}" '
                f'data-wtype="bool"{checked}></label>')
    if t == "select":
        opts = w["options"] or []
        nums = all(isinstance(o, (int, float)) and not isinstance(o, bool)
                   for o in opts) if opts else False
        wtype = "num" if nums else "str"
        sel = "".join(
            f'<option value="{html_mod.escape(str(o))}"'
            f'{" selected" if str(o) == str(w["default"]) else ""}>'
            f'{html_mod.escape(str(o))}</option>' for o in opts)
        return (f'<label class="field">{label}'
                f'<select id="{wid}" data-w="{name}" '
                f'data-wtype="{wtype}">{sel}</select></label>')
    step = '1' if t == "int" else "any"
    val = "" if w["default"] is None else html_mod.escape(str(w["default"]))
    return (f'<label class="field">{label}'
            f'<input type="number" step="{step}" value="{val}" '
            f'id="{wid}" data-w="{name}" data-wtype="{t}"></label>')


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

class _Widget:
    def __init__(self, value=None):
        self.value = value

class _MK:
    def __init__(self, name):
        self._name = name
    def __call__(self, *a, **k):
        w = _Widget(_PARAMS.get(self._name, k.get("value")))
        w.options = k.get("options", [])
        return w

_OUTS = []

def display(obj):
    if isinstance(obj, Markdown):
        _OUTS.append({"kind": "md", "text": obj.text})
    elif isinstance(obj, HTML):
        _OUTS.append({"kind": "html", "text": obj.data})
    elif hasattr(obj, "to_html"):
        _OUTS.append({"kind": "html", "text": obj.to_html()})
    elif isinstance(obj, str):
        _OUTS.append({"kind": "text", "text": obj})

_iw = types.ModuleType("ipywidgets")
class _AnyWidget:
    def __init__(self, *a, **k):
        pass
for _n in ("Label", "HBox", "VBox", "Checkbox", "Dropdown", "Select",
           "IntText", "FloatText", "Text", "Slider", "IntSlider",
           "FloatSlider", "ToggleButtons"):
    setattr(_iw, _n, _AnyWidget)
sys.modules["ipywidgets"] = _iw

_ipy = types.ModuleType("IPython")
_ipy.get_ipython = lambda: None
_ipy.version_info = (8, 0, 0)
_ipyd = types.ModuleType("IPython.display")
_ipyd.display = display
_ipyd.Markdown = Markdown
_ipyd.HTML = HTML
_ipy.display = _ipyd
sys.modules["IPython"] = _ipy
sys.modules["IPython.display"] = _ipyd

def run_all(cells_json, params_json):
    g = globals()
    g["_PARAMS"] = json.loads(params_json)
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
  #loader { position: fixed; inset: 0; background: rgba(249,249,249,.92);
      z-index: 1000; display: flex; align-items: center; justify-content: center; }
  .ldbox { background: #fff; border: 1px solid rgba(11,11,11,.10);
      border-radius: 12px; padding: 24px 32px; text-align: center;
      font-size: 14px; color: #333; max-width: 480px; }
  .spin { width: 42px; height: 42px; margin: 0 auto 12px;
      border: 4px solid #e7e7e7; border-top-color: #257de0;
      border-radius: 50%; animation: rot 1s linear infinite; }
  @keyframes rot { to { transform: rotate(360deg); } }
  .ldbox button { margin-top: 10px; padding: 6px 18px; border: 0;
      border-radius: 8px; background: #257de0; color: #fff; cursor: pointer; }
"""

JS = """
const $ = (id) => document.getElementById(id);
const setStatus = (t) => {
  $("status").textContent = t;
  const ls = $("loadStatus");
  if (ls) ls.textContent = t;
};
function hideLoader() {
  const l = $("loader");
  if (l) l.style.display = "none";
}
function showLoaderError(e) {
  const l = $("loader");
  if (!l) return;
  l.innerHTML = '<div class="ldbox">Не удалось загрузить окружение: ' +
    String(e) + '<br><button id="ldClose">Закрыть</button></div>';
  $("ldClose").onclick = hideLoader;
}
let py = null, kernel = false;

function mdToHtml(text) {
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
    if (o.kind === "png") h += `<img loading="lazy" alt="" src="data:image/png;base64,${o.b64}">`;
    else if (o.kind === "html") h += `<div class="tblwrap">${o.text}</div>`;
    else if (o.kind === "md") h += `<div class="md">${mdToHtml(o.text)}</div>`;
    else h += `<pre class="out">${o.text.replace(/&/g,"&amp;").replace(/</g,"&lt;")}</pre>`;
  }
  if (res.err) h += `<pre class="out err">${res.err}</pre>`;
  div.innerHTML = h || "";
}

function readForm() {
  const p = {};
  document.querySelectorAll("[data-w]").forEach((el) => {
    const name = el.dataset.w, t = el.dataset.wtype;
    if (t === "bool") p[name] = el.checked;
    else if (t === "int") p[name] = parseInt(el.value, 10);
    else if (t === "float" || t === "num") p[name] = parseFloat(el.value);
    else p[name] = el.value;
  });
  return p;
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}

// Переход с главной (окружение уже грузилось в этой вкладке) — без экрана
// загрузки; прямой заход на страницу — с экраном.
let cameFromMain = false;
try { cameFromMain = sessionStorage.getItem("tmm_env") === "1"; } catch (e) {}
if (cameFromMain) hideLoader();

const worker = new Worker("runner.js");
let started = false;

worker.onmessage = (ev) => {
  const m = ev.data;
  if (m.t === "status") setStatus(m.text);
  else if (m.t === "ready") {
    try { sessionStorage.setItem("tmm_env", "1"); } catch (e) {}
    setStatus("Исполнение ячеек");
    hideLoader();
  } else if (m.t === "cell") {
    setStatus(`Исполнение ячеек: ${m.i + 1}/${m.n}…`);
  } else if (m.t === "result") {
    const res = JSON.parse(m.data);
    const div = document.querySelector(`[data-cell="${res.idx}"]`);
    if (div) renderOutputs(div, res);
    if (res.err) setStatus(`Ошибка в ячейке ${res.idx}: ${res.err}`);
  } else if (m.t === "done") {
    setStatus("Готово.");
  } else if (m.t === "error") {
    setStatus("Ошибка: " + m.text);
    if (!started) showLoaderError(m.text);
  }
};
worker.onerror = (e) => {
  setStatus("Ошибка воркера: " + e.message);
  if (!started) showLoaderError(e.message);
};

worker.postMessage({ cmd: "init", needed: NEEDED });

$("go").addEventListener("click", () => {
  started = true;
  worker.postMessage({
    cmd: "run", cells: CELLS, params: JSON.stringify(readForm())});
});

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
    pyPromise = null;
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
        return (f'<img loading="lazy" alt="" '
                f'src="data:image/png;base64,{"".join(data["image/png"])}">')
    if "text/markdown" in data:
        return (f'<div class="md">'
                f'{markdown.markdown("".join(data["text/markdown"]), extensions=["nl2br"])}</div>')
    if "text/plain" in data:
        txt = "".join(data["text/plain"])
        if txt.startswith("VBox(") or txt.startswith("HBox("):
            return ""
        return f'<pre class="out">{html_mod.escape(txt)}</pre>'
    return ""


def render_nb(nb, title, needed_pkgs):
    cells_prog = []
    parts = [f"<!doctype html>\n<html lang=\"ru\">\n<head>\n<meta charset=\"utf-8\">\n"
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
             f"<title>{html_mod.escape(title)}</title>\n"
             "<link rel=\"stylesheet\" href=\"https://cdn.jsdelivr.net/npm/"
             "highlight.js@11.9.0/styles/github.min.css\">\n"
             f"<style>{CSS}</style>\n</head>\n<body>\n<div class=\"wrap\">\n"]
    parts.append("""
<div id="loader">
  <div class="ldbox"><div class="spin"></div>
  <div id="loadStatus">Загрузка окружения…</div></div>
</div>
""")
    parts.append(f"""
<h1>{html_mod.escape(title)}</h1>
<div class="topbar">
  <button id="go" class="run" title="Пересчитать: код ноутбука исполняется в браузере (Pyodide)">▶</button>
  <span id="status">Кнопка ▶ исполнит код ячеек в браузере (Pyodide/WebAssembly).</span>
</div>
""")
    for i, cell in enumerate(nb["cells"]):
        if cell["cell_type"] == "markdown":
            txt = "".join(cell["source"])
            parts.append(f'<div class="cell md">{markdown.markdown(txt, extensions=["nl2br"])}</div>')
            continue
        src = "".join(cell["source"])
        wdefs = _widget_defs(src)
        if wdefs:
            cells_prog.append({"idx": i, "src": _transform_cell(src)})
            form = '<div class="form">' + "".join(_field_html(w) for w in wdefs) + "</div>"
            parts.append(
                f'<details class="cell"><summary>ячейка [{i}] — ввод данных</summary>'
                + code_block(src) + "</details>"
                + f'<div class="outputs" data-cell="{i}">{form}</div>')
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
        if re.search(r"\b(import|from)\s+sympy", all_src):
            needed.append("sympy")
        if re.search(r"\b(import|from)\s+scipy", all_src):
            needed.append("scipy")
        html = render_nb(nb, src[:-len(".ipynb")], needed)
        out_html = os.path.join(BASE, out)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html)
        print("page:", out, os.path.getsize(out_html), "bytes")
    print("build done")


if __name__ == "__main__":
    main()