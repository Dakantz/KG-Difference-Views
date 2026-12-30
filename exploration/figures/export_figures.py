# /// script
# requires-python = ">=3.11"
# dependencies = ["selenium>=4.25", "pypdf>=5", "websockets>=13"]
# ///
"""Paper figures of the query difference views, rendered by the frontend in Firefox.

Each spec in ``specs/`` (one per figure of the paper) names a configuration and a query graph
``before``, plus a ``change`` (or a full ``after`` graph) that is applied with change tracking on, or
history ``steps``. The script opens the hidden page ``/<config>/figure`` of the frontend, loads
``before``, waits for its results (the result diffs compare against them), applies the change, waits
again and saves for the whole figure and each panel (editor, results, history, timecurve):

- ``<out>/<spec>/<panel>.png``: a screenshot (``--scale`` device pixels per CSS pixel)
- ``<out>/<spec>/<panel>.pdf``: Firefox's print of only that panel, the page cropped to its size
  (vector graph and plots; canvases such as three.js views are embedded as images)

Needs the backend with the configurations' KGs running (``--backend``, default
http://localhost:8123). The frontend dev server is started (``npm run dev``, pointed at the backend)
unless ``--frontend`` already answers. Firefox and geckodriver are fetched by Selenium Manager if not
installed. Run with ``uv run exploration/figures/export_figures.py [specs...]``.

Spec format (see specs/*.json):

    {
      "config": "dbpedia",                 # configuration id
      "paper": "Fig. 6: ...",              # what it reproduces (informational)
      "width": 1400, "height": 520,        # figure size in CSS pixels
      "panels": ["editor", "results"],     # shown panels, also exported one by one
      "results_width": 520, "history_width": 420, "colour_blind": false,
      "plot_legend": true,                 # the legend of a projection (dim-reduced results plot)
      "zoom": "fit",                       # the query fills the editor (default), or a fixed CSS zoom
      "fit_padding": 12, "max_zoom": 4,    # free pixels around the fitted query, its largest zoom
      "settle": 1.5,                       # seconds of no loading animation before a capture
      "before": GRAPH,
      "change": PATCH,                     # or "after": GRAPH
      "steps": [GRAPH, PATCH, ...],        # history panel: each step diffed against the previous
      "history_file": "path.json",         # timecurve/history: a saved or downloaded history
      "positions": {"<subject id>": [x, y]}, # optional node positions (else laid out); centred either way
      "agent": {"prompt": "...", "file": "x.agent.json", "expand_thinking": false},
                                           # an agent turn on ``before``: the chat panel shows it and its
                                           # final graph is the ``after`` (``change`` is only the fallback)
      "chat_width": 420
    }

    GRAPH = {"subjects": [{"id", "uri", "label", "subqueries": [SUBQUERY]}],
             "links": [{"id", "uri", "label", "from": <subject id>, "to": <subject id>}]}
    SUBQUERY = a backend QueryGraph subquery, e.g. {"id": "1", "type": "query_prop", "property_id": "dbo:runtime"}
               or {"id": "2", "type": "string", "property_id": "rdfs:label", "value": "York", "operator": "contains"}
    PATCH = {"remove": [<subject or link id>],    # a removed subject takes its links along
             "add": {"subjects": [...], "links": [...]},
             "subqueries": {"<subject id>": {"add": [SUBQUERY], "remove": ["<subquery id>"], "update": [SUBQUERY]}}}

Agent turns are recorded once with ``--record-agent`` (needs the backend with its LLM): the prompt is sent
over ``/<config>/agent/ws`` with ``before`` as the editor graph and the finished messages (thinking,
tool calls with their graph changes, answer) and the final graph are saved to the spec's ``agent.file``.
Later runs replay that file, so the figure does not change with every agent run.

URIs are in n3 form (``dbo:Ship`` or ``<https://...>``); subject ids become SPARQL variable names.
"""
from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from pypdf import PdfReader, PdfWriter
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.print_page_options import PrintOptions

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CM_PER_PX = 2.54 / 96


