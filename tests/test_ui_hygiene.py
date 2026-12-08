import re
import subprocess
from pathlib import Path
from scripts import build_ui


def test_zero_emojis_and_zero_external_urls_and_bundle_size_under_1mib():
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for p in list(Path("ui/src").glob("*")) + [Path("hooks/collect.py")]:
        assert not emoji_re.search(p.read_text(encoding="utf-8")), f"Emoji found in {p}"
    res = build_ui.build_ui(check=True)
    assert res["in_sync"] is True
    assert res["dashboard_bytes"] < 1024 * 1024
    html = Path("ui/dashboard.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html)
    assert "thumbs-up" in Path("ui/src/icons.js").read_text(encoding="utf-8")


def test_diagnostico_tab_and_transport_methods_present():
    app_js = Path("ui/src/app.js").read_text(encoding="utf-8")
    assert "id: 'diagnostico'" in app_js
    assert "viewsDiagnostico" in app_js
    diag_js = Path("ui/src/views_diagnostico.js").read_text(encoding="utf-8")
    for sub in ("contexto", "saude", "produtividade"):
        assert sub in diag_js
    transport_js = Path("ui/src/transport.js").read_text(encoding="utf-8")
    for fn in ("getDiagnostics", "getAccountSchedule", "snoozeChat"):
        assert fn in transport_js


def test_v2_surgical_enhancements_in_existing_tabs_and_overlays():
    hoje = Path("ui/src/views_hoje.js").read_text(encoding="utf-8")
    assert "Silenciar avisos de modelo (4h)" in hoje
    assert "Copiar /compact" in hoje
    assert "data-copy-handoff" in hoje
    assert "contextReport" in hoje
    assert "used_tokens" in hoje

    planejar = Path("ui/src/views_planejar.js").read_text(encoding="utf-8")
    assert "suggested_blocks" in planejar
    assert "sim-refiner-model-sel" in planejar
    assert "sim-dropzone" in planejar

    historico = Path("ui/src/views_historico.js").read_text(encoding="utf-8")
    assert "thumbs-up" in historico
    assert "thumbs-down" in historico

    contas = Path("ui/src/views_contas.js").read_text(encoding="utf-8")
    assert "account_schedule" in contas or "getAccountSchedule" in contas

    ajustes = Path("ui/src/views_ajustes.js").read_text(encoding="utf-8")
    assert "modelHealthDrift" in ajustes
    assert "accountRotation" in ajustes

    overlays = Path("ui/src/overlays.js").read_text(encoding="utf-8")
    assert "modelHealthDrift" in overlays
    assert "accountRotation" in overlays


def test_ui_bundle_mounts_all_six_tabs_without_runtime_crash():
    """Regression test for white-screen crash when any tab view misses template()/bind()/render()."""
    script = r"""
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('ui/pulse_app.js', 'utf8');
function makeEl(tag) {
  return {
    tagName: (tag || 'DIV').toUpperCase(),
    style: {}, dataset: {}, attributes: {}, children: [], options: [],
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    setAttribute(k, v){ this.attributes[k] = v; },
    getAttribute(k){ return this.attributes[k] || null; },
    removeAttribute(k){ delete this.attributes[k]; },
    addEventListener(){}, removeEventListener(){},
    querySelector(){ return makeEl('div'); },
    querySelectorAll(){ return []; },
    appendChild(c){ this.children.push(c); return c; },
    remove(){}, closest(){ return null; }, focus(){},
    innerHTML: '', textContent: '', value: '', checked: false,
    offsetWidth: 80, offsetLeft: 10,
  };
}
const root = makeEl('div');
const doc = {
  body: makeEl('body'), documentElement: makeEl('html'), head: makeEl('head'),
  visibilityState: 'visible',
  getElementById(){ return root; }, createElement(t){ return makeEl(t); },
  createTextNode(t){ return { textContent: t }; },
  querySelector(){ return makeEl('div'); }, querySelectorAll(){ return []; },
  addEventListener(){}, removeEventListener(){},
};
const win = {
  document: doc,
  location: { search: '', href: 'http://127.0.0.1:41234/aux_pane.html', origin: 'http://127.0.0.1:41234', pathname: '/aux_pane.html' },
  localStorage: { getItem(){ return null; }, setItem(){}, removeItem(){} },
  navigator: { clipboard: { writeText(){ return Promise.resolve(); } } },
  matchMedia(){ return { matches: false, addEventListener(){} }; },
  addEventListener(){}, removeEventListener(){},
  setTimeout: () => 1, clearTimeout: () => {}, setInterval: () => 1, clearInterval: () => {},
  requestAnimationFrame: () => 1,
  fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({}), text: () => Promise.resolve('{}') }),
  URLSearchParams,
  CustomEvent: function(n, o){ this.type = n; this.detail = o && o.detail; },
  EventSource: function(){ this.addEventListener = () => {}; this.close = () => {}; },
  console, Math, Date, JSON, Object, Array, String, Number, Boolean, RegExp, Error, Promise, Map, Set,
  parseInt, parseFloat, isNaN, isFinite, encodeURIComponent, decodeURIComponent,
};
win.window = win; win.self = win; win.globalThis = win;
vm.runInNewContext(code, win, { filename: 'pulse_app.js' });
const ns = win.__AgyPulseInternal;
for (const key of ['viewsHoje','viewsPlanejar','viewsHistorico','viewsContas','viewsDiagnostico','viewsAjustes']) {
  if (!ns[key] || typeof ns[key].template !== 'function' || typeof ns[key].bind !== 'function' || typeof ns[key].render !== 'function') {
    throw new Error('Invalid view contract on ' + key);
  }
}
win.AgyPulseApp.mount({ surface: 'aux', transport: 'http', rootEl: root });
if (!root.innerHTML.includes('pane-diagnostico')) throw new Error('Missing pane-diagnostico');
const root2 = makeEl('div');
win.AgyPulseApp.mount({ surface: 'dashboard', transport: 'mcp', rootEl: root2 });
if (!root2.innerHTML.includes('pane-diagnostico')) throw new Error('Missing pane-diagnostico on dashboard');
console.log('MOUNT_OK');
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"UI mount failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "MOUNT_OK" in proc.stdout
