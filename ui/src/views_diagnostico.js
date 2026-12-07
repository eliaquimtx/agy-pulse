/* View: Diagnóstico (Contexto, Saúde, Produtividade) — Zero emojis, Lucide SVG inline */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  const core = ns.core;

  function ico(name, size) {
    return (ns.icons && ns.icons.svg(name, { size: size || 16 })) || '';
  }

  function template() {
    return (
      '<div class="p-view" id="diagnostico-root">' +
      '  <div class="p-stack" id="diag-content">' +
      '    <p class="p-muted">Carregando diagnóstico inteligente…</p>' +
      '  </div>' +
      '</div>'
    );
  }

  function _subTabBar(activeSub) {
    const subs = [
      { id: 'contexto', label: 'Contexto & Desperdício', icon: 'layers' },
      { id: 'saude', label: 'Saúde dos Modelos', icon: 'activity' },
      { id: 'produtividade', label: 'Produtividade & Placar', icon: 'sparkles' },
    ];
    return (
      '<div class="p-subtabs" role="tablist" aria-label="Sub-abas de diagnóstico">' +
      subs
        .map(
          (s) =>
            '<button type="button" class="p-subtab' +
            (activeSub === s.id ? ' active' : '') +
            '" data-diag-sub="' +
            s.id +
            '">' +
            ico(s.icon, 14) +
            ' <span>' +
            core.esc(s.label) +
            '</span></button>'
        )
        .join('') +
      '</div>'
    );
  }

  function _renderContexto(diag) {
    const anatomy = diag.waste_anatomy || {};
    const slices = Array.isArray(anatomy.slices) ? anatomy.slices : [];
    const tips = Array.isArray(anatomy.recovery_tips) ? anatomy.recovery_tips : [];
    const turn0 = diag.context_tax || {};
    const action = diag.context_action || {};
    const rotObj = diag.context_rot || {};
    const rotModels = rotObj && typeof rotObj.models === 'object' && rotObj.models ? rotObj.models : {};
    const rotRows = Array.isArray(rotObj)
      ? rotObj
      : Object.keys(rotModels).map((mid) => ({
          model_id: mid,
          safe_limit_tokens: rotModels[mid].empirical_safe_ceiling_tokens || rotObj.default_safe_ceiling_tokens || 150000,
          samples: rotModels[mid].total_samples || 0,
        }));

    const slicesHtml = slices.length
      ? '<div class="p-kpi-grid" style="margin-bottom:10px">' +
        '<div class="p-kpi"><span class="p-kpi-lbl">Total (30d)</span><strong class="p-kpi-val">' +
        core.fmtUsd(anatomy.total_usd || 0) +
        '</strong></div>' +
        '<div class="p-kpi"><span class="p-kpi-lbl">Desperdício</span><strong class="p-kpi-val">' +
        core.fmtUsd(anatomy.waste_usd || 0) +
        '</strong></div>' +
        '</div>' +
        slices
          .map(
            (s) =>
              '<div class="p-diag-row">' +
              '<div class="p-row-between"><span>' +
              core.esc(s.label || s.key) +
              '</span><span class="p-mono">' +
              (s.usd != null ? core.fmtUsd(s.usd) : core.fmtK(s.tokens || 0)) +
              ' (' +
              Number(s.pct || 0).toFixed(0) +
              '%)</span></div>' +
              '<div class="p-bar-track"><div class="p-bar-fill" style="width:' +
              Math.min(100, Math.max(0, Number(s.pct || 0))) +
              '%"></div></div></div>'
          )
          .join('') +
        (tips.length
          ? '<ul class="p-list" style="margin-top:10px">' +
            tips.slice(0, 3).map((t) => '<li class="p-muted">' + core.esc(t) + '</li>').join('') +
            '</ul>'
          : '')
      : '<p class="p-muted">Sem dados suficientes de desperdício nesta janela.</p>';

    const turn0Html =
      '<div class="p-kpi-grid">' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Peso inicial (Turn-0)</span><strong class="p-kpi-val">' +
      core.fmtK(turn0.turn0_fixed_tokens || turn0.total_tokens || 0) +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">MCP &amp; Ferramentas</span><strong class="p-kpi-val">' +
      core.fmtK(turn0.mcp_tools_tokens || 0) +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Regras &amp; Sistema</span><strong class="p-kpi-val">' +
      core.fmtK((turn0.rules_tokens || 0) + (turn0.system_tokens || 0)) +
      '</strong></div>' +
      '</div>' +
      (action.reason
        ? '<p class="p-muted" style="margin-top:8px">' +
          core.esc(action.reason) +
          (action.handoff_snippet
            ? ' <button type="button" class="p-btn p-btn-xs" data-copy-diag-handoff="1">' +
              ico('copy', 12) +
              ' Copiar Handoff</button>'
            : '') +
          '</p>'
        : '');

    const rotHtml = rotRows.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr><th>Modelo</th><th>Limite seguro</th><th>Amostras</th></tr></thead><tbody>' +
        rotRows
          .sort((a, b) => (b.samples || 0) - (a.samples || 0))
          .slice(0, 8)
          .map(
            (r) =>
              '<tr><td>' +
              core.esc(core.modelLabel ? core.modelLabel(r.model_id) : r.model_id) +
              '</td><td class="p-mono">' +
              core.fmtK(r.safe_limit_tokens || 0) +
              '</td><td class="p-mono">' +
              Number(r.samples || 0) +
              '</td></tr>'
          )
          .join('') +
        '</tbody></table></div>'
      : '<p class="p-muted">Ainda sem curva empírica de limite por modelo.</p>';

    return (
      '<div class="p-grid-2">' +
      '<section class="p-card"><h3 class="p-card-title">' +
      ico('flame', 16) +
      ' Para onde foi sua cota</h3>' +
      slicesHtml +
      '</section>' +
      '<section class="p-card"><h3 class="p-card-title">' +
      ico('layers', 16) +
      ' Peso inicial do chat (Turn-0)</h3>' +
      turn0Html +
      '<h4 class="p-sub-heading">Curva de limite por modelo</h4>' +
      rotHtml +
      '</section>' +
      '</div>'
    );
  }

  function _renderSaude(diag) {
    const drift = diag.drift || {};
    const latDrifts = Array.isArray(drift.latency_drifts) ? drift.latency_drifts : [];
    const qualDrifts = Array.isArray(drift.quality_drifts) ? drift.quality_drifts : [];
    const quotaDrifts = Array.isArray(drift.quota_drifts) ? drift.quota_drifts : [];
    const autopsies = Array.isArray(diag.session_autopsies) ? diag.session_autopsies : [];
    const files = Array.isArray(diag.repo_friction) ? diag.repo_friction : [];
    const hygiene = diag.tool_hygiene || {};

    const driftRows = []
      .concat(
        qualDrifts.map((q) => ({
          name: core.modelLabel ? core.modelLabel(q.model_id) : q.model_id,
          metric: 'Qualidade (CUSUM ' + Number(q.cusum_stat || 0).toFixed(2) + ')',
          detail: Number(q.recent_error_rate_pct || 0).toFixed(0) + '% erros',
          warn: q.status === 'drift_detected',
        }))
      )
      .concat(
        latDrifts.map((l) => ({
          name: core.modelLabel ? core.modelLabel(l.model_id) : l.model_id,
          metric: 'Latência P90 (' + Number(l.ratio || 1).toFixed(1) + 'x)',
          detail: Number(l.p90_recent_ms || 0).toFixed(0) + ' ms',
          warn: l.status === 'drift_detected',
        }))
      )
      .concat(
        quotaDrifts.map((q) => ({
          name: 'Cota ' + (q.pool || '') + ' (' + (q.window_type || '') + ')',
          metric: 'Page-Hinkley ' + Number(q.page_hinkley_stat || 0).toFixed(1),
          detail: 'Viés ' + Number(q.recent_bias_pct || 0).toFixed(1) + '%',
          warn: q.status === 'drift_detected',
        }))
      );

    const healthHtml = driftRows.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr><th>Alvo</th><th>Sinal</th><th>Valor</th><th>Status</th></tr></thead><tbody>' +
        driftRows
          .map(
            (r) =>
              '<tr><td>' +
              core.esc(r.name) +
              '</td><td>' +
              core.esc(r.metric) +
              '</td><td class="p-mono">' +
              core.esc(r.detail) +
              '</td><td><span class="p-pill ' +
              (r.warn ? 'p-pill-warn' : 'p-pill-ok') +
              '">' +
              (r.warn ? 'Atenção' : 'Estável') +
              '</span></td></tr>'
          )
          .join('') +
        '</tbody></table></div>' +
        (drift.calibration_reason ? '<p class="p-muted" style="margin-top:8px">' + core.esc(drift.calibration_reason) + '</p>' : '')
      : '<p class="p-muted">Todos os modelos e janelas de cota operando estáveis.</p>';

    const autopsyHtml = autopsies.length
      ? '<ul class="p-list">' +
        autopsies
          .slice(0, 5)
          .map(
            (a) =>
              '<li class="p-row-between"><span class="p-mono">' +
              core.esc(String(a.conversation_id || '').slice(0, 8)) +
              ' · ' +
              Number(a.task_count || 0) +
              ' tarefas · pico ' +
              core.fmtK(a.peak_context_tokens || 0) +
              '</span><span class="p-mono">' +
              core.fmtUsd(a.total_usd || 0) +
              '</span></li>'
          )
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhuma autópsia registrada nesta janela.</p>';

    const filesHtml = files.length
      ? '<ul class="p-list">' +
        files
          .slice(0, 6)
          .map(
            (f) =>
              '<li class="p-row-between"><span class="p-mono">' +
              core.esc(f.path || f.file_path || '') +
              '</span><span class="p-pill p-pill-warn">' +
              Number(f.failures || f.edit_loops || f.friction_count || 0) +
              'x</span></li>'
          )
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhum arquivo problemático detectado (' +
        Number(hygiene.total_tool_calls || 0) +
        ' chamadas de ferramenta, ' +
        Number(hygiene.overall_error_rate_pct || 0).toFixed(1) +
        '% erros).</p>';

    return (
      '<div class="p-grid-2">' +
      '<section class="p-card"><h3 class="p-card-title">' +
      ico('stethoscope', 16) +
      ' Radar de saúde dos modelos</h3>' +
      healthHtml +
      '<h4 class="p-sub-heading">Autópsias pós-sessão</h4>' +
      autopsyHtml +
      '</section>' +
      '<section class="p-card"><h3 class="p-card-title">' +
      ico('file-warning', 16) +
      ' Arquivos que mais travam a IA</h3>' +
      filesHtml +
      '</section>' +
      '</div>'
    );
  }

  function _renderProdutividade(diag) {
    const dc = diag.delivery_and_circadian || {};
    const space = dc.space || {};
    const fatigue = dc.current_session_fatigue || {};
    const hours = Array.isArray(dc.circadian_24h) ? dc.circadian_24h.filter((h) => Number(h.tasks || 0) > 0) : [];
    const loops = Array.isArray(diag.repetitive_workflows) ? diag.repetitive_workflows : [];
    const ope = diag.counterfactual_scoreboard || {};

    const fatigueLabels = { low: 'Baixa', medium: 'Moderada', high: 'Alta' };
    const fatigueLabel = fatigueLabels[String(fatigue.level || 'low').toLowerCase()] || String(fatigue.level || 'Baixa');

    const kpis =
      '<div class="p-kpi-grid">' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Taxa de commit</span><strong class="p-kpi-val">' +
      Number(space.commit_rate_pct || 0).toFixed(0) +
      '%</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Fadiga atual</span><strong class="p-kpi-val">' +
      core.esc(fatigueLabel) +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Economia Pulse (OPE)</span><strong class="p-kpi-val">' +
      (ope.samples > 0 ? core.fmtUsd(ope.est_savings_usd || 0) : 'Coletando') +
      '</strong></div>' +
      '</div>';

    const hoursHtml = hours.length
      ? '<div class="p-hours-strip">' +
        hours
          .slice(0, 12)
          .map((h) => {
            const okPct = Math.max(0, 100 - Number(h.error_rate_pct || 0));
            return (
              '<div class="p-hour-chip"><span>' +
              String(h.hour_local != null ? h.hour_local : h.hour || 0).padStart(2, '0') +
              'h</span><strong>' +
              okPct.toFixed(0) +
              '%</strong></div>'
            );
          })
          .join('') +
        '</div>'
      : '<p class="p-muted">Coletando mapa de horários.</p>';

    const loopsHtml = loops.length
      ? '<ul class="p-list">' +
        loops
          .slice(0, 5)
          .map((l) => '<li>' + core.esc(l.pattern || l.signature || l.archetype || '') + ' (' + Number(l.count || 0) + 'x)</li>')
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhuma tarefa repetitiva recorrente.</p>';

    return (
      '<section class="p-card">' +
      '<h3 class="p-card-title">' +
      ico('sparkles', 16) +
      ' Placar real do Agy Pulse &amp; Seus melhores horários</h3>' +
      kpis +
      '<h4 class="p-sub-heading">Seus melhores horários</h4>' +
      hoursHtml +
      '<h4 class="p-sub-heading">Caçador de tarefas repetitivas</h4>' +
      loopsHtml +
      '</section>'
    );
  }

  function render(ctx, globalState) {
    const root = ctx && ctx.root;
    if (!root) return;
    const host = root.querySelector('#diag-content');
    if (!host) return;
    const state = ctx.state || globalState || {};
    const sub = state.diagSubTab || 'contexto';
    const diag = state.diagnostics || {};
    const hasData = diag && Object.keys(diag).length > 0;

    let body = '';
    if (!hasData && state._diagLoading) {
      body = '<p class="p-muted">Carregando diagnóstico…</p>';
    } else if (sub === 'saude') {
      body = _renderSaude(diag);
    } else if (sub === 'produtividade') {
      body = _renderProdutividade(diag);
    } else {
      body = _renderContexto(diag);
    }

    host.innerHTML =
      '<div class="p-row-between">' +
      '<div><h2 class="p-section-title">' +
      ico('stethoscope', 18) +
      ' Diagnóstico Inteligente</h2><p class="p-section-sub">Análise de desperdício, saúde dos modelos e produtividade real.</p></div>' +
      '<button type="button" class="p-btn p-btn-xs" data-diag-refresh="1">' +
      ico('refresh-cw', 13) +
      ' Atualizar</button>' +
      '</div>' +
      _subTabBar(sub) +
      body;
  }

  function loadData(ctx) {
    if (!ctx || !ctx.transport || !ctx.transport.getDiagnostics) {
      render(ctx, ctx && ctx.state);
      return Promise.resolve();
    }
    if (ctx.state) ctx.state._diagLoading = true;
    const cid = (ctx.state && ctx.state.selectedChatId) || '';
    return ctx.transport
      .getDiagnostics({ days: 30, conversation_id: cid })
      .then((res) => {
        if (ctx.state) {
          ctx.state.diagnostics = res || {};
          ctx.state._diagLoading = false;
        }
        render(ctx, ctx.state);
      })
      .catch(() => {
        if (ctx.state) ctx.state._diagLoading = false;
        render(ctx, ctx.state);
      });
  }

  function bind(ctx) {
    const root = ctx && ctx.root;
    if (!root) return;
    const container = root.querySelector('#diagnostico-root');
    if (!container) return;
    container.addEventListener('click', (e) => {
      const subBtn = e.target.closest('[data-diag-sub]');
      if (subBtn) {
        if (ctx.state) ctx.state.diagSubTab = subBtn.getAttribute('data-diag-sub') || 'contexto';
        render(ctx, ctx.state);
        return;
      }
      const refBtn = e.target.closest('[data-diag-refresh]');
      if (refBtn) {
        loadData(ctx);
        return;
      }
      const copyBtn = e.target.closest('[data-copy-diag-handoff]');
      if (copyBtn) {
        const snippet =
          (ctx.state && ctx.state.diagnostics && ctx.state.diagnostics.context_action && ctx.state.diagnostics.context_action.handoff_snippet) ||
          '/compact';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(snippet).catch(() => {});
        }
        if (ctx.showToast) ctx.showToast('Handoff copiado para a área de transferência', 'ok');
      }
    });
  }

  ns.viewsDiagnostico = { template, bind, render, loadData };
})();
