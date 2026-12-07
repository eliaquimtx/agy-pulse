/* Tab 2: Planejar — Mockup-aligned Simulator, Model Guide + Efficiency Map SVG, Cycle Forecasts */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function template() {
    return `
      <div class="p-view" data-view="planejar">
        <div class="p-row-between">
          <div class="p-seg" role="tablist" aria-label="Subtelas de Planejar">
            <button type="button" class="p-seg-btn active is-active" data-planejar-sub="sim" role="tab" aria-selected="true">Testar antes de enviar</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="models" role="tab" aria-selected="false">Qual modelo usar</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="runway" role="tab" aria-selected="false">Previsão dos ciclos</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="ai_history" role="tab" aria-selected="false">Histórico IA</button>
          </div>
          <span id="planejar-sample-count" class="p-subtle tabular" style="font-size:12px">Baseado no seu histórico real</span>
        </div>

        <!-- 2A: Simulador Pré-voo -->
        <div class="p-subpanel p-stack" data-planejar-panel="sim">
          <section class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Testar custo antes de enviar</h2>
                <p class="p-section-sub">Estime quanto da cota uma tarefa ou plano vai consumir antes de rodar — sem gastar tokens.</p>
              </div>
              <div class="p-seg" role="group" aria-label="Modo de simulação">
                <button type="button" class="p-seg-btn active is-active" data-sim-mode="single">Prompt único</button>
                <button type="button" class="p-seg-btn" data-sim-mode="batch">Lista / Plano</button>
                <button type="button" class="p-seg-btn" data-sim-mode="concurrency">Chats em paralelo</button>
              </div>
            </div>

            <div id="sim-input-single">
              <textarea id="sim-prompt-text" class="p-textarea" rows="3" aria-label="Descreva o pedido ao agente" placeholder="Descreva ou cole o que pretende pedir ao agente…"></textarea>
            </div>

            <div id="sim-input-batch" hidden>
              <textarea id="sim-batch-text" class="p-textarea" rows="4" aria-label="Lista de tarefas" placeholder="1. Criar endpoint de exportação&#10;2. Ajustar layout responsivo&#10;3. Rodar suite de testes"></textarea>
            </div>

            <div id="sim-input-concurrency" class="p-sub p-grid-3" hidden>
              <label class="p-field">
                <span>Quantos chats extras em paralelo?</span>
                <input id="sim-parallel-count" type="number" min="1" max="10" value="2" class="p-input tabular" />
              </label>
              <label class="p-field">
                <span>Pool usado</span>
                <select id="sim-pool-sel" class="p-select">
                  <option value="gemini">Gemini</option>
                  <option value="claude_gpt">Claude / GPT</option>
                </select>
              </label>
              <label class="p-field">
                <span>Nível dos modelos</span>
                <select id="sim-tier-sel" class="p-select">
                  <option value="">Equilibrado (recomendado)</option>
                  <option value="T1">Máxima capacidade</option>
                  <option value="T3">Rápido / econômico</option>
                </select>
              </label>
            </div>

            <div class="p-grid-5">
              <label class="p-field">
                <span>Projeto</span>
                <select id="sim-project-sel" class="p-select">
                  <option value="">Automático</option>
                </select>
              </label>
              <label class="p-field">
                <span>Memória do chat</span>
                <select id="sim-ctx-sel" class="p-select">
                  <option value="0">Chat novo (0%)</option>
                  <option value="90000" selected>Chat médio (45%)</option>
                  <option value="160000">Chat cheio (80%)</option>
                </select>
              </label>
              <label class="p-field">
                <span>Tipo de tarefa</span>
                <select id="sim-cat-sel" class="p-select">
                  <option value="">Detectar automaticamente</option>
                  <option value="ui_frontend">Interface / Frontend</option>
                  <option value="backend_logic">Backend / Lógica</option>
                  <option value="plan_design">Planejamento</option>
                  <option value="debug_fix">Correção de bug</option>
                  <option value="test_verify">Testes e QA</option>
                </select>
              </label>
              <label class="p-field">
                <span>Tamanho</span>
                <select id="sim-complexity-sel" class="p-select">
                  <option value="auto">Detectar automaticamente</option>
                  <option value="small">Pequena</option>
                  <option value="medium">Média</option>
                  <option value="large">Grande</option>
                </select>
              </label>
              <label class="p-field">
                <span>Forma de execução</span>
                <select id="sim-exec-sel" class="p-select">
                  <option value="auto">Automático</option>
                  <option value="single">Só agente principal</option>
                  <option value="subagents">Com subagentes</option>
                  <option value="swarm">Múltiplos agentes</option>
                </select>
              </label>
            </div>

            <div class="p-row-between" style="flex-wrap:wrap;gap:10px">
              <div class="p-row-actions" style="flex-wrap:wrap">
                <button type="button" id="sim-run-free-btn" class="p-btn p-btn-primary">Estimar agora (grátis)</button>
                <button type="button" id="sim-run-ai-btn" class="p-btn" style="border-color:var(--pred-border);color:var(--pred)">Análise profunda com IA</button>
                <select id="sim-priority-sel" class="p-select" aria-label="Prioridade da recomendação" title="Como escolher o modelo recomendado">
                  <option value="auto">Prioridade: Auto (inteligente)</option>
                  <option value="balanced">Prioridade: Custo-benefício</option>
                  <option value="frugal">Prioridade: Economizar cota</option>
                  <option value="quality">Prioridade: Máxima precisão</option>
                </select>
              </div>
              <span id="sim-status-hint" class="p-subtle" style="font-size:12px">Estimativa pronta · 0 tokens gastos</span>
            </div>

            <div id="sim-result-box" class="p-sub p-stack" hidden></div>
          </section>
        </div>

        <!-- 2B: Guia de Modelos -->
        <div class="p-subpanel p-stack" data-planejar-panel="models" hidden>
          <section class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Melhor modelo para cada tipo de tarefa</h2>
                <p class="p-section-sub">Clique em um tipo de trabalho para comparar acerto de primeira e economia de cota.</p>
              </div>
              <div class="p-row-actions">
                <div class="p-seg" role="group" aria-label="Nível de detalhe">
                  <button type="button" class="p-seg-btn active is-active" data-models-detail="task">Por tarefa</button>
                  <button type="button" class="p-seg-btn" data-models-detail="stage">Por etapa</button>
                  <button type="button" class="p-seg-btn" data-models-detail="overview">Visão geral</button>
                </div>
                <select id="models-priority-sel" class="p-select" aria-label="Prioridade de recomendação">
                  <option value="auto">Prioridade: Auto (inteligente)</option>
                  <option value="balanced">Prioridade: Equilibrado</option>
                  <option value="frugal">Prioridade: Economizar cota</option>
                  <option value="quality">Prioridade: Máxima qualidade</option>
                </select>
              </div>
            </div>

            <div id="archetype-guide-grid" class="p-grid-3"></div>

            <div id="bandit-evidence" class="p-sub p-stack">
              <div class="p-row-between">
                <div>
                  <div id="recommendations-hub" class="p-panel-title-sm">Selecione um tipo de tarefa acima</div>
                  <p id="recommendations-sub" class="p-section-sub">Comparativo de acerto de primeira e gasto médio no seu histórico.</p>
                </div>
                <span id="bandit-progress-badge" class="p-pill p-pill-ok">Aprendendo</span>
              </div>
              <div class="p-table-wrap">
                <table class="p-table">
                  <thead>
                    <tr>
                      <th>Modelo</th>
                      <th>Perfil</th>
                      <th>Acerto de 1ª</th>
                      <th>Cota por tarefa</th>
                      <th>Rendimento / ciclo 5h</th>
                    </tr>
                  </thead>
                  <tbody id="bandit-ranking-body" class="tabular"></tbody>
                </table>
              </div>
            </div>
          </section>

          <section class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h3 class="p-panel-title-sm">Mapa de eficiência · Custo × Taxa de acerto</h3>
                <p class="p-section-sub">Quanto mais para o canto superior esquerdo (menos cota, mais acerto), melhor o custo-benefício.</p>
              </div>
              <div class="p-row" style="gap:12px;font-size:12px;color:var(--ink-2)">
                <span><span style="color:var(--brand)">●</span> Agente único</span>
                <span><span style="color:var(--warn)">◆</span> Com subagentes</span>
                <span><span style="color:var(--pred)">▲</span> Vários agentes</span>
              </div>
            </div>
            <svg id="pareto-svg" viewBox="0 0 640 190" style="width:100%;height:190px;border-radius:12px;background:var(--surface-2);display:block" role="img" aria-label="Mapa de eficiência de custo por taxa de acerto"></svg>
          </section>
        </div>

        <!-- 2C: Previsão dos ciclos (2 painéis lado a lado como no mockup) -->
        <div class="p-subpanel" data-planejar-panel="runway" hidden>
          <div class="p-grid-2">
            <section class="p-panel p-stack">
              <div class="p-row-between">
                <div>
                  <h3 class="p-panel-title-sm">Autonomia até o reset (por conta e pool)</h3>
                  <p class="p-section-sub">A linha vertical indica o horário em que a cota renova.</p>
                </div>
                <span id="runway-status-pill" class="p-pill p-pill-ok">Estável</span>
              </div>
              <div id="runway-tracks-list" class="p-stack-lg"></div>
            </section>

            <section class="p-panel p-stack">
              <div>
                <h3 class="p-panel-title-sm">Sobra de cota e planos em andamento</h3>
                <p class="p-section-sub">Onde você tem cota parada perto de expirar e quanto falta nos seus planos atuais.</p>
              </div>
              <div id="runway-surplus-box" class="p-sub p-stack-sm"></div>
              <div class="p-stack-sm">
                <div style="font-size:12px;font-weight:600">Planos em andamento</div>
                <div id="pred-burndown-list" class="p-stack-sm"></div>
              </div>
            </section>
          </div>
        </div>

        <!-- 2D: Histórico de Análises IA & Auto-aprendizado Local -->
        <div class="p-subpanel p-stack" data-planejar-panel="ai_history" hidden>
          <section class="p-panel p-stack">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Histórico de análises com IA</h2>
                <p class="p-section-sub">Todas as análises feitas pelo refinador local/API. Avalie cada resultado para calibrar automaticamente o estimador local grátis.</p>
              </div>
              <button type="button" class="p-btn p-btn-sm" id="ai-hist-refresh-btn">Atualizar</button>
            </div>
            <div id="ai-hist-stats" class="p-kpi-grid"></div>
            <div id="ai-hist-list" class="p-stack-sm"></div>
          </section>
        </div>
      </div>
    `;
  }

  function setSubTab(ctx, subKey) {
    const root = ctx.root;
    if (!root) return;
    const target = subKey === 'models' || subKey === 'runway' || subKey === 'ai_history' ? subKey : 'sim';
    ctx.state.planejarSub = target;
    root.querySelectorAll('[data-planejar-sub]').forEach((btn) => {
      const active = btn.getAttribute('data-planejar-sub') === target;
      btn.classList.toggle('active', active);
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    root.querySelectorAll('[data-planejar-panel]').forEach((panel) => {
      panel.hidden = panel.getAttribute('data-planejar-panel') !== target;
    });
    if (target === 'ai_history') {
      _loadAiHistory(ctx, root);
    }
  }

  async function _loadAiHistory(ctx, root) {
    const listEl = root.querySelector('#ai-hist-list');
    if (!ctx.transport || !ctx.transport.listAiAnalyses) return;
    if (listEl && !ctx.state._aiHistoryLoaded) {
      listEl.innerHTML = '<div class="p-muted" style="font-size:12px">Carregando histórico de análises IA...</div>';
    }
    try {
      const data = await ctx.transport.listAiAnalyses(40);
      ctx.state.aiHistory = data || { items: [], stats: {} };
      ctx.state._aiHistoryLoaded = true;
      _renderAiHistory(ctx, root);
    } catch (_err) {
      if (listEl) listEl.innerHTML = '<div class="p-muted" style="font-size:12px">Não foi possível carregar o histórico de análises IA.</div>';
    }
  }

  function _renderAiHistory(ctx, root) {
    const core = ns.core;
    const data = (ctx.state && ctx.state.aiHistory) || { items: [], stats: {} };
    const st = data.stats || {};
    const items = Array.isArray(data.items) ? data.items : [];
    const statsEl = root.querySelector('#ai-hist-stats');
    const listEl = root.querySelector('#ai-hist-list');
    if (statsEl) {
      const okPct = st.total > 0 ? Math.round((Number(st.ok_count || 0) / Number(st.total)) * 100) : 0;
      statsEl.innerHTML = `
        <div class="p-kpi"><span class="p-kpi-lbl">Análises registradas</span><strong class="p-kpi-val">${Number(st.total || 0)}</strong><span class="p-diag-kpi-hint">${Number(st.ok_count || 0)} concluídas (${okPct}%)</span></div>
        <div class="p-kpi"><span class="p-kpi-lbl">Calibrando o estimador local</span><strong class="p-kpi-val" style="color:var(--ok)">${Number(st.calibrating_count || 0)}</strong><span class="p-diag-kpi-hint">${Number(st.calibrated_categories || 0)} categoria(s) ajustadas</span></div>
        <div class="p-kpi"><span class="p-kpi-lbl">Suas avaliações</span><strong class="p-kpi-val">${Number(st.positive_count || 0)} úteis · ${Number(st.negative_count || 0)} imprecisas</strong><span class="p-diag-kpi-hint">Votos negativos são excluídos da calibração</span></div>
      `;
    }
    if (!listEl) return;
    if (!items.length) {
      listEl.innerHTML = '<div class="p-empty">Nenhuma análise com IA registrada ainda. Clique em "Análise profunda com IA" na aba Testar antes de enviar para começar a alimentar o histórico e calibrar o estimador local.</div>';
      return;
    }
    listEl.innerHTML = items.map((it) => {
      const ok = it.status === 'ok';
      const lat = Number(it.latency_ms || 0) > 0 ? `${(Number(it.latency_ms) / 1000).toFixed(1)}s` : '';
      const diffTxt = (it.local_scale !== it.ai_scale || Math.round(it.local_steps) !== Math.round(it.ai_steps))
        ? `Local: ${it.local_scale} (~${Math.round(it.local_steps)}p) → IA: ${it.ai_scale} (~${Math.round(it.ai_steps)}p)`
        : `Alinhado: ${it.ai_scale} (~${Math.round(it.ai_steps)}p)`;
      const subs = Array.isArray(it.subtasks) ? it.subtasks : [];
      const rating = Number(it.user_rating || 0);
      return `
        <div class="p-sub p-stack-sm">
          <div class="p-row-between" style="flex-wrap:wrap;gap:6px">
            <div class="p-row" style="gap:6px;flex-wrap:wrap">
              <span class="p-pill ${ok ? 'p-pill-pred' : 'p-pill-warn'}">${ok ? core.esc(it.model || 'IA') : 'Fallback'}${lat ? ` · ${lat}` : ''}</span>
              <span class="p-pill p-pill-neutral">${core.esc(it.ai_category_label || it.ai_category || 'Geral')}</span>
              <span class="p-subtle" style="font-size:11.5px">${core.esc(diffTxt)}</span>
            </div>
            <span class="p-subtle tabular" style="font-size:11.5px">${core.fmtSpDateTime(it.created_at)}</span>
          </div>
          ${ok
            ? `<div style="font-size:12.5px">${core.esc(it.rationale || 'Classificação registrada.')}</div>
               ${subs.length ? `<div class="p-row" style="gap:5px;flex-wrap:wrap">${subs.slice(0, 5).map((s) => `<span class="p-pill p-pill-neutral" style="font-size:11px">${core.esc(s)}</span>`).join('')}</div>` : ''}`
            : `<div class="p-muted" style="font-size:12px">${core.esc(it.error_text || 'Falha ao consultar refinador.')}</div>`}
          <div class="p-row-between" style="flex-wrap:wrap;gap:6px;font-size:11.5px">
            <span class="p-muted">Modelo sugerido: <strong>${core.esc(core.modelLabel(it.recommended_model_id || ''))}</strong>${it.project_name ? ` · ${core.esc(it.project_name)}` : ''}</span>
            <div class="p-row-actions">
              <button type="button" class="p-btn p-btn-xs ${rating === 1 ? 'p-btn-primary' : ''}" data-ai-rate="${it.id}" data-ai-val="${rating === 1 ? 0 : 1}">Útil</button>
              <button type="button" class="p-btn p-btn-xs ${rating === -1 ? 'p-btn-danger' : 'p-btn-ghost'}" data-ai-rate="${it.id}" data-ai-val="${rating === -1 ? 0 : -1}">Imprecisa</button>
            </div>
          </div>
        </div>
      `;
    }).join('');
  }

  function _setSimMode(ctx, root, mode) {
    const m = mode === 'batch' || mode === 'concurrency' ? mode : 'single';
    ctx.state.simMode = m;
    root.querySelectorAll('[data-sim-mode]').forEach((b) => {
      const act = b.getAttribute('data-sim-mode') === m;
      b.classList.toggle('active', act);
      b.classList.toggle('is-active', act);
    });
    const elSingle = root.querySelector('#sim-input-single');
    const elBatch = root.querySelector('#sim-input-batch');
    const elConc = root.querySelector('#sim-input-concurrency');
    if (elSingle) elSingle.hidden = m !== 'single';
    if (elBatch) elBatch.hidden = m !== 'batch';
    if (elConc) elConc.hidden = m !== 'concurrency';
  }

  function _renderSimResult(ctx, root, data, mode) {
    const core = ns.core;
    const copy = ns.copy;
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
        return `<tr><td><strong>${label}</strong></td><td>${core.esc(baseMin)}</td><td>${core.esc(projMin)}</td><td>${breach}</td></tr>`;
      }).join('');
      box.innerHTML = `
        <div class="p-row-between"><strong>Impacto de +${Number(data.hypothetical_chat_count || 0)} chat(s) em paralelo</strong><span class="p-pill p-pill-pred">Simulação</span></div>
        <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Pool</th><th>Autonomia atual</th><th>Autonomia projetada</th><th>Risco antes do reset</th></tr></thead><tbody class="tabular">${rows}</tbody></table></div>
      `;
      return;
    }

    if (mode === 'batch' && Array.isArray(data.items)) {
      const totals = data.totals || {};
      const rawBatch = (root.querySelector('#sim-batch-text') || {}).value || '';
      const batchLines = rawBatch.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      const rows = data.items.map((it, idx) => {
        const lineText = batchLines[it.index ?? idx] || '';
        const labelText = it.prompt_preview || it.prompt_text || lineText || `Tarefa ${idx + 1}`;
        return `
        <tr>
          <td><strong>${core.esc(labelText)}</strong></td>
          <td>${core.esc(it.recommended_model_name || core.modelLabel(it.recommended_model_id || ''))}</td>
          <td>${core.fmtUsd(it.usd_p50 ?? 0)}</td>
          <td>${it.quota_5h_p50 != null ? `${Number(it.quota_5h_p50).toFixed(1)}%` : '—'}</td>
        </tr>
      `;
      }).join('');
      box.innerHTML = `
        <div class="p-row-between"><strong>Lote de ${data.items.length} tarefa(s) · Total: ${core.fmtUsd(totals.usd_p50 || 0)}${totals.quota_5h_p50 != null ? ` (~${Number(totals.quota_5h_p50).toFixed(1)}% cota 5h)` : ''}</strong><span class="p-pill p-pill-ok">Pronto</span></div>
        <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Tarefa</th><th>Modelo sugerido</th><th>Custo est.</th><th>Impacto 5h</th></tr></thead><tbody class="tabular">${rows}</tbody></table></div>
      `;
      return;
    }

    const state = (ctx && ctx.state) || {};
    const activeAcc = core.accountLabel(state, state.active_account_id);
    const models = Array.isArray(data.models) ? data.models : [];
    const recId = data.recommended_model_id || '';
    const recObj = models.find((m) => (m.model_id || m.model) === recId) || models[0] || {};
    const recPool = recObj.pool || (root.querySelector('#sim-pool-sel') || {}).value || 'gemini';
    const activeWins = core.getAccountQuotaWindows(state, state.active_account_id, recPool);
    const curQuota = activeWins.win5h && activeWins.win5h.estimated_remaining_pct != null ? Number(activeWins.win5h.estimated_remaining_pct) : 100;
    const recName = data.recommended_model_name || recObj.display_name || core.modelLabel(recId);
    const q50 = Number(recObj.quota_5h_p50 ?? 0);
    const q85 = Number(recObj.quota_5h_p85 ?? (q50 * 1.6));
    const afterQuota = Math.max(0, curQuota - q50);
    const fpRaw = recObj.predicted_success_pct ?? recObj.first_pass_rate;
    const fpPct = fpRaw != null ? Math.round(Number(fpRaw) <= 1 ? Number(fpRaw) * 100 : Number(fpRaw)) : 90;
    const safeToRun = afterQuota >= 15;

    const rowsHtml = models.slice(0, 6).map((m) => {
      const mId = m.model_id || '';
      const isRec = Boolean(m.recommended) || (recId && mId === recId);
      const mQ50 = Number(m.quota_5h_p50 ?? 0);
      const mQ85 = Number(m.quota_5h_p85 ?? (mQ50 * 1.6));
      const mFpRaw = m.predicted_success_pct ?? m.first_pass_rate;
      const mFp = mFpRaw != null ? Math.round(Number(mFpRaw) <= 1 ? Number(mFpRaw) * 100 : Number(mFpRaw)) : 85;
      let verdictHtml = '<span class="p-pill p-pill-neutral">Alternativa</span>';
      const activePrio = String(data.priority_profile || (state.settings && state.settings.lambdaProfile) || 'auto').toLowerCase();
      const recLabel = activePrio === 'auto'
        ? 'Melhor escolha (Auto)'
        : activePrio === 'frugal' || activePrio === 'economic'
          ? 'Mais econômico'
          : (activePrio === 'quality' || activePrio === 'max_quality' ? 'Máxima precisão' : 'Melhor custo-benefício');
      if (isRec) {
        verdictHtml = `<span class="p-pill p-pill-brand">${recLabel}</span>`;
      } else if (mFp < 78) {
        verdictHtml = '<span class="p-pill p-pill-warn">Risco de retrabalho</span>';
      } else if (q50 > 0 && mQ50 > q50 * 1.25) {
        verdictHtml = `<span class="p-pill p-pill-neutral">Custa ${(mQ50 / q50).toFixed(1)}x mais</span>`;
      } else if (q50 > 0 && mQ50 < q50 * 0.85) {
        verdictHtml = '<span class="p-pill p-pill-ok">Mais barato</span>';
      }
      const fpColor = mFp >= 88 ? 'var(--ok)' : mFp < 78 ? 'var(--warn)' : 'var(--ink)';
      return `
        <tr>
          <td>${isRec ? `<strong>${core.esc(m.display_name || core.modelLabel(mId))}</strong>` : core.esc(m.display_name || core.modelLabel(mId))}</td>
          <td class="p-muted">${core.esc(copy.humanizeTier(m.tier || 'T2'))}</td>
          <td>${isRec ? `<strong>${mQ50.toFixed(1)}%</strong>` : `${mQ50.toFixed(1)}%`}</td>
          <td class="p-muted">${mQ85.toFixed(1)}%</td>
          <td style="color:${fpColor};font-weight:600">${mFp}%</td>
          <td>${verdictHtml}</td>
        </tr>
      `;
    }).join('');

    const clsInfo = (data && data.classification) || {};
    const refStatus = String(data.refiner_status || clsInfo.refiner_status || 'not_requested');
    const refError = String(data.refiner_error || clsInfo.refiner_error || '');
    const refModel = String(clsInfo.refiner_model || '');
    const refLatMs = Number(clsInfo.refiner_latency_ms || 0);
    const refSubtasks = Array.isArray(clsInfo.subtasks) ? clsInfo.subtasks : [];
    const refRationale = String(clsInfo.rationale || '').trim();
    let aiAnalysisHtml = '';
    if (refStatus === 'ok') {
      const metaParts = [
        clsInfo.category_label || copy.humanizeArchetype(clsInfo.inferred_archetype || ''),
        clsInfo.complexity_scale ? `Escala ${clsInfo.complexity_scale}` : '',
        clsInfo.estimated_steps ? `~${Math.round(Number(clsInfo.estimated_steps))} passos` : '',
      ].filter(Boolean).join(' · ');
      aiAnalysisHtml = `
        <div class="p-panel p-panel-compact p-stack-sm" style="border-color:var(--pred-border)">
          <div class="p-row-between" style="flex-wrap:wrap;gap:6px">
            <span class="p-pill p-pill-pred">Análise com IA${refModel ? ` · ${core.esc(refModel)}` : ''}${refLatMs > 0 ? ` (${(refLatMs / 1000).toFixed(1)}s)` : ''}</span>
            <span class="p-subtle" style="font-size:12px">${core.esc(metaParts)}</span>
          </div>
          ${refRationale ? `<div style="font-size:12.5px">${core.esc(refRationale)}</div>` : ''}
          ${refSubtasks.length ? `<div class="p-row" style="gap:6px;flex-wrap:wrap">${refSubtasks.slice(0, 6).map((st) => `<span class="p-pill p-pill-neutral">${core.esc(st)}</span>`).join('')}</div>` : ''}
        </div>
      `;
    } else if (refStatus === 'disabled' || refStatus === 'fallback') {
      aiAnalysisHtml = `
        <div class="p-panel p-panel-compact" style="border-color:var(--warn);font-size:12px">
          <strong style="color:var(--warn)">${refStatus === 'disabled' ? 'Análise com IA desativada' : 'IA indisponível — estimativa local usada'}:</strong>
          <span class="p-muted"> ${core.esc(refError || 'Ative ou teste o provedor em Ajustes → Análise profunda com IA.')}</span>
        </div>
      `;
    } else if (clsInfo.classifier_mode === 'ai_memory' || clsInfo.classifier_mode === 'local_ai_calibrated') {
      const calN = Number(clsInfo.local_calibrated_from_ai_count || 0);
      const badgeTxt = clsInfo.classifier_mode === 'ai_memory'
        ? 'Memória IA (0 tokens · reutilizado do histórico)'
        : `Estimador local calibrado por ${calN} análise(s) IA`;
      aiAnalysisHtml = `
        <div class="p-panel p-panel-compact" style="border-color:var(--ok);font-size:12px">
          <span class="p-pill p-pill-ok">${core.esc(badgeTxt)}</span>
          ${refRationale ? `<div style="margin-top:6px;font-size:12.5px">${core.esc(refRationale)}</div>` : ''}
        </div>
      `;
    }

    box.innerHTML = `
      ${aiAnalysisHtml}
      <div class="p-row-between">
        <div>
          <div class="p-subtle" style="font-size:12px">Recomendação para esta tarefa</div>
          <div style="font-size:14px;font-weight:600;margin-top:2px">
            Usar <span style="color:var(--brand-ink)">${core.esc(recName)}</span> na conta ${core.esc(activeAcc)} · ${safeToRun ? 'cabe com folga antes do reset' : 'considere aliviar ou trocar de conta'}
          </div>
          ${data.auto_summary ? `<div class="p-subtle" style="font-size:11.5px;margin-top:3px">${core.esc(data.auto_summary)}</div>` : ''}
        </div>
        <span class="p-pill ${safeToRun ? 'p-pill-ok' : 'p-pill-warn'}">${safeToRun ? 'Seguro para rodar' : 'Atenção de cota'}</span>
      </div>
      <div class="p-grid-3" style="gap:10px">
        <div class="p-panel p-panel-compact">
          <div class="p-subtle" style="font-size:12px">Custo esperado na cota 5h</div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px">${q50.toFixed(1)}% <span class="p-subtle" style="font-size:12px;font-weight:400">até ${q85.toFixed(1)}% se complicar</span></div>
        </div>
        <div class="p-panel p-panel-compact">
          <div class="p-subtle" style="font-size:12px">Cota depois de rodar</div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px">${afterQuota.toFixed(1)}% <span style="font-size:12px;font-weight:400;color:${safeToRun ? 'var(--ok)' : 'var(--warn)'}">${safeToRun ? 'folga confortável' : 'perto do limite'}</span></div>
        </div>
        <div class="p-panel p-panel-compact">
          <div class="p-subtle" style="font-size:12px">Chance de acertar de 1ª</div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px;color:${fpPct >= 85 ? 'var(--ok)' : 'var(--warn)'}">${fpPct}%</div>
        </div>
      </div>
      ${rowsHtml ? `
        <div class="p-table-wrap">
          <table class="p-table">
            <thead><tr><th>Modelo</th><th>Perfil</th><th>Custo típico</th><th>Se complicar</th><th>Acerto 1ª</th><th>Veredito</th></tr></thead>
            <tbody class="tabular">${rowsHtml}</tbody>
          </table>
        </div>
      ` : ''}
    `;
  }

  function _renderParetoSvg(root, points) {
    const core = ns.core;
    const svg = root.querySelector('#pareto-svg');
    if (!svg) return;
    const list = Array.isArray(points) ? points.filter((p) => Number.isFinite(Number(p.avg_cost_usd)) && Number.isFinite(Number(p.accuracy_pct))) : [];
    if (!list.length) {
      svg.innerHTML = `<text x="320" y="98" text-anchor="middle" fill="var(--ink-3)" font-size="13">Sem amostras suficientes ainda para traçar o mapa.</text>`;
      return;
    }

    const padL = 54, padR = 25, padT = 20, padB = 35;
    const w = 640 - padL - padR;
    const h = 190 - padT - padB;
    const maxCost = Math.max(0.05, ...list.map((p) => Number(p.avg_cost_usd || 0)));

    const dots = list.map((p) => {
      const cost = Number(p.avg_cost_usd || 0);
      const acc = Math.max(0, Math.min(100, Number(p.accuracy_pct || 0)));
      const cx = padL + 10 + (cost / maxCost) * (w - 90);
      const cy = padT + (1 - acc / 100) * (h - 10);
      const label = `${String(p.model || '').slice(0, 18)} (${Math.round(acc)}%)`;
      const fill = p.recommended ? 'var(--brand)' : 'var(--ok)';
      return `
        <g>
          <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${p.recommended ? 7 : 5.5}" fill="${fill}" opacity="${p.recommended ? '1' : '0.82'}" />
          <text x="${(cx + 10).toFixed(1)}" y="${(cy + 4).toFixed(1)}" fill="${p.recommended ? 'var(--ink)' : 'var(--ink-2)'}" font-size="12" font-weight="${p.recommended ? '600' : '400'}">${core.esc(label)}</text>
        </g>
      `;
    }).join('');

    svg.innerHTML = `
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + h}" stroke="currentColor" stroke-opacity="0.16" />
      <line x1="${padL}" y1="${padT + h}" x2="615" y2="${padT + h}" stroke="currentColor" stroke-opacity="0.16" />
      <line x1="${padL}" y1="60" x2="615" y2="60" stroke="currentColor" stroke-opacity="0.08" stroke-dasharray="4 4" />
      <line x1="${padL}" y1="108" x2="615" y2="108" stroke="currentColor" stroke-opacity="0.08" stroke-dasharray="4 4" />
      <rect x="58" y="22" width="220" height="58" rx="10" fill="var(--ok-soft)" opacity="0.72" />
      <text x="68" y="39" fill="var(--ok)" font-size="12" font-weight="600">Zona ideal (barato + confiável)</text>
      <text x="58" y="177" fill="var(--ink-3)" font-size="12">Menor custo de cota → Maior custo</text>
      <text x="14" y="92" fill="var(--ink-3)" font-size="12" transform="rotate(-90 16 92)">Acerto 1ª</text>
      ${dots}
    `;
  }

  function _renderModelsGuide(ctx, root, globalState) {
    const core = ns.core;
    const copy = ns.copy;
    const grid = root.querySelector('#archetype-guide-grid');
    const tbody = root.querySelector('#bandit-ranking-body');
    const hub = root.querySelector('#recommendations-hub');
    const sub = root.querySelector('#recommendations-sub');
    const badge = root.querySelector('#bandit-progress-badge');
    const prioSel = root.querySelector('#models-priority-sel');
    const simPrioSel = root.querySelector('#sim-priority-sel');
    if (globalState && globalState.settings && globalState.settings.lambdaProfile) {
      const lp = String(globalState.settings.lambdaProfile).toLowerCase();
      const uiLp = lp === 'economic' ? 'frugal' : (lp === 'max_quality' ? 'quality' : lp);
      if (prioSel) prioSel.value = uiLp;
      if (simPrioSel) simPrioSel.value = uiLp;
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
      const rankingsList = Array.isArray(g.rankings) ? g.rankings : null;
      const sumRankSamples = rankingsList
        ? rankingsList.reduce((acc, r) => acc + Number(r.direct_samples ?? r.arm_samples ?? r.task_count ?? r.samples ?? 0), 0)
        : 0;
      const totalSamples = Number(g.category_total_samples ?? (sumRankSamples > 0 ? sumRankSamples : (g.arm_samples ?? g.samples ?? 0)));
      const fpRaw = g.predicted_success_pct ?? g.success_rate_pct ?? g.first_pass_rate;
      const hitPct = fpRaw != null ? Math.round(Number(fpRaw) <= 1 ? Number(fpRaw) * 100 : Number(fpRaw)) : null;
      const modelId = g.recommended_model_id || g.recommended_model || g.model || '';
      const recRank = rankingsList ? rankingsList.find((r) => r.model_id === modelId) : null;
      return {
        key,
        label: g.category_label || meta.label || copy.humanizeArchetype(key),
        tier: g.recommended_tier || g.tier || 'T2',
        modelId,
        displayModel: (recRank && recRank.arm_kind === 'orchestrator' && recRank.display_label)
          ? recRank.display_label.replace(/^Orchestrator\s*\(/i, 'Orquestrador (')
          : (core.modelLabel(modelId) || 'Automático'),
        samples: totalSamples,
        quotaPerTask: g.estimated_quota_5h_per_unit_pct ?? g.estimated_quota_5h_per_task_pct ?? (recRank && recRank.quota_5h_per_unit_pct),
        hitPct,
        rankings: rankingsList,
      };
    });

    const selectedKey = ctx.state.selectedArchetype || (guides[0] && guides[0].key) || '';
    if (grid) {
      if (!guides.length) {
        grid.innerHTML = `<div class="p-empty">Continue usando os agentes para montar seu guia personalizado por tipo de tarefa.</div>`;
      } else {
        grid.innerHTML = guides.slice(0, 9).map((g) => {
          const isSel = g.key === selectedKey;
          const qTxt = g.quotaPerTask != null && Number(g.quotaPerTask) > 0
            ? `~${Number(g.quotaPerTask).toFixed(1)}% / tarefa`
            : copy.humanizeTier(g.tier);
          const hitTxt = g.hitPct != null ? `${g.hitPct}% acerto 1ª` : copy.humanizeTier(g.tier);
          const hitColor = g.hitPct == null ? 'var(--ok)' : (g.hitPct >= 85 ? 'var(--ok)' : (g.hitPct >= 75 ? 'var(--warn)' : 'var(--danger)'));
          return `
            <button type="button" class="p-rec-card ${isSel ? 'selected is-active' : ''}" data-select-archetype="${core.esc(g.key)}">
              <div class="p-row-between">
                <span class="p-muted" style="font-size:12px;font-weight:500">${core.esc(g.label)}</span>
                <span class="p-subtle tabular" style="font-size:12px">${g.samples} tarefas</span>
              </div>
              <div style="font-size:14px;font-weight:600">${core.esc(g.displayModel)}</div>
              <div class="p-row-between tabular" style="font-size:12px">
                <span style="color:${hitColor};font-weight:600">${core.esc(hitTxt)}</span>
                <span class="p-muted">${core.esc(qTxt)}</span>
              </div>
            </button>
          `;
        }).join('');
      }
    }

    const activeGuide = guides.find((g) => g.key === selectedKey) || guides[0] || null;
    const matrix = Array.isArray(globalState && globalState.archetype_matrix) ? globalState.archetype_matrix : [];
    let rows = [];
    if ((detail === 'task' || detail === 'stage') && activeGuide && Array.isArray(activeGuide.rankings) && activeGuide.rankings.length) {
      rows = activeGuide.rankings;
    } else {
      rows = activeGuide ? matrix.filter((r) => r.task_archetype === activeGuide.key) : [];
    }
    if (!rows.length) {
      const byModel = {};
      matrix.forEach((r) => {
        const mid = r.model_id || '';
        if (!mid) return;
        if (!byModel[mid]) byModel[mid] = { model_id: mid, tier: r.tier || 'T2', task_count: 0, fp_sum: 0, usd_sum: 0, q_sum: 0 };
        const cnt = Number(r.task_count || 0);
        byModel[mid].task_count += cnt;
        byModel[mid].fp_sum += Number(r.first_pass_rate || 0) * cnt;
        byModel[mid].usd_sum += Number(r.avg_usd || 0) * cnt;
        byModel[mid].q_sum += Number(r.avg_quota_5h_pct || 0) * cnt;
      });
      rows = Object.keys(byModel).map((mid) => {
        const a = byModel[mid];
        const d = Math.max(1, a.task_count);
        return { model_id: mid, tier: a.tier, task_count: a.task_count, first_pass_rate: a.fp_sum / d, avg_usd: a.usd_sum / d, avg_quota_5h_pct: a.q_sum / d };
      });
    }

    const ranking = rows.map((r, idx) => {
      const mid = r.model_id || '';
      const fpRaw = r.success_rate_pct ?? r.predicted_success_pct ?? r.success_rate ?? r.first_pass_rate;
      const fpNum = fpRaw != null ? Number(fpRaw) : 0;
      const accuracyPct = fpNum > 0 && fpNum <= 1 ? fpNum * 100 : fpNum;
      const qPct = Number(
        r.quota_5h_per_unit_pct
        ?? r.estimated_quota_5h_per_unit_pct
        ?? r.estimated_quota_5h_per_task_pct
        ?? r.avg_quota_5h_pct
        ?? 0
      );
      const avgUsd = Number(r.unit_usd ?? r.avg_usd ?? 0);
      const samples = Number(r.direct_samples ?? r.arm_samples ?? r.task_count ?? r.samples ?? 0);
      const isOrch = r.arm_kind === 'orchestrator' || mid.indexOf('orch:') === 0;
      let modelTitle = core.modelLabel(mid);
      if (isOrch) {
        const parts = mid.replace(/^orch:/i, '').split('+');
        if (parts.length === 2) {
          modelTitle = `Orquestrador (${core.modelLabel(parts[0])} → ${core.modelLabel(parts[1])})`;
        } else if (r.display_label) {
          modelTitle = String(r.display_label).replace(/^Orchestrator/i, 'Orquestrador');
        }
      }
      return {
        model: modelTitle,
        tier: r.tier || 'T2',
        tierLabel: isOrch ? 'Orquestrador' : copy.humanizeTier(r.tier || 'T2'),
        accuracy_pct: accuracyPct,
        avg_cost_usd: avgUsd,
        quota_pct: qPct,
        tasks_per_cycle: qPct > 0 ? Math.round(100 / qPct) : null,
        samples,
        isWarmStart: Boolean(r.is_warm_start) || samples === 0,
        score: Number(r.score ?? (100 - idx)),
        recommended: Boolean(activeGuide && activeGuide.modelId && mid === activeGuide.modelId),
      };
    }).sort((a, b) => {
      if (a.recommended !== b.recommended) return a.recommended ? -1 : 1;
      if (a.isWarmStart !== b.isWarmStart) return a.isWarmStart ? 1 : -1;
      return b.score - a.score;
    });

    if (hub) {
      hub.innerHTML = activeGuide
        ? `${core.esc(activeGuide.label)} → Recomendado: <span style="color:var(--brand-ink)">${core.esc(activeGuide.displayModel)}</span>`
        : 'Comparativo geral dos modelos usados recentemente';
    }
    if (sub) {
      sub.textContent = 'Comparativo real de taxa de acerto de primeira, impacto na cota de 5h e rendimento por ciclo.';
    }
    if (badge) {
      const totalSamples = ranking.reduce((acc, r) => acc + r.samples, 0);
      badge.className = `p-pill ${totalSamples >= 15 ? 'p-pill-ok' : 'p-pill-neutral'}`;
      badge.textContent = totalSamples >= 15 ? `Base confiável (${totalSamples} tarefas)` : `Aprendendo (${totalSamples} tarefas)`;
    }
    if (tbody) {
      if (!ranking.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="p-subtle">Sem dados comparativos suficientes ainda.</td></tr>`;
      } else {
        tbody.innerHTML = ranking.map((r) => {
          const accRound = Math.round(r.accuracy_pct);
          const accColor = r.samples === 0
            ? 'var(--ink-3)'
            : (accRound >= 85 ? 'var(--ok)' : (accRound >= 75 ? 'var(--warn)' : 'var(--danger)'));
          const accText = accRound > 0
            ? `${accRound}%${r.samples === 0 ? ' (est.)' : ''}`
            : '—';
          const costCell = r.quota_pct > 0
            ? `<span title="Equivalente estimado: ${core.esc(core.fmtUsd(r.avg_cost_usd))}">${r.quota_pct.toFixed(1)}%</span>`
            : (r.avg_cost_usd > 0 ? core.fmtUsd(r.avg_cost_usd) : '—');
          const yieldCell = r.tasks_per_cycle
            ? `~${r.tasks_per_cycle} tarefas · ${r.samples > 0 ? `${r.samples} amostras` : 'estimado'}`
            : (r.samples > 0 ? `${r.samples} amostras` : 'estimado');
          return `
            <tr${r.samples === 0 ? ' style="opacity:0.72"' : ''}>
              <td><strong>${core.esc(r.model)}</strong> ${r.recommended ? '<span class="p-pill p-pill-brand">Recomendado</span>' : ''}</td>
              <td class="p-muted">${core.esc(r.tierLabel)}</td>
              <td style="color:${accColor};font-weight:600">${core.esc(accText)}</td>
              <td>${costCell}</td>
              <td class="p-muted">${core.esc(yieldCell)}</td>
            </tr>
          `;
        }).join('');
      }
    }

    _renderParetoSvg(root, ranking);
  }

  function _renderRunway(root, globalState) {
    const core = ns.core;
    const copy = ns.copy;
    const tracksEl = root.querySelector('#runway-tracks-list');
    const plansEl = root.querySelector('#pred-burndown-list');
    const surplusEl = root.querySelector('#runway-surplus-box');
    const statusPill = root.querySelector('#runway-status-pill');

    const accounts = Array.isArray(globalState && globalState.accounts) ? globalState.accounts : [];
    const activeId = (globalState && globalState.active_account_id) || '';
    const predRunway = (globalState && globalState.predictions && globalState.predictions.runway_by_pool) || {};

    let warnings = 0;
    if (tracksEl) {
      if (!accounts.length) {
        tracksEl.innerHTML = `<div class="p-empty">Cadastre suas contas para ver a previsão de cada ciclo.</div>`;
      } else {
        const orderedAccounts = accounts.slice().sort((a, b) => {
          const aId = a.id || a.account_id || '';
          const bId = b.id || b.account_id || '';
          if (aId === activeId) return -1;
          if (bId === activeId) return 1;
          return 0;
        });
        const trackItems = [];
        orderedAccounts.forEach((acc, accIdx) => {
          const accId = acc.id || acc.account_id || '';
          const accName = acc.label || acc.name || accId;
          const isActive = accId === activeId;
          const wins = core.getAccountQuotaWindows(globalState, accId, 'gemini');
          const win5h = wins.win5h || {};
          const winWk = wins.winWeekly || {};
          const hasWk = winWk.estimated_remaining_pct != null;
          const wkPct = hasWk ? Math.max(0, Math.min(100, Number(winWk.estimated_remaining_pct))) : null;
          const wkReset = copy.humanizeReset(winWk);
          const blockedByWk = Boolean(win5h.blocked_by_weekly) || (wkPct != null && wkPct <= 0);
          const pct = blockedByWk ? 0 : (win5h.estimated_remaining_pct != null ? Math.max(0, Math.min(100, Number(win5h.estimated_remaining_pct))) : 0);
          const rw = isActive ? (predRunway.gemini || {}) : {};
          const rwInfo = copy.humanizeRunway(rw, win5h);
          const resetInfo = copy.humanizeReset(win5h);

          let status5hText = '';
          let fillColor = 'var(--ok)';
          if (blockedByWk) {
            warnings++;
            fillColor = 'var(--danger)';
            status5hText = `Bloqueada pela semanal · ${wkReset.text || 'Sem cota'}`;
          } else if (pct <= 0) {
            warnings++;
            fillColor = 'var(--danger)';
            status5hText = `Esgotada (0%) · ${resetInfo.text}`;
          } else {
            if (rwInfo.tone === 'warn' || rwInfo.tone === 'danger') warnings++;
            fillColor = rwInfo.tone === 'danger' ? 'var(--danger)' : rwInfo.tone === 'warn' ? 'var(--warn)' : 'var(--ok)';
            status5hText = `${rwInfo.text} · ${isActive ? resetInfo.text : 'Pronta de reserva'}`;
          }

          const hoursLeft = Number(rw.hours_to_reset);
          const markerLeft = !blockedByWk && Number.isFinite(hoursLeft) && hoursLeft > 0 ? Math.max(12, Math.min(94, 100 - (hoursLeft / 5) * 100)) : 0;
          const hintHtml = blockedByWk
            ? `<div class="p-subtle">Semanal zerada — o ciclo de 5h fica indisponível até o reset semanal.</div>`
            : ((isActive && (rwInfo.tone === 'warn' || rwInfo.tone === 'danger'))
              ? `<div class="p-subtle">Acaba antes do reset se mantiver o ritmo pesado. Alternativa: Claude/GPT ou outra conta reserva.</div>`
              : '');

          if (accIdx > 0) {
            trackItems.push(`<div class="p-divider" style="margin:2px 0"></div>`);
          }

          trackItems.push(`
            <div class="p-stack-sm" style="font-size:12px">
              <div class="p-row-between">
                <strong>${core.esc(accName)} · Gemini 5h${isActive ? ' <span class="p-subtle" style="font-weight:400">(ativa)</span>' : ''}</strong>
                <span class="tabular" style="color:${fillColor};font-weight:600">${core.esc(status5hText)}</span>
              </div>
              <div class="p-runway-track">
                <div class="p-runway-bar" style="width:${pct}%;background:${fillColor}"></div>
                ${markerLeft > 0 ? `<div class="p-runway-marker" style="left:${markerLeft.toFixed(0)}%" title="Horário estimado de renovação"></div>` : ''}
              </div>
              ${hintHtml}
            </div>
          `);

          const cgWins = core.getAccountQuotaWindows(globalState, accId, 'claude_gpt');
          const cgWin5h = cgWins.win5h || {};
          if (isActive && (cgWin5h.estimated_remaining_pct != null || predRunway.claude_gpt)) {
            const cgBlocked = blockedByWk || Boolean(cgWin5h.blocked_by_weekly);
            const cgPct = cgBlocked ? 0 : (cgWin5h.estimated_remaining_pct != null ? Math.max(0, Math.min(100, Number(cgWin5h.estimated_remaining_pct))) : 0);
            const cgRw = predRunway.claude_gpt || {};
            const cgRwInfo = copy.humanizeRunway(cgRw, cgWin5h);
            const cgResetInfo = copy.humanizeReset(cgWin5h);
            let cgColor = 'var(--ok)';
            let cgStatusText = '';
            if (cgBlocked) {
              cgColor = 'var(--danger)';
              cgStatusText = `Bloqueada pela semanal · ${wkReset.text || 'Sem cota'}`;
            } else if (cgPct <= 0) {
              warnings++;
              cgColor = 'var(--danger)';
              cgStatusText = `Esgotada (0%) · ${cgResetInfo.text}`;
            } else {
              if (cgRwInfo.tone === 'warn' || cgRwInfo.tone === 'danger') warnings++;
              cgColor = cgRwInfo.tone === 'danger' ? 'var(--danger)' : cgRwInfo.tone === 'warn' ? 'var(--warn)' : 'var(--ok)';
              cgStatusText = `${cgRwInfo.text} · ${cgResetInfo.text}`;
            }
            const cgHours = Number(cgRw.hours_to_reset);
            const cgMarker = !cgBlocked && Number.isFinite(cgHours) && cgHours > 0 ? Math.max(12, Math.min(94, 100 - (cgHours / 5) * 100)) : 0;
            trackItems.push(`
              <div class="p-stack-sm" style="font-size:12px">
                <div class="p-row-between">
                  <strong>${core.esc(accName)} · Claude/GPT 5h</strong>
                  <span class="tabular" style="color:${cgColor};font-weight:600">${core.esc(cgStatusText)}</span>
                </div>
                <div class="p-runway-track">
                  <div class="p-runway-bar" style="width:${cgPct}%;background:${cgColor}"></div>
                  ${cgMarker > 0 ? `<div class="p-runway-marker" style="left:${cgMarker.toFixed(0)}%" title="Horário estimado de renovação"></div>` : ''}
                </div>
              </div>
            `);
          }

          // Weekly track shown for EVERY account (not only active)
          if (hasWk) {
            const wkDays = isActive ? Number(rw.weekly_days_to_exhaust_p50 || 0) : 0;
            const wkDur = wkPct <= 0
              ? 'Esgotada (0%)'
              : (wkDays > 0 ? `Dura ~${wkDays.toFixed(1)}d (${Math.round(wkPct)}%)` : `${Math.round(wkPct)}% restante`);
            const wkHours = isActive
              ? Number(rw.weekly_hours_to_reset)
              : (Number.isFinite(Number(winWk.reset_remaining_sec)) ? Number(winWk.reset_remaining_sec) / 3600 : NaN);
            const wkMarker = Number.isFinite(wkHours) && wkHours > 0 ? Math.max(5, Math.min(95, 100 - (wkHours / 168) * 100)) : 0;
            if (wkPct > 0 && wkPct <= 20) warnings++;
            const wkTextColor = wkPct <= 0 ? 'var(--danger)' : (wkPct <= 20 ? 'var(--warn)' : 'var(--ok)');
            const wkBarColor = wkPct <= 0 ? 'var(--danger)' : (wkPct <= 20 ? 'var(--warn)' : 'var(--brand)');
            trackItems.push(`
              <div class="p-stack-sm" style="font-size:12px">
                <div class="p-row-between">
                  <strong>${core.esc(accName)} · Semanal</strong>
                  <span class="tabular" style="color:${wkTextColor};font-weight:600">${core.esc(wkDur)} · ${core.esc(wkReset.text)}</span>
                </div>
                <div class="p-runway-track">
                  <div class="p-runway-bar" style="width:${wkPct}%;background:${wkBarColor}"></div>
                  ${wkMarker > 0 ? `<div class="p-runway-marker" style="left:${wkMarker.toFixed(0)}%" title="Renovação semanal"></div>` : ''}
                </div>
              </div>
            `);
          } else {
            trackItems.push(`
              <div class="p-stack-sm" style="font-size:12px">
                <div class="p-row-between">
                  <strong>${core.esc(accName)} · Semanal</strong>
                  <span class="tabular p-subtle" style="font-weight:600">A calibrar</span>
                </div>
                <div class="p-runway-track">
                  <div class="p-runway-bar" style="width:0%;background:var(--border-strong)"></div>
                </div>
              </div>
            `);
          }
        });
        tracksEl.innerHTML = trackItems.join('');
      }
    }

    if (statusPill) {
      statusPill.className = `p-pill ${warnings > 0 ? 'p-pill-warn' : 'p-pill-ok'}`;
      statusPill.textContent = warnings > 0 ? `${warnings} atenção` : 'Estável';
    }

    if (surplusEl) {
      const activeGemWins = core.getAccountQuotaWindows(globalState, activeId, 'gemini');
      const activeWk = activeGemWins.winWeekly || {};
      const activeWkBlocked = Boolean(activeGemWins.win5h && activeGemWins.win5h.blocked_by_weekly)
        || (activeWk.estimated_remaining_pct != null && Number(activeWk.estimated_remaining_pct) <= 0);
      const cgWins = core.getAccountQuotaWindows(globalState, activeId, 'claude_gpt');
      const cgBlocked = activeWkBlocked || Boolean(cgWins.win5h && cgWins.win5h.blocked_by_weekly);
      const cgPct = cgBlocked ? 0 : (cgWins.win5h && cgWins.win5h.estimated_remaining_pct != null ? Math.round(Number(cgWins.win5h.estimated_remaining_pct)) : 100);
      const activeName = core.accountLabel(globalState, activeId);
      if (cgBlocked) {
        const readyBackup = accounts.find((a) => {
          const id = a.id || a.account_id || '';
          if (id === activeId) return false;
          const w = core.getAccountQuotaWindows(globalState, id, 'gemini');
          const w5 = w.win5h || {};
          const wWk = w.winWeekly || {};
          const wkZero = wWk.estimated_remaining_pct != null && Number(wWk.estimated_remaining_pct) <= 0;
          return !w5.blocked_by_weekly && !wkZero && Number(w5.estimated_remaining_pct || 0) > 10;
        });
        const backupMsg = readyBackup
          ? `Alternativa disponível: <strong style="color:var(--ink)">${core.esc(readyBackup.label || readyBackup.name || readyBackup.id)}</strong>.`
          : 'Nenhuma conta reserva com cota semanal disponível no momento.';
        surplusEl.innerHTML = `
          <div class="p-row-between">
            <span style="font-size:12px;font-weight:600">Cota semanal esgotada</span>
            <span class="p-pill p-pill-danger">Bloqueada</span>
          </div>
          <p class="p-muted" style="margin:0;font-size:12px;line-height:1.5">
            A conta <strong style="color:var(--ink)">${core.esc(activeName)}</strong> está com a cota semanal zerada, bloqueando o ciclo de 5h. ${backupMsg}
          </p>
        `;
      } else {
        surplusEl.innerHTML = `
          <div class="p-row-between">
            <span style="font-size:12px;font-weight:600">Cota sobrando antes do reset</span>
            <span class="p-pill p-pill-ok">Oportunidade</span>
          </div>
          <p class="p-muted" style="margin:0;font-size:12px;line-height:1.5">
            O pool <strong style="color:var(--ink)">Claude / GPT</strong> de ${core.esc(activeName)} está em <strong style="color:var(--ink)">${cgPct}%</strong>. Use esse espaço em revisões complexas sem encostar no pool Gemini.
          </p>
        `;
      }
    }

    if (plansEl) {
      const plans = Array.isArray(globalState && globalState.predictions && globalState.predictions.active_plans_burndown)
        ? globalState.predictions.active_plans_burndown
        : [];
      if (!plans.length) {
        plansEl.innerHTML = `<div class="p-empty">Nenhum plano ativo detectado no momento.</div>`;
      } else {
        plansEl.innerHTML = plans.map((pl) => {
          const remSteps = Number(pl.remaining_steps_count || 0);
          const estPct = Number(pl.total_remaining_plan_pct_p50 || 0);
          const barW = Math.max(12, Math.min(100, 100 - remSteps * 15));
          return `
            <div class="p-sub p-stack-sm">
              <div class="p-row-between" style="font-size:12px">
                <strong>${core.esc(pl.chat_label || pl.project_scope || 'Plano em andamento')}</strong>
                <span class="p-muted tabular">${remSteps} etapa(s) restante(s) · est. ~${estPct.toFixed(1)}% cota</span>
              </div>
              <div class="p-bar p-bar-sm"><div class="p-bar-fill p-fill-brand" style="width:${barW}%"></div></div>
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
          const act = b === detailBtn;
          b.classList.toggle('active', act);
          b.classList.toggle('is-active', act);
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

      if (ev.target.closest('#ai-hist-refresh-btn')) {
        _loadAiHistory(ctx, root);
        return;
      }

      const rateBtn = ev.target.closest('[data-ai-rate]');
      if (rateBtn && ctx.transport && ctx.transport.rateAiAnalysis) {
        const aid = Number(rateBtn.getAttribute('data-ai-rate') || 0);
        const val = Number(rateBtn.getAttribute('data-ai-val') || 0);
        if (aid > 0) {
          try {
            await ctx.transport.rateAiAnalysis(aid, val);
            await _loadAiHistory(ctx, root);
          } catch (_) {}
        }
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
        const tier = (root.querySelector('#sim-tier-sel') || {}).value || '';
        const project = (root.querySelector('#sim-project-sel') || {}).value || '';
        const ctxTokens = Number((root.querySelector('#sim-ctx-sel') || {}).value || 0);
        const category = (root.querySelector('#sim-cat-sel') || {}).value || '';
        const complexity = (root.querySelector('#sim-complexity-sel') || {}).value || 'auto';
        const execMode = (root.querySelector('#sim-exec-sel') || {}).value || 'auto';
        const priorityProfile = (root.querySelector('#sim-priority-sel') || {}).value || 'auto';

        if (!ctx.transport) return;
        const payload = {
          mode,
          pool,
          project_name: project,
          context_tokens: ctxTokens,
          category,
          execution_mode: execMode,
          priority_profile: priorityProfile,
          use_llm_refiner: useAi,
        };
        if (mode === 'batch') {
          payload.prompts = rawBatch.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        } else if (mode === 'concurrency') {
          payload.extra_chats = parallelChats;
          if (tier) payload.tier = tier;
        } else {
          payload.prompt_text = rawSingle;
          const mo = {};
          if (complexity !== 'auto') {
            mo.complexity_scale = complexity === 'small' ? 'S' : complexity === 'large' ? 'L' : 'M';
          }
          if (category && category !== 'auto') {
            mo.category = category;
          }
          if (Object.keys(mo).length) {
            payload.manual_override = mo;
          }
        }
        btn.disabled = true;
        const hint = root.querySelector('#sim-status-hint');
        if (hint) hint.textContent = useAi ? 'Analisando prompt com IA...' : 'Calculando estimativa...';
        try {
          const res = await ctx.transport.simulatePrompt(payload);
          const refSt = String((res && res.refiner_status) || '');
          const refErr = String((res && res.refiner_error) || '');
          const clsR = (res && res.classification) || {};
          if (hint) {
            if (!useAi) {
              hint.textContent = 'Recalculado agora · 0 tokens gastos';
            } else if (refSt === 'ok') {
              const ms = Number(clsR.refiner_latency_ms || 0);
              hint.textContent = `Refinado com IA (${clsR.refiner_model || 'LLM'}${ms > 0 ? ` · ${(ms / 1000).toFixed(1)}s` : ''})`;
            } else if (refSt === 'disabled') {
              hint.textContent = 'IA desativada em Ajustes · estimativa local usada';
            } else {
              hint.textContent = `Fallback local · ${refErr || 'IA indisponível'}`;
            }
          }
          _renderSimResult(ctx, root, res || {}, mode);
        } catch (err) {
          if (ctx.showToast) ctx.showToast({ title: 'Falha na simulação', body: String(err.message || err), tone: 'danger' });
        } finally {
          btn.disabled = false;
        }
      }
    });

    root.addEventListener('change', async (ev) => {
      if (ev.target && (ev.target.id === 'models-priority-sel' || ev.target.id === 'sim-priority-sel') && ctx.transport) {
        const profile = ev.target.value || 'auto';
        const otherId = ev.target.id === 'sim-priority-sel' ? '#models-priority-sel' : '#sim-priority-sel';
        const otherEl = root.querySelector(otherId);
        if (otherEl) otherEl.value = profile;
        try {
          await ctx.transport.updateSettings({ lambdaProfile: profile });
          if (ev.target.id === 'sim-priority-sel') {
            const runBtn = root.querySelector('#sim-run-free-btn');
            const hasPrompt = Boolean(((root.querySelector('#sim-prompt-text') || {}).value || '').trim());
            if (runBtn && hasPrompt) runBtn.click();
          } else if (ctx.refresh) {
            await ctx.refresh();
          }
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
    const sampleEl = root.querySelector('#planejar-sample-count');
    const totalTasks = Number((globalState && globalState.kpis && globalState.kpis.total_tasks) || 0);
    if (sampleEl) {
      sampleEl.textContent = totalTasks > 0 ? `Baseado em ${totalTasks} tarefas reais do seu histórico` : 'Baseado no catálogo inicial';
    }
    const projSel = root.querySelector('#sim-project-sel');
    if (projSel && projSel.options.length <= 1 && globalState && Array.isArray(globalState.recent_sessions)) {
      const seen = {};
      globalState.recent_sessions.forEach((s) => {
        const p = s.repo_name || s.project_name || '';
        if (p && !seen[p]) {
          seen[p] = true;
          const opt = document.createElement('option');
          opt.value = p;
          opt.textContent = p;
          projSel.appendChild(opt);
        }
      });
    }
    setSubTab(ctx, ctx.state.planejarSub || 'sim');
    _renderModelsGuide(ctx, root, globalState || {});
    _renderRunway(root, globalState || {});
    const simRes = (ctx.state && ctx.state.lastSimResult) || {};
    const blocksEl = root.querySelector('#sim-blocks-preview');
    if (blocksEl && Array.isArray(simRes.suggested_blocks)) {
      blocksEl.innerHTML = simRes.suggested_blocks.map((b) => '<div class="p-pill p-pill-neutral">' + core.esc(b.label || b.id || 'Bloco') + '</div>').join('');
    }
  }

  ns.viewsPlanejar = { template, bind, render, setSubTab };
})();