# --- specs -------------------------------------------------------------------------------------

def expand_graph(graph: dict) -> dict:
    """The compact spec graph as a backend QueryGraph (link endpoints with their labels/uris)."""
    subjects = [{"subqueries": [], **s} for s in graph.get("subjects", [])]
    by_id = {s["id"]: s for s in subjects}
    links = []
    for link in graph.get("links", []):
        link = dict(link)
        source = link.pop("from", None) or link.get("from_subject_id")
        target = link.pop("to", None) or link.get("to_subject_id")
        if source not in by_id or target not in by_id:
            raise ValueError(f"link {link.get('id')}: unknown subject {source!r} or {target!r}")
        links.append({
            **link,
            "from_subject_id": source, "to_subject_id": target,
            "from_subject_label": by_id[source]["label"], "from_subject_uri": by_id[source]["uri"],
            "to_subject_label": by_id[target]["label"], "to_subject_uri": by_id[target]["uri"],
        })
    return {"subjects": subjects, "links": links}


def compact(graph: dict) -> dict:
    """A QueryGraph back in the compact form (for patching)."""
    return {
        "subjects": copy.deepcopy(graph["subjects"]),
        "links": [{**{k: v for k, v in l.items() if not k.startswith(("from_subject", "to_subject"))},
                   "from": l["from_subject_id"], "to": l["to_subject_id"]} for l in graph["links"]],
    }


def apply_patch(graph: dict, patch: dict) -> dict:
    """The QueryGraph after ``patch`` (see the module docstring)."""
    g = compact(graph)
    removed = set(patch.get("remove", []))
    g["subjects"] = [s for s in g["subjects"] if s["id"] not in removed]
    kept = {s["id"] for s in g["subjects"]}
    g["links"] = [l for l in g["links"] if l["id"] not in removed and l["from"] in kept and l["to"] in kept]
    add = patch.get("add", {})
    g["subjects"] += copy.deepcopy(add.get("subjects", []))
    g["links"] += copy.deepcopy(add.get("links", []))
    by_id = {s["id"]: s for s in g["subjects"]}
    for subject_id, ops in patch.get("subqueries", {}).items():
        subject = by_id.get(subject_id)
        if subject is None:
            raise ValueError(f"subquery change of unknown subject {subject_id!r}")
        sqs = subject.setdefault("subqueries", [])
        gone = {str(i) for i in ops.get("remove", [])}
        sqs[:] = [sq for sq in sqs if str(sq.get("id")) not in gone]
        for update in ops.get("update", []):
            index = next((i for i, sq in enumerate(sqs) if str(sq.get("id")) == str(update["id"])), None)
            if index is None:
                raise ValueError(f"update of unknown subquery {update['id']!r} of {subject_id!r}")
            sqs[index] = copy.deepcopy(update)
        sqs += copy.deepcopy(ops.get("add", []))
    return expand_graph(g)


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text())
    spec["name"] = path.stem
    if "before" in spec:
        spec["before"] = expand_graph(spec["before"])
        if "after" in spec:
            spec["after"] = expand_graph(spec["after"])
        elif "change" in spec:
            spec["after"] = apply_patch(spec["before"], spec["change"])
    if "steps" in spec:
        steps = [expand_graph(spec["steps"][0])]
        for patch in spec["steps"][1:]:
            steps.append(apply_patch(steps[-1], patch))
        spec["steps"] = steps
    if "history_file" in spec:
        spec["history_file"] = (path.parent / spec["history_file"]).resolve()
    if "agent" in spec:
        spec["agent"]["file"] = (path.parent / spec["agent"]["file"]).resolve()
        if spec["agent"]["file"].exists():
            recording = json.loads(spec["agent"]["file"].read_text())
            spec["agent"]["messages"] = recording["messages"]
            spec["after"] = recording["graph"]
    return spec


# --- agent recording ---------------------------------------------------------------------------

