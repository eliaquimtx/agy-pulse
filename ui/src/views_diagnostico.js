/* View: Diagnóstico (Contexto, Saúde, Produtividade) — Linguagem clara, acionável, Lucide SVG inline */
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
      '    <section class="p-panel p-stack-sm">' +
      '      <p class="p-muted">Carregando diagnóstico inteligente…</p>' +
      '    </section>' +
      '  </div>' +
      '</div>'
    );
  }

  function _subTabBar(activeSub, counts) {
    const c = counts || {};
    const subs = [
      { id: 'contexto', label: 'Contexto & Desperdício', icon: 'layers', badge: c.wastePct ? Math.round(c.wastePct) + '%' : '' },
      { id: 'saude', label: 'Saúde dos Modelos', icon: 'activity', badge: c.alerts ? String(c.alerts) : '' },
      { id: 'produtividade', label: 'Produtividade & Placar', icon: 'sparkles', badge: '' },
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
            '</span>' +
            (s.badge ? ' <span class="p-pill p-pill-neutral" style="font-size:10px;padding:1px 6px">' + core.esc(s.badge) + '</span>' : '') +
            '</button>'
        )
        .join('') +
      '</div>'
    );
  }

  function _actionMeta(action) {
    const a = String(action || 'continue').toLowerCase();
    if (a === 'new_chat') {
      return { label: 'Abrir novo chat', tone: 'danger', desc: 'Contexto já passou do limite eficiente ou acumula várias compactações. Um chat novo custa menos e erra menos.' };
    }
    if (a === 'compact') {
      return { label: 'Rodar /compact agora', tone: 'warn', desc: 'O chat cruzou a faixa ideal de 150k tokens. Compactar agora reduz o custo dos próximos turnos e preserva qualidade.' };
    }
    return { label: 'Pode continuar neste chat', tone: 'ok', desc: 'O tamanho do contexto está dentro da faixa saudável para continuar sem perda de qualidade.' };
  }

  function _renderExecutiveHero(diag) {
    const anatomy = diag.waste_anatomy || {};
    const totalUsd = Number(anatomy.total_usd || 0);
    const wasteUsd = Number(anatomy.waste_usd || 0);
    const totalQuota = Number(anatomy.total_quota_pct_5h || 0);
    const wasteQuota = Number(anatomy.waste_quota_pct_5h || 0);
    const wastePct = totalUsd > 0 ? (wasteUsd / totalUsd) * 100 : 0;

    const drift = diag.drift || {};
    const alertCount =
      (Array.isArray(drift.quality_drifts) ? drift.quality_drifts.length : 0) +
      (Array.isArray(drift.latency_drifts) ? drift.latency_drifts.length : 0) +
      (Array.isArray(drift.quota_drifts) ? drift.quota_drifts.length : 0);

    const act = diag.context_action || {};
    const actInfo = _actionMeta(act.action);
    const curTok = Number(act.total_tokens || 0);

    const headline =
      alertCount > 0 || act.action === 'compact' || act.action === 'new_chat'
        ? 'Pontos de atenção encontrados para economizar cota hoje'
        : 'Uso saudável — nenhum desvio crítico detectado nos últimos ' + Number(diag.days || 30) + ' dias';

    const planTag = diag.quota_plan_label || anatomy.plan_label || 'Pro';
    return (
      '<section class="p-panel p-diag-hero">' +
      '  <div class="p-row-between" style="flex-wrap:wrap;gap:8px">' +
      '    <div>' +
      '      <div class="p-row" style="gap:6px">' +
      ico('stethoscope', 16) +
      '        <strong style="font-size:13.5px">' + core.esc(headline) + '</strong>' +
      '      </div>' +
      '      <p class="p-diag-explain" style="margin-top:4px">Análise dos últimos ' +
      Number(diag.days || 30) +
      ' dias calculada pela taxa calibrada real de cada conta e plano (<strong>' + core.esc(planTag) + '</strong>).</p>' +
      '    </div>' +
      '    <button type="button" class="p-btn p-btn-xs" data-diag-refresh="1">' +
      ico('refresh-cw', 13) +
      ' Atualizar análise</button>' +
      '  </div>' +
      '  <div class="p-kpi-grid" style="margin-top:10px">' +
      '    <div class="p-kpi" data-tip="diag_waste" tabindex="0">' +
      '      <span class="p-kpi-lbl p-tip-lbl">Desperdício de cota (30d)<span class="p-tip-i" aria-hidden="true">i</span></span>' +
      '      <strong class="p-kpi-val" style="color:' + (wastePct >= 30 ? 'var(--warn)' : 'var(--ink)') + '">' +
      (wasteQuota > 0 ? core.fmtQuota(wasteQuota) : core.fmtUsd(wasteUsd)) +
      ' <span class="p-subtle" style="font-size:11px;font-weight:500">(' + wastePct.toFixed(0) + '% do uso)</span></strong>' +
      '      <span class="p-diag-kpi-hint">De ' +
      (totalQuota > 0 ? core.fmtQuota(totalQuota) : core.fmtUsd(totalUsd)) +
      ' · ' + core.fmtUsd(wasteUsd) + ' / ' + core.fmtUsd(totalUsd) + ' equiv.</span>' +
      '    </div>' +
      '    <div class="p-kpi" data-tip="diag_model_health" tabindex="0">' +
      '      <span class="p-kpi-lbl p-tip-lbl">Saúde dos modelos<span class="p-tip-i" aria-hidden="true">i</span></span>' +
      '      <strong class="p-kpi-val" style="color:' + (alertCount > 0 ? 'var(--warn)' : 'var(--ok)') + '">' +
      (alertCount > 0 ? alertCount + (alertCount === 1 ? ' alerta' : ' alertas') : 'Estável') +
      '</strong>' +
      '      <span class="p-diag-kpi-hint">' +
      (alertCount > 0 ? 'Ver detalhes em Saúde dos Modelos' : 'Latência, erros e calibração normais') +
      '</span>' +
      '    </div>' +
      '    <div class="p-kpi" data-tip="diag_current_chat" tabindex="0">' +
      '      <span class="p-kpi-lbl p-tip-lbl">Chat atual<span class="p-tip-i" aria-hidden="true">i</span></span>' +
      '      <strong class="p-kpi-val"><span class="p-pill p-pill-' + actInfo.tone + '">' + core.esc(actInfo.label) + '</span></strong>' +
      '      <span class="p-diag-kpi-hint">' +
      (curTok > 0 ? core.fmtK(curTok) + ' tokens ativos (meta ' + core.fmtK(act.safe_ceiling_tokens || 150000) + ')' : 'Selecione um chat ativo em Hoje') +
      '</span>' +
      '    </div>' +
      '  </div>' +
      '</section>'
    );
  }

  function _renderContexto(diag) {
    const anatomy = diag.waste_anatomy || {};
    const slices = Array.isArray(anatomy.slices) ? anatomy.slices : [];
    const tips = Array.isArray(anatomy.recovery_tips) ? anatomy.recovery_tips : [];
    const turn0 = diag.context_tax || {};
    const action = diag.context_action || {};
    const actInfo = _actionMeta(action.action);
    const rotObj = diag.context_rot || {};
    const rotModels = rotObj && typeof rotObj.models === 'object' && rotObj.models ? rotObj.models : {};
    const rotRows = Object.keys(rotModels).map((mid) => {
      const m = rotModels[mid] || {};
      const buckets = Array.isArray(m.buckets) ? m.buckets : [];
      const bHigh = buckets.filter((b) => b.bucket === '150k-200k' || b.bucket === '200k+');
      const bLow = buckets.filter((b) => b.bucket === '0-50k' || b.bucket === '50k-100k' || b.bucket === '100k-150k');
      const sumErr = (arr) => {
        const totSamples = arr.reduce((a, x) => a + Number(x.samples || 0), 0);
        if (!totSamples) return null;
        const totTools = arr.reduce((a, x) => a + Number(x.tool_calls || 0), 0);
        if (totTools > 0) {
          const totErrs = arr.reduce((a, x) => a + Number(x.tool_errors || 0), 0);
          return (totErrs / totTools) * 100.0;
        }
        const w = arr.reduce((a, x) => a + Number(x.samples || 0) * Number(x.error_rate_pct || 0), 0);
        return w / totSamples;
      };
      return {
        model_id: mid,
        safe_limit_tokens: m.empirical_safe_ceiling_tokens || rotObj.default_safe_ceiling_tokens || 150000,
        samples: Number(m.total_samples || 0),
        low_err: sumErr(bLow),
        high_err: sumErr(bHigh),
      };
    });

    const advisorCard =
      '<section class="p-panel p-stack-sm" data-module-id="diag_chat_consultant">' +
      '  <div class="p-row-between" style="flex-wrap:wrap;gap:8px">' +
      '    <h3 class="p-card-title">' + ico('compass', 16) + ' Consultor do chat atual</h3>' +
      '    <span class="p-pill p-pill-' + actInfo.tone + '">' + core.esc(actInfo.label) + '</span>' +
      '  </div>' +
      '  <p class="p-diag-explain">' + core.esc(action.reason || actInfo.desc) + '</p>' +
      (action.total_tokens > 0
        ? '<div class="p-row" style="gap:10px;flex-wrap:wrap;font-size:12px">' +
          '<span class="p-pill p-pill-neutral">Contexto atual: ' + core.fmtK(action.total_tokens) + '</span>' +
          '<span class="p-pill p-pill-neutral">Faixa ideal: até ' + core.fmtK(action.safe_ceiling_tokens || 150000) + '</span>' +
          (action.tool_outputs_share_pct > 0
            ? '<span class="p-pill p-pill-neutral">Saídas de ferramentas: ' + Number(action.tool_outputs_share_pct).toFixed(0) + '%</span>'
            : '') +
          (action.handoff_snippet
            ? '<button type="button" class="p-btn p-btn-primary p-btn-xs" data-copy-diag-handoff="1">' +
              ico('copy', 12) +
              ' Copiar resumo para /compact ou Novo Chat</button>'
            : '') +
          '</div>'
        : '') +
      '</section>';

    const slicesHtml = slices.length
      ? slices
          .map((s) => {
            const isProd = s.key === 'productive';
            const fillCls = isProd ? 'p-fill-ok' : Number(s.pct || 0) >= 15 ? 'p-fill-danger' : 'p-fill-warn';
            const qVal = Number(s.quota_pct_5h || 0);
            return (
              '<div class="p-diag-row">' +
              '  <div class="p-row-between" style="font-size:12.5px;gap:8px"><span>' +
              core.esc(s.label || s.key) +
              '</span><span class="p-mono"><strong>' +
              (qVal > 0 ? core.fmtQuota(qVal) : '0% cota') +
              '</strong> (' +
              Number(s.pct || 0).toFixed(0) +
              '%) <span class="p-subtle">· ' +
              core.fmtUsd(s.usd || 0) +
              '</span></span></div>' +
              '  <div class="p-bar-track"><div class="p-bar-fill ' + fillCls + '" style="width:' +
              Math.min(100, Math.max(2, Number(s.pct || 0))) +
              '%"></div></div>' +
              '</div>'
            );
          })
          .join('') +
        (tips.length
          ? '<div class="p-diag-tip-box"><div style="font-size:12px;font-weight:600;margin-bottom:4px">Como recuperar cota na prática:</div><ul class="p-list">' +
            tips.map((t) => '<li>' + core.esc(t) + '</li>').join('') +
            '</ul></div>'
          : '')
      : '<p class="p-muted">Sem tarefas suficientes nesta janela para decompor o uso.</p>';

    const hasTax = Boolean(turn0.has_context_report && Number(turn0.turn0_fixed_tokens || 0) > 0);
    const turn0Html = hasTax
      ? '<div class="p-kpi-grid">' +
        '  <div class="p-kpi" data-tip="diag_turn0_fixed" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Custo fixo inicial<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' + core.fmtK(turn0.turn0_fixed_tokens || 0) + '</strong><span class="p-diag-kpi-hint">' + Number(turn0.fixed_share_pct || 0).toFixed(0) + '% do contexto atual</span></div>' +
        '  <div class="p-kpi" data-tip="diag_turn0_mcp" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Ferramentas &amp; MCP<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' + core.fmtK(turn0.mcp_tools_tokens || 0) + '</strong><span class="p-diag-kpi-hint">Schemas carregados no turno 0</span></div>' +
        '  <div class="p-kpi" data-tip="diag_turn0_rules" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Regras, Skills &amp; Sistema<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' + core.fmtK((turn0.rules_tokens || 0) + (turn0.system_tokens || 0)) + '</strong><span class="p-diag-kpi-hint">Instruções globais + skills</span></div>' +
        '</div>' +
        (Number(turn0.est_period_tax_usd || 0) > 0
          ? '<p class="p-diag-explain" style="margin-top:8px">Impacto estimado desse peso fixo nos últimos 30 dias (' +
            Number(turn0.tasks_in_period || 0) +
            ' tarefas): <strong>' +
            (Number(turn0.est_period_tax_quota_pct_5h || 0) > 0
              ? core.fmtQuota(turn0.est_period_tax_quota_pct_5h)
              : core.fmtUsd(turn0.est_period_tax_usd)) +
            '</strong> <span class="p-subtle">(' + core.fmtUsd(turn0.est_period_tax_usd) + ' equiv.)</span>.</p>'
          : '')
      : '<p class="p-muted">Abra ou selecione um chat ativo do Antigravity para medir o peso exato de Regras, Skills e MCP carregados antes da 1ª mensagem.</p>';

    const rotHtml = rotRows.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr>' + core.thTip('Modelo', 'th_model') + core.thTip('Limite seguro', 'th_rot_limit') + core.thTip('Erros/100 tools ≤150k', 'th_rot_err_low') + core.thTip('Erros/100 tools &gt;150k', 'th_rot_err_high') + core.thTip('Amostras', 'th_rot_samples') + '</tr></thead><tbody>' +
        rotRows
          .sort((a, b) => b.samples - a.samples)
          .slice(0, 6)
          .map(
            (r) =>
              '<tr><td><strong>' +
              core.esc(core.modelLabel ? core.modelLabel(r.model_id) : r.model_id) +
              '</strong></td><td class="p-mono">' +
              core.fmtK(r.safe_limit_tokens) +
              '</td><td class="p-mono">' +
              (r.low_err != null ? r.low_err.toFixed(1) + '%' : '—') +
              '</td><td class="p-mono" style="color:' +
              (r.high_err != null && r.high_err >= 5 ? 'var(--warn)' : 'inherit') +
              '">' +
              (r.high_err != null ? r.high_err.toFixed(1) + '%' : '—') +
              '</td><td class="p-mono">' +
              r.samples +
              '</td></tr>'
          )
          .join('') +
        '</tbody></table></div>'
      : '<p class="p-muted">Ainda acumulando amostras para medir o limite seguro por modelo.</p>';

    return (
      advisorCard +
      '<div class="p-grid-2" data-module-id="diag_quota_breakdown">' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('flame', 16) + ' Para onde foi sua cota (30 dias · ' + core.esc(diag.quota_plan_label || anatomy.plan_label || 'Pro') + ')</h3>' +
      '    <p class="p-diag-explain">Separa o trabalho produtivo do gasto extra com contexto muito longo, cache frio ou tentativas repetidas.</p>' +
      slicesHtml +
      '  </section>' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('layers', 16) + ' Quanto pesa abrir um chat (Turn-0)</h3>' +
      '    <p class="p-diag-explain">Tudo o que o Antigravity carrega automaticamente (regras, skills e ferramentas MCP) antes da sua primeira mensagem e reenvia em cada turno.</p>' +
      turn0Html +
      '    <h4 class="p-sub-heading" style="margin-top:12px">Limite seguro por modelo (seu histórico real)</h4>' +
      '    <p class="p-diag-explain">Taxa de erros a cada 100 chamadas de ferramenta (normalizada pelo tamanho da tarefa) com chat leve (≤150k) vs pesado (&gt;150k).</p>' +
      rotHtml +
      '  </section>' +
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
    const topTools = Array.isArray(hygiene.tools) ? hygiene.tools.slice(0, 6) : [];

    const alerts = [];
    qualDrifts.forEach((q) => {
      alerts.push({
        title: (core.modelLabel ? core.modelLabel(q.model_id) : q.model_id) + ' com mais erros que o normal',
        detail: 'Taxa recente de erro em ' + Number(q.recent_error_rate_pct || 0).toFixed(0) + '% (desvio estatístico detectado). Considere alternar de modelo se os retries persistirem.',
        badge: 'Qualidade',
        tone: 'danger',
      });
    });
    latDrifts.forEach((l) => {
      const recS = (Number(l.p90_recent_ms || 0) / 1000).toFixed(1);
      const baseS = (Number(l.p90_baseline_ms || 0) / 1000).toFixed(1);
      alerts.push({
        title: (core.modelLabel ? core.modelLabel(l.model_id) : l.model_id) + ' mais lento que o habitual',
        detail: 'Tempo de resposta recente ' + Number(l.ratio || 1).toFixed(1) + 'x maior (' + recS + 's vs ' + baseS + 's de referência nas últimas ' + Number(l.recent_steps || 0) + ' etapas).',
        badge: 'Latência',
        tone: 'warn',
      });
    });
    quotaDrifts.forEach((q) => {
      const poolLbl = q.pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
      alerts.push({
        title: 'Estimativa de cota ' + poolLbl + ' (' + (q.window_type || '5h') + ') precisa de conferência',
        detail: 'Desvio médio recente de ' + Number(q.recent_bias_pct || 0).toFixed(1) + '% em relação às últimas ' + Number(q.sample_count || 0) + ' calibrações. Registre o % atual na aba Contas.',
        badge: 'Calibrar',
        tone: 'warn',
      });
    });

    const healthHtml = alerts.length
      ? '<div class="p-stack-sm">' +
        alerts
          .map(
            (a) =>
              '<div class="p-diag-item">' +
              '  <div class="p-row-between"><strong>' + core.esc(a.title) + '</strong><span class="p-pill p-pill-' + a.tone + '">' + core.esc(a.badge) + '</span></div>' +
              '  <p class="p-diag-explain" style="margin-top:4px">' + core.esc(a.detail) + '</p>' +
              '</div>'
          )
          .join('') +
        '</div>'
      : '<div class="p-diag-tip-box" style="border-color:var(--ok)">' +
        ico('check-circle', 14) +
        ' <strong>Tudo estável:</strong> nenhum modelo apresentou queda de qualidade, lentidão anormal ou erro sistemático de calibração.</div>';

    const tagLabels = {
      context_over_200k: 'Contexto > 200k',
      high_tool_errors: 'Muitos erros de ferramenta',
      context_bloated: 'Contexto muito grande',
      high_errors: 'Muitos erros',
      heavy_spend: 'Alto consumo',
      long_session: 'Sessão longa',
    };
    const autopsyHtml = autopsies.length
      ? '<div class="p-stack-sm">' +
        autopsies
          .slice(0, 5)
          .map((a) => {
            const cid = String(a.conversation_id || '');
            const title = a.chat_label || a.chat_title || a.project_name || ('Chat ' + cid.slice(0, 8));
            const repo = a.repo_name ? String(a.repo_name) : '';
            const tags = Array.isArray(a.tags)
              ? a.tags.map((t) => '<span class="p-pill p-pill-warn" style="font-size:10.5px">' + core.esc(tagLabels[t] || t) + '</span>').join(' ')
              : '';
            return (
              '<div class="p-diag-item" title="ID: ' + core.esc(cid) + '">' +
              '  <div class="p-row-between" style="gap:8px">' +
              '    <div class="p-row" style="gap:6px;min-width:0;flex-wrap:wrap">' +
              '      <strong class="p-truncate" style="font-size:12.5px">' + core.esc(title) + '</strong>' +
              (repo ? '<span class="p-pill p-pill-neutral" style="font-size:10.5px">' + core.esc(repo) + '</span>' : '') +
              '    </div>' +
              '    <div class="p-mono" style="flex-shrink:0;text-align:right">' +
              '      <strong>' + (Number(a.quota_pct_5h || 0) > 0 ? core.fmtQuota(a.quota_pct_5h) : core.fmtUsd(a.total_usd || 0)) + '</strong>' +
              '      <span class="p-subtle" style="font-size:11px;margin-left:4px">' + core.fmtUsd(a.total_usd || 0) + '</span>' +
              '    </div>' +
              '  </div>' +
              '  <div class="p-subtle" style="font-size:11.5px;margin-top:3px">' +
              Number(a.task_count || 0) + ' tarefas · pico de ' + core.fmtK(a.peak_context_tokens || 0) + ' tokens · ' + Number(a.total_errors || 0) + ' erros</div>' +
              (tags ? '<div class="p-row" style="gap:4px;margin-top:6px;flex-wrap:wrap">' + tags + '</div>' : '') +
              '</div>'
            );
          })
          .join('') +
        '</div>'
      : '<p class="p-muted">Nenhuma sessão pesada registrada nesta janela.</p>';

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
              ' retrabalhos</span></li>'
          )
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhum arquivo causou loops repetidos de edição nos últimos ' + Number(diag.days || 30) + ' dias.</p>';

    const toolsHtml = topTools.length
      ? '<div class="p-table-wrap"><table class="p-table"><thead><tr><th>Ferramenta</th><th>Chamadas</th><th>Erros</th><th>Cota 5h (USD)</th></tr></thead><tbody>' +
        topTools
          .map(
            (t) =>
              '<tr><td class="p-mono">' +
              core.esc(t.tool_name || '') +
              '</td><td class="p-mono">' +
              Number(t.calls || 0) +
              '</td><td class="p-mono">' +
              Number(t.error_rate_pct || 0).toFixed(0) +
              '%</td><td class="p-mono"><strong>' +
              (Number(t.quota_pct_5h || 0) > 0 ? core.fmtQuota(t.quota_pct_5h) : '0%') +
              '</strong> <span class="p-subtle">· ' +
              core.fmtUsd(t.usd || 0) +
              '</span></td></tr>'
          )
          .join('') +
        '</tbody></table></div>'
      : '<p class="p-muted">Sem chamadas de ferramentas registradas no período.</p>';

    return (
      '<div class="p-grid-2" data-module-id="diag_performance">' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('stethoscope', 16) + ' Radar de desempenho e calibração</h3>' +
      '    <p class="p-diag-explain">Monitora continuamente se algum modelo ficou mais lento, passou a errar mais ou se a estimativa de cota está desalinhada.</p>' +
      healthHtml +
      '    <h4 class="p-sub-heading" style="margin-top:12px">Sessões mais pesadas (últimos 30d)</h4>' +
      '    <p class="p-diag-explain">Os chats que mais gastaram cota — útil para identificar quando um chat cresceu demais sem compactar.</p>' +
      autopsyHtml +
      '  </section>' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('file-warning', 16) + ' Arquivos que mais travam a IA</h3>' +
      '    <p class="p-diag-explain">Arquivos editados repetidamente com erro costumam indicar código acoplado ou falta de testes locais.</p>' +
      filesHtml +
      '    <h4 class="p-sub-heading" style="margin-top:12px">Uso de ferramentas (' + Number(hygiene.total_tool_calls || 0) + ' chamadas)</h4>' +
      '    <p class="p-diag-explain">Quais ferramentas os agentes mais acionam e quanto custam em tokens.</p>' +
      toolsHtml +
      '  </section>' +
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

    const fatigueLabels = { low: 'Baixa (fresco)', medium: 'Moderada', high: 'Alta (pausa recomendada)' };
    const fatigueLabel = fatigueLabels[String(fatigue.level || 'low').toLowerCase()] || String(fatigue.level || 'Baixa');

    const kpis =
      '<div class="p-kpi-grid">' +
      '  <div class="p-kpi" data-tip="diag_commit_rate" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Entregas com commit<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' +
      Number(space.commit_rate_pct || 0).toFixed(0) +
      '%</strong><span class="p-diag-kpi-hint">' +
      Number(space.committed_tasks || 0) + ' de ' + Number(space.total_tasks || 0) + ' tarefas viraram commit</span></div>' +
      '  <div class="p-kpi" data-tip="diag_quota_commit" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Cota por commit<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' +
      (Number(space.committed_tasks || 0) > 0
        ? (Number(space.cost_per_commit_quota_pct_5h || 0) > 0
            ? core.fmtQuota(space.cost_per_commit_quota_pct_5h)
            : core.fmtUsd(space.cost_per_commit_usd || 0))
        : '—') +
      '</strong><span class="p-diag-kpi-hint">' +
      (Number(space.committed_tasks || 0) > 0 ? core.fmtUsd(space.cost_per_commit_usd || 0) + ' equiv. · ' : '') +
      'média ' + Math.round(Number(space.avg_task_duration_sec || 0)) + 's/tarefa</span></div>' +
      '  <div class="p-kpi" data-tip="diag_fatigue" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Fadiga na sessão atual<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' +
      core.esc(fatigueLabel) +
      '</strong><span class="p-diag-kpi-hint">Baseado em duração e taxa recente de erros</span></div>' +
      '</div>';

    const isHistBase = String(ope.source || '') === 'historical_baseline';
    const opeHtml = Number(ope.samples || 0) > 0
      ? '<div class="p-kpi-grid">' +
        '  <div class="p-kpi" data-tip="diag_adherence" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">' + (isHistBase ? 'Uso de modelos econômicos' : 'Aderência ao Pulse') + '<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' + Number(ope.adherence_pct || 0).toFixed(0) + '%</strong><span class="p-diag-kpi-hint">' + Number(ope.samples) + ' tarefas analisadas</span></div>' +
        '  <div class="p-kpi" data-tip="diag_observed_quota" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">' + (isHistBase ? 'Cota se tudo fosse T1' : 'Cota observada') + '<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">' +
        (Number(ope.observed_quota_pct_5h || 0) > 0 ? core.fmtQuota(ope.observed_quota_pct_5h) : core.fmtUsd(ope.observed_usd || 0)) +
        '</strong><span class="p-diag-kpi-hint">' + core.fmtUsd(ope.observed_usd || 0) + ' equiv.</span></div>' +
        '  <div class="p-kpi" data-tip="diag_potential_savings" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">' + (isHistBase ? 'Cota economizada' : 'Economia potencial') + '<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val" style="color:var(--ok)">' +
        (Number(ope.est_savings_quota_pct_5h || 0) > 0 ? core.fmtQuota(ope.est_savings_quota_pct_5h) : core.fmtUsd(ope.est_savings_usd || 0)) +
        '</strong><span class="p-diag-kpi-hint">' + core.fmtUsd(ope.est_savings_usd || 0) + (isHistBase ? ' economizados vs baseline' : ' seguindo 100% o roteador') + '</span></div>' +
        '</div>'
      : '<div class="p-diag-tip-box">Ainda coletando tarefas para calcular o placar comparativo.</div>';

    const hoursHtml = hours.length
      ? '<div class="p-hours-strip">' +
        hours
          .sort((a, b) => Number(a.hour_local || 0) - Number(b.hour_local || 0))
          .map((h) => {
            const okPct = Math.max(0, 100 - Number(h.error_rate_pct || 0));
            const cls = okPct >= 90 ? ' p-hour-chip-good' : okPct < 75 ? ' p-hour-chip-warn' : '';
            return (
              '<div class="p-hour-chip' + cls + '" title="' + Number(h.tasks || 0) + ' tarefas neste horário">' +
              '<span>' + String(h.hour_local != null ? h.hour_local : 0).padStart(2, '0') + 'h</span>' +
              '<strong>' + okPct.toFixed(0) + '% ok</strong>' +
              '<span class="p-subtle" style="font-size:10px">' + Number(h.tasks || 0) + ' tar.</span>' +
              '</div>'
            );
          })
          .join('') +
        '</div>'
      : '<p class="p-muted">Coletando mapa de rendimento por hora do dia.</p>';

    const loopsHtml = loops.length
      ? '<ul class="p-list">' +
        loops
          .slice(0, 5)
          .map((l) => '<li><strong>' + core.esc(l.label || l.pattern || l.signature || l.archetype || '') + '</strong> — repetido ' + Number(l.occurrences || l.count || 0) + 'x (bom candidato para virar uma Skill)</li>')
          .join('') +
        '</ul>'
      : '<p class="p-muted">Nenhuma sequência repetitiva detectada ainda.</p>';

    return (
      '<div class="p-stack" data-module-id="diag_habits">' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('sparkles', 16) + ' Ritmo de entrega &amp; Fadiga</h3>' +
      '    <p class="p-diag-explain">Mostra o quanto suas interações com a IA estão se convertendo em entregas reais (commits) sem desgaste.</p>' +
      kpis +
      '  </section>' +
      '  <section class="p-panel p-stack-sm">' +
      '    <h3 class="p-card-title">' + ico('zap', 16) + ' Placar real das recomendações do Agy Pulse</h3>' +
      '    <p class="p-diag-explain">Compara o custo real das suas tarefas com o custo estimado caso todas tivessem seguido o modelo sugerido pelo roteador.</p>' +
      opeHtml +
      '  </section>' +
      '  <div class="p-grid-2">' +
      '    <section class="p-panel p-stack-sm">' +
      '      <h3 class="p-card-title">' + ico('clock', 16) + ' Seus melhores horários</h3>' +
      '      <p class="p-diag-explain">Percentual de tarefas concluídas sem erro em cada hora do dia (horário local).</p>' +
      hoursHtml +
      '    </section>' +
      '    <section class="p-panel p-stack-sm">' +
      '      <h3 class="p-card-title">' + ico('refresh-cw', 16) + ' Tarefas repetitivas (candidatas a Skill)</h3>' +
      '      <p class="p-diag-explain">Fluxos que se repetem com frequência podem ser automatizados em uma Skill ou comando rápido.</p>' +
      loopsHtml +
      '    </section>' +
      '  </div>' +
      '</div>'
    );
  }

  function render(ctx, globalState) {
    const root = ctx && ctx.root;
    if (!root) return;
    const host = root.querySelector('#diag-content');
    if (!host) return;
    const state = ctx.state || globalState || {};
    const sub = state.diagSubTab || 'contexto';
    const diag = state.diagnostics || null;
    const hasData = Boolean(diag && typeof diag === 'object' && Object.keys(diag).length > 0 && !diag.error);

    if (!hasData && !state._diagLoading && !state._diagFetched && !state._diagError && ctx.transport && ctx.transport.getDiagnostics) {
      loadData(ctx);
      return;
    }

    const _setHostHtml = (html) => {
      if (ctx && ctx.portal && typeof ctx.portal.preserveDuring === 'function') {
        ctx.portal.preserveDuring('diagnostico', () => {
          host.innerHTML = html;
        });
      } else {
        host.innerHTML = html;
      }
    };

    if (!hasData) {
      const emptySig = `empty|${state._diagError || ''}|${state._diagFetched ? 1 : 0}|${state._diagLoading ? 1 : 0}`;
      if (host.dataset && host.dataset.renderSig === emptySig) return;
      if (host.dataset) host.dataset.renderSig = emptySig;
      if (state._diagError) {
        _setHostHtml(
          '<section class="p-panel p-stack-sm">' +
          '  <h3 class="p-card-title">' + ico('shield-alert', 16) + ' Não foi possível carregar o Diagnóstico</h3>' +
          '  <p class="p-diag-explain">' + core.esc(state._diagError) + '</p>' +
          '  <div><button type="button" class="p-btn p-btn-primary p-btn-sm" data-diag-refresh="1">' +
          ico('refresh-cw', 13) + ' Tentar novamente</button></div>' +
          '</section>'
        );
      } else if (state._diagFetched && !state._diagLoading) {
        _setHostHtml(
          '<section class="p-panel p-stack-sm">' +
          '  <h3 class="p-card-title">' + ico('stethoscope', 16) + ' Diagnóstico sem dados ainda</h3>' +
          '  <p class="p-diag-explain">Ainda não há histórico suficiente para gerar o relatório de diagnóstico.</p>' +
          '  <div><button type="button" class="p-btn p-btn-sm" data-diag-refresh="1">' +
          ico('refresh-cw', 13) + ' Atualizar análise</button></div>' +
          '</section>'
        );
      } else {
        _setHostHtml(
          '<section class="p-panel p-stack-sm">' +
          '  <p class="p-muted">Analisando histórico dos últimos 30 dias…</p>' +
          '</section>'
        );
      }
      return;
    }

    const anatomy = diag.waste_anatomy || {};
    const totalUsd = Number(anatomy.total_usd || 0);
    const wasteUsd = Number(anatomy.waste_usd || 0);
    const drift = diag.drift || {};
    const alertCount =
      (Array.isArray(drift.quality_drifts) ? drift.quality_drifts.length : 0) +
      (Array.isArray(drift.latency_drifts) ? drift.latency_drifts.length : 0) +
      (Array.isArray(drift.quota_drifts) ? drift.quota_drifts.length : 0);

    const dataSig = `data|${sub}|${totalUsd}|${wasteUsd}|${alertCount}|${diag.generated_at || ''}|${(diag.context_action && diag.context_action.used_tokens) || 0}|${Array.isArray(diag.recurring_loops) ? diag.recurring_loops.length : 0}`;
    if (host.dataset && host.dataset.renderSig === dataSig) return;
    if (host.dataset) host.dataset.renderSig = dataSig;

    const diagPanels =
      '<div class="p-stack" data-diag-panel="contexto"' + (sub !== 'contexto' ? ' hidden' : '') + '>' + _renderContexto(diag) + '</div>' +
      '<div class="p-stack" data-diag-panel="saude"' + (sub !== 'saude' ? ' hidden' : '') + '>' + _renderSaude(diag) + '</div>' +
      '<div class="p-stack" data-diag-panel="produtividade"' + (sub !== 'produtividade' ? ' hidden' : '') + '>' + _renderProdutividade(diag) + '</div>';

    _setHostHtml(
      _renderExecutiveHero(diag) +
      _subTabBar(sub, {
        wastePct: totalUsd > 0 ? (wasteUsd / totalUsd) * 100 : 0,
        alerts: alertCount,
      }) +
      diagPanels
    );
  }

  function loadData(ctx) {
    if (!ctx || !ctx.transport || !ctx.transport.getDiagnostics) {
      render(ctx, ctx && ctx.state);
      return Promise.resolve();
    }
    if (ctx.state) {
      ctx.state._diagLoading = true;
      ctx.state._diagFetched = true;
      ctx.state._diagError = '';
    }
    const cid =
      (ctx.state && (ctx.state.selectedChatId || (ctx.state.chatState && ctx.state.chatState.conversation_id))) ||
      '';
    return ctx.transport
      .getDiagnostics({ days: 30, conversation_id: cid })
      .then((res) => {
        if (ctx.state) {
          ctx.state._diagLoading = false;
          if (res && res.error) {
            ctx.state._diagError = String(res.error);
          } else {
            ctx.state.diagnostics = res || {};
            ctx.state._diagError = '';
          }
        }
        render(ctx, ctx.state);
      })
      .catch((err) => {
        if (ctx.state) {
          ctx.state._diagLoading = false;
          ctx.state._diagError = String((err && err.message) || err || 'Erro ao consultar /api/diagnostics');
        }
        render(ctx, ctx.state);
      });
  }

  function bind(ctx) {
    const root = ctx && ctx.root;
    if (!root) return;
    const container = root.querySelector('#diagnostico-root');
    if (!container) return;
    root.addEventListener('click', (e) => {
      const copyBtn = e.target.closest('[data-copy-diag-handoff]');
      if (copyBtn) {
        const snippet =
          (ctx.state &&
            ctx.state.diagnostics &&
            ctx.state.diagnostics.context_action &&
            ctx.state.diagnostics.context_action.handoff_snippet) ||
          '/compact';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(snippet).catch(() => {});
        }
        if (ctx.showToast) ctx.showToast('Resumo de handoff copiado!', 'ok');
        return;
      }
      const refBtn = e.target.closest('[data-diag-refresh]');
      if (refBtn) {
        loadData(ctx);
      }
    });
    container.addEventListener('click', (e) => {
      const subBtn = e.target.closest('[data-diag-sub]');
      if (subBtn) {
        if (ctx.state) ctx.state.diagSubTab = subBtn.getAttribute('data-diag-sub') || 'contexto';
        render(ctx, ctx.state);
      }
    });
  }

  ns.viewsDiagnostico = { template, bind, render, loadData };
})();
