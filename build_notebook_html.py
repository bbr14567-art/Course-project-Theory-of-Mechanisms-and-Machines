# -*- coding: utf-8 -*-
"""Генерация HTML-страниц «как ipynb» из ноутбуков.

Каждая страница выглядит как ноутбук: кодовые ячейки подписаны «ячейка [i]»,
внутри — нумерация строк с 0, код раскрывается/сворачивается; ниже — сохранённые
выводы. Сверху — зелёная треугольная кнопка «Run» в стиле VSCode: по нажатию
Pyodide исполняет calc_core.py с параметрами из формы и обновляет живой блок
результатов (таблица + графики) без сервера.

Запуск:  python build_notebook_html.py [--no-run]
  (--no-run — не исполнять ноутбуки, а рендерить с сохранёнными выводами)
"""
import html as html_mod
import json
import os
import subprocess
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

CSS = """
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
         background: #f9f9f9; color: #191919; margin: 0; padding: 20px 14px; }
  .wrap { max-width: 1150px; margin: 0 auto; }
  h1 { font-size: 20px; margin: 0 0 10px; }
  .topbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
      background: #fff; border: 1px solid rgba(11,11,11,.10); border-radius: 12px;
      padding: 12px; margin: 0 0 16px; }
  .run { background: #1a7f37; color: #fff; border: 0; border-radius: 8px;
      width: 44px; height: 34px; font-size: 16px; cursor: pointer; }
  .run:disabled { background: #9bc7a5; cursor: wait; }
  .field { display: flex; flex-direction: column; font-size: 11px; color: #666; }
  .field input, .field select { font-size: 13px; padding: 4px 6px;
      border: 1px solid #c2c2c2; border-radius: 6px; min-width: 70px; }
  #status { font-size: 12px; color: #666; }
  .cell { background: #fff; border: 1px solid rgba(11,11,11,.10);
      border-radius: 10px; padding: 10px 14px; margin: 0 0 12px; }
  .cell > summary { cursor: pointer; color: #257de0; font-size: 13px;
      user-select: none; margin: 0 0 6px; }
  .codebox { display: flex; font-family: ui-monospace, Consolas, monospace;
      font-size: 12.5px; line-height: 1.5; }
  .gutter { text-align: right; padding: 0 10px 0 2px; color: #999;
      user-select: none; white-space: pre; }
  pre.code { margin: 0; overflow-x: auto; flex: 1; }
  pre.out { background: #f6f8fa; border-radius: 6px; padding: 8px 10px;
      font-size: 12.5px; overflow-x: auto; }
  pre.out.err { color: #b3261e; }
  .md { font-size: 14px; }
  table { border-collapse: collapse; font-size: 12.5px; }
  td, th { border: 1px solid #e0e0e0; padding: 3px 7px; text-align: right; }
  th { background: #f3f4f6; }
  .tblwrap { overflow-x: auto; }
  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 12px; }
  .live { background: #fff; border: 1px solid rgba(11,11,11,.10); border-radius: 12px;
      padding: 14px; margin: 0 0 16px; }
  .live h2 { font-size: 15px; margin: 0 0 8px; }
"""

