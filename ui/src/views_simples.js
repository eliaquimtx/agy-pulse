/* Modo Simples (Meu Painel + Configurar) & Preview Avancado */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const SIMPLES_STATE = {
    configSubTab: 'customize',
    searchQuery: '',
    expandedGuides: {},
    simPrompt: '',
    simResult: null,
    simError: '',
    simUsedAi: false,
    simBusy: false,
  };

  function getCore() {
    if (ns.core) return ns.core;
    return {
      esc: (s) => String(s == null ? '' : s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;'),
      fmtK: (v) => String(v == null ? 0 : v),
      fmtPct: (v, d) => `${Number(v || 0).toFixed(d == null ? 0 : d)}%`,
      fmtUsd: (v) => `$${Number(v || 0).toFixed(2)}`,
      fmtQuota: (v) => `${Number(v || 0).toFixed(1)}% cota 5h`,
      fmtDurationMin: (m) => `${Math.round(Number(m || 0))}min`,
      modelLabel: (m) => String(m || 'Auto'),
      accountLabel: (_st, id) => String(id || 'Principal'),
      getAccountQuotaWindows: () => ({ win5h: {}, winWeekly: {} }),
    };
  }

  function getCopy() {
    if (ns.copy) return ns.copy;
    return {
      humanizeReset: () => ({ text: 'Sem horario de reset', tone: 'neutral' }),
      humanizeRunway: () => ({ text: 'Sem previsao ainda', tone: 'neutral' }),
    };
  }

  function getBlocks(globalState) {
    const raw = globalState && globalState.settings && globalState.settings.uiPrefs &&
      globalState.settings.uiPrefs.simples && globalState.settings.uiPrefs.simples.blocks;
    return ns.modeCatalog.normalizeBlocks(raw);
  }

  function _isFocusInside(el) {
    try {
      const act = document.activeElement;
      return Boolean(act && el && typeof el.contains === 'function' && el.contains(act));
    } catch (_) {
      return false;
    }
  }

  function _poolLabel(pool) {
    return pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
  }

  function _toneColor(pct) {
    if (!Number.isFinite(pct)) return 'var(--ok)';
    if (pct <= 15) return 'var(--danger)';
    if (pct <= 35) return 'var(--warn)';
    return 'var(--ok)';
  }

  function _getActiveChat(ctx, state) {
    const cState = (ctx && ctx.state && ctx.state.chatState) || state.chatState;
    if (cState && cState.conversation_id) return cState;
    return state.latest_chat || state.active_chat || cState || {};
  }

  function _getChatSnoozeUntil(state, convId) {
    if (!convId) return null;
    const map = state && state.settings && state.settings.snoozedConversations;
    if (!map || typeof map !== 'object') return null;
    const raw = map[convId];
    if (!raw) return null;
    const dt = new Date(String(raw));
    if (Number.isNaN(dt.getTime()) || dt.getTime() <= Date.now()) return null;
    return dt;
  }

  function template() {
    return [
      '<section id="pane-simples" class="p-pane" hidden>',
      '  <div class="p-simples-head">',
      '    <div>',
      '      <h2 class="p-section-title">Meu Painel</h2>',
      '      <p class="p-section-sub">Visão direta dos seus blocos essenciais. Personalize em Configurar.</p>',
      '    </div>',
      '    <button type="button" class="p-btn p-btn-ghost" data-simples-go-config>Configurar painel</button>',
      '  </div>',
      '  <div id="simples-home-list" class="p-simples-grid"></div>',
      '</section>',
      '<section id="pane-simples-config" class="p-pane" hidden>',
      '  <div id="simples-config-root" class="p-simples-config"></div>',
      '</section>',
      '<section id="pane-avancado-preview" class="p-pane" hidden>',
      '  <div id="avancado-preview-root" class="p-avancado-preview"></div>',
      '</section>',
    ].join('\n');
  }

  function _renderCompactSimResultHtml(ctx, globalState) {
    const core = getCore();
    const esc = core.esc;
    if (SIMPLES_STATE.simError) {
      return `<div class="p-compact-sim-result"><span class="p-pill p-pill-danger">Erro</span><span>${esc(SIMPLES_STATE.simError)}</span></div>`;
    }
    const res = SIMPLES_STATE.simResult;
    if (!res) {
      return '<div class="p-compact-meta">Digite uma tarefa curta para estimar custo de cota e modelo ideal antes de rodar.</div>';
    }
    const state = globalState || (ctx && ctx.state) || {};
    const models = Array.isArray(res.models) ? res.models : [];
    const recId = res.recommended_model_id || '';
    const recObj = models.find((m) => (m.model_id || m.model) === recId) || models[0] || {};
    const recName = res.recommended_model_name || recObj.display_name || core.modelLabel(recId || 'auto');
    const recPool = recObj.pool || (ctx && ctx.state && ctx.state.selectedPool) || 'gemini';
    const q50 = Number(recObj.quota_5h_p50 != null ? recObj.quota_5h_p50 : (res.quota_5h_p50 || 0));
    const q85 = Number(recObj.quota_5h_p85 != null ? recObj.quota_5h_p85 : (q50 * 1.6));
    const wins = core.getAccountQuotaWindows(state, state.active_account_id, recPool);
    const curQuota = wins.win5h && wins.win5h.estimated_remaining_pct != null ? Number(wins.win5h.estimated_remaining_pct) : null;
    const afterQuota = curQuota != null ? Math.max(0, curQuota - q50) : null;
    const refSt = String(res.refiner_status || (res.classification && res.classification.refiner_status) || '');
    const badgeTxt = SIMPLES_STATE.simUsedAi
      ? (refSt === 'ok' ? 'Refinado com IA' : 'Fallback local')
      : 'Estimativa grátis';
    const badgeCls = SIMPLES_STATE.simUsedAi && refSt === 'ok' ? 'p-pill-pred' : 'p-pill-ok';
    const afterTxt = afterQuota != null ? ` · Saldo previsto: ~${Math.round(afterQuota)}%` : '';
    return [
      '<div class="p-compact-sim-result tabular">',
      `  <div class="p-row-between"><strong>${esc(recName)}</strong><span class="p-pill ${badgeCls}">${esc(badgeTxt)}</span></div>`,
      `  <div class="p-compact-meta">Impacto 5h (${esc(_poolLabel(recPool))}): <strong>~${q50.toFixed(1)}%</strong> (pico ${q85.toFixed(1)}%)${esc(afterTxt)}</div>`,
      '</div>',
    ].join('');
  }

  function _syncCompactRefinerControls(ctx, bodyEl, globalState) {
    if (!bodyEl) return;
    const modSel = bodyEl.querySelector('[data-simples-refiner-model]');
    const effSel = bodyEl.querySelector('[data-simples-refiner-effort]');
    const helper = ns.refinerUi;
    if (!modSel || !helper) return;

    const root = (ctx && ctx.root) || document.documentElement;
    const settingsObj = (globalState && globalState.settings) || (ctx && ctx.state && ctx.state.settings) || {};
    const ref = (settingsObj.predictor && settingsObj.predictor.llmRefiner) || {};
    const prov = helper.normalizeProviderId(ref.provider);
    const meta = (helper.PROVIDERS && helper.PROVIDERS[prov]) || { label: prov, defaultModel: '' };
    const savedModel = String(ref.model || meta.defaultModel || '').trim();
    const savedEffort = String(ref.reasoningEffort || 'auto').trim().toLowerCase();
    const cachedInfos = (root && root._refinerModelsCache && Array.isArray(root._refinerModelsCache[prov]))
      ? root._refinerModelsCache[prov]
      : [];

    const sig = `${prov}|${savedModel}|${savedEffort}|${cachedInfos.length}`;
    if (modSel.dataset.renderSig !== sig && document.activeElement !== modSel && document.activeElement !== effSel) {
      modSel.dataset.renderSig = sig;
      modSel.innerHTML = helper.buildSelectOptions(cachedInfos, savedModel, { includePlaceholder: false, compact: true });
      if (savedModel) modSel.value = savedModel;
    }

    if (effSel) {
      const activeModel = String(modSel.value || savedModel || '').trim();
      const cap = helper.detectEffortSupport(prov, activeModel, root && root._refinerModelInfoMap);
      if (!cap.supports || !cap.levels.length) {
        effSel.style.display = 'none';
      } else {
        const effVal = cap.levels.indexOf(savedEffort) >= 0 ? savedEffort : 'auto';
        const effSig = `${activeModel}|${cap.levels.join(',')}|${effVal}`;
        if (effSel.dataset.renderSig !== effSig && document.activeElement !== effSel) {
          effSel.dataset.renderSig = effSig;
          effSel.innerHTML = cap.levels.map((lvl) => {
            const lbl = (helper.EFFORT_SHORT_LABELS && helper.EFFORT_SHORT_LABELS[lvl]) || lvl;
            return `<option value="${getCore().esc(lvl)}"${lvl === effVal ? ' selected' : ''}>${getCore().esc(lbl)}</option>`;
          }).join('');
          effSel.value = effVal;
        }
        effSel.style.display = '';
      }
    }
  }

  function _mountCompactSimulator(ctx, bodyEl, globalState) {
    const esc = getCore().esc;
    bodyEl.innerHTML = [
      '<div class="p-compact-sim">',
      `  <textarea class="p-input p-compact-sim-input" rows="2" placeholder="Descreva a tarefa antes de enviar..." data-simples-sim-input>${esc(SIMPLES_STATE.simPrompt)}</textarea>`,
      '  <div class="p-compact-sim-refiner">',
      '    <span class="p-compact-label">IA refinadora:</span>',
      '    <select class="p-select p-input-sm" data-simples-refiner-model aria-label="Modelo da IA refinadora"></select>',
      '    <select class="p-select p-input-sm" data-simples-refiner-effort aria-label="Esforço de raciocínio da IA" style="display:none"></select>',
      '  </div>',
      '  <div class="p-compact-sim-actions">',
      `    <button type="button" class="p-btn p-btn-primary p-btn-sm" data-simples-sim-run="free" ${SIMPLES_STATE.simBusy ? 'disabled' : ''}>${SIMPLES_STATE.simBusy && !SIMPLES_STATE.simUsedAi ? 'Estimando...' : 'Estimar grátis'}</button>`,
      `    <button type="button" class="p-btn p-btn-sm" data-simples-sim-run="ai" ${SIMPLES_STATE.simBusy ? 'disabled' : ''}>${SIMPLES_STATE.simBusy && SIMPLES_STATE.simUsedAi ? 'Analisando...' : 'Análise profunda com IA'}</button>`,
      '  </div>',
      `  <div data-simples-sim-result>${_renderCompactSimResultHtml(ctx, globalState)}</div>`,
      '</div>',
    ].join('');
    _syncCompactRefinerControls(ctx, bodyEl, globalState);
  }

  function _patchCompactSimulator(ctx, bodyEl, globalState) {
    if (!bodyEl.querySelector('[data-simples-sim-input]')) {
      _mountCompactSimulator(ctx, bodyEl, globalState);
      return;
    }
    const freeBtn = bodyEl.querySelector('[data-simples-sim-run="free"]');
    const aiBtn = bodyEl.querySelector('[data-simples-sim-run="ai"]');
    if (freeBtn) {
      freeBtn.disabled = SIMPLES_STATE.simBusy;
      freeBtn.textContent = SIMPLES_STATE.simBusy && !SIMPLES_STATE.simUsedAi ? 'Estimando...' : 'Estimar grátis';
    }
    if (aiBtn) {
      aiBtn.disabled = SIMPLES_STATE.simBusy;
      aiBtn.textContent = SIMPLES_STATE.simBusy && SIMPLES_STATE.simUsedAi ? 'Analisando...' : 'Análise profunda com IA';
    }
    const resEl = bodyEl.querySelector('[data-simples-sim-result]');
    if (resEl) {
      const nextRes = _renderCompactSimResultHtml(ctx, globalState);
      if (resEl.dataset.renderSig !== nextRes) {
        resEl.dataset.renderSig = nextRes;
        resEl.innerHTML = nextRes;
      }
    }
    _syncCompactRefinerControls(ctx, bodyEl, globalState);
  }

  function renderCompactCard(ctx, blockId, globalState) {
    const core = getCore();
    const copy = getCopy();
    const esc = core.esc;
    const state = globalState || {};
    const pool = (ctx && ctx.state && ctx.state.selectedPool) || 'gemini';

    if (blockId === 'hoje_accounts_runway') {
      const accounts = Array.isArray(state.accounts) ? state.accounts : [];
      const activeId = state.active_account_id || '';
      const active = accounts.find((a) => (a.id || a.account_id) === activeId || Boolean(a.is_active)) || accounts[0];
      if (!active) {
        return '<div class="p-compact-empty">Nenhuma conta cadastrada ainda.</div>';
      }
      const accId = active.id || active.account_id || '';
      const accName = active.label || active.display_name || active.name || accId || 'Conta';
      const wins = core.getAccountQuotaWindows(state, accId, pool);
      const win5h = wins.win5h || {};
      const winW = wins.winWeekly || {};
      const pct5h = win5h.estimated_remaining_pct != null ? Number(win5h.estimated_remaining_pct) : NaN;
      const pctW = winW.estimated_remaining_pct != null ? Number(winW.estimated_remaining_pct) : NaN;
      const blockedByWeekly = Boolean(win5h.blocked_by_weekly);
      const predRunway = (state.predictions && state.predictions.runway_by_pool) || {};
      const rwInfo = copy.humanizeRunway(predRunway[pool] || null, win5h);
      const reset5h = copy.humanizeReset(win5h);
      const resetW = copy.humanizeReset(winW);
      const fill5h = blockedByWeekly ? 'var(--danger)' : _toneColor(pct5h);
      const fillW = Number.isFinite(pctW) && pctW <= 0 ? 'var(--danger)' : 'var(--brand)';
      const others = accounts.filter((a) => (a.id || a.account_id) !== accId);

      const switchBtns = others.length
        ? '<div class="p-compact-actions"><span class="p-compact-label">Trocar conta:</span>' +
          others.slice(0, 3).map((o) => {
            const oid = o.id || o.account_id || '';
            const oname = o.label || o.display_name || o.name || oid;
            return `<button type="button" class="p-btn p-btn-xs" data-switch-account="${esc(oid)}">${esc(oname)}</button>`;
          }).join('') + '</div>'
        : '';

      return [
        '<div class="p-compact-stack">',
        '  <div class="p-row-between" style="flex-wrap:wrap;gap:6px">',
        `    <div class="p-row" style="gap:6px"><strong>${esc(accName)}</strong><span class="p-pill p-pill-brand">Em uso</span></div>`,
        '    <div class="p-seg p-seg-xs" role="tablist" aria-label="Pool de cota">',
        `      <button type="button" class="p-seg-btn ${pool === 'gemini' ? 'active is-active' : ''}" data-hoje-pool="gemini" aria-selected="${pool === 'gemini' ? 'true' : 'false'}">Gemini</button>`,
        `      <button type="button" class="p-seg-btn ${pool === 'claude_gpt' ? 'active is-active' : ''}" data-hoje-pool="claude_gpt" aria-selected="${pool === 'claude_gpt' ? 'true' : 'false'}">Claude / GPT</button>`,
        '    </div>',
        '  </div>',
        `  <button type="button" class="p-qrow" data-cal-trigger data-account-id="${esc(accId)}" data-account-name="${esc(accName)}" data-pool="${esc(pool)}" data-window="5h" data-pct="${Number.isFinite(pct5h) ? Math.round(pct5h) : ''}" data-reset-sec="${Number.isFinite(Number(win5h.reset_remaining_sec)) ? Math.round(Number(win5h.reset_remaining_sec)) : ''}" title="Clique para calibrar ciclo de 5h">`,
        `    <div class="p-row-between tabular"><span class="p-compact-meta">Ciclo 5h (${esc(_poolLabel(pool))})</span><strong>${Number.isFinite(pct5h) ? `${Math.round(pct5h)}%` : '—'}</strong></div>`,
        `    <div class="p-bar"><div class="p-bar-fill" style="width:${Number.isFinite(pct5h) ? Math.max(0, Math.min(100, pct5h)) : 0}%;background:${fill5h}"></div></div>`,
        `    <div class="p-row-between tabular" style="font-size:12px"><span>${esc(blockedByWeekly ? 'Bloqueada pela semanal' : rwInfo.text)}</span><span class="p-subtle">${esc(reset5h.text)}</span></div>`,
        '  </button>',
        `  <button type="button" class="p-qrow" data-cal-trigger data-account-id="${esc(accId)}" data-account-name="${esc(accName)}" data-pool="${esc(pool)}" data-window="weekly" data-pct="${Number.isFinite(pctW) ? Math.round(pctW) : ''}" data-reset-sec="${Number.isFinite(Number(winW.reset_remaining_sec)) ? Math.round(Number(winW.reset_remaining_sec)) : ''}" title="Clique para calibrar cota semanal">`,
        `    <div class="p-row-between tabular"><span class="p-compact-meta">Semanal</span><span><strong>${Number.isFinite(pctW) ? `${Math.round(pctW)}%` : '—'}</strong> <span class="p-subtle">· ${esc(resetW.text)}</span></span></div>`,
        `    <div class="p-bar p-bar-sm"><div class="p-bar-fill" style="width:${Number.isFinite(pctW) ? Math.max(0, Math.min(100, pctW)) : 0}%;background:${fillW}"></div></div>`,
        '  </button>',
        switchBtns,
        '</div>',
      ].join('');
    }

    if (blockId === 'hoje_chat_context') {
      const activeChat = _getActiveChat(ctx, state);
      const convId = String(activeChat.conversation_id || activeChat.chat_id || activeChat.id || '').trim();
      const tasks = Array.isArray(activeChat.tasks) ? activeChat.tasks : [];
      const lastTask = tasks.length ? tasks[tasks.length - 1] : {};
      const totals = activeChat.totals || {};
      const cr = activeChat.contextReport && !activeChat.contextReport.error ? activeChat.contextReport : null;
      const targetTok = Number(activeChat.context_compact_target_tokens || 150000);
      const limitTok = Number((cr && cr.limit_tokens) || activeChat.model_context_window || 1048576);
      const ctxTokens = (cr && Number(cr.used_tokens) > 0)
        ? Number(cr.used_tokens)
        : Number(lastTask.context_after_tokens || totals.peak_context_tokens || 0);
      const windowPct = (cr && cr.used_pct != null && Number.isFinite(Number(cr.used_pct)))
        ? Math.max(0, Math.min(100, Number(cr.used_pct)))
        : (limitTok > 0 && ctxTokens > 0 ? Math.max(0, Math.min(100, (ctxTokens / limitTok) * 100)) : 0);
      const compactRatio = targetTok > 0 && ctxTokens > 0 ? (ctxTokens / targetTok) * 100 : 0;
      const tone = compactRatio >= 100 ? 'danger' : compactRatio >= 75 ? 'warn' : 'ok';

      let turn0 = Number(activeChat.turn0_tokens || 0);
      if (!turn0 && cr && Array.isArray(cr.categories)) {
        const fixedKeys = { system_prompt: 1, system_tools: 1, rules: 1, skills: 1, subagents: 1, plugins: 1, mcp_tools: 1 };
        turn0 = cr.categories.reduce((acc, c) => acc + (fixedKeys[c.key] ? Number(c.tokens || 0) : 0), 0);
      }
      const turn0Label = turn0 > 0 ? core.fmtK(turn0) : '—';

      const behavior = activeChat.behavior_forecast || (state.predictions && state.predictions.latest_chat_behavior) || {};
      const turns = behavior.turns_to_150k;
      let hintTxt = 'Contexto saudável neste chat';
      if (ctxTokens >= targetTok) {
        hintTxt = `Acima da meta de ${core.fmtK(targetTok)} — considere rodar /compact`;
      } else if (turns != null && Number.isFinite(Number(turns))) {
        const n = Math.max(0, Math.round(Number(turns)));
        hintTxt = n === 0 ? 'Hora de rodar /compact' : `~${n} turno${n === 1 ? '' : 's'} antes de compactar`;
      }

      const snoozeUntil = _getChatSnoozeUntil(state, convId);
      const isSnoozed = Boolean(snoozeUntil);
      const untilClock = snoozeUntil ? snoozeUntil.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : '';
      const snoozeLabel = isSnoozed ? `Silenciado até ${untilClock} · Reativar` : 'Silenciar avisos de modelo (4h)';
      const pillTxt = ctxTokens > 0 ? `${core.fmtK(ctxTokens)} / ${core.fmtK(limitTok)} (${windowPct.toFixed(1)}%)` : 'Sem uso ainda';

      return [
        '<div class="p-compact-chat-bar">',
        '  <div class="p-compact-chat-main">',
        '    <div class="p-row" style="gap:8px;flex-wrap:wrap;align-items:center">',
        `      <span class="p-pill p-pill-${tone} tabular">${esc(pillTxt)}</span>`,
        `      <span class="p-compact-meta">${esc(hintTxt)}</span>`,
        '    </div>',
        `    <div class="p-bar p-bar-sm" style="margin-top:6px"><div class="p-bar-fill p-fill-${tone}" style="width:${Math.max(ctxTokens > 0 ? 2 : 0, Math.min(100, windowPct)).toFixed(1)}%"></div></div>`,
        '  </div>',
        '  <div class="p-compact-actions">',
        `    <span class="p-pill ${turn0 >= 50000 ? 'p-pill-warn' : 'p-pill-neutral'} tabular">Contexto fixo inicial: ${esc(turn0Label)}</span>`,
        '    <button type="button" class="p-btn p-btn-xs" data-copy-handoff="1">Copiar /compact</button>',
        `    <button type="button" class="p-btn p-btn-xs ${isSnoozed ? 'p-btn-soft' : ''}" data-snooze-chat="${esc(convId)}" data-snoozed="${isSnoozed ? '1' : '0'}" aria-pressed="${isSnoozed ? 'true' : 'false'}" ${convId ? '' : 'disabled'}>${esc(snoozeLabel)}</button>`,
        '  </div>',
        '</div>',
      ].join('');
    }

    if (blockId === 'hoje_actions_now') {
      const insights = Array.isArray(state.insights) ? state.insights.slice(0, 2) : [];
      if (!insights.length) {
        return '<div class="p-compact-empty">Tudo equilibrado no momento. Nenhuma ação urgente.</div>';
      }
      return '<div class="p-compact-stack">' + insights.map((item) => {
        const sev = String(item.severity || 'pred').toLowerCase();
        const tone = sev === 'danger' ? 'danger' : sev === 'warn' ? 'warn' : sev === 'ok' ? 'ok' : 'pred';
        const btnLabel = item.action_label || item.cta_label || 'Ver';
        const btnTarget = item.action_target || item.action || '';
        return [
          '<div class="p-sub p-stack-sm">',
          '  <div class="p-row-between" style="gap:6px">',
          `    <span class="p-pill p-pill-${tone}">${esc(item.badge || 'Dica de uso')}</span>`,
          btnTarget ? `<button type="button" class="p-btn p-btn-xs" data-insight-action="${esc(btnTarget)}">${esc(btnLabel)}</button>` : '',
          '  </div>',
          `  <div class="p-compact-meta">${esc(item.body || item.message || item.title || '')}</div>`,
          '</div>',
        ].join('');
      }).join('') + '</div>';
    }

    if (blockId === 'hoje_kpis') {
      const k = state.kpis || {};
      const activeMin = k.total_active_hours != null ? Number(k.total_active_hours) * 60 : Number(k.active_minutes || 0);
      const activeTxt = activeMin > 0 ? core.fmtDurationMin(activeMin) : '0min';
      const savedUsd = Number(k.total_savings_usd != null ? k.total_savings_usd : (k.savings_usd || 0));
      const savedQuota = Number(k.total_savings_quota_pct_5h || 0);
      const savedTxt = savedQuota > 0 ? core.fmtQuota(savedQuota) : core.fmtUsd(savedUsd);
      const rawCache = k.avg_cache_hit_ratio != null ? k.avg_cache_hit_ratio : k.cache_hit_pct;
      const cachePct = rawCache != null ? (Number(rawCache) <= 1 ? Number(rawCache) * 100 : Number(rawCache)) : NaN;
      const rawFp = k.first_pass_rate != null ? k.first_pass_rate : k.first_pass_pct;
      const fpPct = rawFp != null ? (Number(rawFp) <= 1 ? Number(rawFp) * 100 : Number(rawFp)) : NaN;
      return [
        '<div class="p-compact-row tabular">',
        `  <div class="p-compact-kpi"><span class="p-compact-label">Horas ativas</span><strong>${esc(activeTxt)}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Economia acumulada</span><strong>${esc(savedTxt)}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Cache</span><strong>${esc(Number.isFinite(cachePct) ? core.fmtPct(cachePct, 0) : '—')}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Acerto de 1ª</span><strong>${esc(Number.isFinite(fpPct) ? core.fmtPct(fpPct, 0) : '—')}</strong></div>`,
        '</div>',
      ].join('');
    }

    if (blockId === 'planejar_cycles') {
      const accounts = Array.isArray(state.accounts) ? state.accounts : [];
      const activeId = state.active_account_id || '';
      const active = accounts.find((a) => (a.id || a.account_id) === activeId || Boolean(a.is_active)) || accounts[0];
      if (!active) {
        return '<div class="p-compact-empty">Cadastre suas contas para ver a previsão de ciclos.</div>';
      }
      const accId = active.id || active.account_id || '';
      const accName = active.label || active.display_name || active.name || accId;
      const wins = core.getAccountQuotaWindows(state, accId, pool);
      const win5h = wins.win5h || {};
      const winW = wins.winWeekly || {};
      const predRunway = (state.predictions && state.predictions.runway_by_pool) || {};
      const rwInfo = copy.humanizeRunway(predRunway[pool] || null, win5h);
      const reset5h = copy.humanizeReset(win5h);
      const resetW = copy.humanizeReset(winW);
      const pctW = winW.estimated_remaining_pct != null ? Number(winW.estimated_remaining_pct) : NaN;
      const blockedByWk = Boolean(win5h.blocked_by_weekly) || (Number.isFinite(pctW) && pctW <= 0);
      const statusTxt = blockedByWk ? 'Bloqueada pela semanal' : rwInfo.text;
      return [
        '<div class="p-compact-stack">',
        `  <div class="p-row-between"><strong>${esc(accName)} (${esc(_poolLabel(pool))})</strong><span class="p-subtle tabular">${esc(reset5h.text)}</span></div>`,
        `  <div class="p-compact-meta">${esc(statusTxt)} · Semanal: <strong>${Number.isFinite(pctW) ? `${Math.round(pctW)}%` : '—'}</strong> (${esc(resetW.text)})</div>`,
        '</div>',
      ].join('');
    }

    return '<div class="p-compact-empty">Modo compacto indisponível para este bloco.</div>';
  }

  function render(ctx, globalState) {
    const listEl = ctx.root.querySelector('#simples-home-list');
    if (!listEl) return;
    const cfgRoot = ctx.root.querySelector('#simples-config-root');
    if (cfgRoot && cfgRoot.dataset) cfgRoot.dataset.configSub = '';

    const core = getCore();
    const esc = core.esc;
    const blocks = getBlocks(globalState).filter((b) => b.enabled);

    if (!blocks.length) {
      if (ctx.portal && typeof ctx.portal.restoreAll === 'function') {
        ctx.portal.restoreAll();
      }
      if (listEl.dataset) listEl.dataset.layoutSig = '__empty__';
      listEl.innerHTML = [
        '<div class="p-card p-simples-empty">',
        '  <h3>Nenhum bloco ativo no Meu Painel</h3>',
        '  <p>Ative blocos essenciais em Configurar para montar seu painel.</p>',
        '  <button type="button" class="p-btn p-btn-primary" data-simples-go-config>Abrir Configurar</button>',
        '</div>',
      ].join('');
      return;
    }

    const layoutParts = [];
    const resolved = [];
    for (let i = 0; i < blocks.length; i += 1) {
      const entry = blocks[i];
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) continue;
      const variant = meta.hasCompact ? (entry.variant || 'compact') : 'full';
      resolved.push({ entry, meta, variant });
      layoutParts.push(`${meta.id}:${variant}`);
    }
    const layoutSig = layoutParts.join('|');

    const fullAllMounted = resolved.every((r) => {
      if (r.variant !== 'full') return true;
      return Boolean(ctx.portal && typeof ctx.portal.isMounted === 'function' && ctx.portal.isMounted(r.meta.id));
    });

    const needsRebuild = !listEl.dataset || listEl.dataset.layoutSig !== layoutSig || !fullAllMounted;

    if (needsRebuild) {
      if (ctx.portal && typeof ctx.portal.restoreAll === 'function') {
        ctx.portal.restoreAll();
      }
      listEl.innerHTML = '';
      if (listEl.dataset) listEl.dataset.layoutSig = layoutSig;

      resolved.forEach(({ meta, variant }) => {
        const isCompactBar = variant === 'compact' && (meta.id === 'hoje_chat_context' || meta.id === 'hoje_kpis');
        const layoutKind = variant === 'full' ? 'full' : (isCompactBar ? 'bar' : 'card');
        const card = document.createElement('article');
        card.className = 'p-card p-simples-block';
        card.setAttribute('data-simples-block-id', meta.id);
        card.setAttribute('data-simples-variant-active', variant);
        card.setAttribute('data-simples-layout', layoutKind);

        const header = document.createElement('header');
        header.className = 'p-simples-block-head';

        const titleWrap = document.createElement('div');
        titleWrap.className = 'p-simples-block-title';
        titleWrap.innerHTML = `<strong>${esc(meta.title)}</strong><span class="p-simples-block-group">${esc(meta.group)}</span>`;

        const controls = document.createElement('div');
        controls.className = 'p-simples-block-controls';
        const parts = [];
        if (meta.hasCompact) {
          parts.push(
            '<div class="p-seg p-seg-xs" role="group" aria-label="Versão do bloco">',
            `<button type="button" class="p-seg-btn ${variant === 'compact' ? 'is-active' : ''}" data-simples-variant="compact" data-block-id="${esc(meta.id)}">Enxuta</button>`,
            `<button type="button" class="p-seg-btn ${variant === 'full' ? 'is-active' : ''}" data-simples-variant="full" data-block-id="${esc(meta.id)}">Completa</button>`,
            '</div>'
          );
        }
        parts.push(
          `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-simples-open-full="${esc(meta.id)}">Abrir no Completo</button>`,
          `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-simples-hide="${esc(meta.id)}">Ocultar</button>`
        );
        controls.innerHTML = parts.join('');

        header.appendChild(titleWrap);
        header.appendChild(controls);

        const body = document.createElement('div');
        body.className = 'p-simples-block-body';
        body.setAttribute('data-simples-body', meta.id);

        card.appendChild(header);
        card.appendChild(body);
        listEl.appendChild(card);

        if (variant === 'compact' && meta.hasCompact) {
          if (meta.id === 'planejar_simulator') {
            _mountCompactSimulator(ctx, body, globalState);
          } else {
            const html = renderCompactCard(ctx, meta.id, globalState);
            if (body.dataset) body.dataset.renderSig = html;
            body.innerHTML = html;
          }
        } else if (ctx.portal && typeof ctx.portal.mountInto === 'function') {
          ctx.portal.mountInto(meta.id, body);
        }
      });
      return;
    }

    // Incremental update: preserve portaled DOM nodes, focus, and simulator textarea!
    resolved.forEach(({ meta, variant }) => {
      if (variant !== 'compact' || !meta.hasCompact) return;
      const body = listEl.querySelector(`[data-simples-body="${meta.id}"]`);
      if (!body) return;
      if (meta.id === 'planejar_simulator') {
        _patchCompactSimulator(ctx, body, globalState);
        return;
      }
      if (_isFocusInside(body)) return;
      const html = renderCompactCard(ctx, meta.id, globalState);
      if (!body.dataset || body.dataset.renderSig !== html) {
        if (body.dataset) body.dataset.renderSig = html;
        body.innerHTML = html;
      }
    });
  }

  function _renderConfigRowsHtml(globalState) {
    const core = getCore();
    const esc = core.esc;
    const blocks = getBlocks(globalState);
    const query = (SIMPLES_STATE.searchQuery || '').trim().toLowerCase();
    const isFiltered = query.length > 0;
    const filtered = blocks.filter((entry) => {
      if (!isFiltered) return true;
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) return false;
      const hay = `${meta.title} ${meta.group} ${meta.guide.what} ${meta.guide.purpose}`.toLowerCase();
      return hay.includes(query);
    });

    if (!filtered.length) {
      return '<div class="p-compact-empty">Nenhum bloco encontrado para essa busca.</div>';
    }

    return filtered.map((entry, idx) => {
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) return '';
      const isExpanded = Boolean(SIMPLES_STATE.expandedGuides[meta.id]);
      const variant = meta.hasCompact ? (entry.variant || 'compact') : 'full';
      const guide = meta.guide;
      const disableUp = isFiltered || idx === 0;
      const disableDown = isFiltered || idx === filtered.length - 1;
      const moveTitle = isFiltered ? 'Limpe a busca para reordenar' : 'Reordenar bloco';
      return [
        `<div class="p-card p-config-row" data-config-block="${esc(meta.id)}">`,
        '  <div class="p-config-row-main">',
        '    <label class="p-config-toggle">',
        `      <input type="checkbox" data-config-enable="${esc(meta.id)}" ${entry.enabled ? 'checked' : ''}>`,
        `      <span class="p-config-title">${esc(meta.title)}</span>`,
        `      <span class="p-simples-block-group">${esc(meta.group)}</span>`,
        '    </label>',
        '    <div class="p-config-row-actions">',
        meta.hasCompact
          ? `<div class="p-seg p-seg-xs"><button type="button" class="p-seg-btn ${variant === 'compact' ? 'is-active' : ''}" data-config-variant="compact" data-block-id="${esc(meta.id)}">Enxuta</button><button type="button" class="p-seg-btn ${variant === 'full' ? 'is-active' : ''}" data-config-variant="full" data-block-id="${esc(meta.id)}">Completa</button></div>`
          : '<span class="p-badge">Versão única</span>',
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-move="-1" data-block-id="${esc(meta.id)}" ${disableUp ? 'disabled' : ''} title="${esc(moveTitle)}" aria-label="Mover para cima">↑</button>`,
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-move="1" data-block-id="${esc(meta.id)}" ${disableDown ? 'disabled' : ''} title="${esc(moveTitle)}" aria-label="Mover para baixo">↓</button>`,
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-guide="${esc(meta.id)}">${isExpanded ? 'Fechar guia' : 'Entender esta função'}</button>`,
        '    </div>',
        '  </div>',
        isExpanded ? [
          '  <div class="p-config-guide">',
          `    <p><strong>O que é:</strong> ${esc(guide.what)}</p>`,
          `    <p><strong>Para que serve:</strong> ${esc(guide.purpose)}</p>`,
          `    <p><strong>Por que importa:</strong> ${esc(guide.whyItMatters)}</p>`,
          `    <p><strong>Como ler:</strong> ${esc(guide.howToRead)}</p>`,
          `    <p><strong>Quando ativar no Simples:</strong> ${esc(guide.whyEnableInSimples)}</p>`,
          '  </div>',
        ].join('') : '',
        '</div>',
      ].join('');
    }).join('');
  }

  function renderConfigure(ctx, globalState) {
    const root = ctx.root.querySelector('#simples-config-root');
    if (!root) return;
    const homeList = ctx.root.querySelector('#simples-home-list');
    if (homeList && homeList.dataset) homeList.dataset.layoutSig = '';

    const core = getCore();
    const esc = core.esc;
    const sub = SIMPLES_STATE.configSubTab || 'customize';

    const headHtml = [
      '<div class="p-simples-config-head">',
      '  <div>',
      '    <h2 class="p-section-title">Configurar Modo Simples</h2>',
      '    <p class="p-section-sub">Escolha quais blocos aparecem no Meu Painel e ajuste preferências do app.</p>',
      '  </div>',
      '  <div class="p-seg" role="tablist">',
      `    <button type="button" class="p-seg-btn ${sub === 'customize' ? 'is-active' : ''}" data-config-sub="customize">Personalizar Meu Painel</button>`,
      `    <button type="button" class="p-seg-btn ${sub === 'prefs' ? 'is-active' : ''}" data-config-sub="prefs">Preferências do App</button>`,
      '  </div>',
      '</div>',
    ].join('');

    if (sub === 'prefs') {
      const allPrefsMounted = ns.modeCatalog.AJUSTES_MODULES.every((modId) =>
        Boolean(ctx.portal && typeof ctx.portal.isMounted === 'function' && ctx.portal.isMounted(modId))
      );
      if (root.dataset && root.dataset.configSub === 'prefs' && allPrefsMounted) {
        return;
      }
      if (ctx.portal && typeof ctx.portal.restoreAll === 'function') {
        ctx.portal.restoreAll();
      }
      if (root.dataset) root.dataset.configSub = 'prefs';
      root.innerHTML = headHtml + '<div id="simples-prefs-portal" class="p-simples-prefs-grid"></div>';
      const portalHost = root.querySelector('#simples-prefs-portal');
      if (portalHost && ctx.portal && typeof ctx.portal.mountInto === 'function') {
        ns.modeCatalog.AJUSTES_MODULES.forEach((modId) => {
          const slot = document.createElement('div');
          slot.className = 'p-simples-prefs-slot';
          portalHost.appendChild(slot);
          ctx.portal.mountInto(modId, slot);
        });
      }
      return;
    }

    const existingList = root.querySelector('#simples-config-list');
    if (root.dataset && root.dataset.configSub === 'customize' && existingList) {
      const searchEl = root.querySelector('[data-config-search]');
      if (searchEl && document.activeElement !== searchEl && searchEl.value !== SIMPLES_STATE.searchQuery) {
        searchEl.value = SIMPLES_STATE.searchQuery;
      }
      const nextRows = _renderConfigRowsHtml(globalState);
      if (!existingList.dataset || existingList.dataset.renderSig !== nextRows) {
        if (existingList.dataset) existingList.dataset.renderSig = nextRows;
        existingList.innerHTML = nextRows;
      }
      return;
    }

    if (ctx.portal && typeof ctx.portal.restoreAll === 'function') {
      ctx.portal.restoreAll();
    }
    if (root.dataset) root.dataset.configSub = 'customize';

    const presetValues = Array.isArray(ns.modeCatalog.PRESETS)
      ? ns.modeCatalog.PRESETS
      : Object.values(ns.modeCatalog.PRESETS || {});
    const presetsHtml = presetValues.map((p) => {
      return `<button type="button" class="p-btn p-btn-ghost p-btn-sm" data-simples-preset="${esc(p.id)}" title="${esc(p.description || '')}">${esc(p.label)}</button>`;
    }).join('');

    const rowsHtml = _renderConfigRowsHtml(globalState);
    root.innerHTML = [
      headHtml,
      '<div class="p-config-toolbar">',
      `  <div class="p-config-presets">${presetsHtml}</div>`,
      '  <div class="p-config-search-wrap">',
      `    <input type="search" class="p-input p-input-sm" placeholder="Buscar função..." value="${esc(SIMPLES_STATE.searchQuery)}" data-config-search>`,
      '    <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-config-reset>Restaurar padrão do Simples</button>',
      '  </div>',
      '</div>',
      `<div id="simples-config-list" class="p-config-list">${rowsHtml}</div>`,
    ].join('');
    const listNode = root.querySelector('#simples-config-list');
    if (listNode && listNode.dataset) listNode.dataset.renderSig = rowsHtml;
  }

  function renderAvancadoPreview(ctx) {
    const root = ctx.root.querySelector('#avancado-preview-root');
    if (!root) return;
    const homeList = ctx.root.querySelector('#simples-home-list');
    if (homeList && homeList.dataset) homeList.dataset.layoutSig = '';
    const cfgRoot = ctx.root.querySelector('#simples-config-root');
    if (cfgRoot && cfgRoot.dataset) cfgRoot.dataset.configSub = '';
    if (ctx.portal && typeof ctx.portal.restoreAll === 'function') {
      ctx.portal.restoreAll();
    }
    if (root.dataset && root.dataset.rendered === '1') return;
    if (root.dataset) root.dataset.rendered = '1';
    root.innerHTML = [
      '<div class="p-card p-avancado-card">',
      '  <span class="p-badge">Em construção</span>',
      '  <h2>Modo Avançado</h2>',
      '  <p>Este modo reunirá ferramentas de engenharia de cota, inspeção de eventos brutos e automações em lote para usuários avançados.</p>',
      '  <ul class="p-avancado-list">',
      '    <li>Telemetria bruta por sessão, modelo e janela de 5 horas</li>',
      '    <li>Simulação comparativa em lote para múltiplos prompts e agentes</li>',
      '    <li>Regras personalizadas de alerta e exportação estruturada</li>',
      '  </ul>',
      '  <div class="p-avancado-actions">',
      '    <button type="button" class="p-btn p-btn-primary" data-avancado-back>Voltar ao modo anterior</button>',
      '  </div>',
      '</div>',
    ].join('');
  }

  function bind(ctx) {
    if (!ctx || !ctx.root || ctx.root.__simplesBound) return;
    ctx.root.__simplesBound = true;

    ctx.root.addEventListener('click', (ev) => {
      const target = ev.target && ev.target.closest
        ? ev.target.closest('[data-simples-go-config],[data-simples-variant],[data-simples-open-full],[data-simples-hide],[data-simples-sim-run],[data-config-sub],[data-simples-preset],[data-config-variant],[data-config-move],[data-config-guide],[data-config-reset],[data-avancado-back]')
        : null;
      if (!target) return;

      if (target.hasAttribute('data-simples-go-config')) {
        if (typeof ctx.openTab === 'function') ctx.openTab('simples_config');
        return;
      }

      if (target.hasAttribute('data-simples-variant')) {
        const blockId = target.getAttribute('data-block-id');
        const variant = target.getAttribute('data-simples-variant');
        const blocks = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
          b.id === blockId ? Object.assign({}, b, { variant }) : b
        );
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(blocks);
        return;
      }

      if (target.hasAttribute('data-simples-open-full')) {
        const blockId = target.getAttribute('data-simples-open-full');
        const meta = ns.modeCatalog.getBlock(blockId);
        if (meta && typeof ctx.setAppMode === 'function') {
          ctx.setAppMode('completo', {
            tab: meta.portalSource.tab,
            subTab: meta.portalSource.subTab,
          });
        }
        return;
      }

      if (target.hasAttribute('data-simples-hide')) {
        const blockId = target.getAttribute('data-simples-hide');
        const meta = ns.modeCatalog.getBlock(blockId);
        const prev = getBlocks(ctx.getState ? ctx.getState() : {});
        const next = prev.map((b) => (b.id === blockId ? Object.assign({}, b, { enabled: false }) : b));
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(next);
        if (typeof ctx.showToast === 'function') {
          ctx.showToast({
            title: 'Bloco ocultado do Meu Painel',
            body: meta ? meta.title : blockId,
            tone: 'ok',
            actionLabel: 'Desfazer',
            onAction: () => {
              if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(prev);
            },
          });
        }
        return;
      }

      if (target.hasAttribute('data-simples-sim-run')) {
        const prompt = (SIMPLES_STATE.simPrompt || '').trim();
        if (!prompt || SIMPLES_STATE.simBusy) return;
        const modeKind = target.getAttribute('data-simples-sim-run') === 'ai' ? 'ai' : 'free';
        const useAi = modeKind === 'ai';
        const st = (ctx.getState && ctx.getState()) || {};
        const simWrap = target.closest('.p-compact-sim');
        const modSel = simWrap ? simWrap.querySelector('[data-simples-refiner-model]') : null;
        const effSel = simWrap ? simWrap.querySelector('[data-simples-refiner-effort]') : null;
        const payload = {
          mode: 'single',
          pool: st.selectedPool || 'gemini',
          prompt_text: prompt,
          priority_profile: (st.settings && st.settings.lambdaProfile) || 'auto',
          use_llm_refiner: useAi,
        };
        if (useAi && modSel && modSel.value) payload.refiner_model = String(modSel.value).trim();
        if (useAi && effSel && effSel.style.display !== 'none' && effSel.value) {
          payload.refiner_effort = String(effSel.value).trim().toLowerCase();
        }
        SIMPLES_STATE.simBusy = true;
        SIMPLES_STATE.simUsedAi = useAi;
        SIMPLES_STATE.simError = '';
        if (typeof ctx.render === 'function') ctx.render();
        Promise.resolve(
          ctx.transport && typeof ctx.transport.simulatePrompt === 'function'
            ? ctx.transport.simulatePrompt(payload)
            : {}
        ).then((res) => {
          SIMPLES_STATE.simResult = res || {};
          if (useAi && ctx.state) ctx.state._aiHistoryDirty = true;
        }).catch((err) => {
          SIMPLES_STATE.simError = String((err && err.message) || err || 'Falha ao simular tarefa');
        }).finally(() => {
          SIMPLES_STATE.simBusy = false;
          if (typeof ctx.render === 'function') ctx.render();
        });
        return;
      }

      if (target.hasAttribute('data-config-sub')) {
        SIMPLES_STATE.configSubTab = target.getAttribute('data-config-sub') || 'customize';
        if (typeof ctx.render === 'function') ctx.render();
        else renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
        return;
      }

      if (target.hasAttribute('data-simples-preset')) {
        const presetId = target.getAttribute('data-simples-preset');
        const next = ns.modeCatalog.applyPreset(presetId);
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute('data-config-variant')) {
        const blockId = target.getAttribute('data-block-id');
        const variant = target.getAttribute('data-config-variant');
        const next = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
          b.id === blockId ? Object.assign({}, b, { variant }) : b
        );
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute('data-config-move')) {
        if ((SIMPLES_STATE.searchQuery || '').trim()) return;
        const blockId = target.getAttribute('data-block-id');
        const delta = Number(target.getAttribute('data-config-move') || 0);
        const list = getBlocks(ctx.getState ? ctx.getState() : {}).slice();
        const idx = list.findIndex((b) => b.id === blockId);
        const swapIdx = idx + delta;
        if (idx >= 0 && swapIdx >= 0 && swapIdx < list.length) {
          const tmp = list[idx];
          list[idx] = list[swapIdx];
          list[swapIdx] = tmp;
          if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(list);
        }
        return;
      }

      if (target.hasAttribute('data-config-guide')) {
        const blockId = target.getAttribute('data-config-guide');
        SIMPLES_STATE.expandedGuides[blockId] = !SIMPLES_STATE.expandedGuides[blockId];
        renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
        return;
      }

      if (target.hasAttribute('data-config-reset')) {
        const next = ns.modeCatalog.getDefaultBlocks();
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute('data-avancado-back')) {
        const prevMode = typeof ctx.getPreviousMode === 'function' ? ctx.getPreviousMode() : 'simples';
        if (typeof ctx.setAppMode === 'function') {
          ctx.setAppMode(prevMode === 'avancado' ? 'simples' : prevMode);
        }
      }
    });

    ctx.root.addEventListener('change', (ev) => {
      const target = ev.target;
      if (!target || !target.hasAttribute) return;
      if (target.hasAttribute('data-config-enable')) {
        const blockId = target.getAttribute('data-config-enable');
        const enabled = Boolean(target.checked);
        const next = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
          b.id === blockId ? Object.assign({}, b, { enabled }) : b
        );
        if (typeof ctx.saveSimplesBlocks === 'function') ctx.saveSimplesBlocks(next);
        return;
      }
      if (target.hasAttribute('data-simples-refiner-model') || target.hasAttribute('data-simples-refiner-effort')) {
        const wrap = target.closest && target.closest('.p-compact-sim');
        const modSel = wrap ? wrap.querySelector('[data-simples-refiner-model]') : null;
        const effSel = wrap ? wrap.querySelector('[data-simples-refiner-effort]') : null;
        const nextModel = String((modSel && modSel.value) || '').trim();
        if (!nextModel) return;
        const st = (ctx.getState && ctx.getState()) || {};
        const curPred = (st.settings && st.settings.predictor) || {};
        const curRef = curPred.llmRefiner || {};
        const helper = ns.refinerUi;
        const prov = helper ? helper.normalizeProviderId(curRef.provider) : String(curRef.provider || 'ollama');
        const cap = helper ? helper.detectEffortSupport(prov, nextModel, ctx.root._refinerModelInfoMap) : { supports: false, levels: [] };
        let nextEffort = effSel && effSel.style.display !== 'none'
          ? String(effSel.value || curRef.reasoningEffort || 'auto').trim().toLowerCase()
          : String(curRef.reasoningEffort || 'auto').trim().toLowerCase();
        if (!cap.supports || cap.levels.indexOf(nextEffort) < 0) nextEffort = 'auto';

        if (!st.settings) st.settings = {};
        st.settings.predictor = Object.assign({}, curPred, {
          llmRefiner: Object.assign({}, curRef, { model: nextModel, reasoningEffort: nextEffort }),
        });
        if (modSel && modSel.dataset) modSel.dataset.renderSig = '';
        if (effSel && effSel.dataset) effSel.dataset.renderSig = '';
        _syncCompactRefinerControls(ctx, wrap, st);
        if (ctx.transport && typeof ctx.transport.updateSettings === 'function') {
          ctx.transport.updateSettings({
            predictor: { llmRefiner: { model: nextModel, reasoningEffort: nextEffort } },
          }).catch(() => {});
        }
      }
    });

    ctx.root.addEventListener('input', (ev) => {
      const target = ev.target;
      if (!target || !target.hasAttribute) return;
      if (target.hasAttribute('data-config-search')) {
        SIMPLES_STATE.searchQuery = target.value || '';
        renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
      } else if (target.hasAttribute('data-simples-sim-input')) {
        SIMPLES_STATE.simPrompt = target.value || '';
      }
    });
  }

  ns.viewsSimples = {
    template,
    bind,
    render,
    renderConfigure,
    renderAvancadoPreview,
  };
})();
