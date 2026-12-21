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
from datetime import datetime, timezone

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
  .rowsctl { display: flex; align-items: center; gap: 6px; font-size: 12px;
      color: #666; }
  .p3d-slots { display: flex; gap: 12px; flex-wrap: wrap; }
  .p3d-slot { flex: 1 1 30%; min-width: 260px; }
  .p3d-cv canvas { width: 100% !important; height: 260px !important;
      display: block; border-radius: 8px; }
  .p3d-par { font-size: 11px; margin-top: 6px; overflow-x: auto; }
  .p3d-par table { margin: 0 0 6px; }
  .p3d-par .ph { color: #999; padding: 12px; text-align: center; }
  .xlsbtn { margin: 4px 6px 4px 0; padding: 4px 10px; border: 1px solid #c2c2c2;
      border-radius: 6px; background: #fff; cursor: pointer; font-size: 12px;
      color: #333; }
  .xlsbtn:hover { border-color: #257de0; color: #257de0; }
  .tblwrap { overflow: auto; max-height: 70vh; }
  .tblwrap thead th { position: sticky; top: 0; background: #f3f4f6; z-index: 1; }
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
    if (o.kind === "png") h += `<img alt="" src="data:image/png;base64,${o.b64}">`;
    else if (o.kind === "html") h += `<div class="tblwrap">${o.text}</div>`;
    else if (o.kind === "md") h += `<div class="md">${mdToHtml(o.text)}</div>`;
    else h += `<pre class="out">${o.text.replace(/&/g,"&amp;").replace(/</g,"&lt;")}</pre>`;
  }
  if (res.err) h += `<pre class="out err">${res.err}</pre>`;
  div.innerHTML = h || "";
  applyRows();
}

// Количество отображаемых строк таблиц — меняется мгновенно, без перезапуска.
function applyRows() {
  const el = document.getElementById("rowsN");
  if (!el) return;
  const n = parseInt(el.value, 10);
  document.querySelectorAll(".outputs table").forEach((tb) => {
    tb.querySelectorAll("tbody tr").forEach((tr, i) => {
      tr.style.display = (!n || n <= 0 || i < n) ? "" : "none";
    });
  });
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

// ---------- выгрузка таблиц в Excel (SheetJS) ----------
function tableRows(tb) {
  const rows = [];
  tb.querySelectorAll("tr").forEach((tr) => {
    rows.push(Array.from(tr.children).map((td) => {
      const t = td.textContent.trim();
      return t !== "" && isFinite(Number(t)) ? Number(t) : t;
    }));
  });
  return rows;
}
function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function downloadXls(sheets, name) {
  if (!sheets.length || typeof XLSX === "undefined") return;
  const wb = XLSX.utils.book_new();
  sheets.forEach((sh) => {
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(sh.rows),
                                 sh.name.slice(0, 31));
  });
  let fname = name;
  let blob;
  try {
    blob = new Blob([XLSX.write(wb, {bookType: "xls", type: "array"})],
                    {type: "application/vnd.ms-excel"});
  } catch (e) {
    fname = name.replace(/\.xls$/, ".xlsx");
    blob = new Blob(
      [XLSX.write(wb, {bookType: "xlsx", type: "array"})],
      {type: "application/vnd.openxmlformats-officedocument." +
            "spreadsheetml.sheet"});
  }
  saveBlob(blob, fname);
}
function allTables() {
  return Array.from(document.querySelectorAll(".outputs table, .p3d-par table"));
}
function addXlsButtons() {
  allTables().forEach((tb, i) => {
    if (!tb.dataset.xls) {
      tb.dataset.xls = "1";
      const btn = document.createElement("button");
      btn.className = "xlsbtn";
      btn.textContent = "Скачать эту таблицу (.xls)";
      btn.addEventListener("click", () =>
        downloadXls([{name: "Таблица " + (i + 1), rows: tableRows(tb)}],
                     "tablitsa_" + (i + 1) + ".xls"));
      tb.parentNode.insertBefore(btn, tb.nextSibling);
    }
  });
  if (!document.getElementById("xlsall") && allTables().length) {
    const wrap = document.createElement("div");
    wrap.id = "xlsall";
    wrap.style.margin = "6px 0";
    const b = document.createElement("button");
    b.className = "xlsbtn";
    b.textContent = "Скачать все таблицы (.xls)";
    b.addEventListener("click", () =>
      downloadXls(allTables().map((tb, i) =>
        ({name: "Таблица " + (i + 1), rows: tableRows(tb)})),
        "raschety_vse_tablitsy.xls"));
    wrap.appendChild(b);
    const holder = allTables()[0].closest(".outputs") ||
      allTables()[0].closest(".p3d-slot") || document.body;
    holder.parentNode.insertBefore(wrap, holder);
  }
}
window.addXlsButtons = addXlsButtons;

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}

// Переход с главной (окружение уже грузилось в этой вкладке) — без экрана
// загрузки; прямой заход на страницу — с экраном.
let cameFromMain = false;
try { cameFromMain = sessionStorage.getItem("tmm_env") === "1"; } catch (e) {}
if (cameFromMain) hideLoader();

const worker = new Worker("runner.js?v=3");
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
    // форму ввода данных не перезаписываем результатами ячейки
    if (div && !div.hasAttribute("data-form")) renderOutputs(div, res);
    if (window.addRadios) window.addRadios();
    if (window.addChecks3d) window.addChecks3d();
    addXlsButtons();
    if (res.err) setStatus(`Ошибка в ячейке ${res.idx}: ${res.err}`);
  } else if (m.t === "done") {
    setStatus("Готово.");
    if (window.addRadios) window.addRadios();
    if (window.addChecks3d) window.addChecks3d();
    addXlsButtons();
  } else if (m.t === "error") {
    setStatus("Ошибка: " + m.text);
    if (!started) showLoaderError(m.text);
  }
};
worker.onerror = (e) => {
  setStatus("Ошибка воркера: " + e.message);
  if (!started) showLoaderError(e.message);
};

