from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from core.settings import load_settings, normalize_ui_prefs, save_settings

REPO_ROOT = Path(__file__).resolve().parent.parent
BUNDLE_JS = REPO_ROOT / "ui" / "pulse_app.js"


def test_settings_normalize_and_persist_tooltip_prefs(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.json"
    defaults = load_settings(cfg_path)
    tt = defaults["uiPrefs"]["tooltips"]
    assert tt == {"enabled": True, "trigger": "card_hover", "disabledKeys": []}

    saved = save_settings(
        {
            "uiPrefs": {
                "appMode": "completo",
                "tooltips": {
                    "enabled": True,
                    "trigger": "icon_click",
                    "disabledKeys": ["kpi_active_hours", "kpi_active_hours", " ", "chat_context"],
                },
            }
        },
        path=cfg_path,
    )
    assert saved["popupMode"] == "compact"
    assert saved["uiPrefs"]["appMode"] == "completo"
    assert saved["uiPrefs"]["tooltips"] == {
        "enabled": True,
        "trigger": "icon_click",
        "disabledKeys": ["kpi_active_hours", "chat_context"],
    }

    reloaded = load_settings(cfg_path)
    assert reloaded["uiPrefs"]["tooltips"] == saved["uiPrefs"]["tooltips"]

    # Invalid trigger falls back safely to card_hover
    bad = normalize_ui_prefs({"tooltips": {"enabled": False, "trigger": "bogus", "disabledKeys": "nope"}})
    assert bad["tooltips"] == {"enabled": False, "trigger": "card_hover", "disabledKeys": []}


def test_runtime_tooltip_modes_and_ajustes_ui() -> None:
    assert BUNDLE_JS.exists(), "ui/pulse_app.js must be built before running runtime tests"

    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

class MiniClassList {
  constructor(el) { this.el = el; this.set = new Set(); }
  _syncFromAttr(v) {
    this.set = new Set(String(v || '').split(/\s+/).filter(Boolean));
  }
  _writeAttr() { this.el._attrs.set('class', Array.from(this.set).join(' ')); }
  add(...cs) { cs.forEach((c) => c && this.set.add(c)); this._writeAttr(); }
  remove(...cs) { cs.forEach((c) => this.set.delete(c)); this._writeAttr(); }
  toggle(c, f) {
    if (f === undefined) { if (this.set.has(c)) this.set.delete(c); else this.set.add(c); }
    else if (f) this.set.add(c);
    else this.set.delete(c);
    this._writeAttr();
  }
  contains(c) { return this.set.has(c); }
}

class MiniEl {
  constructor(tag, doc) {
    this.tagName = String(tag || 'DIV').toUpperCase();
    this.ownerDocument = doc;
    this._attrs = new Map();
    this.classList = new MiniClassList(this);
    this.children = [];
    this.parentNode = null;
    this.style = {};
    this.dataset = {};
    this._listeners = new Map();
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.indeterminate = false;
    this.open = false;
    this._innerHTML = '';
    this._text = '';
  }
  get id() { return this._attrs.get('id') || ''; }
  set id(v) { this.setAttribute('id', String(v || '')); }
  get className() { return this._attrs.get('class') || ''; }
  set className(v) { this.setAttribute('class', String(v || '')); }
  setAttribute(k, v) {
    this._attrs.set(k, String(v));
    if (k === 'class') this.classList._syncFromAttr(v);
    if (k === 'checked') this.checked = true;
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[camel] = String(v);
    }
  }
  getAttribute(k) { return this._attrs.has(k) ? this._attrs.get(k) : null; }
  hasAttribute(k) { return this._attrs.has(k); }
  removeAttribute(k) { this._attrs.delete(k); }
  appendChild(ch) {
    if (ch.parentNode) {
      const idx = ch.parentNode.children.indexOf(ch);
      if (idx >= 0) ch.parentNode.children.splice(idx, 1);
    }
    ch.parentNode = this;
    this.children.push(ch);
    return ch;
  }
  contains(node) {
    let cur = node;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
  }
  getBoundingClientRect() {
    return { left: 20, top: 20, right: 120, bottom: 50, width: 100, height: 30 };
  }
  matches(sel) {
    const parts = String(sel || '').split(',').map((s) => s.trim()).filter(Boolean);
    return parts.some((p) => {
      if (p.startsWith('#')) return this.id === p.slice(1);
      if (p.startsWith('.')) return this.classList.contains(p.slice(1));
      if (p.startsWith('[') && p.endsWith(']')) {
        const inner = p.slice(1, -1);
        const eq = inner.indexOf('=');
        if (eq >= 0) {
          const k = inner.slice(0, eq).trim();
          const v = inner.slice(eq + 1).trim().replace(/^["']|["']$/g, '');
          return this.getAttribute(k) === v;
        }
        return this.hasAttribute(inner);
      }
      if (/^[a-z0-9]+$/i.test(p)) return this.tagName === p.toUpperCase();
      // Combined like input[data-tt-key]
      const m = /^([a-z0-9]+)?(\.[a-z0-9_-]+)?(\[[^\]]+\])?$/i.exec(p);
      if (m) {
        if (m[1] && this.tagName !== m[1].toUpperCase()) return false;
        if (m[2] && !this.classList.contains(m[2].slice(1))) return false;
        if (m[3] && !this.matches(m[3])) return false;
        return Boolean(m[1] || m[2] || m[3]);
      }
      return false;
    });
  }
  closest(sel) {
    let cur = this;
    while (cur) {
      if (cur.matches && cur.matches(sel)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  querySelectorAll(sel) {
    const parts = String(sel || '').trim().split(/\s+/);
    const last = parts[parts.length - 1];
    const out = [];
    const walk = (n) => {
      for (const ch of n.children) {
        if (ch.matches(last)) {
          if (parts.length === 1) out.push(ch);
          else {
            let p = ch.parentNode;
            let ok = false;
            while (p && p !== this.parentNode) {
              if (p.matches && p.matches(parts[0])) { ok = true; break; }
              p = p.parentNode;
            }
            if (ok) out.push(ch);
          }
        }
        walk(ch);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  addEventListener(type, fn, capture) {
    const key = type + (capture ? ':cap' : '');
    if (!this._listeners.has(key)) this._listeners.set(key, []);
    this._listeners.get(key).push(fn);
  }
  set innerHTML(html) {
    this._innerHTML = String(html || '');
    this.children = [];
    // Minimal HTML parser for test DOM
    const stack = [this];
    const re = /<\/?([a-zA-Z0-9-]+)([^>]*)>/g;
    let m;
    while ((m = re.exec(this._innerHTML)) !== null) {
      const full = m[0];
      const tag = m[1].toLowerCase();
      const attrs = m[2] || '';
      if (full.startsWith('</')) {
        if (stack.length > 1) stack.pop();
        continue;
      }
      const el = new MiniEl(tag, this.ownerDocument);
      const attrRe = /([a-zA-Z0-9_:-]+)(?:="([^"]*)")?/g;
      let am;
      while ((am = attrRe.exec(attrs)) !== null) {
        const k = am[1];
        const v = am[2] !== undefined ? am[2] : '';
        if (k === '/') continue;
        el.setAttribute(k, v);
      }
      stack[stack.length - 1].appendChild(el);
      const voidTags = new Set(['input', 'br', 'hr', 'img', 'meta', 'link']);
      if (!full.endsWith('/>') && !voidTags.has(tag)) {
        stack.push(el);
      }
    }
  }
  get innerHTML() { return this._innerHTML; }
  set textContent(v) { this._text = String(v || ''); }
  get textContent() { return this._text; }
}

const doc = {
  documentElement: null,
  body: null,
  _listeners: new Map(),
  createElement(tag) { return new MiniEl(tag, doc); },
  getElementById(id) { return doc.body.querySelector('#' + id); },
  querySelectorAll(sel) { return doc.body.querySelectorAll(sel); },
  querySelector(sel) { return doc.body.querySelector(sel); },
  addEventListener(type, fn, capture) {
    const key = type + (capture ? ':cap' : '');
    if (!doc._listeners.has(key)) doc._listeners.set(key, []);
    doc._listeners.get(key).push(fn);
  },
  dispatch(type, evt) {
    const cap = doc._listeners.get(type + ':cap') || [];
    const bub = doc._listeners.get(type) || [];
    for (const fn of cap) fn(evt);
    for (const fn of bub) fn(evt);
  },
};
doc.documentElement = new MiniEl('HTML', doc);
doc.body = new MiniEl('BODY', doc);
doc.documentElement.appendChild(doc.body);

let nextTimerId = 1;
const timers = new Map();
function fakeSetTimeout(fn) {
  const id = nextTimerId++;
  timers.set(id, fn);
  return id;
}
function fakeClearTimeout(id) { timers.delete(id); }
function flushTimers() {
  const fns = Array.from(timers.values());
  timers.clear();
  fns.forEach((fn) => fn());
}

const sandbox = {
  window: {
    innerWidth: 1200,
    innerHeight: 800,
    addEventListener() {},
    matchMedia() { return { matches: false, addEventListener() {} }; },
    localStorage: { getItem() { return null; }, setItem() {} },
  },
  document: doc,
  setTimeout: fakeSetTimeout,
  clearTimeout: fakeClearTimeout,
  console,
  Promise,
  Set,
  Map,
  Array,
  Object,
  String,
  Number,
  Boolean,
  Math,
  Date,
  RegExp,
  JSON,
};
sandbox.window.window = sandbox.window;
sandbox.window.document = doc;

const code = fs.readFileSync(process.env.BUNDLE_PATH, 'utf8');
vm.runInNewContext(code, sandbox);

const ns = sandbox.window.__AgyPulseInternal;
assert(ns && ns.core && ns.copy && ns.viewsAjustes, 'internal modules must load');

// 1. Verify TOOLTIP_GROUPS covers 100% of TOOLTIPS keys
const allTipKeys = Object.keys(ns.copy.TOOLTIPS);
const groupedKeys = new Set();
ns.copy.TOOLTIP_GROUPS.forEach((g) => g.keys.forEach((k) => groupedKeys.add(k)));
for (const k of allTipKeys) {
  assert(groupedKeys.has(k), 'TOOLTIP_GROUPS missing key: ' + k);
}

// 2. Mount two test tooltip cards + initTooltips
const host = doc.createElement('div');
host.innerHTML =
  '<div class="p-kpi" id="card-1" data-tip="kpi_active_hours"><span class="p-tip-lbl">Horas<span class="p-tip-i" id="icon-1">i</span></span></div>' +
  '<div class="p-kpi" id="card-2" data-tip="kpi_savings"><span class="p-tip-lbl">Economia<span class="p-tip-i" id="icon-2">i</span></span></div>';
doc.body.appendChild(host);

ns.core.initTooltips();
const pop = doc.getElementById('p-tooltip-pop');
const card1 = doc.getElementById('card-1');
const icon1 = doc.getElementById('icon-1');
const card2 = doc.getElementById('card-2');
const icon2 = doc.getElementById('icon-2');

const makeEvt = (target) => ({
  target,
  pointerType: 'mouse',
  relatedTarget: null,
  stopPropagation() {},
  preventDefault() {},
});

// Default mode: card_hover -> hovering card1 opens tooltip
ns.core.applyTooltipPrefs({ enabled: true, trigger: 'card_hover', disabledKeys: [] }, doc.body);
doc.dispatch('pointerover', makeEvt(card1));
flushTimers();
assert(pop.classList.contains('is-open'), 'card_hover should open on card hover');

// Close it
doc.dispatch('click', makeEvt(doc.body));
assert(!pop.classList.contains('is-open'), 'click outside should close tooltip');

// Mode: icon_hover -> hovering card1 must NOT open, hovering icon1 MUST open
ns.core.applyTooltipPrefs({ enabled: true, trigger: 'icon_hover', disabledKeys: [] }, doc.body);
assert.strictEqual(doc.documentElement.getAttribute('data-tip-trigger'), 'icon_hover');
doc.dispatch('pointerover', makeEvt(card1));
flushTimers();
assert(!pop.classList.contains('is-open'), 'icon_hover must NOT open when hovering card body');

doc.dispatch('pointerover', makeEvt(icon1));
flushTimers();
assert(pop.classList.contains('is-open'), 'icon_hover MUST open when hovering .p-tip-i');

doc.dispatch('click', makeEvt(doc.body));
assert(!pop.classList.contains('is-open'));

// Mode: icon_click -> hovering icon1 must NOT open, clicking card1 must NOT open, clicking icon1 MUST open & toggle
ns.core.applyTooltipPrefs({ enabled: true, trigger: 'icon_click', disabledKeys: [] }, doc.body);
assert.strictEqual(doc.documentElement.getAttribute('data-tip-trigger'), 'icon_click');
doc.dispatch('pointerover', makeEvt(icon1));
flushTimers();
assert(!pop.classList.contains('is-open'), 'icon_click must NOT open on icon hover');

doc.dispatch('click', makeEvt(card1));
assert(!pop.classList.contains('is-open'), 'icon_click must NOT open on card click');

doc.dispatch('click', makeEvt(icon1));
assert(pop.classList.contains('is-open'), 'icon_click MUST open on icon click');

doc.dispatch('click', makeEvt(icon1));
assert(!pop.classList.contains('is-open'), 'icon_click MUST toggle closed on second icon click');

// Per-key disabled: disable kpi_active_hours, keep kpi_savings
ns.core.applyTooltipPrefs({ enabled: true, trigger: 'icon_click', disabledKeys: ['kpi_active_hours'] }, doc.body);
assert.strictEqual(card1.getAttribute('data-tip-disabled'), '1');
assert.strictEqual(card2.getAttribute('data-tip-disabled'), null);
doc.dispatch('click', makeEvt(icon1));
assert(!pop.classList.contains('is-open'), 'disabled key must NOT open');
doc.dispatch('click', makeEvt(icon2));
assert(pop.classList.contains('is-open'), 'enabled key MUST still open');

// Global disabled: enabled: false immediately closes open tooltip and blocks all
ns.core.applyTooltipPrefs({ enabled: false, trigger: 'card_hover', disabledKeys: [] }, doc.body);
assert.strictEqual(doc.documentElement.getAttribute('data-tip-enabled'), '0');
assert(!pop.classList.contains('is-open'), 'disabling globally must close active tooltip');
doc.dispatch('click', makeEvt(icon2));
assert(!pop.classList.contains('is-open'), 'global disabled must block all tooltips');

// 3. Ajustes UI renders checklist and saves uiPrefs.tooltips while preserving appMode/simples
const ajustesHost = doc.createElement('div');
ajustesHost.innerHTML = ns.viewsAjustes.template();
doc.body.appendChild(ajustesHost);

let savedPayload = null;
const ctx = {
  root: ajustesHost,
  state: {
    settings: {
      themeMode: 'dark',
      uiPrefs: {
        appMode: 'simples',
        simples: { blocks: [{ id: 'hoje_kpis', enabled: true, variant: 'compact' }] },
        tooltips: { enabled: true, trigger: 'icon_hover', disabledKeys: ['kpi_cache'] },
      },
    },
  },
  transport: {
    mode: 'http',
    updateSettings(payload) {
      savedPayload = payload;
      return Promise.resolve({ settings: payload });
    },
  },
  rerender() {},
  showToast() {},
};

ns.viewsAjustes.bind(ctx);
ns.viewsAjustes.render(ctx, ctx.state);

const trigSel = ajustesHost.querySelector('#set-tooltips-trigger');
const cacheChk = ajustesHost.querySelector('input[data-tt-key="kpi_cache"]');
const hoursChk = ajustesHost.querySelector('input[data-tt-key="kpi_active_hours"]');
assert.strictEqual(trigSel.value, 'icon_hover');
assert.strictEqual(cacheChk.checked, false, 'kpi_cache must start unchecked');
assert.strictEqual(hoursChk.checked, true, 'kpi_active_hours must start checked');

// Change trigger to icon_click and disable kpi_active_hours, then click save
trigSel.value = 'icon_click';
hoursChk.checked = false;
const saveBtn = ajustesHost.querySelector('#set-save-tooltips-btn');
const clickFns = saveBtn._listeners.get('click') || [];
assert(clickFns.length > 0, 'saveTooltipsBtn must have click listener');
clickFns.forEach((fn) => fn({ target: saveBtn }));

assert(savedPayload && savedPayload.uiPrefs && savedPayload.uiPrefs.tooltips, 'payload must include uiPrefs.tooltips');
assert.strictEqual(savedPayload.uiPrefs.appMode, 'simples', 'must preserve appMode');
assert.strictEqual(savedPayload.uiPrefs.simples.blocks.length, 1, 'must preserve simples.blocks');
assert.strictEqual(savedPayload.uiPrefs.tooltips.enabled, true);
assert.strictEqual(savedPayload.uiPrefs.tooltips.trigger, 'icon_click');
assert(savedPayload.uiPrefs.tooltips.disabledKeys.includes('kpi_cache'));
assert(savedPayload.uiPrefs.tooltips.disabledKeys.includes('kpi_active_hours'));
assert.strictEqual(doc.documentElement.getAttribute('data-tip-trigger'), 'icon_click');

console.log('TOOLTIP_RUNTIME_OK');
"""

    proc = subprocess.run(
        ["node", "-e", node_script],
        env={**os.environ, "BUNDLE_PATH": str(BUNDLE_JS)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node runtime test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "TOOLTIP_RUNTIME_OK" in proc.stdout
