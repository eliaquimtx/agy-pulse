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

  function playNotificationSound(preset, volume) {
    if (!preset || preset === 'none' || preset === 'mute') return;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const vol = Math.min(1, Math.max(0.02, Number(volume ?? 0.35)));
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
    playNotificationSound,
    applyThemePreference,
    accountLabel,
    modelLabel,
    getAccountQuotaWindows,
    getNotificationLists,
  };
})();
