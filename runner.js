// Pyodide-воркер: исполняет код ячеек ноутбука в отдельном потоке,
// чтобы страница не зависала во время пересчёта.
importScripts("https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.js");

const PRELUDE_SRC = `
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

def run_cell(cell_json):
    cell = json.loads(cell_json)
    buf = io.StringIO()
    fig_before = set(plt.get_fignums())
    old = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = buf, buf
    _OUTS.clear()
    err = None
    try:
        exec(cell["src"], globals())
    except Exception as e:
        err = type(e).__name__ + ": " + str(e)
    finally:
        sys.stdout, sys.stderr = old
    text = buf.getvalue()
    outs = []
    if text.strip():
        outs.append({"kind": "text", "text": text})
    outs.extend(_OUTS)
    for f in [f for f in plt.get_fignums() if f not in fig_before]:
        fig = plt.figure(f)
        if not any(ax.has_data() for ax in fig.axes):
            plt.close(fig)
            continue
        b = io.BytesIO()
        fig.savefig(b, format="png", dpi=110, bbox_inches="tight")
        outs.append({"kind": "png", "b64": base64.b64encode(b.getvalue()).decode()})
    return json.dumps({"idx": cell["idx"], "outs": outs, "err": err})
`;

let py = null;

self.onmessage = async (ev) => {
  const msg = ev.data;
  try {
    if (msg.cmd === "init") {
      if (py) {
        self.postMessage({ t: "ready" });
        return;
      }
      self.postMessage({ t: "status", text: "Loading Python…" });
      py = await loadPyodide({
        indexURL: "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/"});
      self.postMessage({ t: "status", text: "Loading packages…" });
      await py.loadPackage(msg.needed);
      py.runPython(PRELUDE_SRC);
      self.postMessage({ t: "ready" });
      return;
    }
    if (msg.cmd === "run") {
      const cells = JSON.parse(msg.cells);
      py.globals.set("_PARAMS_JSON", msg.params);
      py.runPython(
        "import json as _j; _PARAMS = _j.loads(_PARAMS_JSON)");
      for (let i = 0; i < cells.length; i++) {
        self.postMessage({ t: "cell", i, n: cells.length });
        const data = py.runPython(
          `run_cell(${JSON.stringify(JSON.stringify(cells[i]))})`);
        self.postMessage({ t: "result", data });
      }
      self.postMessage({ t: "done" });
      return;
    }
  } catch (e) {
    self.postMessage({ t: "error", text: String(e) });
  }
};