JS = """
const BLUE = "#257de0", ORANGE = "#f47230", INK2 = "#666";
const COL_NAMES = {x1m:"x₁ₘ", x1:"x₁", eps_alpha:"εα", eps_gamma:"εγ",
  sa1_m:"sa₁/m", lambda1:"λ₁", lambda2:"λ₂", abs_lambda_diff:"|λ₁−λ₂|",
  theta:"ϑ", aw:"aw"};
let py = null, coreLoaded = false;
const $ = (id) => document.getElementById(id);
const setStatus = (t) => { $("status").textContent = t; };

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
  setStatus("Загрузка numpy…");
  await py.loadPackage("numpy");
}

function chart(div, title, series, hline) {
  const W = 500, H = 300, M = {l: 48, r: 10, t: 30, b: 32};
  const xs = series[0].xs;
  let ymin = Math.min(...series.flatMap(s => s.ys));
  let ymax = Math.max(...series.flatMap(s => s.ys));
  if (hline != null) { ymin = Math.min(ymin, hline); ymax = Math.max(ymax, hline); }
  const pad = (ymax - ymin) * 0.08 || 1; ymin -= pad; ymax += pad;
  const xmin = xs[0], xmax = xs[xs.length - 1];
  const X = v => M.l + (v - xmin) / (xmax - xmin) * (W - M.l - M.r);
  const Y = v => H - M.b - (v - ymin) / (ymax - ymin) * (H - M.t - M.b);
  let g = "";
  for (let i = 0; i <= 4; i++) {
    const yv = ymin + (ymax - ymin) * i / 4;
    g += `<line x1="${M.l}" y1="${Y(yv)}" x2="${W - M.r}" y2="${Y(yv)}" stroke="#e7e7e7"/>` +
         `<text x="${M.l - 6}" y="${Y(yv) + 4}" font-size="10" fill="${INK2}" text-anchor="end">${yv.toPrecision(3)}</text>`;
  }
  for (let i = 0; i <= 4; i++) {
    const xv = xmin + (xmax - xmin) * i / 4;
    g += `<text x="${X(xv)}" y="${H - M.b + 16}" font-size="10" fill="${INK2}" text-anchor="middle">${xv.toFixed(2)}</text>`;
  }
  if (hline != null)
    g += `<line x1="${M.l}" y1="${Y(hline)}" x2="${W - M.r}" y2="${Y(hline)}" stroke="#c2c2c2" stroke-dasharray="5 4"/>`;
  for (const s of series) {
    const pts = s.xs.map((x, i) => `${X(x).toFixed(1)},${Y(s.ys[i]).toFixed(1)}`).join(" ");
    g += `<polyline points="${pts}" fill="none" stroke="${s.color}" stroke-width="2"/>`;
  }
  let legend = "";
  series.forEach((s, i) => {
    legend += `<text x="${M.l + i * 110}" y="18" font-size="11" fill="${s.color}">${s.label}</text>`;
  });
  div.innerHTML =
    `<svg viewBox="0 0 ${W} ${H}" style="width:100%">` +
    `<text x="${M.l}" y="14" font-size="12" font-weight="bold" fill="#191919">${title}</text>` +
    legend + g +
    `<line x1="${M.l}" y1="${H - M.b}" x2="${W - M.r}" y2="${H - M.b}" stroke="#c2c2c2"/>` +
    `<text x="${(M.l + W - M.r) / 2}" y="${H - 4}" font-size="10" fill="${INK2}" text-anchor="middle">x₁</text></svg>`;
}

function renderLive(res) {
  const d = res.data, meta = res.meta, n = d.x1m.length;
  const bestTxt = res.best == null
      ? " <b style='color:#6d40a1'>подходящих вариантов нет</b>"
      : ` выбран x₁ₘ = ${d.x1m[res.best].toFixed(2)} мм`;
  $("liveMeta").innerHTML =
      `<b>v</b> = ${meta.v.toFixed(2)} м/с; ${meta.helical ? "косозубая" : "прямозубая"}, β = ${meta.beta}°<br>` +
      `<b>Класс точности:</b> по скорости = ${meta.class_v}, по механизму = ${meta.class_mech} ` +
      `→ принят наименьший: <b>${meta.class_final}</b><br>` +
      `<b>Отсев:</b> [εα(εγ)] ≥ ${meta.eps_limit}, sa₁/m ≥ ${meta.sa_allow}; ` +
      `критерий «${meta.rule}»;${bestTxt}`;
  let h = "<table><tr>" + res.columns.map(c => `<th>${COL_NAMES[c] || c}</th>`).join("") +
            "<th>Отсев</th></tr>";
  for (let i = 0; i < n; i++) {
    const chosen = i === res.best, cut = res.reasons[i] !== "";
    const bg = chosen ? "#d7f0d7" : (cut ? "#e6d9f5" : "");
    h += `<tr${bg ? ` style="background:${bg}"` : ""}>` +
      res.columns.map(c => `<td>${(+d[c][i]).toFixed(4)}</td>`).join("") +
      `<td style="text-align:left">${res.reasons[i]}</td></tr>`;
  }
  $("liveTable").innerHTML = h + "</table>";
  const x = d.x1, c = $("liveCharts"); c.innerHTML = "";
  const mk = (title, series, hline) => {
    const div = document.createElement("div"); c.appendChild(div);
    chart(div, title, series, hline);
  };
  mk("εα, εγ от x₁", [{label: "εα", color: BLUE, xs: x, ys: d.eps_alpha},
      {label: "εγ", color: ORANGE, xs: x, ys: d.eps_gamma}], meta.eps_limit);
  mk("sa₁/m от x₁", [{label: "sa₁/m", color: BLUE, xs: x, ys: d.sa1_m}], meta.sa_allow);
  mk("λ₁, λ₂ от x₁", [{label: "λ₁", color: BLUE, xs: x, ys: d.lambda1},
      {label: "λ₂", color: ORANGE, xs: x, ys: d.lambda2}], null);
  mk("|λ₁ − λ₂| от x₁", [{label: "|λ₁−λ₂|", color: BLUE, xs: x, ys: d.abs_lambda_diff}], null);
  mk("ϑ от x₁", [{label: "ϑ", color: BLUE, xs: x, ys: d.theta}], null);
  mk("aw от x₁", [{label: "aw, мм", color: BLUE, xs: x, ys: d.aw}], null);
}

$("go").addEventListener("click", async () => {
  const btn = $("go"); btn.disabled = true;
  try {
    await ensurePy();
    if (!coreLoaded) {
      setStatus("Загрузка calc_core.py…");
      const src = await (await fetch("calc_core.py?v=" + Date.now())).text();
      py.runPython(src);
      coreLoaded = true;
    }
    const params = {
      z1: +$("f_z1").value, z2: +$("f_z2").value, m: +$("f_m").value,
      n: +$("f_n").value, alf: +$("f_alf").value, kind: $("f_kind").value,
      purpose: $("f_purpose").value, mech: $("f_mech").value,
      beta: +$("f_beta").value, p4: +$("f_p4").value,
    };
    setStatus("Пересчёт…");
    const out = py.runPython(`run_json(${JSON.stringify(JSON.stringify(params))})`);
    renderLive(JSON.parse(out));
    setStatus("Готово.");
  } catch (e) {
    setStatus("Ошибка: " + e);
    console.error(e);
  } finally {
    btn.disabled = false;
  }
});
"""