def record_agent(spec: dict, backend: str, timeout: float) -> None:
    """Runs the spec's agent prompt on ``before`` and saves the finished messages and final graph."""
    from websockets.sync.client import connect

    agent = spec["agent"]
    url = urlparse(backend)
    ws_url = url._replace(scheme="wss" if url.scheme == "https" else "ws",
                          path=f"{url.path.rstrip('/')}/{spec['config']}/agent/ws").geturl()
    print(f"{spec['name']}: recording the agent ({agent['prompt']!r})")
    messages: list[dict] = []  # finished chat entries, in order
    streamed: dict[tuple[str, str], dict] = {}  # thinking/answer by (type, id), deltas joined
    calls: dict[str, dict] = {}  # tool calls of this turn by call id (updated running -> done)
    graph = details = None
    reason = None
    with connect(ws_url, open_timeout=30, max_size=None) as ws:
        ws.send(json.dumps({"type": "graph_sync", "graph": spec["before"]}))
        ws.send(json.dumps({"type": "user_message", "content": agent["prompt"]}))
        messages.append({"type": "user_message", "content": agent["prompt"]})
        deadline = time.time() + timeout
        while reason is None:
            message = json.loads(ws.recv(timeout=max(1.0, deadline - time.time())))
            kind = message["type"]
            if kind in ("thinking", "assistant_message"):
                entry = streamed.get((kind, message["id"]))
                if entry is None:
                    entry = streamed[(kind, message["id"])] = {**message, "content": "", "final": False}
                    messages.append(entry)
                entry["content"] += message.get("delta") or ""
                if message.get("final"):
                    entry.update(final=True, delta="", content=message.get("content") or entry["content"])
            elif kind == "tool_call":
                entry = calls.get(message["call_id"])
                if entry is None:
                    entry = calls[message["call_id"]] = {}
                    messages.append(entry)
                entry.clear()
                entry.update(message)
                print(f"  {message['name']} {message['status']}")
            elif kind == "graph_state":
                graph, details = message["graph"], message["details"]
            elif kind == "error":
                print(f"  agent error: {message['message']}")
                messages.append(message)
            elif kind == "done":
                reason = message["reason"]
                messages.append(message)
    # empty answers (the agent only called tools) are not shown by the chat either
    messages = [m for m in messages if m["type"] not in ("thinking", "assistant_message") or m["content"].strip()]
    if reason != "completed":
        print(f"  warning: the turn ended with {reason!r}")
    if graph is None:
        print("  warning: the agent did not change the graph")
        graph = spec["before"]
    agent["file"].write_text(json.dumps({
        "config": spec["config"], "prompt": agent["prompt"], "reason": reason,
        "recorded": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "before": spec["before"], "graph": graph, "details": details, "messages": messages,
    }, indent=2) + "\n")
    agent["messages"] = messages
    spec["after"] = graph
    print(f"  saved {agent['file']}")


# --- services ----------------------------------------------------------------------------------

def reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3):
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError):
        return False


