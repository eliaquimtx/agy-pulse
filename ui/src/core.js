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
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h <= 0 && m <= 0) return '< 1min';
    if (h <= 0) return `${m}min`;
    if (m <= 0) return `${h}h`;
    return `${h}h ${String(m).padStart(2, '0')}m`;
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

  ns.core = {
    esc,
    fmtK,
    fmtUsd,
    fmtPct,
    fmtDurationMin,
    fmtResetDuration,
    fmtSpDateTime,
    playNotificationSound,
    applyThemePreference,
  };
})();