MECH_OPTIONS = [
    "Измерительные колеса", "Редукторы турбин и турбомашин",
    "Станки металло режущие", "Пассажирский ж.-д. подвижный состав",
    "Товарный ж.-д. подвижный состав", "Легковые автомобили",
    "Грузовые автомобили", "Тракторы", "Редукторы общего назначения",
    "Зубчатые колеса прокатных станов", "Шахтные лебедки",
    "Крановые механизмы", "Сельскохозяйственные машины",
]


def code_block(source):
    lines = source.splitlines()
    gutter = "\n".join(str(i) for i in range(len(lines)))
    return (f'<div class="codebox"><div class="gutter">{gutter}</div>'
            f'<pre class="code">{html_mod.escape(source)}</pre></div>')


def output_html(o):
    if o["output_type"] == "stream":
        txt = "".join(o.get("text", []))
        return f'<pre class="out">{html_mod.escape(txt)}</pre>'
    if o["output_type"] == "error":
        txt = f'{o.get("ename", "")}: {o.get("evalue", "")}'
        return f'<pre class="out err">{html_mod.escape(txt)}</pre>'
    data = o.get("data", {})
    if "text/html" in data:
        return "".join(data["text/html"])
    if "image/png" in data:
        return f'<img alt="" src="data:image/png;base64,{"".join(data["image/png"])}">'
    if "text/markdown" in data:
        return f'<div class="md">{markdown.markdown("".join(data["text/markdown"]), extensions=["nl2br"])}</div>'
    if "text/plain" in data:
        txt = "".join(data["text/plain"])
        if txt.startswith("VBox("):          # статичный repr виджетов — не показываем
            return ""
        return f'<pre class="out">{html_mod.escape(txt)}</pre>'
    return ""


def render_nb(nb, title):
    parts = [f"<!doctype html>\n<html lang=\"ru\">\n<head>\n<meta charset=\"utf-8\">\n"
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
             f"<title>{html_mod.escape(title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
             "<div class=\"wrap\">\n"]
    mech_opts = "\n".join(
        f'<option{" selected" if o == "Шахтные лебедки" else ""}>{o}</option>'
        for o in MECH_OPTIONS)
    parts.append(f"""
<h1>{html_mod.escape(title)}</h1>
<div class="topbar">
  <button id="go" class="run" title="Пересчитать (Pyodide)">▶</button>
  <label class="field">z1<input id="f_z1" type="number" value="14" style="width:60px"></label>
  <label class="field">z2<input id="f_z2" type="number" value="28" style="width:60px"></label>
  <label class="field">m<input id="f_m" type="number" step="0.1" value="10" style="width:65px"></label>
  <label class="field">n<input id="f_n" type="number" value="2000" style="width:80px"></label>
  <label class="field">угол<input id="f_alf" type="number" value="20" style="width:60px"></label>
  <label class="field">вид<select id="f_kind"><option>Цилиндрическая</option><option>Коническая</option></select></label>
  <label class="field">назначение<select id="f_purpose"><option>Силовые</option><option selected>Скоростные</option><option>Отсчётные</option></select></label>
  <label class="field">механизм<select id="f_mech">{mech_opts}</select></label>
  <label class="field">beta<input id="f_beta" type="number" value="20" style="width:60px"></label>
  <label class="field">подача<input id="f_p4" type="number" step="0.5" value="1" style="width:65px"></label>
  <span id="status"></span>
</div>
<div class="live" id="live">
  <h2>Живой результат (кнопка ▶ пересчитывает здесь)</h2>
  <div id="liveMeta" style="font-size:13px; margin:0 0 8px">Нажмите ▶ — расчёт выполнится в браузере.</div>
  <div class="tblwrap" id="liveTable"></div>
  <div class="charts" id="liveCharts"></div>
</div>
""")
    for i, cell in enumerate(nb["cells"]):
        if cell["cell_type"] == "markdown":
            txt = "".join(cell["source"])
            parts.append(f'<div class="cell md">{markdown.markdown(txt, extensions=["nl2br"])}</div>')
        else:
            src = "".join(cell["source"])
            outs = "".join(output_html(o) for o in cell.get("outputs", []))
            parts.append(
                f'<details class="cell" open><summary>ячейка [{i}]</summary>'
                + code_block(src) + outs + "</details>")
    parts.append(f"<script>{JS}</script>\n</div>\n</body>\n</html>")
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
        title = src[:-len(".ipynb")]
        html = render_nb(nb, title)
        out_html = os.path.join(BASE, out)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(html)
        print("page:", out, os.path.getsize(out_html), "bytes")
    print("build done")


if __name__ == "__main__":
    main()