def start_frontend(frontend: str, backend: str, timeout: float) -> subprocess.Popen:
    port = urlparse(frontend).port or 80
    env = {**os.environ, "ONSET_API_BASE_URL": backend}
    print(f"starting the frontend dev server on port {port} (backend {backend})")
    # own process group: stopping npm alone would leave its vite child running
    process = subprocess.Popen(["npm", "run", "dev", "--", "--port", str(port), "--strictPort"],
                               cwd=REPO / "frontend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                               start_new_session=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError("the frontend dev server exited (is the port taken? run `npm install`?)")
        if reachable(frontend):
            return process
        time.sleep(1)
    stop_frontend(process)
    raise RuntimeError(f"the frontend did not answer at {frontend} within {timeout}s")


def stop_frontend(process: subprocess.Popen):
    """Stops the dev server started by start_frontend (npm and vite)."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=10)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        os.killpg(process.pid, signal.SIGKILL)


def make_driver(headless: bool, scale: float) -> webdriver.Firefox:
    options = webdriver.FirefoxOptions()
    if headless:
        options.add_argument("-headless")
    # sharper screenshots; the PDFs are vector output either way
    options.set_preference("layout.css.devPixelsPerPx", str(scale))
    return webdriver.Firefox(options=options)


# --- capture -----------------------------------------------------------------------------------

def call(driver, method: str, *args):
    """Awaits ``window.__figure[method](...args)`` in the page."""
    result = driver.execute_async_script(
        """const [method, args, done] = [arguments[0], arguments[1], arguments[arguments.length - 1]];
        Promise.resolve(window.__figure[method](...args))
            .then((value) => done({ value: value ?? null }), (e) => done({ error: String(e && e.stack || e) }));""",
        method, list(args))
    if result and result.get("error"):
        raise RuntimeError(f"__figure.{method}: {result['error']}")
    return result.get("value") if result else None


def wait_idle(driver, settle: float, timeout: float):
    """Waits until no panel shows a loading animation for ``settle`` seconds."""
    time.sleep(0.5)  # the queries start after Vue's next render
    deadline = time.time() + timeout
    idle_since = None
    while time.time() < deadline:
        if driver.execute_script("return window.__figure.busy()"):
            idle_since = None
        elif idle_since is None:
            idle_since = time.time()
        elif time.time() - idle_since >= settle:
            return
        time.sleep(0.2)
    print(f"  warning: still loading after {timeout}s, capturing anyway")


def open_page(driver, frontend: str, config: str, timeout: float):
    driver.get(f"{frontend.rstrip('/')}/{config}/figure")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if driver.execute_script("return !!window.__figure"):
            return
        if "/figure" not in driver.current_url:
            raise RuntimeError(f"redirected to {driver.current_url}: unknown configuration {config!r} or no backend?")
        time.sleep(0.25)
    raise RuntimeError("the figure page did not load")


def print_pdf(driver, rect: dict) -> bytes:
    options = PrintOptions()
    options.background = True
    options.shrink_to_fit = False
    options.margin_top = options.margin_bottom = options.margin_left = options.margin_right = 0
    # one extra pixel so rounding never pushes the panel onto a second page
    options.page_width = (rect["width"] + 1) * CM_PER_PX
    options.page_height = (rect["height"] + 1) * CM_PER_PX
    pdf = base64.b64decode(driver.print_page(options))
    reader = PdfReader(io.BytesIO(pdf))
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def capture(driver, spec: dict, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = [None, *spec["panels"]] if len(spec["panels"]) > 1 else spec["panels"]
    for panel in targets:
        name = panel or "figure"
        selector = f'[data-figure-panel="{panel}"]' if panel else ".figure_root"
        elements = driver.find_elements(By.CSS_SELECTOR, selector)
        if not elements:
            print(f"  {name}: not shown, skipped")
            continue
        elements[0].screenshot(str(out_dir / f"{name}.png"))
        rect = call(driver, "printOnly", panel)
        (out_dir / f"{name}.pdf").write_bytes(print_pdf(driver, rect))
        print(f"  {name}: {out_dir / name}.pdf/.png ({rect['width']:.0f}x{rect['height']:.0f}px)")
    call(driver, "printOnly", None)


def render(driver, spec: dict, args) -> None:
    print(f"{spec['name']}: {spec.get('paper', '')}")
    zoom = spec.get("zoom", "fit")
    layout = {
        "width": spec.get("width", 1400), "height": spec.get("height", 520),
        "panels": spec.get("panels", ["editor", "results"]),
        "results_width": spec.get("results_width", 520), "history_width": spec.get("history_width", 420),
        "chat_width": spec.get("chat_width", 420),
        # "fit": the query fills the editor (spec ``fit_padding``/``max_zoom``), a number: a fixed zoom
        **({"fit": True, "zoom": 1} if zoom == "fit" else {"fit": False, "zoom": zoom}),
        "fit_padding": spec.get("fit_padding", 12), "max_zoom": spec.get("max_zoom", 4),
        "colour_blind": spec.get("colour_blind", args.colour_blind),
        "plot_legend": spec.get("plot_legend", True),
    }
    spec["panels"] = layout["panels"]
    scale = args.scale
    driver.set_window_size(int((layout["width"] + 40) * scale), int((layout["height"] + 160) * scale))
    open_page(driver, args.frontend, spec["config"], args.timeout)
    call(driver, "setup", layout)
    settle = spec.get("settle", args.settle)
    positions = spec.get("positions")
    if "agent" in spec:
        if "messages" in spec["agent"]:
            call(driver, "chat", spec["agent"]["messages"], spec["agent"].get("expand_thinking", False))
        else:
            print(f"  warning: no agent recording ({spec['agent']['file'].name}), showing `change` (--record-agent)")
    if "before" in spec:
        call(driver, "load", spec["before"], positions)
        wait_idle(driver, settle, args.timeout)
        if spec.get("after"):
            call(driver, "change", spec["after"], positions)
            wait_idle(driver, settle, args.timeout)
    if "steps" in spec:
        call(driver, "history", spec["steps"], positions)
    if "history_file" in spec:
        call(driver, "historyFile", Path(spec["history_file"]).read_text())
    if "steps" in spec or "history_file" in spec:
        wait_idle(driver, settle, args.timeout)
    for error in call(driver, "errors") or []:
        print(f"  page error: {error}")
    capture(driver, spec, args.out / spec["name"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("specs", nargs="*", type=Path, help="spec files (default: all in specs/)")
    parser.add_argument("--out", type=Path, default=HERE / "out", help="output directory (default: %(default)s)")
    parser.add_argument("--frontend", default="http://localhost:5174/onset",
                        help="frontend URL incl. its base path (default: %(default)s)")
    parser.add_argument("--backend", default="http://localhost:8123", help="backend URL (default: %(default)s)")
    parser.add_argument("--no-start-frontend", action="store_true", help="fail instead of starting `npm run dev`")
    parser.add_argument("--show", action="store_true", help="show the browser window (not headless)")
    parser.add_argument("--scale", type=float, default=2, help="device pixels per CSS pixel of the PNGs")
    parser.add_argument("--settle", type=float, default=1.5, help="seconds without loading before a capture")
    parser.add_argument("--timeout", type=float, default=180, help="seconds to wait for results/servers")
    parser.add_argument("--colour-blind", action="store_true", help="red-green colour-blind palette")
    parser.add_argument("--skip-backend-check", action="store_true")
    parser.add_argument("--record-agent", action="store_true",
                        help="run the agent prompts of the specs again and save them (else only missing recordings)")
    parser.add_argument("--agent-timeout", type=float, default=900, help="seconds an agent turn may take")
    args = parser.parse_args()

    # recorded agent turns (*.agent.json) live next to the specs
    paths = args.specs or sorted(p for p in (HERE / "specs").glob("*.json") if not p.name.endswith(".agent.json"))
    specs = [load_spec(p) for p in paths]
    if not args.skip_backend_check and not reachable(f"{args.backend}/configs"):
        sys.exit(f"no backend at {args.backend} (start it: cd backend/src && uv run python -m uvicorn api:app --port 8123)")

    for spec in specs:
        if "agent" in spec and (args.record_agent or "messages" not in spec["agent"]):
            try:
                record_agent(spec, args.backend, args.agent_timeout)
            except Exception as e:  # the figure falls back to its `change`
                print(f"  recording failed: {e}")

    server = None
    if not reachable(args.frontend):
        if args.no_start_frontend:
            sys.exit(f"no frontend at {args.frontend}")
        server = start_frontend(args.frontend, args.backend, args.timeout)
    driver = make_driver(not args.show, args.scale)
    failed = []
    try:
        for spec in specs:
            try:
                render(driver, spec, args)
            except Exception as e:  # keep going with the other figures
                print(f"  failed: {e}")
                failed.append(spec["name"])
    finally:
        driver.quit()
        if server:
            stop_frontend(server)
    if failed:
        sys.exit(f"failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
