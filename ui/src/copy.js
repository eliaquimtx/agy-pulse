/* Human-friendly copy dictionary & legacy tab migration map */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const TAB_MIGRATION = {
    now: { tab: 'hoje' },
    agora: { tab: 'hoje' },
    hoje: { tab: 'hoje' },
    predict: { tab: 'planejar', sub: 'sim' },
    simulador: { tab: 'planejar', sub: 'sim' },
    rec: { tab: 'planejar', sub: 'models' },
    roteamento: { tab: 'planejar', sub: 'models' },
    previsoes: { tab: 'planejar', sub: 'runway' },
    planejar: { tab: 'planejar', sub: 'sim' },
    explore: { tab: 'historico' },
    longterm: { tab: 'historico' },
    explorador: { tab: 'historico' },
    historico: { tab: 'historico' },
    accounts: { tab: 'contas' },
    contas: { tab: 'contas' },
    diagnostico: { tab: 'diagnostico' },
    diagnostics: { tab: 'diagnostico' },
    settings: { tab: 'ajustes' },
    config: { tab: 'ajustes' },
    ajustes: { tab: 'ajustes' },
    methodology: { tab: 'hoje', openHow: true },
    metodologia: { tab: 'hoje', openHow: true },
  };

  const ARCHETYPE_LABELS = {
    architecture_and_planning: 'Arquitetura e planejamento',
    planning_and_design: 'Planejamento e design',
    debugging_and_root_cause: 'Depuração e causa-raiz',
    bugfix_and_debugging: 'Correção de bugs',
    feature_implementation: 'Implementação de feature',
    refactoring: 'Refatoração',
    code_review_and_audit: 'Revisão e auditoria',
    testing_and_qa: 'Testes e QA',
    docs_and_copy: 'Documentação e texto',
    exploration_and_research: 'Pesquisa no código',
    mechanical_edit: 'Edição mecânica',
    devops_and_infra: 'Infra e deploy',
    general: 'Uso geral',
  };

  const TIER_LABELS = {
    T1: 'Máxima precisão',
    T2: 'Equilibrado',
    T3: 'Econômico rápido',
    T4: 'Ultra leve',
  };

  const LAMBDA_LABELS = {
    economico: 'Máxima economia',
    equilibrado: 'Equilibrado',
    qualidade: 'Máxima qualidade',
  };

  function humanizeArchetype(key) {
    const k = String(key || '').trim().toLowerCase();
    if (!k) return 'Uso geral';
    if (ARCHETYPE_LABELS[k]) return ARCHETYPE_LABELS[k];
    return k
      .replace(/[_-]+/g, ' ')
      .replace(/\b\w/g, (m) => m.toUpperCase());
  }

  function humanizeTier(tier) {
    const t = String(tier || '').trim().toUpperCase();
    return TIER_LABELS[t] || (t ? `Nível ${t}` : 'Equilibrado');
  }

  function humanizeLambda(profile) {
    const p = String(profile || '').trim().toLowerCase();
    return LAMBDA_LABELS[p] || 'Equilibrado';
  }

  function _fmtSecShort(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    if (s >= 86400) {
      const d = Math.floor(s / 86400);
      const h = Math.floor((s % 86400) / 3600);
      if (h > 0) return `${d}d ${h}h`;
      return `${d}d`;
    }
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h <= 0 && m <= 0) return '< 1min';
    if (h <= 0) return `${m}min`;
    if (m <= 0) return `${h}h`;
    return `${h}h ${String(m).padStart(2, '0')}m`;
  }

  function humanizeReset(win) {
    if (!win || typeof win !== 'object') {
      return { text: 'A calibrar', tone: 'neutral', awaiting: false };
    }
    const source = String(win.reset_source || '').toLowerCase();
    const pct = Number(win.estimated_remaining_pct);
    if (source === 'awaiting_first_drop' || (pct >= 99.9 && !win.reset_remaining_sec)) {
      return { text: 'Inicia no 1º uso', tone: 'ok', awaiting: true };
    }
    if (!win.calibrated && !Number.isFinite(Number(win.reset_remaining_sec))) {
      return { text: 'A calibrar', tone: 'neutral', awaiting: false };
    }
    const sec = Number(win.reset_remaining_sec);
    if (Number.isFinite(sec) && sec > 0) {
      const tone = sec <= 1800 ? 'ok' : 'neutral';
      const core = ns.core;
      const targetIso = win.reset_time || win.reset_at || null;
      const when = core && core.fmtResetTarget
        ? core.fmtResetTarget(targetIso || sec)
        : '';
      const base = `Renova em ${_fmtSecShort(sec)}`;
      return { text: when ? `${base} (${when})` : base, tone, awaiting: false };
    }
    if (win.reset_at || win.reset_time) {
      return { text: 'Renovação iminente', tone: 'ok', awaiting: false };
    }
    return { text: 'A calibrar', tone: 'neutral', awaiting: false };
  }

  function humanizeRunway(runwayObj, win) {
    if (!win || typeof win !== 'object') {
      return { text: 'Sem dados ainda', tone: 'neutral' };
    }
    if (win.blocked_by_weekly) {
      return { text: 'Bloqueada (semanal 0%)', tone: 'danger' };
    }
    if (win.estimated_remaining_pct != null && Number(win.estimated_remaining_pct) <= 0) {
      return { text: 'Esgotada (0%)', tone: 'danger' };
    }
    const source = String(win.reset_source || '').toLowerCase();
    if (source === 'awaiting_first_drop') {
      return { text: 'Cheia (100%)', tone: 'ok' };
    }
    if (!runwayObj || typeof runwayObj !== 'object') {
      return { text: 'Estável', tone: 'ok' };
    }
    const breach = Number(runwayObj.breach_prob_pct || 0);
    const exhaustMin = Number(runwayObj.exhaust_minutes_p50 || 0);
    if (exhaustMin > 0 && breach >= 50) {
      const h = Math.floor(exhaustMin / 60);
      const m = Math.round(exhaustMin % 60);
      const dur = h > 0 ? `~${h}h ${String(m).padStart(2, '0')}m` : `~${Math.max(1, m)}min`;
      return {
        text: `Dura ${dur} neste ritmo`,
        tone: breach >= 75 ? 'danger' : 'warn',
      };
    }
    return { text: 'Dura até renovar', tone: 'ok' };
  }

  function humanizeAccuracy(maePp, evalCount) {
    const count = Number(evalCount || 0);
    const mae = Number(maePp);
    if (!count || !Number.isFinite(mae)) {
      return 'Aprendendo com seu uso';
    }
    const accPct = Math.max(0, Math.min(100, 100 - Math.abs(mae))).toFixed(1);
    if (mae <= 4) {
      return `Alta precisão (~${accPct}% em ${count} conferências)`;
    }
    if (mae <= 9) {
      return `Boa precisão (~${accPct}% em ${count} conferências)`;
    }
    return `Calibrando estimativa (~${accPct}% em ${count} conferências)`;
  }

  ns.copy = {
    TAB_MIGRATION,
    humanizeArchetype,
    humanizeTier,
    humanizeLambda,
    humanizeReset,
    humanizeRunway,
    humanizeAccuracy,
  };
})();
