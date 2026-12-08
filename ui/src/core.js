/* Shared formatting, escaping, audio notification, and theme helpers */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtK(n) {
    const num = Number(n || 0);
    if (!Number.isFinite(num)) return '0';
    if (Math.abs(num) >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
    if (Math.abs(num) >= 1_000) return `${(num / 1_000).toFixed(1)}k`;
    return String(Math.round(num));
  }

  function fmtUsd(n) {
    const num = Number(n || 0);
    if (!Number.isFinite(num)) return '$0.00';
    if (Math.abs(num) < 0.01 && num !== 0) return `$${num.toFixed(4)}`;
    return `$${num.toFixed(2)}`;
  }

  function fmtPct(n, digits) {
    const num = Number(n);
    if (!Number.isFinite(num)) return '—';
    const d = typeof digits === 'number' ? digits : 0;
    return `${num.toFixed(d)}%`;
  }

  function fmtQuota(pct5h, opts) {
    const num = Number(pct5h);
    if (!Number.isFinite(num)) return '0% cota';
    const o = opts || {};
    const abs = Math.abs(num);
    const sign = num < 0 ? '-' : '';
    if (abs >= 100) {
      const cycles = abs / 100;
      const cycStr = cycles >= 10 ? cycles.toFixed(1) : cycles.toFixed(1);
      return o.detailed
        ? `${sign}${cycStr} ciclos 5h (${Math.round(abs)}%)`
        : `${sign}${cycStr} ciclos 5h`;
    }
    const digits = abs >= 10 ? 0 : 1;
    return o.short ? `${sign}${abs.toFixed(digits)}%` : `${sign}${abs.toFixed(digits)}% cota`;
  }

  function fmtDurationMin(min) {
    const m = Math.max(0, Math.round(Number(min) || 0));
    const h = Math.floor(m / 60);
    const rem = m % 60;
    if (h <= 0) return `${rem}min`;
    if (rem === 0) return `${h}h`;
    return `${h}h ${String(rem).padStart(2, '0')}m`;
  }

  function fmtResetDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    if (s >= 86400) {
      const d = Math.floor(s / 86400);
      const h = Math.floor((s % 86400) / 3600);
      const m = Math.floor((s % 3600) / 60);
      if (h > 0 && m > 0) return `${d}d ${h}h ${String(m).padStart(2, '0')}m`;
      if (h > 0) return `${d}d ${h}h`;
      if (m > 0) return `${d}d ${String(m).padStart(2, '0')}m`;
      return `${d}d`;
    }
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h <= 0 && m <= 0) return '< 1min';
    if (h <= 0) return `${m}min`;
    if (m <= 0) return `${h}h`;
    return `${h}h ${String(m).padStart(2, '0')}m`;
  }

  function fmtResetTarget(isoOrSec) {
    let dt = null;
    if (typeof isoOrSec === 'number' && Number.isFinite(isoOrSec) && isoOrSec > 0) {
      dt = new Date(Date.now() + isoOrSec * 1000);
    } else if (typeof isoOrSec === 'string' && isoOrSec.trim()) {
      const parsed = new Date(isoOrSec);
      if (!Number.isNaN(parsed.getTime())) dt = parsed;
    }
    if (!dt) return '';
    try {
      const now = new Date();
      const tz = 'America/Sao_Paulo';
      const dayFmt = new Intl.DateTimeFormat('pt-BR', { timeZone: tz, day: '2-digit', month: '2-digit', year: 'numeric' });
      const sameDay = dayFmt.format(dt) === dayFmt.format(now);
      if (sameDay) {
        return new Intl.DateTimeFormat('pt-BR', {
          timeZone: tz,
          hour: '2-digit',
          minute: '2-digit',
        }).format(dt);
      }
      const dPart = new Intl.DateTimeFormat('pt-BR', {
        timeZone: tz,
        day: '2-digit',
        month: '2-digit',
      }).format(dt);
      const tPart = new Intl.DateTimeFormat('pt-BR', {
        timeZone: tz,
        hour: '2-digit',
        minute: '2-digit',
      }).format(dt);
      return `${dPart} ${tPart}`;
    } catch (_) {
      return '';
    }
  }

  function fmtSpDateTime(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return String(iso);
      return new Intl.DateTimeFormat('pt-BR', {
        timeZone: 'America/Sao_Paulo',
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      }).format(d);
    } catch (_) {
      return String(iso);
    }
  }

  const SOUND_PRESETS = ['soft', 'chime', 'double', 'glass', 'bong', 'urgent', 'none'];
  const SOUND_ASSET_SET = { soft: 1, chime: 1, double: 1, glass: 1, bong: 1, urgent: 1 };

  function _playWebAudioFallback(preset, vol) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const now = ctx.currentTime;
      osc.type = preset === 'urgent' ? 'triangle' : 'sine';
      if (preset === 'soft' || preset === 'chime') {
        osc.frequency.setValueAtTime(523.25, now);
        osc.frequency.exponentialRampToValueAtTime(659.25, now + 0.14);
      } else if (preset === 'urgent') {
        osc.frequency.setValueAtTime(740, now);
        osc.frequency.setValueAtTime(880, now + 0.1);
      } else {
        osc.frequency.setValueAtTime(587.33, now);
      }
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.exponentialRampToValueAtTime(vol * 0.25, now + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.26);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.28);
      setTimeout(() => {
        try { ctx.close(); } catch (_) {}
      }, 350);
    } catch (_) {}
  }

  function playNotificationSound(preset, volume) {
    if (!preset || preset === 'none' || preset === 'mute') return;
    const safePreset = SOUND_ASSET_SET[preset] ? preset : 'double';
    const vol = Math.min(1, Math.max(0.02, Number(volume ?? 0.35)));
    if (typeof Audio === 'function') {
      try {
        const audio = new Audio('/assets/sounds/' + safePreset + '.wav');
        audio.volume = vol;
        const p = audio.play();
        if (p && typeof p.catch === 'function') {
          p.catch(() => {
            _playWebAudioFallback(safePreset, vol);
          });
        }
        return;
      } catch (_) {}
    }
    _playWebAudioFallback(safePreset, vol);
  }

  function applyThemePreference(mode, hostTheme) {
    const pref = String(mode || 'auto').toLowerCase();
    let resolved = 'light';
    if (pref === 'dark' || pref === 'light') {
      resolved = pref;
    } else if (hostTheme === 'dark' || hostTheme === 'light') {
      resolved = hostTheme;
    } else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      resolved = 'dark';
    }
    document.documentElement.setAttribute('data-theme', resolved);
    if (document.body) {
      document.body.setAttribute('data-theme', resolved);
    }
    return resolved;
  }

  function accountLabel(state, accountId) {
    const id = String(accountId || '').trim();
    if (!id) return '—';
    const accs = Array.isArray(state && state.accounts) ? state.accounts : [];
    for (let i = 0; i < accs.length; i++) {
      const a = accs[i];
      if (a && (a.id === id || a.account_id === id)) {
        return String(a.label || a.display_name || a.name || id);
      }
    }
    const lq = Array.isArray(state && state.live_quota) ? state.live_quota : [];
    for (let i = 0; i < lq.length; i++) {
      if (lq[i] && lq[i].account_id === id && lq[i].label) {
        return String(lq[i].label);
      }
    }
    return id;
  }

  function modelLabel(modelId) {
    const raw = String(modelId || '').trim();
    if (!raw) return '—';
    const cleaned = raw.replace(/_/g, '-').split('/').pop();
    const parts = cleaned.split('-').filter(Boolean);
    return parts
      .map((p) => (p === 'gpt' || p === 'oss' ? p.toUpperCase() : p.charAt(0).toUpperCase() + p.slice(1)))
      .join(' ');
  }

  function getAccountQuotaWindows(state, accountId, pool) {
    const p = pool === 'claude_gpt' ? 'claude_gpt' : 'gemini';
    const lq = Array.isArray(state && state.live_quota) ? state.live_quota : [];
    const entry = lq.find((e) => e && e.account_id === accountId);
    let win5h = null;
    let winWeekly = null;
    if (entry && Array.isArray(entry.windows)) {
      win5h = entry.windows.find((w) => w && w.pool === p && (w.window_type === '5h' || !w.window_type)) || null;
      winWeekly = entry.windows.find((w) => w && w.pool === p && (w.window_type === 'weekly' || w.window_type === '7d')) || null;
    }
    if (!win5h && !winWeekly) {
      const accs = Array.isArray(state && state.accounts) ? state.accounts : [];
      const acc = accs.find((a) => a && (a.id === accountId || a.account_id === accountId));
      const pData = acc && ((acc.pools && acc.pools[p]) || (acc.quota && acc.quota[p]));
      if (pData && typeof pData === 'object') {
        win5h = pData['5h'] || pData.w5h || (pData.pct_remaining != null ? { estimated_remaining_pct: pData.pct_remaining } : null);
        winWeekly = pData.weekly || pData['7d'] || null;
      }
    }
    return { win5h: win5h || {}, winWeekly: winWeekly || {} };
  }

  function getNotificationLists(state) {
    const raw = state && state.notifications;
    if (Array.isArray(raw)) {
      const active = raw.filter((n) => n && !n.dismissed);
      const history = raw.filter((n) => n && n.dismissed);
      const unreadCount = active.filter((n) => !n.read).length;
      return { active, history, unreadCount, raw: {} };
    }
    if (raw && typeof raw === 'object') {
      const active = Array.isArray(raw.items) ? raw.items : Array.isArray(raw.active) ? raw.active : [];
      const history = Array.isArray(raw.history) ? raw.history : [];
      const unreadCount = Number.isFinite(Number(raw.unread_count))
        ? Number(raw.unread_count)
        : active.filter((n) => n && !n.read).length;
      return { active, history, unreadCount, raw };
    }
    return { active: [], history: [], unreadCount: 0, raw: {} };
  }

  function tipAttr(key) {
    const k = String(key || '').trim();
    if (!k) return '';
    return ` data-tip="${esc(k)}"`;
  }

  function tipMark() {
    return '<span class="p-tip-i" aria-hidden="true">i</span>';
  }

  function thTip(label, key) {
    const k = String(key || '').trim();
    if (!k) return `<th>${label}</th>`;
    return `<th class="p-th-tip" data-tip="${esc(k)}" tabindex="0"><span class="p-th-tip-in">${label}${tipMark()}</span></th>`;
  }

  let _tooltipsInitDone = false;
  let _tooltipHideFn = null;
  let _tooltipActiveElGetter = null;
  const _tooltipPrefs = {
    enabled: true,
    trigger: 'card_hover', // 'card_hover' | 'icon_hover' | 'icon_click'
    disabledKeys: [],
    disabledSet: new Set(),
  };

  function normalizeTooltipPrefs(raw) {
    const src = raw && typeof raw === 'object' ? raw : {};
    const trigRaw = String(src.trigger || '').trim().toLowerCase();
    const trigger = (trigRaw === 'icon_hover' || trigRaw === 'icon_click' || trigRaw === 'card_hover')
      ? trigRaw
      : 'card_hover';
    const disabledKeys = [];
    const seen = new Set();
    if (Array.isArray(src.disabledKeys)) {
      src.disabledKeys.forEach((k) => {
        const ks = String(k || '').trim();
        if (!ks || seen.has(ks)) return;
        seen.add(ks);
        disabledKeys.push(ks);
      });
    }
    return {
      enabled: src.enabled !== false,
      trigger,
      disabledKeys,
    };
  }

  function getTooltipPrefs() {
    return {
      enabled: _tooltipPrefs.enabled,
      trigger: _tooltipPrefs.trigger,
      disabledKeys: _tooltipPrefs.disabledKeys.slice(),
    };
  }

  function isTooltipKeyEnabled(key) {
    if (!_tooltipPrefs.enabled) return false;
    const k = String(key || '').trim();
    if (!k) return true;
    return !_tooltipPrefs.disabledSet.has(k);
  }

  function syncTooltipMarks(rootEl) {
    if (typeof document === 'undefined') return;
    const scope = rootEl && typeof rootEl.querySelectorAll === 'function' ? rootEl : document;
    const nodes = scope.querySelectorAll('[data-tip]');
    for (let i = 0; i < nodes.length; i += 1) {
      const el = nodes[i];
      const key = String(el.getAttribute('data-tip') || '').trim();
      const disabled = !_tooltipPrefs.enabled || (Boolean(key) && _tooltipPrefs.disabledSet.has(key));
      if (disabled) {
        if (el.getAttribute('data-tip-disabled') !== '1') {
          el.setAttribute('data-tip-disabled', '1');
        }
      } else if (el.getAttribute('data-tip-disabled') !== null) {
        el.removeAttribute('data-tip-disabled');
      }
    }
  }

  function applyTooltipPrefs(raw, rootEl) {
    const norm = normalizeTooltipPrefs(raw);
    _tooltipPrefs.enabled = norm.enabled;
    _tooltipPrefs.trigger = norm.trigger;
    _tooltipPrefs.disabledKeys = norm.disabledKeys;
    _tooltipPrefs.disabledSet = new Set(norm.disabledKeys);

    if (typeof document !== 'undefined' && document.documentElement) {
      document.documentElement.setAttribute('data-tip-enabled', norm.enabled ? '1' : '0');
      document.documentElement.setAttribute('data-tip-trigger', norm.trigger);
    }
    syncTooltipMarks(rootEl);

    if (_tooltipHideFn && _tooltipActiveElGetter) {
      const curEl = _tooltipActiveElGetter();
      if (curEl) {
        const curKey = String(curEl.getAttribute('data-tip') || '').trim();
        if (!isTooltipKeyEnabled(curKey)) {
          _tooltipHideFn();
        }
      }
    }
    return getTooltipPrefs();
  }

  function initTooltips() {
    if (_tooltipsInitDone || typeof document === 'undefined' || !document.body) return;
    _tooltipsInitDone = true;

    if (document.documentElement && typeof document.documentElement.getAttribute === 'function') {
      if (document.documentElement.getAttribute('data-tip-enabled') === null) {
        document.documentElement.setAttribute('data-tip-enabled', _tooltipPrefs.enabled ? '1' : '0');
      }
      if (document.documentElement.getAttribute('data-tip-trigger') === null) {
        document.documentElement.setAttribute('data-tip-trigger', _tooltipPrefs.trigger);
      }
    }

    let pop = document.getElementById('p-tooltip-pop');
    if (!pop) {
      pop = document.createElement('div');
      pop.id = 'p-tooltip-pop';
      pop.className = 'p-tooltip-pop';
      pop.setAttribute('role', 'tooltip');
      pop.setAttribute('aria-hidden', 'true');
      document.body.appendChild(pop);
    }

    let activeEl = null;
    let activeAnchor = null;
    let pinned = false;
    let openTimer = null;
    let closeTimer = null;

    function clearTimers() {
      if (openTimer) { clearTimeout(openTimer); openTimer = null; }
      if (closeTimer) { clearTimeout(closeTimer); closeTimer = null; }
    }

    function lookupSpec(el) {
      if (!el) return null;
      const key = String(el.getAttribute('data-tip') || '').trim();
      if (!isTooltipKeyEnabled(key)) return null;
      const dict = ns.copy && ns.copy.TOOLTIPS ? ns.copy.TOOLTIPS : null;
      if (key && dict && dict[key]) return dict[key];
      const inline = String(el.getAttribute('data-tip-text') || '').trim();
      if (inline) return { title: String(el.getAttribute('data-tip-title') || 'Explicação'), what: inline };
      return null;
    }

    function resolveAnchor(triggerEl, iconEl) {
      if (_tooltipPrefs.trigger === 'icon_hover' || _tooltipPrefs.trigger === 'icon_click') {
        if (iconEl && triggerEl && triggerEl.contains(iconEl)) return iconEl;
        const found = triggerEl && triggerEl.querySelector ? triggerEl.querySelector('.p-tip-i') : null;
        if (found) return found;
      }
      return triggerEl;
    }

    function positionPop(targetEl) {
      if (!targetEl || !pop) return;
      const rect = targetEl.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) {
        hideNow();
        return;
      }
      const vw = window.innerWidth || document.documentElement.clientWidth || 1024;
      const vh = window.innerHeight || document.documentElement.clientHeight || 768;
      const margin = 10;
      const gap = 8;

      pop.style.left = '0px';
      pop.style.top = '0px';
      const pr = pop.getBoundingClientRect();
      const pw = pr.width || 320;
      const ph = pr.height || 140;

      let left = rect.left + (rect.width - pw) / 2;
      if (left < margin) left = margin;
      if (left + pw > vw - margin) left = Math.max(margin, vw - margin - pw);

      const spaceBelow = vh - rect.bottom - margin;
      const spaceAbove = rect.top - margin;
      let top;
      if (spaceBelow >= ph + gap || spaceBelow >= spaceAbove) {
        top = Math.min(vh - margin - ph, rect.bottom + gap);
      } else {
        top = Math.max(margin, rect.top - ph - gap);
      }
      if (top < margin) top = margin;

      pop.style.left = `${Math.round(left)}px`;
      pop.style.top = `${Math.round(top)}px`;
    }

    function showFor(targetEl, isPinned, iconEl) {
      clearTimers();
      const spec = lookupSpec(targetEl);
      if (!spec) return;

      if (activeEl && activeEl !== targetEl) {
        activeEl.classList.remove('is-tip-open');
        activeEl.removeAttribute('aria-describedby');
      }
      activeEl = targetEl;
      activeAnchor = resolveAnchor(targetEl, iconEl);
      pinned = Boolean(isPinned);
      activeEl.classList.add('is-tip-open');
      activeEl.setAttribute('aria-describedby', 'p-tooltip-pop');

      let rows = '';
      if (spec.what) {
        rows += `<div class="p-tooltip-row"><span class="p-tooltip-k">O que é</span><span class="p-tooltip-v">${esc(spec.what)}</span></div>`;
      }
      if (spec.why) {
        rows += `<div class="p-tooltip-row"><span class="p-tooltip-k">Por que importa</span><span class="p-tooltip-v">${esc(spec.why)}</span></div>`;
      }
      if (spec.how) {
        rows += `<div class="p-tooltip-row"><span class="p-tooltip-k">Como ler</span><span class="p-tooltip-v">${esc(spec.how)}</span></div>`;
      }

      pop.innerHTML =
        `<div class="p-tooltip-head">` +
          `<span class="p-tooltip-title">${esc(spec.title || '')}</span>` +
          `<button type="button" class="p-tooltip-close" aria-label="Fechar explicação">×</button>` +
        `</div>` +
        `<div class="p-tooltip-rows">${rows}</div>`;

      pop.setAttribute('aria-hidden', 'false');
      pop.classList.add('is-open');
      positionPop(activeAnchor || targetEl);
    }

    function hideNow() {
      clearTimers();
      if (activeEl) {
        activeEl.classList.remove('is-tip-open');
        activeEl.removeAttribute('aria-describedby');
      }
      activeEl = null;
      activeAnchor = null;
      pinned = false;
      pop.classList.remove('is-open');
      pop.setAttribute('aria-hidden', 'true');
    }

    _tooltipHideFn = hideNow;
    _tooltipActiveElGetter = () => activeEl;

    function scheduleClose() {
      if (pinned) return;
      if (closeTimer) clearTimeout(closeTimer);
      closeTimer = setTimeout(() => {
        if (!pinned) hideNow();
      }, 170);
    }

    function isInteractiveChild(node, triggerEl) {
      if (!node || node === triggerEl) return false;
      if (node.closest && node.closest('.p-tip-i')) return false;
      const inter = node.closest('button, a, input, select, textarea, summary, [role="button"]');
      return Boolean(inter && inter !== triggerEl && triggerEl.contains(inter));
    }

    document.addEventListener('pointerover', (e) => {
      if (e.pointerType === 'touch') return;
      if (!_tooltipPrefs.enabled || _tooltipPrefs.trigger === 'icon_click') return;
      if (pop.contains(e.target)) {
        if (closeTimer) { clearTimeout(closeTimer); closeTimer = null; }
        return;
      }
      const iconEl = e.target && e.target.closest ? e.target.closest('.p-tip-i') : null;
      const trigger = e.target && e.target.closest ? e.target.closest('[data-tip]') : null;
      if (!trigger) return;
      const key = String(trigger.getAttribute('data-tip') || '').trim();
      if (!isTooltipKeyEnabled(key)) return;
      if (_tooltipPrefs.trigger === 'icon_hover') {
        if (!iconEl || !trigger.contains(iconEl)) return;
      } else if (isInteractiveChild(e.target, trigger)) {
        return;
      }
      if (activeEl === trigger && pop.classList.contains('is-open')) {
        if (closeTimer) { clearTimeout(closeTimer); closeTimer = null; }
        return;
      }
      clearTimers();
      openTimer = setTimeout(() => {
        showFor(trigger, false, iconEl);
      }, 115);
    }, true);

    document.addEventListener('pointerout', (e) => {
      if (e.pointerType === 'touch') return;
      if (!_tooltipPrefs.enabled || _tooltipPrefs.trigger === 'icon_click') return;
      const rel = e.relatedTarget;
      const hoverRoot = (_tooltipPrefs.trigger === 'icon_hover' && activeAnchor) ? activeAnchor : activeEl;
      if (rel && (pop.contains(rel) || (hoverRoot && hoverRoot.contains(rel)))) return;
      if (hoverRoot && (e.target === hoverRoot || hoverRoot.contains(e.target) || pop.contains(e.target))) {
        scheduleClose();
      } else if (openTimer) {
        clearTimeout(openTimer);
        openTimer = null;
      }
    }, true);

    document.addEventListener('click', (e) => {
      if (e.target && e.target.closest && e.target.closest('.p-tooltip-close')) {
        e.stopPropagation();
        hideNow();
        return;
      }
      if (pop.contains(e.target)) return;
      const iconEl = e.target && e.target.closest ? e.target.closest('.p-tip-i') : null;
      const trigger = e.target && e.target.closest ? e.target.closest('[data-tip]') : null;
      if (trigger && _tooltipPrefs.enabled) {
        const key = String(trigger.getAttribute('data-tip') || '').trim();
        if (!isTooltipKeyEnabled(key)) {
          if (activeEl) hideNow();
          return;
        }
        const iconOnly = _tooltipPrefs.trigger === 'icon_hover' || _tooltipPrefs.trigger === 'icon_click';
        if (iconOnly) {
          if (!iconEl || !trigger.contains(iconEl)) {
            if (activeEl) hideNow();
            return;
          }
          // Clicking the "i" inside a button/link should toggle the tooltip without firing the button action
          if (trigger.matches && trigger.matches('button, a, [role="button"]')) {
            e.preventDefault();
            e.stopPropagation();
          }
        } else if (isInteractiveChild(e.target, trigger)) {
          return;
        }
        if (activeEl === trigger && pinned && pop.classList.contains('is-open')) {
          hideNow();
        } else {
          showFor(trigger, true, iconEl);
        }
        return;
      }
      if (activeEl) hideNow();
    }, true);

    document.addEventListener('focusin', (e) => {
      if (!_tooltipPrefs.enabled || _tooltipPrefs.trigger !== 'card_hover') return;
      const trigger = e.target && e.target.closest ? e.target.closest('[data-tip]') : null;
      if (trigger && trigger === e.target) {
        const key = String(trigger.getAttribute('data-tip') || '').trim();
        if (!isTooltipKeyEnabled(key)) return;
        showFor(trigger, false, null);
      }
    });

    document.addEventListener('focusout', (e) => {
      if (activeEl && e.target === activeEl && !pinned) {
        scheduleClose();
      }
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && activeEl) {
        hideNow();
      }
    });

    window.addEventListener('scroll', () => {
      if (activeEl && pop.classList.contains('is-open')) {
        const anchor = activeAnchor || activeEl;
        const r = anchor.getBoundingClientRect();
        const vh = window.innerHeight || 768;
        if (r.bottom < 0 || r.top > vh) {
          hideNow();
        } else {
          positionPop(anchor);
        }
      }
    }, true);

    window.addEventListener('resize', () => {
      if (activeEl && pop.classList.contains('is-open')) {
        positionPop(activeAnchor || activeEl);
      }
    });
  }

  ns.core = {
    esc,
    fmtK,
    fmtUsd,
    fmtMoney: fmtUsd,
    fmtPct,
    fmtQuota,
    fmtDurationMin,
    fmtResetDuration,
    fmtResetTarget,
    fmtSpDateTime,
    SOUND_PRESETS,
    playNotificationSound,
    applyThemePreference,
    accountLabel,
    modelLabel,
    getAccountQuotaWindows,
    getNotificationLists,
    tipAttr,
    tipMark,
    thTip,
    initTooltips,
    normalizeTooltipPrefs,
    getTooltipPrefs,
    isTooltipKeyEnabled,
    syncTooltipMarks,
    applyTooltipPrefs,
  };
})();
