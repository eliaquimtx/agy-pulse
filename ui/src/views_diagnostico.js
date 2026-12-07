/* View: Diagnóstico (Contexto, Saúde, Produtividade) — Zero emojis, Lucide SVG inline */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  const core = ns.core;

  function ico(name, size) {
    return (ns.icons && ns.icons.svg(name, { size: size || 16 })) || '';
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
    const turn0 = diag.turn0_xray || {};
    const rot = diag.context_rot || [];

    const slicesHtml = slices.length
      ? slices
          .map(
            (s) =>
              '<div class="p-diag-row">' +
              '<div class="p-row-between"><span>' +
              core.esc(s.label || s.key) +
              '</span><span class="p-mono">' +
              core.fmtK(s.tokens || 0) +
              ' (' +
              Number(s.pct || 0).toFixed(0) +
              '%)</span></div>' +
              '<div class="p-bar-track"><div class="p-bar-fill" style="width:' +
              Math.min(100, Math.max(0, Number(s.pct || 0))) +
              '%"></div></div></div>'
          )
          .join('')
      : '<p class="p-muted">Sem dados suficientes de desperdício nesta janela.</p>';

    const turn0Html =
      '<div class="p-kpi-grid">' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Peso inicial do chat</span><strong class="p-kpi-val">' +
      core.fmtK(turn0.total_tokens || 0) +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">MCP &amp; Ferramentas</span><strong class="p-kpi-val">' +
      core.fmtK(turn0.mcp_tokens || 0) +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Regras &amp; Skills</span><strong class="p-kpi-val">' +
      core.fmtK((turn0.rules_tokens || 0) + (turn0.skills_tokens || 0)) +
      '</strong></div>' +
      '</div>';

    const rotHtml = rot.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr><th>Modelo</th><th>Limite seguro</th><th>Amostras</th></tr></thead><tbody>' +
        rot
          .map(
            (r) =>
              '<tr><td>' +
              core.esc(r.model_id) +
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
    const health = Array.isArray(diag.model_health) ? diag.model_health : [];
    const autopsy = diag.post_session_autopsy || {};
    const files = Array.isArray(diag.problematic_files) ? diag.problematic_files : [];

    const healthHtml = health.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr><th>Modelo</th><th>Qualidade (CUSUM)</th><th>Latência P90</th><th>Status</th></tr></thead><tbody>' +
        health
          .map(
            (m) =>
              '<tr><td>' +
              core.esc(m.model_id) +
              '</td><td class="p-mono">' +
              Number(m.cusum_score || 0).toFixed(2) +
              '</td><td class="p-mono">' +
              Number(m.latency_p90_ms || 0).toFixed(0) +
              ' ms</td><td><span class="p-pill ' +
              (m.drift_detected ? 'p-pill-warn' : 'p-pill-ok') +
              '">' +
              (m.drift_detected ? 'Atenção' : 'Estável') +
              '</span></td></tr>'
          )
          .join('') +
        '</tbody></table></div>'
      : '<p class="p-muted">Sem histórico suficiente para radar de saúde.</p>';

    const filesHtml = files.length
      ? '<ul class="p-list">' +
        files
          .slice(0, 6)
          .map(
            (f) =>
              '<li class="p-row-between"><span class="p-mono">' +
              core.esc(f.path || f.file_path || '') +
              '</span><span class="p-pill p-pill-warn">' +
              Number(f.failures || f.edit_loops || 0) +
              'x</span></li>'
          )
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhum arquivo problemático detectado.</p>';

    const autopsyHtml = autopsy.summary
      ? '<p>' + core.esc(autopsy.summary) + '</p>'
      : '<p class="p-muted">Nenhuma autópsia pendente para a sessão atual.</p>';

    return (
      '<div class="p-grid-2">' +
      '<section class="p-card"><h3 class="p-card-title">' +
      ico('stethoscope', 16) +
      ' Radar de saúde dos modelos</h3>' +
      healthHtml +
      '<h4 class="p-sub-heading">Autópsia pós-sessão</h4>' +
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
    const space = diag.space_metrics || {};
    const hours = Array.isArray(diag.best_hours) ? diag.best_hours : [];
    const loops = Array.isArray(diag.repetitive_tasks) ? diag.repetitive_tasks : [];
    const ope = diag.pulse_scorecard || {};

    const kpis =
      '<div class="p-kpi-grid">' +
      '<div class="p-kpi"><span class="p-kpi-lbl">1ª tentativa</span><strong class="p-kpi-val">' +
      Number(space.first_pass_pct || 0).toFixed(0) +
      '%</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Fadiga atual</span><strong class="p-kpi-val">' +
      core.esc(space.fatigue_level || 'Baixa') +
      '</strong></div>' +
      '<div class="p-kpi"><span class="p-kpi-lbl">Economia Pulse (OPE)</span><strong class="p-kpi-val">' +
      Number(ope.estimated_savings_pct || 0).toFixed(0) +
      '%</strong></div>' +
      '</div>';

    const hoursHtml = hours.length
      ? '<div class="p-hours-strip">' +
        hours
          .slice(0, 12)
          .map(
            (h) =>
              '<div class="p-hour-chip"><span>' +
              String(h.hour).padStart(2, '0') +
              'h</span><strong>' +
              Number(h.success_pct || 0).toFixed(0) +
              '%</strong></div>'
          )
          .join('') +
        '</div>'
      : '<p class="p-muted">Coletando mapa de horários.</p>';

    const loopsHtml = loops.length
      ? '<ul class="p-list">' +
        loops
          .slice(0, 5)
          .map((l) => '<li>' + core.esc(l.pattern || l.archetype || '') + ' (' + Number(l.count || 0) + 'x)</li>')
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

  function render(ctx) {
    const state = ctx.state || {};
    const sub = state.diagSubTab || 'contexto';
    const diag = state.diagnostics || {};
    let body = '';
    if (sub === 'saude') body = _renderSaude(diag);
    else if (sub === 'produtividade') body = _renderProdutividade(diag);
    else body = _renderContexto(diag);

    return (
      '<div class="p-stack">' +
      '<div class="p-row-between">' +
      '<div><h2 class="p-section-title">' +
      ico('stethoscope', 18) +
      ' Diagnóstico Inteligente</h2><p class="p-section-sub">Análise de desperdício, saúde dos modelos e produtividade real.</p></div>' +
      '</div>' +
      _subTabBar(sub) +
      body +
      '</div>'
    );
  }

  function bind(ctx, root) {
    root.querySelectorAll('[data-diag-sub]').forEach((btn) => {
      btn.addEventListener('click', () => {
        ctx.state.diagSubTab = btn.getAttribute('data-diag-sub') || 'contexto';
        if (ctx.render) ctx.render();
      });
    });
  }

  ns.viewsDiagnostico = { render, bind };
})();
