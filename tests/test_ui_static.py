"""The web UI is plain JavaScript with no build step, so check what a compiler would: syntax, ids, files and API paths."""
import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "services" / "gateway" / "static"
JS = [STATIC / "app.js", STATIC / "trips.js", STATIC / "itineraries.js", STATIC / "map.js"]
HTML = (STATIC / "index.html").read_text(encoding="utf-8")


def gateway_routes():
    spec = importlib.util.spec_from_file_location("gateway_app_for_ui_test", ROOT / "services" / "gateway" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    app = mod.create_app(env={"TRIP_URL": "http://x", "CAREER_URL": "http://x", "HEALTH_URL": "http://x", "QUEUE_URL": "http://x", "BRAIN_URL": "http://x"})
    return {(getattr(r, "path", ""), m) for r in app.routes for m in (getattr(r, "methods", None) or [])}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("path", JS, ids=lambda p: p.name)
def test_javascript_parses(path):
    r = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_every_element_id_the_scripts_look_up_exists_in_the_page():
    html_ids = set(re.findall(r'\bid="([^"]+)"', HTML))
    made_in_js = set()
    wanted = {}
    for f in JS:
        src = f.read_text(encoding="utf-8")
        made_in_js |= set(re.findall(r'\bid:\s*"([^"]+)"', src))
        for i in re.findall(r'(?:\$|querySelector)\(\s*["\']#([A-Za-z][\w-]*)["\']\s*\)', src):
            if not i.endswith("-"):                       # "#q-" + id is built at run time
                wanted.setdefault(i, f.name)
        for i in re.findall(r'getElementById\(\s*["\']([\w-]+)["\']', src):
            wanted.setdefault(i, f.name)
    missing = {i: f for i, f in wanted.items() if i not in html_ids | made_in_js}
    assert not missing, missing


def test_every_static_file_the_page_and_scripts_use_exists():
    refs = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', HTML))
    for f in JS:
        refs |= set(re.findall(r'["\'](/static/[\w./-]+)["\']', f.read_text(encoding="utf-8")))
    assert refs, "no static references found"
    missing = [r for r in refs if not (STATIC / r[len("/static/"):]).is_file()]
    assert not missing, missing
    for icon in (STATIC / "icons").glob("*.svg"):
        assert icon.stat().st_size > 0
    assert (STATIC / "logo-128.png").is_file()


def test_every_api_path_the_scripts_call_is_a_gateway_route():
    routes = gateway_routes()
    paths = {p for p, _ in routes}
    called = set()
    for f in JS:
        called |= set(re.findall(r'["\'`](/api/[\w/.-]+?)["\'`?]', f.read_text(encoding="utf-8")))
    assert len(called) >= 20
    unknown = []
    for f in JS:                                                      # paths built as "/api/trips/" + name: check every name used
        src = f.read_text(encoding="utf-8")
        if '"/api/trips/" + path' in src:
            called -= {"/api/trips/"}
            called |= {"/api/trips/" + n for n in re.findall(r'\btapi\(\s*"(\w+)"', src)}
    for c in sorted(called):
        base = c.rstrip("/")
        if base in paths or any(re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", p), base + "/x") for p in paths if "{" in p and p.startswith(base + "/")):
            continue
        unknown.append(c)
    assert not unknown, unknown


def test_the_pages_scripts_load_in_dependency_order():
    order = re.findall(r'<script src="/static/([\w./-]+)"', HTML)
    assert order.index("vendor/maplibre-gl.js") < order.index("map.js") < order.index("app.js")
    assert order.index("app.js") < order.index("trips.js") < order.index("itineraries.js")      # both define functions that app.js calls once the page is ready


def test_no_inline_event_handlers_or_external_scripts():
    assert not re.search(r"\son\w+=", HTML), "inline handlers need unsafe-inline in a CSP"
    assert not re.search(r'<script[^>]+src="https?://', HTML), "scripts must be served by the gateway"
