/* Tab 2: Planejar — Simulator (3 modes), Model Guide + Pareto SVG, Cycle Forecasts */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function template() {
    return `
      <section class="p-view p-stack" data-view="planejar">
        <div class="p-subtabs" role="tablist" aria-label="Ferramentas de planejamento">
          <button type="button" class="p-subtab is-active" data-planejar-sub="sim" role="tab" aria-selected="true">Testar antes de enviar</button>
          <button type="button" class="p-subtab" data-planejar-sub="models" role="tab" aria-selected="false">Qual modelo usar</button>
          <button type="button" class="p-subtab" data-planejar-sub="runway" role="tab" aria-selected="false">Previsão dos ciclos</button>
        </div>

        <!-- 2A: Simulador -->
        <div class="p-subpanel" data-planejar-panel="sim">
          <article class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Testar antes de enviar</h2>
                <p class="p-subtle">Veja quanto de cota uma tarefa ou lote consome antes de rodar</p>
              </div>
              <div class="p-seg" role="tablist" aria-label="Modo de simulação">
                <button type="button" class="p-seg-btn is-active" data-sim-mode="single">Prompt único</button>
                <button type="button" class="p-seg-btn" data-sim-mode="batch">Lista de tarefas</button>
                <button type="button" class="p-seg-btn" data-sim-mode="concurrency">Chats em paralelo</button>
              </div>
            </div>

            <div id="sim-input-single" class="p-field">
              <label for="sim-prompt-text" class="p-label">Descreva o que você quer pedir ao agente</label>
              <textarea id="sim-prompt-text" class="p-textarea" rows="3" placeholder="Ex.: Refatorar autenticação e adicionar testes unitários em 4 arquivos..."></textarea>
            </div>

            <div id="sim-input-batch" class="p-field" hidden>
              <label for="sim-batch-text" class="p-label">Cole uma tarefa por linha</label>
              <textarea id="sim-batch-text" class="p-textarea" rows="4" placeholder="1. Criar endpoint de exportação&#10;2. Ajustar layout mobile&#10;3. Rodar suite de testes"></textarea>
            </div>

            <div id="sim-input-concurrency" class="p-field" hidden>
              <label for="sim-parallel-count" class="p-label">Quantos chats extras rodando ao mesmo tempo?</label>
              <div class="p-row-actions">
                <input id="sim-parallel-count" type="range" min="1" max="6" value="2" class="p-range" />
                <strong id="sim-parallel-val" class="tabular">+2 chats</strong>
              </div>
            </div>

            <div class="p-form-grid">
              <div class="p-field">
                <label for="sim-pool-sel" class="p-label">Conjunto de modelos</label>
                <select id="sim-pool-sel" class="p-select">
                  <option value="gemini">Gemini</option>
                  <option value="claude_gpt">Claude / GPT</option>
                </select>
              </div>
              <div class="p-field">
                <label for="sim-priority-sel" class="p-label">Prioridade</label>
                <select id="sim-priority-sel" class="p-select">
                  <option value="equilibrado">Equilibrado</option>
                  <option value="economico">Economizar cota</option>
                  <option value="qualidade">Máxima qualidade</option>
                </select>
              </div>
              <div class="p-field">
                <label for="sim-complexity-sel" class="p-label">Tamanho da tarefa</label>
                <select id="sim-complexity-sel" class="p-select">
                  <option value="auto">Detectar automaticamente</option>
                  <option value="small">Curta / pontual</option>
                  <option value="medium">Média (alguns arquivos)</option>
                  <option value="large">Grande / arquitetural</option>
                </select>
              </div>
            </div>

            <div class="p-row-actions">
              <button type="button" id="sim-run-free-btn" class="p-btn p-btn-primary">Estimar agora (grátis)</button>
              <button type="button" id="sim-run-ai-btn" class="p-btn p-btn-secondary">Análise profunda com IA</button>
            </div>

            <div id="sim-result-box" class="p-sim-result" hidden></div>
          </article>
        </div>

        <!-- 2B: Guia de Modelos -->
        <div class="p-subpanel" data-planejar-panel="models" hidden>
          <article class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Qual modelo usar em cada tipo de tarefa</h2>
                <p class="p-subtle">Recomendações aprendidas com seu histórico real de acertos e custo</p>
              </div>
              <div class="p-row-actions">
                <div class="p-seg" role="tablist" aria-label="Nível de detalhe">
                  <button type="button" class="p-seg-btn is-active" data-models-detail="task">Por tarefa</button>
                  <button type="button" class="p-seg-btn" data-models-detail="stage">Por etapa</button>
                  <button type="button" class="p-seg-btn" data-models-detail="overview">Visão geral</button>
                </div>
                <select id="models-priority-sel" class="p-select" aria-label="Prioridade de recomendação">
                  <option value="balanced">Equilibrado</option>
                  <option value="frugal">Economizar cota</option>
                  <option value="quality">Máxima qualidade</option>
                </select>
              </div>
            </div>

            <div id="archetype-guide-grid" class="p-guide-grid"></div>

            <div id="bandit-evidence" class="p-card p-stack">
              <div class="p-panel-head">
                <div>
                  <h3 class="p-panel-title">Evidências do histórico</h3>
                  <p id="recommendations-hub" class="p-subtle">Selecione um tipo de tarefa acima para ver o comparativo</p>
                </div>
                <span id="bandit-progress-badge" class="p-badge p-badge-neutral">Aprendendo</span>
              </div>
              <div class="p-table-wrap">
                <table class="p-table">
                  <thead>
                    <tr>
                      <th>Modelo</th>
                      <th>Taxa de acerto</th>
                      <th>Custo médio</th>
                      <th>Amostras</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody id="bandit-ranking-body"></tbody>
                </table>
              </div>
            </div>

            <div class="p-card p-stack">
              <div class="p-panel-head">
                <div>
                  <h3 class="p-panel-title">Mapa de eficiência · Custo × Taxa de acerto</h3>
                  <p class="p-subtle">Quanto mais acima e à esquerda, melhor o custo-benefício</p>
                </div>
              </div>
              <div class="p-chart-wrap">
                <svg id="pareto-svg" viewBox="0 0 560 220" width="100%" height="220" role="img" aria-label="Mapa de eficiência de custo por taxa de acerto"></svg>
              </div>
            </div>
          </article>
        </div>

        <!-- 2C: Previsão dos ciclos -->
        <div class="p-subpanel" data-planejar-panel="runway" hidden>
          <article class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Previsão dos ciclos</h2>
                <p class="p-subtle">Veja se a cota atual dura até a renovação ou quanto vai sobrar</p>
              </div>
            </div>
            <div id="runway-tracks-list" class="p-stack"></div>
          </article>

          <article class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h3 class="p-panel-title">Planos e metas em andamento</h3>
                <p class="p-subtle">Acompanhamento de entregas estimadas dentro do ciclo</p>
              </div>
            </div>
            <div id="pred-burndown-list" class="p-stack"></div>
          </article>
        </div>
      </section>
    `;
  }

  function setSubTab(ctx, subKey) {
    const root = ctx.root;
    if (!root) return;
    const target = subKey === 'models' || subKey === 'runway' ? subKey : 'sim';
    ctx.state.planejarSub = target;
    root.querySelectorAll('[data-planejar-sub]').forEach((btn) => {
      const active = btn.getAttribute('data-planejar-sub') === target;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    root.querySelectorAll('[data-planejar-panel]').forEach((panel) => {
      panel.hidden = panel.getAttribute('data-planejar-panel') !== target;
    });
  }

  function _setSimMode(ctx, root, mode) {
    const m = mode === 'batch' || mode === 'concurrency' ? mode : 'single';
    ctx.state.simMode = m;
    root.querySelectorAll('[data-sim-mode]').forEach((b) => {
      b.classList.toggle('is-active', b.getAttribute('data-sim-mode') === m);
    });
    const elSingle = root.querySelector('#sim-input-single');
    const elBatch = root.querySelector('#sim-input-batch');
    const elConc = root.querySelector('#sim-input-concurrency');
    if (elSingle) elSingle.hidden = m !== 'single';
    if (elBatch) elBatch.hidden = m !== 'batch';
    if (elConc) elConc.hidden = m !== 'concurrency';
  }

  function _renderSimResult(root, data, mode) {
    const core = ns.core;
    const box = root.querySelector('#sim-result-box');
    if (!box) return;
    box.hidden = false;

    if (mode === 'concurrency' && data.pools) {
      const rows = Object.keys(data.pools).map((pk) => {
        const p = data.pools[pk] || {};
        const label = pk === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
        const baseMin = p.baseline_exhaust_minutes_p50 != null ? core.fmtDurationMin(p.baseline_exhaust_minutes_p50) : 'Dura até renovar';
        const projMin = p.projected_exhaust_minutes_p50 != null ? core.fmtDurationMin(p.projected_exhaust_minutes_p50) : 'Dura até renovar';
        const breach = p.projected_breach_prob_pct != null ? `${Math.round(Number(p.projected_breach_prob_pct))}%` : '—';
        return `<tr><td><strong>${label}</strong></td><td class="tabular">${core.esc(baseMin)}</td><td class="tabular">${core.esc(projMin)}</td><td class="tabular">${breach}</td></tr>`;
      }).join('');
      box.innerHTML = `
        <div class="p-banner p-banner-info"><div class="p-banner-body"><strong>Impacto de +${Number(data.hypothetical_chat_count || 0)} chat(s) em paralelo</strong><span>Comparação da autonomia estimada antes e depois de abrir novos chats.</span></div></div>
        <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Pool</th><th>Autonomia atual</th><th>Autonomia projetada</th><th>Risco de zerar antes do reset</th></tr></thead><tbody>${rows}</tbody></table></div>
      `;
      return;
    }

    if (mode === 'batch' && Array.isArray(data.items)) {
      const totals = data.totals || {};
      const rows = data.items.map((it, idx) => `
        <tr>
          <td><strong>${core.esc(it.prompt_preview || it.prompt_text || `Tarefa ${idx + 1}`)}</strong></td>
          <td>${core.esc(it.recommended_model_name || core.modelLabel(it.recommended_model_id || ''))}</td>
          <td class="tabular">${core.fmtUsd(it.usd_p50 ?? it.estimated_cost_usd ?? 0)}</td>
          <td class="tabular">${it.quota_5h_p50 != null ? `${Number(it.quota_5h_p50).toFixed(1)}%` : '—'}</td>
        </tr>
      `).join('');
      const totQ = totals.quota_5h_p50 != null ? `${Number(totals.quota_5h_p50).toFixed(1)}% da cota de 5h` : '';
      const split = data.pool_split_suggestion ? ` · ${data.pool_split_suggestion}` : '';
      box.innerHTML = `
        <div class="p-banner p-banner-info"><div class="p-banner-body"><strong>Lote de ${data.items.length} tarefa(s)</strong><span>Total estimado: ${core.fmtUsd(totals.usd_p50 || 0)}${totQ ? ` · ${totQ}` : ''}${core.esc(split)}</span></div></div>
        <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Tarefa</th><th>Modelo sugerido</th><th>Custo est.</th><th>Impacto 5h</th></tr></thead><tbody>${rows}</tbody></table></div>
      `;
      return;
    }

    const models = Array.isArray(data.models) ? data.models : Array.isArray(data.comparisons) ? data.comparisons : [];
    const recId = data.recommended_model_id || '';
    const recModelObj = models.find((m) => (m.model_id || m.model) === recId) || data.recommended || data.best || {};
    const recName = data.recommended_model_name || recModelObj.display_name || core.modelLabel(recId || recModelObj.model || '');
    const clsLabel = data.classification && data.classification.category_label ? ` (${data.classification.category_label})` : '';
    const summaryText = data.summary || (recName && recName !== '—'
      ? `Melhor opção${clsLabel}: ${recName} · ${core.fmtUsd(recModelObj.usd_p50 ?? recModelObj.estimated_cost_usd ?? 0)} · ~${Number(recModelObj.quota_5h_p50 ?? recModelObj.quota_impact_pct ?? 0).toFixed(1)}% da cota de 5h.`
      : 'Estimativa concluída.');

    const rowsHtml = models.map((m) => {
      const mId = m.model_id || m.model || '';
      const isRec = Boolean(m.recommended) || (recId && mId === recId);
      const fpRaw = m.first_pass_rate ?? m.success_prob_pct ?? m.accuracy_pct;
      const fpPct = fpRaw != null ? (Number(fpRaw) <= 1 ? Number(fpRaw) * 100 : Number(fpRaw)) : NaN;
      const qImpact = m.quota_5h_p50 ?? m.quota_impact_pct;
      return `
        <tr>
          <td><strong>${core.esc(m.display_name || core.modelLabel(mId || m.name || 'Modelo'))}</strong></td>
          <td class="tabular">${core.fmtUsd(m.usd_p50 ?? m.estimated_cost_usd ?? m.cost_usd ?? 0)}</td>
          <td class="tabular">${qImpact != null && Number.isFinite(Number(qImpact)) ? `${Number(qImpact).toFixed(1)}%` : '—'}</td>
          <td class="tabular">${Number.isFinite(fpPct) ? `${Math.round(fpPct)}%` : '—'}</td>
          <td><span class="p-badge ${isRec ? 'p-badge-ok' : 'p-badge-neutral'}">${core.esc(m.note || (isRec ? 'Recomendado' : 'Alternativa'))}</span></td>
        </tr>
      `;
    }).join('');

    box.innerHTML = `
      <div class="p-banner p-banner-info">
        <div class="p-banner-body">
          <strong>Resultado da simulação</strong>
          <span>${core.esc(summaryText)}</span>
        </div>
      </div>
      ${rowsHtml ? `
        <div class="p-table-wrap">
          <table class="p-table">
            <thead>
              <tr>
                <th>Modelo</th>
                <th>Custo est.</th>
                <th>Impacto 5h</th>
                <th>Acerto est.</th>
                <th>Nota</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      ` : ''}
    `;
  }

  function _renderParetoSvg(root, points) {
    const core = ns.core;
    const svg = root.querySelector('#pareto-svg');
    if (!svg) return;
    const list = Array.isArray(points) ? points.filter((p) => Number.isFinite(Number(p.cost_usd ?? p.avg_cost_usd)) && Number.isFinite(Number(p.accuracy_pct ?? p.success_rate_pct))) : [];
    if (!list.length) {
      svg.innerHTML = `<text x="280" y="112" text-anchor="middle" fill="var(--ink-3)" font-size="13">Sem amostras suficientes ainda para traçar o mapa.</text>`;
      return;
    }

    const padL = 48;
    const padR = 24;
    const padT = 18;
    const padB = 34;
    const w = 560 - padL - padR;
    const h = 220 - padT - padB;
    const maxCost = Math.max(0.05, ...list.map((p) => Number(p.cost_usd ?? p.avg_cost_usd ?? 0)));

    const dots = list.map((p) => {
      const cost = Number(p.cost_usd ?? p.avg_cost_usd ?? 0);
      const acc = Math.max(0, Math.min(100, Number(p.accuracy_pct ?? p.success_rate_pct ?? 0)));
      const cx = padL + (cost / maxCost) * w;
      const cy = padT + (1 - acc / 100) * h;
      const label = String(p.model || p.name || '').split('/').pop().slice(0, 18);
      const fill = p.recommended ? 'var(--ok)' : 'var(--brand)';
      return `
        <g>
          <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${p.recommended ? 7 : 5}" fill="${fill}" opacity="0.9"></circle>
          <text x="${(cx + 9).toFixed(1)}" y="${(cy + 4).toFixed(1)}" fill="var(--ink-2)" font-size="11">${core.esc(label)}</text>
        </g>
      `;
    }).join('');

    svg.innerHTML = `
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + h}" stroke="var(--border-strong)" stroke-width="1" />
      <line x1="${padL}" y1="${padT + h}" x2="${padL + w}" y2="${padT + h}" stroke="var(--border-strong)" stroke-width="1" />
      <text x="${padL + w / 2}" y="212" text-anchor="middle" fill="var(--ink-3)" font-size="11">Custo médio por tarefa (menor à esquerda)</text>
      <text x="14" y="${padT + h / 2}" text-anchor="middle" fill="var(--ink-3)" font-size="11" transform="rotate(-90 14 ${padT + h / 2})">Acerto (%)</text>
      ${dots}
    `;
  }

  function _renderModelsGuide(ctx, root, globalState) {
    const core = ns.core;
    const copy = ns.copy;
    const grid = root.querySelector('#archetype-guide-grid');
    const tbody = root.querySelector('#bandit-ranking-body');
    const hub = root.querySelector('#recommendations-hub');
    const badge = root.querySelector('#bandit-progress-badge');
    const prioSel = root.querySelector('#models-priority-sel');
    if (prioSel && globalState && globalState.settings && globalState.settings.lambdaProfile) {
      prioSel.value = globalState.settings.lambdaProfile;
    }

    const detail = ctx.state.modelsDetail || 'task';
    const hier = (globalState && globalState.hierarchical_guide) || {};
    const catMeta = hier.category_meta || {};
    const rawGuides = detail === 'task' && Array.isArray(hier.task_categories) && hier.task_categories.length
      ? hier.task_categories
      : detail === 'stage' && Array.isArray(hier.step_categories) && hier.step_categories.length
        ? hier.step_categories
        : Array.isArray(globalState && globalState.archetype_guide) && globalState.archetype_guide.length
          ? globalState.archetype_guide
          : Array.isArray(hier.archetypes) ? hier.archetypes : [];

    const guides = rawGuides.map((g) => {
      const key = g.task_archetype || g.category_key || g.scope_key || g.archetype || g.key || 'general';
      const meta = catMeta[key] || {};
      return {
        key,
        label: g.category_label || meta.label || copy.humanizeArchetype(key),
        tier: g.recommended_tier || g.tier || 'T2',
        modelId: g.recommended_model_id || g.recommended_model || g.model || '',
        samples: Number(g.arm_samples ?? g.samples ?? 0),
        quotaPerTask: g.estimated_quota_5h_per_task_pct,
        reason: g.reason || (g.arm_samples ? `${g.arm_samples} tarefas observadas` : 'Baseado no catálogo inicial'),
      };
    });

    const selectedKey = ctx.state.selectedArchetype || (guides[0] && guides[0].key) || '';

    if (grid) {
      if (!guides.length) {
        grid.innerHTML = `<div class="p-empty">Continue usando os agentes para montar seu guia personalizado por tipo de tarefa.</div>`;
      } else {
        grid.innerHTML = guides.slice(0, 12).map((g) => {
          const isSel = g.key === selectedKey;
          const qHint = g.quotaPerTask != null ? ` · ~${Number(g.quotaPerTask).toFixed(1)}% da cota 5h` : '';
          return `
            <button type="button" class="p-card p-guide-card ${isSel ? 'is-active' : ''}" data-select-archetype="${core.esc(g.key)}">
              <div class="p-guide-top">
                <strong>${core.esc(g.label)}</strong>
                <span class="p-badge p-badge-brand">${core.esc(copy.humanizeTier(g.tier))}</span>
              </div>
              <div class="p-guide-model">${core.esc(core.modelLabel(g.modelId) || 'Automático')}</div>
              <span class="p-subtle">${core.esc(g.reason + qHint)}</span>
            </button>
          `;
        }).join('');
      }
    }

    const activeGuide = guides.find((g) => g.key === selectedKey) || guides[0] || null;
    const matrix = Array.isArray(globalState && globalState.archetype_matrix) ? globalState.archetype_matrix : [];
    let rows = activeGuide ? matrix.filter((r) => r.task_archetype === activeGuide.key) : [];
    if (!rows.length) {
      // Aggregate across all archetypes by model_id so the table & efficiency map always show real data
      const byModel = {};
      matrix.forEach((r) => {
        const mid = r.model_id || '';
        if (!mid) return;
        if (!byModel[mid]) byModel[mid] = { model_id: mid, task_count: 0, fp_sum: 0, usd_sum: 0 };
        const cnt = Number(r.task_count || 0);
        byModel[mid].task_count += cnt;
        byModel[mid].fp_sum += Number(r.first_pass_rate || 0) * cnt;
        byModel[mid].usd_sum += Number(r.avg_usd || 0) * cnt;
      });
      rows = Object.keys(byModel).map((mid) => {
        const agg = byModel[mid];
        const denom = Math.max(1, agg.task_count);
        return {
          model_id: mid,
          task_count: agg.task_count,
          first_pass_rate: agg.fp_sum / denom,
          avg_usd: agg.usd_sum / denom,
        };
      });
    }

    const ranking = rows.map((r) => {
      const mid = r.model_id || r.model || '';
      const fp = Number(r.first_pass_rate ?? r.accuracy_pct ?? 0);
      return {
        model: core.modelLabel(mid),
        model_id: mid,
        accuracy_pct: fp <= 1 ? fp * 100 : fp,
        avg_cost_usd: Number(r.avg_usd ?? r.avg_cost_usd ?? r.cost_usd ?? 0),
        samples: Number(r.task_count ?? r.samples ?? 0),
        recommended: Boolean(activeGuide && activeGuide.modelId && mid === activeGuide.modelId),
      };
    }).sort((a, b) => b.samples - a.samples);

    if (hub) {
      hub.textContent = activeGuide
        ? `Comparativo para ${activeGuide.label}`
        : 'Comparativo geral dos modelos usados recentemente';
    }
    if (badge) {
      const totalSamples = ranking.reduce((acc, r) => acc + Number(r.samples || 0), 0);
      badge.textContent = totalSamples >= 15 ? `Confiável (${totalSamples} amostras)` : `Aprendendo (${totalSamples} amostras)`;
    }
    if (tbody) {
      if (!ranking.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="p-subtle">Sem dados comparativos suficientes ainda.</td></tr>`;
      } else {
        tbody.innerHTML = ranking.map((r) => `
          <tr>
            <td><strong>${core.esc(r.model || 'Modelo')}</strong></td>
            <td class="tabular">${Number.isFinite(r.accuracy_pct) ? `${Math.round(r.accuracy_pct)}%` : '—'}</td>
            <td class="tabular">${core.fmtUsd(r.avg_cost_usd)}</td>
            <td class="tabular">${r.samples}</td>
            <td><span class="p-badge ${r.recommended ? 'p-badge-ok' : 'p-badge-neutral'}">${r.recommended ? 'Recomendado' : 'Observado'}</span></td>
          </tr>
        `).join('');
      }
    }

    _renderParetoSvg(root, ranking);
  }

  function _renderRunway(root, globalState) {
    const core = ns.core;
    const copy = ns.copy;
    const tracksEl = root.querySelector('#runway-tracks-list');
    const plansEl = root.querySelector('#pred-burndown-list');

    const accounts = Array.isArray(globalState && globalState.accounts) ? globalState.accounts : [];
    const activeId = (globalState && globalState.active_account_id) || '';
    const predRunway = (globalState && globalState.predictions && globalState.predictions.runway_by_pool) || {};

    if (tracksEl) {
      if (!accounts.length) {
        tracksEl.innerHTML = `<div class="p-empty">Cadastre suas contas para ver a previsão de cada ciclo.</div>`;
      } else {
        tracksEl.innerHTML = accounts.map((acc) => {
          const accId = acc.id || acc.account_id || '';
          const accName = acc.label || acc.display_name || acc.name || accId;
          const isActive = accId === activeId;
          const rows = ['gemini', 'claude_gpt'].map((poolKey) => {
            const wins = core.getAccountQuotaWindows(globalState, accId, poolKey);
            const win5h = wins.win5h || {};
            const pct = win5h.estimated_remaining_pct != null ? Number(win5h.estimated_remaining_pct) : NaN;
            const rw = isActive ? (predRunway[poolKey] || {}) : {};
            const rwInfo = copy.humanizeRunway(rw, win5h);
            const resetInfo = copy.humanizeReset(win5h);
            const surplus = Number(rw.surplus_pct_at_reset);
            const hoursLeft = Number(rw.hours_to_reset);
            const resetMarkerPct = Number.isFinite(hoursLeft) && hoursLeft > 0
              ? Math.max(12, Math.min(95, 100 - (hoursLeft / 5) * 100))
              : 75;
            return `
              <div class="p-runway-row">
                <div class="p-runway-head">
                  <span><strong>${poolKey === 'claude_gpt' ? 'Claude / GPT' : 'Gemini'}</strong> · ${core.esc(rwInfo.text)}</span>
                  <span class="p-subtle">${core.esc(resetInfo.text)}${Number.isFinite(surplus) && surplus > 0 ? ` · Cota sobrando antes do reset: ~${Math.round(surplus)}%` : ''}</span>
                </div>
                <div class="p-runway-track">
                  <div class="p-bar-fill p-fill-${rwInfo.tone}" style="width:${Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0}%"></div>
                  <span class="p-runway-marker" style="left:${resetMarkerPct.toFixed(0)}%" title="Progresso da janela até renovação"></span>
                </div>
              </div>
            `;
          }).join('');
          return `
            <div class="p-card p-stack">
              <div class="p-row-between"><strong>${core.esc(accName)}</strong>${isActive ? '<span class="p-badge p-badge-brand">Ativa</span>' : ''}</div>
              ${rows}
            </div>
          `;
        }).join('');
      }
    }

    if (plansEl) {
      const plans = Array.isArray(globalState && globalState.predictions && globalState.predictions.active_plans_burndown)
        ? globalState.predictions.active_plans_burndown
        : Array.isArray(globalState && globalState.active_plans) ? globalState.active_plans : [];
      if (!plans.length) {
        plansEl.innerHTML = `<div class="p-empty">Nenhum plano ativo detectado no momento.</div>`;
      } else {
        plansEl.innerHTML = plans.map((pl) => {
          const steps = Array.isArray(pl.steps) ? pl.steps : [];
          const remSteps = Number(pl.remaining_steps_count ?? steps.length);
          const estPct = Number(pl.total_remaining_plan_pct_p50 ?? 0);
          const pct = Number.isFinite(Number(pl.progress_pct)) ? Number(pl.progress_pct) : Math.max(8, Math.min(100, estPct));
          return `
            <div class="p-card p-stack">
              <div class="p-quota-row-top">
                <strong>${core.esc(pl.chat_label || pl.title || pl.name || 'Plano ativo')}</strong>
                <span class="tabular p-muted">${remSteps} etapa(s) restante(s) · ~${estPct.toFixed(1)}% da cota 5h</span>
              </div>
              <div class="p-bar">
                <div class="p-bar-fill p-fill-brand" style="width:${Math.max(0, Math.min(100, pct))}%"></div>
              </div>
              <span class="p-subtle">${core.esc(pl.project_scope ? `Projeto: ${pl.project_scope}` : (pl.eta_label || 'Em andamento'))}</span>
            </div>
          `;
        }).join('');
      }
    }
  }

  function bind(ctx) {
    const root = ctx.root;
    if (!root) return;

    root.addEventListener('click', async (ev) => {
      const subBtn = ev.target.closest('[data-planejar-sub]');
      if (subBtn) {
        setSubTab(ctx, subBtn.getAttribute('data-planejar-sub'));
        return;
      }

      const modeBtn = ev.target.closest('[data-sim-mode]');
      if (modeBtn) {
        _setSimMode(ctx, root, modeBtn.getAttribute('data-sim-mode'));
        return;
      }

      const detailBtn = ev.target.closest('[data-models-detail]');
      if (detailBtn) {
        ctx.state.modelsDetail = detailBtn.getAttribute('data-models-detail') || 'task';
        root.querySelectorAll('[data-models-detail]').forEach((b) => {
          b.classList.toggle('is-active', b === detailBtn);
        });
        if (ctx.rerender) ctx.rerender();
        return;
      }

      const archBtn = ev.target.closest('[data-select-archetype]');
      if (archBtn) {
        ctx.state.selectedArchetype = archBtn.getAttribute('data-select-archetype') || '';
        if (ctx.rerender) ctx.rerender();
        return;
      }

      if (ev.target.closest('#sim-run-free-btn') || ev.target.closest('#sim-run-ai-btn')) {
        const useAi = Boolean(ev.target.closest('#sim-run-ai-btn'));
        const btn = ev.target.closest('button');
        const mode = ctx.state.simMode || 'single';
        const rawSingle = (root.querySelector('#sim-prompt-text') || {}).value || '';
        const rawBatch = (root.querySelector('#sim-batch-text') || {}).value || '';
        const parallelChats = Number((root.querySelector('#sim-parallel-count') || {}).value || 2);
        const pool = (root.querySelector('#sim-pool-sel') || {}).value || 'gemini';
        const complexity = (root.querySelector('#sim-complexity-sel') || {}).value || 'auto';

        if (!ctx.transport) return;
        const payload = { mode, pool, use_llm_refiner: useAi };
        if (mode === 'batch') {
          payload.prompts = rawBatch.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        } else if (mode === 'concurrency') {
          payload.extra_chats = parallelChats;
        } else {
          payload.prompt_text = rawSingle;
          if (complexity !== 'auto') {
            payload.manual_override = { complexity_scale: complexity === 'small' ? 'S' : complexity === 'large' ? 'L' : 'M' };
          }
        }
        btn.disabled = true;
        try {
          const res = await ctx.transport.simulatePrompt(payload);
          _renderSimResult(root, res || {}, mode);
        } catch (err) {
          if (ctx.showToast) {
            ctx.showToast({ title: 'Falha na simulação', body: String(err.message || err), tone: 'danger' });
          }
        } finally {
          btn.disabled = false;
        }
      }
    });

    root.addEventListener('input', (ev) => {
      if (ev.target && ev.target.id === 'sim-parallel-count') {
        const valEl = root.querySelector('#sim-parallel-val');
        if (valEl) valEl.textContent = `+${ev.target.value} chats`;
      }
    });

    root.addEventListener('change', async (ev) => {
      if (ev.target && ev.target.id === 'models-priority-sel' && ctx.transport) {
        const profile = ev.target.value || 'balanced';
        try {
          await ctx.transport.updateSettings({ lambdaProfile: profile });
          if (ctx.refresh) await ctx.refresh();
        } catch (_) {}
      }
    });
  }

  function render(ctx, globalState) {
    const root = ctx.root;
    if (!root) return;
    if (ctx.state.pendingSimMode) {
      _setSimMode(ctx, root, ctx.state.pendingSimMode);
      ctx.state.pendingSimMode = null;
    }
    setSubTab(ctx, ctx.state.planejarSub || 'sim');
    _renderModelsGuide(ctx, root, globalState || {});
    _renderRunway(root, globalState || {});
  }

  ns.viewsPlanejar = { template, bind, render, setSubTab };
})();