const rowsEl = document.getElementById("rowsN");
if (rowsEl) rowsEl.addEventListener("input", applyRows);
applyRows();
addXlsButtons();

worker.postMessage({ cmd: "init", needed: NEEDED });

$("go").addEventListener("click", () => {
  started = true;
  worker.postMessage({
    cmd: "run", cells: CELLS, params: JSON.stringify(readForm())});
});

"""

THREE_JS = """
// ---------- 3D-прототип планетарного редуктора (three.js) ----------
function addRadios() {
  if (typeof THREE === "undefined") return;
  document.querySelectorAll(".outputs table").forEach((tb) => {
    if (tb.dataset.radios) return;
    tb.dataset.radios = "1";
    const head = tb.querySelector("thead tr");
    if (head) {
      const th = document.createElement("th");
      th.textContent = "3D";
      head.appendChild(th);
    }
    tb.querySelectorAll("tbody tr").forEach((tr) => {
      const td = document.createElement("td");
      const inp = document.createElement("input");
      inp.type = "radio";
      inp.name = "variant3d";
      td.appendChild(inp);
      tr.appendChild(td);
    });
  });
}
addRadios();

const go3dBtn = document.getElementById("go3d");
if (go3dBtn) {
  const cvWrap = document.getElementById("cv3d");
  const massDiv = document.getElementById("mass3d");
  let renderer = null, scene = null, camera = null, anim = null;
  let suns = [], carriers = [], planets = [];
  let speeds = null;

  function gearShape(z, m, tip, root) {
    const al = 20 * Math.PI / 180;
    const r = m * z / 2;
    const rb = r * Math.cos(al);
    const inv = (a) => Math.tan(a) - a;
    const invA = inv(al);
    const halfT = Math.PI / (2 * z);
    const n = 6;
    const rlo = Math.max(rb, Math.min(tip, root));
    const rhi = Math.max(tip, root);
    const pts = [];
    for (let j = 0; j < z; j++) {
      const a0 = (2 * Math.PI * j) / z;
      for (let i = 0; i <= n; i++) {
        const x = rlo + ((rhi - rlo) * i) / n;
        const ax = Math.acos(Math.min(1, rb / x));
        const th = a0 - halfT - invA + inv(ax);
        pts.push([x * Math.cos(th), x * Math.sin(th)]);
      }
      const thTip = halfT + invA - inv(Math.acos(Math.min(1, rb / rhi)));
      for (let i = 1; i < 3; i++) {
        const th = a0 - thTip + (2 * thTip * i) / 3;
        pts.push([rhi * Math.cos(th), rhi * Math.sin(th)]);
      }
      for (let i = n; i >= 0; i--) {
        const x = rlo + ((rhi - rlo) * i) / n;
        const ax = Math.acos(Math.min(1, rb / x));
        const th = a0 + halfT + invA - inv(ax);
        pts.push([x * Math.cos(th), x * Math.sin(th)]);
      }
      const thRoot = halfT + invA - inv(Math.acos(Math.min(1, rb / rlo)));
      const aNext = (2 * Math.PI * (j + 1)) / z;
      for (let i = 1; i < 3; i++) {
        const th = a0 + thRoot + ((aNext - thRoot) * i) / 3;
        pts.push([rlo * Math.cos(th), rlo * Math.sin(th)]);
      }
    }
    const sh = new THREE.Shape();
    sh.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) sh.lineTo(pts[i][0], pts[i][1]);
    sh.closePath();
    return sh;
  }

  function extrude(shape, depth, color) {
    const g = new THREE.ExtrudeGeometry(shape, {depth, bevelEnabled: false});
    return new THREE.Mesh(g, new THREE.MeshLambertMaterial({color}));
  }

  function selectedVariant() {
    const inp = document.querySelector('input[name="variant3d"]:checked');
    if (!inp) return null;
    const tb = inp.closest("table");
    const heads = Array.from(tb.querySelectorAll("thead th"))
      .map((h) => h.textContent.trim());
    const vals = Array.from(inp.closest("tr").children)
      .map((td) => td.textContent.trim());
    const o = {};
    heads.forEach((h, i) => { o[h] = vals[i]; });
    return o;
  }

  function build() {
    const v = selectedVariant();
    const f = readForm();
    if (!v) {
      massDiv.innerHTML = "<p>Отметьте галочкой вариант в таблице и нажмите 3D.</p>";
      return;
    }
    const z1 = +v.z1, z2 = +v.z2, z3 = +v.z3, z4 = +v.z4;
    const k = (v.k !== undefined && v.k !== "") ? +v.k : (+f.in_K || 3);
    const m = f.in_m, rho = f.in_rho, b = f.in_b;
    if (!(z1 && z2 && z3 && z4 && k && m > 0 && rho > 0 && b > 0)) return;

    if (!renderer) {
      renderer = new THREE.WebGLRenderer({antialias: true});
      renderer.setSize(Math.min(cvWrap.clientWidth || 640, 900), 460);
      cvWrap.appendChild(renderer.domElement);
      scene = new THREE.Scene();
      scene.background = new THREE.Color(0xf9f9f9);
      camera = new THREE.PerspectiveCamera(45, 1.5, 0.1, 5000);
      scene.add(new THREE.AmbientLight(0xffffff, 0.7));
      const dl = new THREE.DirectionalLight(0xffffff, 0.8);
      dl.position.set(1, 1, 2);
      scene.add(dl);
    }
    scene.children.slice(2).forEach((ch) => scene.remove(ch));
    suns = []; carriers = []; planets = [];

    const gap = 2;
    const mkRow = (zoff) => {
      const rs = m * z1 / 2, rp2 = m * z2 / 2, rp3 = m * z3 / 2,
            rr4 = m * z4 / 2, a = m * (z1 + z2) / 2;
      const sun = extrude(gearShape(z1, m, rs + m, rs - 1.25 * m), b, 0xe07b39);
      sun.position.z = zoff;
      scene.add(sun);
      suns.push(sun);
      const ringSh = new THREE.Shape();
      ringSh.absarc(0, 0, rr4 + 3 * m, 0, 2 * Math.PI, false);
      ringSh.holes.push(gearShape(z4, m, rr4 + 1.25 * m, rr4 - m));
      const ring = extrude(ringSh, b, 0x8899aa);
      ring.position.z = zoff;
      scene.add(ring);
      const car = new THREE.Group();
      car.position.z = zoff - gap;
      const plate = new THREE.Mesh(
        new THREE.CylinderGeometry(a + 1.5 * m, a + 1.5 * m, b / 2, 48),
        new THREE.MeshLambertMaterial({color: 0x257de0, transparent: true, opacity: 0.55}));
      plate.rotation.x = Math.PI / 2;
      car.add(plate);
      for (let j = 0; j < k; j++) {
        const ang = (2 * Math.PI * j) / k;
        const pg = new THREE.Group();
        pg.position.set(a * Math.cos(ang), a * Math.sin(ang), 0);
        const p2 = extrude(gearShape(z2, m, rp2 + m, rp2 - 1.25 * m), b, 0x4caf50);
        const p3 = extrude(gearShape(z3, m, rp3 + m, rp3 - 1.25 * m), b, 0x9ccc65);
        p3.position.z = b + gap / 2;
        pg.add(p2);
        pg.add(p3);
        car.add(pg);
        planets.push(pg);
      }
      scene.add(car);
      carriers.push(car);
    };
    mkRow(0);
    mkRow(b + gap);

    const wc = 1 * z1 / (z1 + z4);
    const wpRel = -(1 - wc) * z1 / z2;
    speeds = {sun: 1, car: wc, planet: wpRel};
    let t0 = performance.now();
    if (anim) cancelAnimationFrame(anim);
    const loop = () => {
      const dt = (performance.now() - t0) / 1000;
      t0 = performance.now();
      suns.forEach((s) => { s.rotation.z += speeds.sun * dt; });
      carriers.forEach((c) => { c.rotation.z += speeds.car * dt; });
      planets.forEach((p) => { p.rotation.z += speeds.planet * dt; });
      renderer.render(scene, camera);
      anim = requestAnimationFrame(loop);
    };
    loop();
    const R = m * z4 / 2;
    camera.position.set(0, -2.6 * R, 2.6 * R);
    camera.lookAt(0, 0, b);

    const e9 = 1e-9;
    const rs = m * z1 / 2, rp2 = m * z2 / 2, rp3 = m * z3 / 2;
    const rr4 = m * z4 / 2, Ro = rr4 + 3 * m, Ri = rr4 - 1.25 * m;
    const a = m * (z1 + z2) / 2;
    const mSun = rho * b * Math.PI * rs * rs * e9;
    const mP2 = rho * b * Math.PI * rp2 * rp2 * e9;
    const mP3 = rho * b * Math.PI * rp3 * rp3 * e9;
    const mRing = rho * b * Math.PI * (Ro * Ro - Ri * Ri) * e9;
    const mCar = rho * b * Math.PI * a * a * e9 * 0.5;
    const I4 = (x) => x.toFixed(4);
    massDiv.innerHTML =
      "<table><thead><tr><th>зацепление / звено</th><th>i</th>" +
      "<th>масса, кг</th><th>I относительно оси солнца, кг·м²</th></tr></thead><tbody>" +
      `<tr><td>солнце z${z1} — сателлит z${z2}</td><td>${(z2 / z1).toFixed(3)}</td>` +
      `<td>${I4(mSun)}</td><td>${I4(0.5 * mSun * rs * rs)}</td></tr>` +
      `<tr><td>сателлит z${z3} — кольцо z${z4}</td><td>${(z4 / z3).toFixed(3)}</td>` +
      `<td>${I4(mP2 + mP3)}</td><td>${I4(0.5 * mP2 * rp2 * rp2 + 0.5 * mP3 * rp3 * rp3 + (mP2 + mP3) * a * a)}</td></tr>` +
      `<tr><td>кольцо (внутреннее)</td><td>—</td><td>${I4(mRing)}</td>` +
      `<td>${I4(0.5 * mRing * (Ro * Ro + Ri * Ri))}</td></tr>` +
      `<tr><td>водило (оценка)</td><td>—</td><td>${I4(mCar)}</td>` +
      `<td>${I4(0.5 * mCar * a * a)}</td></tr>` +
      `<tr><td>общее передаточное отношение</td><td>${(1 + z2 * z4 / (z1 * z3)).toFixed(3)}</td><td colspan="2"></td></tr>` +
      "</tbody></table>";
  }

  go3dBtn.addEventListener("click", () => {
    document.getElementById("td3d").style.display = "block";
    build();
  });
}
"""


P3D_CONTAINER = (
    '<div id="p3d" style="background:#fff;border:1px solid rgba(11,11,11,.10);'
    'border-radius:12px;padding:12px;margin:16px 0">'
    '<div style="font-size:13px;color:#666;margin:0 0 8px">'
    '3D-модель планетарного механизма: отметьте галочками до трёх вариантов '
    'в таблице (колонка «3D») — под таблицей появятся модели и расчётные '
    'параметры.</div>'
    '<div class="p3d-slots">'
    '<div class="p3d-slot" data-slot="0"><div class="p3d-cv"></div>'
    '<div class="p3d-par"></div></div>'
    '<div class="p3d-slot" data-slot="1"><div class="p3d-cv"></div>'
    '<div class="p3d-par"></div></div>'
    '<div class="p3d-slot" data-slot="2"><div class="p3d-cv"></div>'
    '<div class="p3d-par"></div></div>'
    '</div></div>')

PLANET3D_JS = """
// ---------- 3D-визуализация планетарного механизма (по мотивам app/src) ----------
(function () {
  if (typeof THREE === "undefined") return;
  const TAU = Math.PI * 2;
  const ALPHA = 20 * Math.PI / 180;
  const scenes = [];
  let lastTs = null;

  // Эвольвентный профиль зуба (al=20°, ha*=1, hf*=1.25)
  function involuteGearPoints(z, mod, n) {
    const inv = (a) => Math.tan(a) - a;
    const r = mod * z / 2;
    const rb = r * Math.cos(ALPHA);
    const ra = r + mod;
    const rf = r - 1.25 * mod;
    const invA = inv(ALPHA);
    const half = Math.PI / (2 * z);
    const thAt = (rho) =>
      half + invA - inv(Math.acos(Math.min(1, rb / rho)));
    const pol = (rho, ang) =>
      new THREE.Vector2(rho * Math.cos(ang), rho * Math.sin(ang));
    const pts = [];
    const rStart = Math.max(rb, rf);
    for (let j = 0; j < z; j += 1) {
      const c = (j * TAU) / z;
      if (rf < rb) pts.push(pol(rf, c - thAt(rb)));
      for (let i = 0; i <= n; i += 1) {
        const rho = rStart + ((ra - rStart) * i) / n;
        pts.push(pol(rho, c - thAt(rho)));
      }
      const thTip = thAt(ra);
      for (let i = 1; i < 3; i += 1) {
        pts.push(pol(ra, c - thTip + (2 * thTip * i) / 3));
      }
      for (let i = n; i >= 0; i -= 1) {
        const rho = rStart + ((ra - rStart) * i) / n;
        pts.push(pol(rho, c + thAt(rho)));
      }
      if (rf < rb) pts.push(pol(rf, c + thAt(rb)));
      const g0 = c + thAt(rStart);
      const g1 = c + TAU / z - thAt(rStart);
      for (let i = 1; i < 3; i += 1) {
        pts.push(pol(rf, g0 + ((g1 - g0) * i) / 3));
      }
    }
    return pts;
  }

  // Контур отверстия внутреннего колеса: эвольвента, зеркальная
  // относительно окружности делительной (зубья смотрят внутрь)
  function internalHolePoints(z, mod) {
    const r = mod * z / 2;
    return involuteGearPoints(z, mod, 8).map((p) => {
      const rho = Math.hypot(p.x, p.y);
      const phi = Math.atan2(p.y, p.x);
      const nr = 2 * r - rho;
      return new THREE.Vector2(nr * Math.cos(phi), nr * Math.sin(phi));
    });
  }

  // Площадь и осевой момент инерции сечения полигона
  function polyArea(p) {
    let s = 0;
    for (let i = 0; i < p.length; i += 1) {
      const a = p[i], b = p[(i + 1) % p.length];
      s += a.x * b.y - b.x * a.y;
    }
    return Math.abs(s) / 2;
  }
  function polyIzz(p) {
    let s = 0;
    for (let i = 0; i < p.length; i += 1) {
      const a = p[i], b = p[(i + 1) % p.length];
      const cr = a.x * b.y - b.x * a.y;
      s += cr * (a.x * a.x + a.x * b.x + b.x * b.x +
                 a.y * a.y + a.y * b.y + b.y * b.y);
    }
    return s / 12;
  }

  function extrudeH(shape, th, mod) {
    const g = new THREE.ExtrudeGeometry(shape, {
      depth: th, steps: 1, bevelEnabled: true, bevelSegments: 2,
      bevelSize: mod * 0.18, bevelThickness: mod * 0.18, curveSegments: 48,
    });
    g.center();
    g.rotateX(Math.PI / 2);
    g.computeVertexNormals();
    return g;
  }

  function variantParams(v, mod, rho, b) {
    const r = (z) => mod * z / 2;
    const sec = (z) => {
      const pts = involuteGearPoints(z, mod, 16);
      return { A: polyArea(pts), I: polyIzz(pts) };
    };
    const s1 = sec(v.z1), s2 = sec(v.z2),
          s3 = sec(v.z3), h4 = sec(v.z4);
    const Ro = r(v.z4) + 6.2 * mod;
    const kg = (A) => rho * (b / 1000) * A * 1e-6;
    const kgm2 = (I) => rho * (b / 1000) * I * 1e-8;
    const mSun = kg(s1.A), I1 = kgm2(s1.I);
    const mP2 = kg(s2.A), I2 = kgm2(s2.I);
    const mP3 = kg(s3.A), I3 = kgm2(s3.I);
    const mRing = kg(Math.PI * Ro * Ro - h4.A);
    const I4 = kgm2(Math.PI * Ro ** 4 / 2 - h4.I);
    const aM = (mod * (v.z1 + v.z2) / 2) / 1000;
    const rad = (z, kind) => (kind === "external"
      ? [r(z) + mod, r(z) - 1.25 * mod]
      : [r(z) - mod, r(z) + 1.25 * mod]);
    const tA = Math.tan(ALPHA);
    const tanAaExt = (z) => Math.tan(Math.acos(
      Math.min(1, (r(z) * Math.cos(ALPHA)) / (r(z) + mod))));
    const tanAaInt = (z) => Math.tan(Math.acos(
      Math.min(1, (r(z) * Math.cos(ALPHA)) / (r(z) - mod))));
    const epsSP = (v.z1 * (tanAaExt(v.z1) - tA) +
                   v.z2 * (tanAaExt(v.z2) - tA)) / TAU;
    const epsPR = (v.z3 * (tanAaExt(v.z3) - tA) -
                   v.z4 * (tanAaInt(v.z4) - tA)) / TAU;
    const u = 1 + v.z2 * v.z4 / (v.z1 * v.z3);
    return {
      v, mod, u, epsSP, epsPR,
      a: mod * (v.z1 + v.z2) / 2,
      aPR: mod * (v.z4 - v.z3) / 2,
      gears: [
        { name: "Солнечное z" + v.z1, z: v.z1, ra: rad(v.z1, "external")[0],
          rf: rad(v.z1, "external")[1], m: mSun, I: I1, Ir: I1 },
        { name: "Сателлит z" + v.z2, z: v.z2, ra: rad(v.z2, "external")[0],
          rf: rad(v.z2, "external")[1], m: mP2, I: I2,
          Ir: I2 + mP2 * aM * aM },
        { name: "Сателлит z" + v.z3, z: v.z3, ra: rad(v.z3, "external")[0],
          rf: rad(v.z3, "external")[1], m: mP3, I: I3,
          Ir: I3 + mP3 * aM * aM },
        { name: "Кольцо z" + v.z4, z: v.z4, ra: rad(v.z4, "internal")[0],
          rf: rad(v.z4, "internal")[1], m: mRing, I: I4, Ir: I4 },
      ],
      linkPlanet: { m: mP2 + mP3, I: I2 + I3 + (mP2 + mP3) * aM * aM },
      moments: { sun: 1, H: u, ring: -(1 + u) },
    };
  }

  function paramsHtml(P) {
    let h = '<table><thead><tr><th>колесо / звено</th><th>z</th>' +
      '<th>ra, мм</th><th>rf, мм</th><th>масса, кг</th>' +
      '<th>I свой, кг·м²</th><th>I к оси солнца, кг·м²</th></tr></thead><tbody>';
    for (const g of P.gears) {
      h += '<tr><td>' + g.name + '</td><td>' + g.z + '</td><td>' +
        g.ra.toFixed(2) + '</td><td>' + g.rf.toFixed(2) + '</td><td>' +
        g.m.toFixed(4) + '</td><td>' + g.I.toFixed(5) + '</td><td>' +
        g.Ir.toFixed(5) + '</td></tr>';
    }
    h += '<tr><td>сателлит z' + P.v.z2 + '+z' + P.v.z3 + ' (звено)</td><td>—</td>' +
      '<td colspan="2"></td><td>' + P.linkPlanet.m.toFixed(4) + '</td><td>—</td><td>' +
      P.linkPlanet.I.toFixed(5) + '</td></tr></tbody></table>';
    const mp = P.v.z1 ** 2 + 3 * P.v.z2 ** 2 + 3 * P.v.z3 ** 2 + P.v.z4 ** 2;
    h += '<table><thead><tr><th>показатель массы</th><th>значение</th></tr></thead>' +
      '<tbody><tr><td>z1² + 3·z2² + 3·z3² + z4²</td><td>' + mp + '</td></tr></tbody></table>';
    h += '<table><thead><tr><th>зацепление</th><th>тип</th><th>i</th>' +
      '<th>a, мм</th><th>εα</th></tr></thead><tbody>';
    h += '<tr><td>солнце z' + P.v.z1 + ' — сателлит z' + P.v.z2 + '</td><td>внешнее</td>' +
      '<td>' + (P.v.z2 / P.v.z1).toFixed(3) + '</td><td>' + P.a.toFixed(2) +
      '</td><td>' + P.epsSP.toFixed(3) + '</td></tr>';
    h += '<tr><td>сателлит z' + P.v.z3 + ' — кольцо z' + P.v.z4 + '</td><td>внутреннее</td>' +
      '<td>' + (P.v.z4 / P.v.z3).toFixed(3) + '</td><td>' + P.aPR.toFixed(2) +
      '</td><td>' + P.epsPR.toFixed(3) + '</td></tr>';
    h += '<tr><td>полное</td><td>—</td><td>' + P.u.toFixed(3) +
      '</td><td colspan="2"></td></tr></tbody></table>';
    h += '<table><thead><tr><th>моменты (кольцо закреплено, относит.)</th>' +
      '<th>солнце</th><th>водило H</th><th>кольцо</th></tr></thead><tbody>' +
      '<tr><td>M</td><td>1</td><td>' + P.moments.H.toFixed(3) + '</td><td>' +
      P.moments.ring.toFixed(3) + '</td></tr></tbody></table>';
    return h;
  }

  function buildScene(slot, v, mod, rho, b) {
    const cv = slot.querySelector(".p3d-cv");
    cv.innerHTML = "";
    const W = Math.max(cv.clientWidth || 300, 220), H = 260;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    renderer.setSize(W, H);
    cv.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0b1218);
    const camera = new THREE.PerspectiveCamera(42, W / H, 0.1, 5000);
    const controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    scene.add(new THREE.HemisphereLight(0xc7dfec, 0x17232b, 0.9));
    const key = new THREE.DirectionalLight(0xffe4bd, 1.8);
    key.position.set(5, 9, 4);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0x9bc7e2, 0.7);
    fill.position.set(-6, 4, -5);
    scene.add(fill);
    const under = new THREE.DirectionalLight(0xc7dfec, 1.0);
    under.position.set(-4, -8, -4);
    scene.add(under);

    const mat = (c, o) => new THREE.MeshStandardMaterial(
      Object.assign({ color: c, metalness: 0.5, roughness: 0.45 }, o || {}));
    const mSun = mat(0xd98945), mLg = mat(0x4f9f9a), mLs = mat(0x82c6b8),
          mRing = mat(0x78909b, { transparent: true, opacity: 0.45,
                                  side: THREE.DoubleSide }),
          mCar = mat(0xd2ad62);

    const r = (z) => mod * z / 2;
    const a = mod * (v.z1 + v.z2) / 2;
    const th = b;

    const ringSh = new THREE.Shape();
    ringSh.absarc(0, 0, r(v.z4) + 6.2 * mod, 0, TAU, false);
    ringSh.holes.push(new THREE.Path(
      internalHolePoints(v.z4, mod).slice().reverse()));
    const mech = new THREE.Group();
    mech.add(new THREE.Mesh(extrudeH(ringSh, th * 1.4, mod), mRing));

    const sunG = new THREE.Group();
    sunG.add(new THREE.Mesh(
      extrudeH(new THREE.Shape(involuteGearPoints(v.z1, mod, 10)), th, mod),
      mSun));
    mech.add(sunG);

    const carG = new THREE.Group();
    carG.add(new THREE.Mesh(
      new THREE.CylinderGeometry(0.36 * mod, 0.36 * mod, th * 0.8, 32), mCar));
    const lg = extrudeH(new THREE.Shape(
      involuteGearPoints(v.z2, mod, 10)), th, mod);
    const sg = extrudeH(new THREE.Shape(
      involuteGearPoints(v.z3, mod, 10)), th, mod);
    const spins = [];
    for (let j = 0; j < v.k; j += 1) {
      const ang = (TAU * j) / v.k;
      const axis = new THREE.Group();
      axis.position.set(Math.cos(ang) * a, 0, Math.sin(ang) * a);
      carG.add(axis);
      const arm = new THREE.Mesh(
        new THREE.BoxGeometry(a, th * 0.5, th * 0.8), mCar);
      arm.position.set(Math.cos(ang) * a / 2, -th, Math.sin(ang) * a / 2);
      arm.rotation.y = -ang;
      carG.add(arm);
      const spin = new THREE.Group();
      axis.add(spin);
      spin.add(new THREE.Mesh(lg, mLg));
      const small = new THREE.Mesh(sg, mLs);
      small.position.y = th * 1.2;
      spin.add(small);
      spins.push(spin);
    }
    mech.add(carG);
    scene.add(mech);

    const R = r(v.z4) + 6.2 * mod;
    // вид с обратной стороны, снизу текущей точки обзора
    camera.position.set(-R * 1.5, -R * 1.4, -R * 1.8);
    controls.target.set(0, 0, 0);
    controls.update();

    const wc = v.z1 / (v.z1 + v.z4);
    const wrel = -(1 - wc) * v.z1 / v.z2;
    const obj = { renderer, scene, camera, controls, sunG, carG, spins, wc, wrel };
    scenes.push(obj);
    return obj;
  }

  let last = null;
  function loop(ts) {
    requestAnimationFrame(loop);
    const dt = last == null ? 0.016 : Math.min((ts - last) / 1000, 0.05);
    last = ts;
    for (const s of scenes) {
      s.sunG.rotation.y += 2 * dt;
      s.carG.rotation.y += 2 * s.wc * dt;
      for (const sp of s.spins) sp.rotation.y += 2 * s.wrel * dt;
      s.controls.update();
      s.renderer.render(s.scene, s.camera);
    }
  }
  requestAnimationFrame(loop);

  function rowVariant(cb) {
    const tr = cb.closest("tr");
    const tb = tr.closest("table");
    const heads = Array.from(tb.querySelectorAll("thead th"))
      .map((h) => h.textContent.trim());
    const vals = Array.from(tr.children).map((td) => td.textContent.trim());
    const o = {};
    heads.forEach((h, i) => { o[h] = vals[i]; });
    const kField = document.getElementById("w_in_K");
    const kVal = (o.k !== undefined && o.k !== "") ? +o.k
      : (kField ? +kField.value : 3);
    const v = { z1: +o.z1, z2: +o.z2, z3: +o.z3, z4: +o.z4, k: kVal };
    if (!(v.z1 && v.z2 && v.z3 && v.z4 && v.k)) return null;
    return v;
  }

  function rebuild(checked) {
    scenes.length = 0;
    const mod = +(document.getElementById("w_in_m")?.value || 3);
    const rho = +(document.getElementById("w_in_rho")?.value || 7850);
    const b = +(document.getElementById("w_in_b")?.value || 10);
    document.querySelectorAll(".p3d-slot").forEach((slot, idx) => {
      if (slot._obj) {
        slot._obj.renderer.dispose();
        slot._obj = null;
      }
      slot.querySelector(".p3d-cv").innerHTML = "";
      slot.querySelector(".p3d-par").innerHTML =
        '<div class="ph">Отметьте вариант галочкой в таблице (до трёх)</div>';
    });
    checked.slice(0, 3).forEach((cb, idx) => {
      const slot = document.querySelector('.p3d-slot[data-slot="' + idx + '"]');
      const v = rowVariant(cb);
      if (!slot || !v) return;
      slot._obj = buildScene(slot, v, mod, rho, b);
      slot.querySelector(".p3d-par").innerHTML =
        paramsHtml(variantParams(v, mod, rho, b));
      if (window.addXlsButtons) window.addXlsButtons();
    });
  }

  function addChecks() {
    document.querySelectorAll(".outputs table").forEach((tb) => {
      const head = tb.querySelector("thead tr");
      if (!head || tb.dataset.checks) return;
      const heads = Array.from(head.children).map((t) => t.textContent.trim());
      if (!heads.includes("z1") || !heads.includes("z4")) return;
      tb.dataset.checks = "1";
      const th = document.createElement("th");
      th.textContent = "3D";
      head.appendChild(th);
      tb.querySelectorAll("tbody tr").forEach((tr) => {
        const td = document.createElement("td");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "v3d";
        td.appendChild(cb);
        tr.appendChild(td);
      });
    });
  }

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (!t.classList || !t.classList.contains("v3d")) return;
    const checked = Array.from(document.querySelectorAll(".v3d:checked"));
    if (checked.length > 3) {
      t.checked = false;
      setStatus("Одновременно можно выбрать не более трёх вариантов.");
      return;
    }
    rebuild(checked);
  });

  window.addChecks3d = addChecks;
  addChecks();
})();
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
             "<link rel=\"icon\" type=\"image/svg+xml\" href=\"favicon.svg\">\n"
             f"<style>{CSS}</style>\n</head>\n<body>\n<div class=\"wrap\">\n"]
    parts.append("""
<div id="loader">
  <div class="ldbox"><div class="spin"></div>
  <div id="loadStatus">Загрузка окружения…</div></div>
</div>
""")
    build_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    is_planet = "planetary" in title
    rows_ctl = ('<label class="rowsctl" '
                'title="Сколько строк таблиц показывать; пусто или 0 — все строки">'
                'строк<input id="rowsN" type="number" min="0" max="500" placeholder="все" '
                'style="width:64px;padding:4px 6px;border:1px solid #c2c2c2;'
                'border-radius:6px"></label>') if is_planet else ""
    first_table = None
    if is_planet:
        for i, c in enumerate(nb["cells"]):
            if c["cell_type"] != "code":
                continue
            for o in c.get("outputs", []):
                html_out = "".join(o.get("data", {}).get("text/html", []))
                if "<table" in html_out:
                    first_table = i
                    break
            if first_table is not None:
                break
    has_3d = is_planet
    three_tag = ('<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/'
                 'build/three.min.js"></script>'
                 '<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/'
                 'examples/js/controls/OrbitControls.js"></script>') if has_3d else ""
    three_js = PLANET3D_JS if has_3d else ""
    parts.append(f"""
<h1>{html_mod.escape(title)}</h1>
<div class="topbar">
  <button id="go" class="run" title="Пересчитать: код ноутбука исполняется в браузере (Pyodide)">▶</button>
  {rows_ctl if first_table is None else ""}
  <span id="status">Кнопка ▶ исполнит код ячеек в браузере (Pyodide/WebAssembly).</span>
  <span style="margin-left:auto;font-size:11px;color:#999">build {build_ts}</span>
</div>
""")
    if has_3d:
        pass  # контейнер 3D вставляется под таблицей вариантов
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
                + f'<div class="outputs" data-cell="{i}" data-form="1">{form}</div>')
        else:
            cells_prog.append({"idx": i, "src": src})
            outs = "".join(output_html(o) for o in cell.get("outputs", []))
            pre = (f'<div style="margin:6px 0">{rows_ctl}</div>'
                   if i == first_table else "")
            parts.append(
                f'<details class="cell"><summary>ячейка [{i}]</summary>'
                + code_block(src) + "</details>"
                + pre
                + f'<div class="outputs" data-cell="{i}">{outs}</div>')
            if has_3d and i == first_table:
                parts.append(P3D_CONTAINER)
    parts.append(f"""
<script>
const NEEDED = {json.dumps(needed_pkgs)};
const CELLS = {json.dumps(json.dumps(cells_prog))};
</script>
{three_tag}
<script src="https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js"></script>
<script src="https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build/highlight.min.js"></script>
<script>if (window.hljs) hljs.highlightAll();</script>
<script>{JS}{three_js}</script>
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
        if re.search(r"\.style\b", all_src):
            needed.append("jinja2")  # DataFrame.style требует Jinja2
        html = render_nb(nb, src[:-len(".ipynb")], needed)
        out_html = os.path.join(BASE, out)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html)
        print("page:", out, os.path.getsize(out_html), "bytes")
    print("build done")


if __name__ == "__main__":
    main()