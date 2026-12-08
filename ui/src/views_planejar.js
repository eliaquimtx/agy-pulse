/* Tab 2: Planejar — Mockup-aligned Simulator, Model Guide + Efficiency Map SVG, Cycle Forecasts */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const _paretoState = {
    yScale: 'zoom',
    xMetric: 'auto',
    kinds: { single: true, subagents: true, multi: true },
    selectedId: null,
    hoveredId: null,
    lastPoints: [],
    lastLayout: null,
    activeArchetypeKey: '',
    activeArchetypeLabel: '',
  };

  function template() {
    return `
      <div class="p-view" data-view="planejar">
        <div class="p-row-between">
          <div class="p-seg" role="tablist" aria-label="Subtelas de Planejar">
            <button type="button" class="p-seg-btn active is-active" data-planejar-sub="sim" role="tab" aria-selected="true">Testar antes de enviar</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="models" role="tab" aria-selected="false">Qual modelo usar</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="matrix" role="tab" aria-selected="false">Matriz de Modelos</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="runway" role="tab" aria-selected="false">Previsão dos ciclos</button>
            <button type="button" class="p-seg-btn" data-planejar-sub="ai_history" role="tab" aria-selected="false">Histórico IA</button>
          </div>
          <span id="planejar-sample-count" class="p-subtle tabular" style="font-size:12px">Baseado no seu histórico real</span>
        </div>

        <!-- 2A: Simulador Pré-voo -->
        <div class="p-subpanel p-stack" data-planejar-panel="sim">
          <section class="p-panel p-stack" data-module-id="planejar_simulator">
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
              <div id="sim-dropzone" class="p-sim-dropzone">
                <div class="p-sim-drop-hint">Solte aqui para anexar (imagem, PDF ou .md)</div>
                <textarea id="sim-prompt-text" class="p-textarea" rows="3" aria-label="Descreva o pedido ao agente" placeholder="Descreva ou cole (Ctrl+V) o pedido — aceita texto, prints/imagens, PDF e .md…"></textarea>
                <div id="sim-attachments-list" class="p-sim-att-strip" hidden></div>
                <div class="p-sim-toolbar">
                  <div class="p-sim-toolbar-actions">
                    <button type="button" id="sim-paste-btn" class="p-btn p-btn-xs" title="Cola texto ou print/imagem direto da área de transferência">Colar</button>
                    <button type="button" id="sim-copy-btn" class="p-btn p-btn-xs" title="Copia o texto do prompt para a área de transferência">Copiar</button>
                    <button type="button" id="sim-attach-btn" class="p-btn p-btn-xs" title="Opcional: escolher arquivos do computador (imagens, PDF, .md, .txt)">Anexar arquivo</button>
                    <button type="button" id="sim-clear-atts-btn" class="p-link-btn" style="font-size:11.5px;display:none">Limpar anexos</button>
                    <input type="file" id="sim-file-input" multiple accept="image/png,image/jpeg,image/webp,image/gif,application/pdf,.md,.markdown,.txt" hidden />
                  </div>
                  <span id="sim-att-hint" class="p-subtle" style="font-size:11px">Arraste ou dê Ctrl+V · imagens, PDF, .md (até 4 · 2 MB/arq)</span>
                </div>
              </div>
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

            <div id="sim-refiner-bar" class="p-row-between" style="flex-wrap:wrap;gap:8px;padding-top:2px;border-top:1px solid var(--border-subtle, var(--border))">
              <div class="p-row" style="gap:8px;flex-wrap:wrap;align-items:center;min-width:0;flex:1">
                <span class="p-subtle p-tip-lbl" style="font-size:12px;white-space:nowrap" data-tip="plan_sim_refiner_model" tabindex="0">Modelo da IA<span class="p-tip-i" aria-hidden="true">i</span></span>
                <select id="sim-refiner-model-sel" class="p-select" style="min-width:190px;max-width:320px;height:30px;font-size:12px;padding-top:3px;padding-bottom:3px" aria-label="Modelo usado na análise profunda com IA"></select>
                <select id="sim-refiner-effort-sel" class="p-select" style="min-width:132px;max-width:190px;height:30px;font-size:12px;padding-top:3px;padding-bottom:3px;display:none" aria-label="Esforço de raciocínio do modelo de IA"></select>
                <button type="button" id="sim-refiner-refresh-btn" class="p-btn p-btn-xs" title="Atualizar lista de modelos disponíveis no provedor">↻ Modelos</button>
              </div>
              <div class="p-row" style="gap:8px;align-items:center">
                <span id="sim-refiner-provider-badge" class="p-subtle" style="font-size:11.5px"></span>
                <button type="button" id="sim-refiner-config-btn" class="p-link-btn" style="font-size:11.5px">Ajustes IA</button>
              </div>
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
                      <th class="p-th-tip" data-tip="th_model" tabindex="0"><span class="p-th-tip-in">Modelo<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                      <th class="p-th-tip" data-tip="th_profile" tabindex="0"><span class="p-th-tip-in">Perfil<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                      <th class="p-th-tip" data-tip="th_first_pass" tabindex="0"><span class="p-th-tip-in">Acerto de 1ª<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                      <th class="p-th-tip" data-tip="th_quota_per_task" tabindex="0"><span class="p-th-tip-in">Cota por tarefa<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                      <th class="p-th-tip" data-tip="th_yield_5h" tabindex="0"><span class="p-th-tip-in">Rendimento / ciclo 5h<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    </tr>
                  </thead>
                  <tbody id="bandit-ranking-body" class="tabular"></tbody>
                </table>
              </div>
            </div>
          </section>

          <section class="p-panel p-stack" id="pareto-panel" data-module-id="planejar_pareto">
            <div class="p-panel-head" style="align-items:flex-start;gap:12px">
              <div>
                <h3 class="p-panel-title-sm p-tip-lbl" data-tip="planejar_pareto" tabindex="0">Mapa de eficiência · Custo × Taxa de acerto<span class="p-tip-i" aria-hidden="true">i</span></h3>
                <p class="p-section-sub">Quanto mais para o canto superior esquerdo (menos cota, mais acerto), melhor o custo-benefício.</p>
              </div>
              <div class="p-pareto-controls">
                <div class="p-seg" role="group" aria-label="Métrica de custo no eixo horizontal" id="pareto-x-metric-seg">
                  <button type="button" class="p-seg-btn active is-active" data-pareto-xmetric="quota">% Cota</button>
                  <button type="button" class="p-seg-btn" data-pareto-xmetric="usd">US$</button>
                </div>
                <div class="p-seg" role="group" aria-label="Escala do eixo de acerto" id="pareto-yscale-seg">
                  <button type="button" class="p-seg-btn active is-active" data-pareto-yscale="zoom">Zoom</button>
                  <button type="button" class="p-seg-btn" data-pareto-yscale="full">0–100%</button>
                </div>
              </div>
            </div>

            <div class="p-pareto-toolbar">
              <div class="p-pareto-legend" role="group" aria-label="Filtrar por modo de execução" id="pareto-legend">
                <button type="button" class="p-pareto-chip is-active" data-pareto-kind="single" aria-pressed="true">
                  <span style="color:var(--brand);font-size:12px;line-height:1">●</span>
                  <span>Agente único</span>
                  <span class="p-pareto-chip-cnt" data-pareto-cnt="single">0</span>
                </button>
                <button type="button" class="p-pareto-chip is-active" data-pareto-kind="subagents" aria-pressed="true">
                  <span style="color:var(--warn);font-size:12px;line-height:1">◆</span>
                  <span>Com subagentes</span>
                  <span class="p-pareto-chip-cnt" data-pareto-cnt="subagents">0</span>
                </button>
                <button type="button" class="p-pareto-chip is-active" data-pareto-kind="multi" aria-pressed="true">
                  <span style="color:var(--pred);font-size:11px;line-height:1">▲</span>
                  <span>Vários agentes</span>
                  <span class="p-pareto-chip-cnt" data-pareto-cnt="multi">0</span>
                </button>
              </div>
              <div class="p-row" style="gap:12px;font-size:11.2px;color:var(--ink-3);flex-wrap:wrap">
                <span class="p-row" style="gap:5px"><span style="display:inline-block;width:10px;height:10px;border-radius:50%;border:2px solid var(--ok)"></span> Recomendado</span>
                <span class="p-row" style="gap:5px"><span style="display:inline-block;width:14px;height:0;border-top:2px dashed var(--ok)"></span> Fronteira ideal</span>
              </div>
            </div>

            <div class="p-pareto-stage" id="pareto-stage">
              <svg id="pareto-svg" class="p-pareto-svg" viewBox="0 0 880 310" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Mapa interativo de eficiência de custo por taxa de acerto"></svg>
              <div id="pareto-popover" class="p-pareto-popover" role="tooltip" aria-hidden="true"></div>
            </div>

            <div id="pareto-inspector" class="p-pareto-inspector" hidden></div>

            <div class="p-pareto-foot">
              <span>Tamanho do marcador = volume de amostras · Contorno tracejado = estimativa inicial</span>
              <span>Passe o mouse ou clique em um ponto (ou linha da tabela acima) para comparar</span>
            </div>
          </section>
        </div>

        <!-- 2C: Previsão dos ciclos (2 painéis lado a lado como no mockup) -->
        <div class="p-subpanel" data-planejar-panel="runway" hidden>
          <div class="p-grid-2" data-module-id="planejar_cycles">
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
          <section class="p-panel p-stack" data-module-id="planejar_ai_history">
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

        <!-- 2E: Matriz de Modelos (Prior × Real) -->
        <div class="p-subpanel p-stack" data-planejar-panel="matrix" hidden>
          <section class="p-panel p-stack" data-module-id="planejar_model_matrix">
            <div class="p-panel-head">
              <div>
                <h2 class="p-panel-title">Matriz de Modelos (Prior × Real)</h2>
                <p class="p-section-sub">Compare o catálogo de tiers e preços com o desempenho empírico observado nas suas tarefas reais.</p>
              </div>
              <div class="p-row-actions" style="flex-wrap:wrap;gap:6px">
                <span id="matrix-verified-pill" class="p-pill p-pill-neutral">Verificado: —</span>
                <span id="matrix-ttl-pill" class="p-pill p-pill-ok">TTL OK</span>
                <span id="matrix-source-pill" class="p-pill p-pill-neutral">Fonte: Padrão</span>
              </div>
            </div>

            <div class="p-row-between" style="flex-wrap:wrap;gap:8px">
              <div class="p-row-actions" style="flex-wrap:wrap;gap:6px">
                <button type="button" class="p-btn p-btn-primary p-btn-sm" id="matrix-ai-refresh-btn">Atualizar Matriz via IA</button>
                <button type="button" class="p-btn p-btn-sm" id="matrix-price-sync-btn">Sincronizar Preços</button>
                <button type="button" class="p-btn p-btn-sm" id="matrix-aa-config-btn">Benchmarks AA</button>
                <button type="button" class="p-btn p-btn-soft p-btn-sm" id="matrix-reset-btn">Restaurar Padrão</button>
              </div>
              <input type="search" id="matrix-search-input" class="p-input" style="max-width:260px;height:32px;font-size:12px" placeholder="Filtrar modelo, família ou pool..." aria-label="Filtrar modelos na matriz" />
            </div>

            <div id="matrix-aa-panel" class="p-sub p-stack-sm" hidden>
              <div class="p-row-between" style="flex-wrap:wrap;gap:6px">
                <div>
                  <strong style="font-size:12px">Artificial Analysis API v2 (Tier Gratuito — Intelligence Index)</strong>
                  <div class="p-subtle" style="font-size:11px">Chave gratuita gerada em artificialanalysis.ai (ou variável ARTIFICIAL_ANALYSIS_API_KEY). Salva criptografada localmente.</div>
                </div>
                <span id="matrix-aa-status-pill" class="p-pill p-pill-neutral" style="font-size:11px">Não configurada</span>
              </div>
              <div class="p-row-nowrap" style="gap:6px">
                <input type="password" id="matrix-aa-key-input" class="p-input" style="flex:1;height:32px;font-size:12px" autocomplete="off" spellcheck="false" placeholder="Cole sua API key gratuita do Artificial Analysis" aria-label="API Key do Artificial Analysis" />
                <button type="button" class="p-btn p-btn-primary p-btn-sm" id="matrix-aa-save-btn">Salvar e atualizar</button>
                <button type="button" class="p-btn p-btn-sm" id="matrix-aa-refresh-btn">Atualizar</button>
                <button type="button" class="p-btn p-btn-soft p-btn-sm" id="matrix-aa-clear-btn" hidden>Remover</button>
              </div>
            </div>

            <div id="matrix-refresh-prompt-wrap" class="p-sub p-stack-sm" hidden>
              <div class="p-row-between">
                <strong style="font-size:12px">Prompt de atualização da Matriz (cole no chat do agente)</strong>
                <div class="p-row-actions" style="gap:6px">
                  <button type="button" class="p-btn p-btn-sm" id="matrix-copy-prompt-select-btn">Selecionar tudo</button>
                  <button type="button" class="p-btn p-btn-soft p-btn-sm" id="matrix-close-prompt-btn">Fechar</button>
                </div>
              </div>
              <textarea id="matrix-refresh-prompt-box" class="p-textarea" rows="5" readonly style="font-family:var(--font-mono,monospace);font-size:11px"></textarea>
            </div>

            <div id="matrix-tiers-grid" class="p-grid-4"></div>

            <div class="p-row-between" style="flex-wrap:wrap;gap:8px">
              <div class="p-seg" role="group" aria-label="Filtro de status da matriz">
                <button type="button" class="p-seg-btn active is-active" data-matrix-filter="active" data-tip="matrix_tab_active">Ativos<span class="p-tip-i" aria-hidden="true">i</span></button>
                <button type="button" class="p-seg-btn" data-matrix-filter="pareto" data-tip="matrix_tab_pareto">Pareto-dominados<span class="p-tip-i" aria-hidden="true">i</span></button>
                <button type="button" class="p-seg-btn" data-matrix-filter="restricted" data-tip="matrix_tab_restricted">Pool restrito<span class="p-tip-i" aria-hidden="true">i</span></button>
                <button type="button" class="p-seg-btn" data-matrix-filter="legacy" data-tip="matrix_tab_legacy">Sunset / Legado<span class="p-tip-i" aria-hidden="true">i</span></button>
              </div>
              <span id="matrix-models-count" class="p-subtle tabular" style="font-size:12px">—</span>
            </div>

            <div class="p-table-wrap">
              <table class="p-table">
                <thead>
                  <tr>
                    <th class="p-th-tip" data-tip="th_matrix_model" tabindex="0"><span class="p-th-tip-in">Modelo / Família<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_prior" tabindex="0"><span class="p-th-tip-in">Tier / Pool<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_cost" tabindex="0"><span class="p-th-tip-in">Preço API (In / Out)<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_aa" tabindex="0"><span class="p-th-tip-in">II / Custo tarefa<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_real" tabindex="0"><span class="p-th-tip-in">Desempenho Real<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_ceiling" tabindex="0"><span class="p-th-tip-in">Teto Seguro<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                    <th class="p-th-tip" data-tip="th_matrix_status" tabindex="0"><span class="p-th-tip-in">Status<span class="p-tip-i" aria-hidden="true">i</span></span></th>
                  </tr>
                </thead>
                <tbody id="matrix-models-tbody">
                  <tr><td colspan="7" class="p-muted" style="font-size:12px">Abra esta aba para carregar a matriz de modelos.</td></tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>
    `;
  }

  let _aiHistInFlight = null;
  let _matrixInFlight = null;
  let _matrixResetArmed = false;
  let _matrixResetTimer = null;

  function _aiHistorySignature(data) {
    const d = data || {};
    const st = d.stats || {};
    const items = Array.isArray(d.items) ? d.items : [];
    return JSON.stringify([
      Number(st.total || 0),
      Number(st.ok_count || 0),
      Number(st.calibrating_count || 0),
      Number(st.calibrated_categories || 0),
      Number(st.positive_count || 0),
      Number(st.negative_count || 0),
      items.map((it) => [it.id, it.status, it.user_rating || 0, it.created_at || '']),
    ]);
  }

  function setSubTab(ctx, subKey, opts) {
    const root = ctx.root;
    if (!root) return;
    const options = opts || {};
    const target = subKey === 'models' || subKey === 'matrix' || subKey === 'runway' || subKey === 'ai_history' ? subKey : 'sim';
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
    if (target === 'matrix') {
      if (ctx.state.modelMatrixData) {
        _renderModelMatrix(ctx, root, ctx.state.modelMatrixData);
      }
      if (!ctx.state._modelMatrixLoaded || ctx.state._modelMatrixDirty || options.force) {
        _loadModelMatrix(ctx, root, { force: Boolean(options.force) });
      }
    }
    if (target === 'ai_history') {
      if (ctx.state._aiHistoryLoaded && ctx.state.aiHistory) {
        _renderAiHistory(ctx, root);
      }
      if (!options.fromRender || !ctx.state._aiHistoryLoaded || ctx.state._aiHistoryDirty) {
        if (!ctx.state._aiHistoryLoaded || ctx.state._aiHistoryDirty || options.force) {
          _loadAiHistory(ctx, root, { force: Boolean(options.force) });
        }
      }
    }
  }

  function _matrixRenderSignature(data, filterKey, searchQ) {
    const d = data || {};
    const h = d.health || {};
    const aa = d.aa_status || {};
    const models = Array.isArray(d.models) ? d.models : [];
    const tc = d.tiers_comparison || {};
    return JSON.stringify([
      filterKey || 'active',
      searchQ || '',
      d.source || h.source || '',
      h.last_verified || '',
      Boolean(h.ttl_expired || h.needs_attention),
      Boolean(aa.ok),
      Number(aa.model_count || 0),
      Boolean(aa.has_saved_key),
      models.length,
      models.map((m) => [
        m.model_id,
        m.tier,
        m.input_per_1m,
        m.output_per_1m,
        m.status,
        Boolean(m.pareto_dominated),
        m.benchmarks && m.benchmarks.intelligence_index,
        m.empirical && m.empirical.tasks_observed,
      ]),
      Object.keys(tc).map((k) => [k, tc[k] && tc[k].primary, tc[k] && tc[k].bandit_divergences && tc[k].bandit_divergences.length]),
    ]);
  }

  async function _loadModelMatrix(ctx, root, opts) {
    const options = opts || {};
    if (!ctx.transport || !ctx.transport.getModelMatrix) return;
    if (_matrixInFlight && !options.force) return _matrixInFlight;
    const tbody = root.querySelector('#matrix-models-tbody');
    if (tbody && !ctx.state.modelMatrixData) {
      tbody.innerHTML = '<tr><td colspan="7" class="p-muted" style="font-size:12px">Carregando matriz de modelos...</td></tr>';
    }
    const p = Promise.resolve(ctx.transport.getModelMatrix({ include_legacy: true, days: 60, force_aa: Boolean(options.forceAa) }))
      .then((data) => {
        if (data && typeof data === 'object') {
          ctx.state.modelMatrixData = data;
          ctx.state._modelMatrixLoaded = true;
          ctx.state._modelMatrixDirty = false;
          _renderModelMatrix(ctx, root, data, { forceRender: true });
        } else if (tbody && !ctx.state.modelMatrixData) {
          tbody.innerHTML = '<tr><td colspan="7" class="p-muted" style="font-size:12px">Resposta vazia ao carregar a matriz de modelos.</td></tr>';
        }
      })
      .catch(() => {
        if (tbody && !ctx.state.modelMatrixData) {
          tbody.innerHTML = '<tr><td colspan="7" class="p-muted" style="font-size:12px">Não foi possível carregar a matriz de modelos.</td></tr>';
        }
      })
      .finally(() => {
        if (_matrixInFlight === p) _matrixInFlight = null;
      });
    _matrixInFlight = p;
    return p;
  }

  function _renderModelMatrix(ctx, root, data, opts) {
    const core = ns.core;
    const copy = ns.copy;
    const d = data || {};
    const options = opts || {};
    const filterKey = (ctx.state && ctx.state.matrixFilter) || 'active';
    const searchQ = String((root.querySelector('#matrix-search-input') || {}).value || '').trim().toLowerCase();

    // Always keep sub-tab pills in sync with state.matrixFilter
    root.querySelectorAll('[data-matrix-filter]').forEach((b) => {
      const act = (b.getAttribute('data-matrix-filter') || 'active') === filterKey;
      b.classList.toggle('active', act);
      b.classList.toggle('is-active', act);
    });

    const sig = _matrixRenderSignature(d, filterKey, searchQ);
    const tbodyCheck = root.querySelector('#matrix-models-tbody');
    if (
      !options.forceRender
      && tbodyCheck
      && tbodyCheck.children.length > 0
      && ctx.state
      && ctx.state._modelMatrixRenderSig === sig
    ) {
      return;
    }
    if (ctx.state) ctx.state._modelMatrixRenderSig = sig;
    const health = d.health || {};
    const verifiedEl = root.querySelector('#matrix-verified-pill');
    const ttlEl = root.querySelector('#matrix-ttl-pill');
    const sourceEl = root.querySelector('#matrix-source-pill');
    if (verifiedEl) {
      const lv = health.last_verified || '—';
      const rawAge = health.days_old !== undefined ? health.days_old : health.age_days;
      const age = rawAge !== undefined && rawAge !== null && Number.isFinite(Number(rawAge)) ? ` (${Number(rawAge)}d)` : '';
      verifiedEl.textContent = `Verificado: ${lv}${age}`;
    }
    if (ttlEl) {
      const expired = Boolean(health.ttl_expired || health.needs_attention);
      ttlEl.textContent = expired ? 'Precisa atualizar' : 'Atualizado';
      ttlEl.className = 'p-pill ' + (expired ? 'p-pill-warn' : 'p-pill-ok');
    }
    const src = String(d.source || health.source || 'bundled').toLowerCase();
    const isOverride = src === 'user_override' || src === 'override' || src === 'custom';
    if (sourceEl) {
      sourceEl.textContent = isOverride ? 'Fonte: Atualizada por você' : 'Fonte: Padrão do plugin';
      sourceEl.className = 'p-pill ' + (isOverride ? 'p-pill-info' : 'p-pill-neutral');
    }
    const resetEl = root.querySelector('#matrix-reset-btn');
    if (resetEl) {
      resetEl.hidden = !isOverride;
    }

    const aaStatus = d.aa_status || {};
    const aaPill = root.querySelector('#matrix-aa-status-pill');
    const aaClearBtn = root.querySelector('#matrix-aa-clear-btn');
    if (aaPill) {
      if (aaStatus.ok && Number(aaStatus.model_count || 0) > 0) {
        const ver = aaStatus.intelligence_index_version ? ` v${aaStatus.intelligence_index_version}` : '';
        aaPill.textContent = `AA${ver}: ${aaStatus.model_count} modelos`;
        aaPill.className = 'p-pill p-pill-ok';
      } else if (aaStatus.configured) {
        const errCode = String(aaStatus.error || '');
        if (errCode === 'http_429') {
          const ra = Number(aaStatus.retry_after_sec || 0);
          const waitTxt = ra >= 3600 ? `~${Math.ceil(ra / 3600)}h` : (ra >= 60 ? `~${Math.ceil(ra / 60)}min` : 'em breve');
          aaPill.textContent = `Limite diário AA (aguarde ${waitTxt})`;
        } else if (errCode === 'http_401' || errCode === 'http_403') {
          aaPill.textContent = 'Chave AA inválida ou sem permissão';
        } else {
          aaPill.textContent = errCode ? `Chave salva (${errCode})` : 'Chave configurada';
        }
        aaPill.className = 'p-pill p-pill-warn';
      } else {
        aaPill.textContent = 'Opcional (API gratuita)';
        aaPill.className = 'p-pill p-pill-neutral';
      }
    }
    if (aaClearBtn) {
      aaClearBtn.hidden = !Boolean(aaStatus.has_saved_key);
    }

    const allModels = Array.isArray(d.models) ? d.models : [];
    const modelById = {};
    allModels.forEach((m) => {
      if (m && m.model_id) modelById[String(m.model_id).toLowerCase()] = m;
    });

    const tiersGrid = root.querySelector('#matrix-tiers-grid');
    if (tiersGrid) {
      const tc = d.tiers_comparison || {};
      const order = ['T1', 'T2', 'T3', 'T4'];
      tiersGrid.innerHTML = order.map((tk) => {
        const item = tc[tk] || {};
        const emp = item.primary_empirical || {};
        const obs = Number(emp.tasks_observed || 0);
        const fp = obs > 0 ? `${Number(emp.first_pass_rate_pct || 0).toFixed(0)}% acerto (${obs})` : 'Sem amostras';
        const quotaStr = obs > 0 ? `${Number(emp.avg_quota_5h_pct || 0).toFixed(2)}% cota 5h` : 'Prior ativo';
        const primaryLabel = item.primary ? core.modelLabel(item.primary) : '—';
        const primaryEntry = item.primary ? modelById[String(item.primary).toLowerCase()] : null;
        const primaryBench = (primaryEntry && primaryEntry.benchmarks) || {};
        const aaOn = !(ctx.state && ctx.state.settings && ctx.state.settings.benchmarks && ctx.state.settings.benchmarks.artificialAnalysisEnabled === false);
        const tierIiHtml = (aaOn && primaryBench.intelligence_index != null)
          ? `<span class="p-pill p-pill-ok tabular" style="font-size:10px;padding:1px 6px">II ${Number(primaryBench.intelligence_index).toFixed(1)}</span>`
          : '';
        const divs = Array.isArray(item.bandit_divergences) ? item.bandit_divergences : [];
        const divCats = divs.map((x) => (copy.humanizeCategory ? copy.humanizeCategory(x.category) : x.category)).slice(0, 2).join(', ');
        const alignHtml = divs.length
          ? `<div class="p-subtle p-tip-lbl" data-tip="matrix_tier_divergence" tabindex="0" style="font-size:10.5px;margin-top:3px">No seu histórico, ${core.esc(core.modelLabel(divs[0].model_id))} vence em ${core.esc(divCats)}<span class="p-tip-i" aria-hidden="true">i</span></div>`
          : (obs > 0 ? '<div class="p-subtle" style="font-size:10.5px;margin-top:3px">Alinhado ao seu uso</div>' : '');
        return (
          '<div class="p-sub p-stack-sm" style="padding:12px" data-tip="matrix_tier_' + core.esc(tk) + '" tabindex="0">' +
          '<div class="p-row-between"><strong class="p-tip-lbl">' + core.esc(tk) + '<span class="p-tip-i" aria-hidden="true">i</span></strong><span class="p-subtle" style="font-size:11px">' + core.esc(copy.humanizeTier(tk)) + '</span></div>' +
          '<div class="p-row-between" style="gap:6px"><span style="font-size:12px;font-weight:600">' + core.esc(primaryLabel) + '</span>' + tierIiHtml + '</div>' +
          '<div class="p-muted" style="font-size:11px">' + core.esc(item.role || 'Catálogo padrão') + '</div>' +
          alignHtml +
          '<div class="p-row-between" style="font-size:11px;margin-top:4px"><span class="p-pill p-pill-neutral">' + core.esc(fp) + '</span><span class="p-subtle tabular">' + core.esc(quotaStr) + '</span></div>' +
          '</div>'
        );
      }).join('');
    }

    const filtered = allModels.filter((m) => {
      const st = String(m.status || 'active').toLowerCase();
      const pool = String(m.pool || '').toLowerCase();
      const isLegacy = st === 'legacy' || st === 'deprecated' || st === 'sunset';
      const isPareto = Boolean(m.pareto_dominated);
      const isRestricted = pool.includes('claude') || pool.includes('openai') || pool.includes('restricted') || st === 'restricted';
      if (filterKey === 'active' && (isLegacy || isPareto)) return false;
      if (filterKey === 'pareto' && !isPareto) return false;
      if (filterKey === 'restricted' && !isRestricted) return false;
      if (filterKey === 'legacy' && !isLegacy) return false;
      if (searchQ) {
        const hay = `${m.model_id || ''} ${m.display_name || ''} ${m.model_family || ''} ${m.pool || ''} ${m.tier || ''}`.toLowerCase();
        if (!hay.includes(searchQ)) return false;
      }
      return true;
    });

    const countEl = root.querySelector('#matrix-models-count');
    if (countEl) {
      countEl.textContent = `${filtered.length} de ${allModels.length} modelos`;
    }

    const tbody = root.querySelector('#matrix-models-tbody');
    if (tbody) {
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="p-muted" style="font-size:12px">Nenhum modelo encontrado para o filtro atual.</td></tr>';
      } else {
        tbody.innerHTML = filtered.map((m) => {
          const emp = m.empirical || {};
          const bm = m.benchmarks || {};
          const obs = Number(emp.tasks_observed || 0);
          const fpStr = obs > 0
            ? `${Number(emp.first_pass_rate_pct || 0).toFixed(0)}% · ${Number(emp.avg_quota_5h_pct || 0).toFixed(2)}% 5h (${obs})`
            : 'Sem amostras';
          const winners = Array.isArray(emp.bandit_winning_categories) ? emp.bandit_winning_categories : [];
          const winLabels = winners.slice(0, 3).map((cat) => (copy.humanizeCategory ? copy.humanizeCategory(cat) : cat));
          const winBadge = winLabels.length
            ? `<div class="p-subtle" style="font-size:10px;margin-top:2px">Líder em: ${core.esc(winLabels.join(', '))}</div>`
            : '';
          const ceil = emp.empirical_safe_ceiling_tokens
            ? `${Math.round(Number(emp.empirical_safe_ceiling_tokens) / 1000)}k tok`
            : (m.context_window ? `${Math.round(Number(m.context_window) / 1000)}k janela` : '—');
          const st = String(m.status || 'active').toLowerCase();
          let stLabel = 'Ativo';
          let stCls = 'p-pill-ok';
          if (st === 'legacy' || st === 'deprecated' || st === 'sunset') {
            stLabel = 'Legado';
            stCls = 'p-pill-warn';
          } else if (m.pareto_dominated) {
            stLabel = 'Pareto-dominado';
            stCls = 'p-pill-neutral';
          }
          const priceStr = `$${Number(m.input_per_1m || 0).toFixed(2)} / $${Number(m.output_per_1m || 0).toFixed(2)}`;
          const cacheSub = `<div class="p-subtle" style="font-size:10px">Cache $${Number(m.cached_per_1m || 0).toFixed(3)}</div>`;
          const iiHtml = bm.intelligence_index != null
            ? `<span class="p-pill p-pill-brand" style="font-size:10.5px">II ${core.esc(Number(bm.intelligence_index).toFixed(1))}</span>`
              + (bm.coding_index != null ? ` <span class="p-subtle" style="font-size:10px">Cod ${core.esc(Number(bm.coding_index).toFixed(1))}</span>` : '')
            : '<span class="p-subtle" style="font-size:11px">II —</span>';
          const taskCostVal = obs > 0 && Number(emp.avg_cost_usd || 0) > 0
            ? `$${Number(emp.avg_cost_usd).toFixed(3)}/tarefa (real)`
            : (m.ref_cost_per_task_usd != null ? `~$${Number(m.ref_cost_per_task_usd).toFixed(3)}/tarefa` : '—');
          return (
            '<tr>' +
            '<td><strong>' + core.esc(m.display_name || m.model_id) + '</strong><div class="p-subtle" style="font-size:11px">' + core.esc(m.model_id) + (m.effort ? ' · ' + core.esc(m.effort) : '') + '</div></td>' +
            '<td><span class="p-pill p-pill-neutral">' + core.esc(m.tier || 'T2') + '</span> <span class="p-subtle" style="font-size:11px">' + core.esc(m.pool || '—') + '</span></td>' +
            '<td class="tabular" style="font-size:12px">' + core.esc(priceStr) + cacheSub + '</td>' +
            '<td class="tabular" style="font-size:11.5px"><div>' + iiHtml + '</div><div class="p-subtle" style="font-size:10.5px;margin-top:2px">' + core.esc(taskCostVal) + '</div></td>' +
            '<td style="font-size:12px">' + core.esc(fpStr) + winBadge + '</td>' +
            '<td class="tabular" style="font-size:12px">' + core.esc(ceil) + '</td>' +
            '<td><span class="p-pill ' + stCls + '">' + core.esc(stLabel) + '</span></td>' +
            '</tr>'
          );
        }).join('');
      }
    }
  }

  async function _loadAiHistory(ctx, root, opts) {
    const options = opts || {};
    const listEl = root.querySelector('#ai-hist-list');
    if (!ctx.transport || !ctx.transport.listAiAnalyses) return;
    if (_aiHistInFlight && !options.force) return _aiHistInFlight;
    if (listEl && !ctx.state._aiHistoryLoaded && !listEl.children.length) {
      listEl.innerHTML = '<div class="p-muted" style="font-size:12px">Carregando histórico de análises IA...</div>';
    }
    const refreshBtn = options.buttonEl || null;
    const origBtnText = refreshBtn ? refreshBtn.textContent : '';
    if (refreshBtn) {
      refreshBtn.disabled = true;
      refreshBtn.classList.add('is-busy');
      refreshBtn.textContent = 'Atualizando…';
    }
    const job = (async () => {
      try {
        const data = await ctx.transport.listAiAnalyses(40);
        ctx.state.aiHistory = data || { items: [], stats: {} };
        ctx.state._aiHistoryLoaded = true;
        ctx.state._aiHistoryDirty = false;
        _renderAiHistory(ctx, root);
      } catch (_err) {
        if (listEl && !ctx.state._aiHistoryLoaded) {
          listEl.innerHTML = '<div class="p-muted" style="font-size:12px">Não foi possível carregar o histórico de análises IA.</div>';
        }
      } finally {
        if (refreshBtn) {
          refreshBtn.disabled = false;
          refreshBtn.classList.remove('is-busy');
          refreshBtn.textContent = origBtnText || 'Atualizar';
        }
        if (_aiHistInFlight === job) _aiHistInFlight = null;
      }
    })();
    _aiHistInFlight = job;
    return job;
  }

  function _renderAiHistory(ctx, root, forceRender) {
    const core = ns.core;
    const data = (ctx.state && ctx.state.aiHistory) || { items: [], stats: {} };
    const st = data.stats || {};
    const items = Array.isArray(data.items) ? data.items : [];
    const statsEl = root.querySelector('#ai-hist-stats');
    const listEl = root.querySelector('#ai-hist-list');
    const sig = _aiHistorySignature(data);
    if (!forceRender && listEl && listEl.children.length > 0 && ctx.state._aiHistoryRenderSig === sig) {
      return;
    }
    ctx.state._aiHistoryRenderSig = sig;
    if (statsEl) {
      const okPct = st.total > 0 ? Math.round((Number(st.ok_count || 0) / Number(st.total)) * 100) : 0;
      statsEl.innerHTML = `
        <div class="p-kpi" data-tip="plan_ai_total" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Análises registradas<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">${Number(st.total || 0)}</strong><span class="p-diag-kpi-hint">${Number(st.ok_count || 0)} concluídas (${okPct}%)</span></div>
        <div class="p-kpi" data-tip="plan_ai_calibrating" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Calibrando o estimador local<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val" style="color:var(--ok)">${Number(st.calibrating_count || 0)}</strong><span class="p-diag-kpi-hint">${Number(st.calibrated_categories || 0)} categoria(s) ajustadas</span></div>
        <div class="p-kpi" data-tip="plan_ai_votes" tabindex="0"><span class="p-kpi-lbl p-tip-lbl">Suas avaliações<span class="p-tip-i" aria-hidden="true">i</span></span><strong class="p-kpi-val">${Number(st.positive_count || 0)} úteis · ${Number(st.negative_count || 0)} imprecisas</strong><span class="p-diag-kpi-hint">Votos negativos são excluídos da calibração</span></div>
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

  function _syncSimRefinerBar(ctx, root, globalState) {
    const helper = ns.refinerUi;
    const modSel = root.querySelector('#sim-refiner-model-sel');
    const effSel = root.querySelector('#sim-refiner-effort-sel');
    const provBadge = root.querySelector('#sim-refiner-provider-badge');
    if (!modSel || !helper) return;

    const settingsObj = (globalState && globalState.settings)
      || (ctx && ctx.state && ctx.state.settings)
      || {};
    const ref = (settingsObj.predictor && settingsObj.predictor.llmRefiner) || {};
    const prov = helper.normalizeProviderId(ref.provider);
    const meta = (helper.PROVIDERS && helper.PROVIDERS[prov]) || { label: prov, defaultModel: '' };
    const savedModel = String(ref.model || meta.defaultModel || '').trim();
    const savedEffort = String(ref.reasoningEffort || 'auto').trim().toLowerCase();
    const cachedInfos = (root._refinerModelsCache && Array.isArray(root._refinerModelsCache[prov]))
      ? root._refinerModelsCache[prov]
      : [];

    if (provBadge) {
      const enabledTag = ref.enabled ? meta.label : `${meta.label} (desativada)`;
      provBadge.textContent = enabledTag;
      provBadge.style.color = ref.enabled ? 'var(--ink-3)' : 'var(--warn)';
    }

    const sig = `${prov}|${savedModel}|${savedEffort}|${cachedInfos.length}|${cachedInfos[0] ? cachedInfos[0].id : ''}`;
    if (modSel.dataset.renderSig !== sig && document.activeElement !== modSel && document.activeElement !== effSel) {
      modSel.dataset.renderSig = sig;
      modSel.innerHTML = helper.buildSelectOptions(cachedInfos, savedModel, { includePlaceholder: false, compact: true });
      if (savedModel) modSel.value = savedModel;
    }

    if (effSel) {
      const activeModel = String(modSel.value || savedModel || '').trim();
      const cap = helper.detectEffortSupport(prov, activeModel, root._refinerModelInfoMap);
      if (!cap.supports || !cap.levels.length) {
        effSel.style.display = 'none';
      } else {
        const effVal = cap.levels.indexOf(savedEffort) >= 0 ? savedEffort : 'auto';
        const effSig = `${activeModel}|${cap.levels.join(',')}|${effVal}`;
        if (effSel.dataset.renderSig !== effSig && document.activeElement !== effSel) {
          effSel.dataset.renderSig = effSig;
          effSel.innerHTML = cap.levels.map((lvl) => {
            const lbl = (helper.EFFORT_SHORT_LABELS && helper.EFFORT_SHORT_LABELS[lvl]) || lvl;
            return `<option value="${ns.core.esc(lvl)}"${lvl === effVal ? ' selected' : ''}>${ns.core.esc(lbl)}</option>`;
          }).join('');
          effSel.value = effVal;
        }
        effSel.style.display = '';
      }
    }

    // Auto-fetch live model list once if provider is ready and not cached yet
    const autoKey = `${prov}|${String(ref.endpoint || '')}|${ref.hasApiKey ? '1' : '0'}`;
    if (ctx && !cachedInfos.length && root._refinerAutoFetchedKey !== autoKey) {
      if (prov === 'ollama' || ref.hasApiKey || ref.envKeyPresent) {
        root._refinerAutoFetchedKey = autoKey;
        helper.fetchModels(root, ctx, { silent: true, provider: prov });
      }
    }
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

  const _SIM_MAX_ATTS = 4;
  const _SIM_MAX_FILE_BYTES = 2 * 1024 * 1024;
  const _SIM_MAX_TOTAL_BYTES = 4 * 1024 * 1024;
  const _SIM_MAX_TEXT_BYTES = 200 * 1024;
  const _SIM_IMAGE_MIMES = { 'image/png': 1, 'image/jpeg': 1, 'image/webp': 1, 'image/gif': 1 };

  function _fmtAttBytes(bytes) {
    const n = Number(bytes || 0);
    if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    return `${Math.max(1, Math.round(n / 1024))} KB`;
  }

  function _renderSimAttachments(ctx, root) {
    const atts = Array.isArray(ctx.state.simAttachments) ? ctx.state.simAttachments : [];
    const listEl = root.querySelector('#sim-attachments-list');
    const clearBtn = root.querySelector('#sim-clear-atts-btn');
    const hintEl = root.querySelector('#sim-att-hint');
    if (clearBtn) clearBtn.style.display = atts.length ? '' : 'none';
    if (hintEl) {
      if (atts.length) {
        const totalB = atts.reduce((acc, a) => acc + Number(a.sizeBytes || 0), 0);
        hintEl.textContent = `${atts.length}/${_SIM_MAX_ATTS} anexo(s) · ${_fmtAttBytes(totalB)} de 4 MB`;
      } else {
        hintEl.textContent = 'Arraste ou dê Ctrl+V · imagens, PDF, .md (até 4 · 2 MB/arq)';
      }
    }
    if (!listEl) return;
    if (!atts.length) {
      listEl.hidden = true;
      listEl.innerHTML = '';
      return;
    }
    listEl.hidden = false;
    listEl.innerHTML = atts.map((a, idx) => {
      let previewHtml = '<span class="p-sim-att-tag">TXT</span>';
      if (a.kind === 'image' && a.previewUrl) {
        previewHtml = `<img class="p-sim-att-thumb" src="${a.previewUrl}" alt="" />`;
      } else if (a.kind === 'pdf') {
        previewHtml = '<span class="p-sim-att-tag">PDF</span>';
      } else if (/\.md$|\.markdown$/i.test(a.name || '')) {
        previewHtml = '<span class="p-sim-att-tag">MD</span>';
      }
      return `
        <span class="p-sim-att-chip" title="${core.esc(a.name)} (${_fmtAttBytes(a.sizeBytes)})">
          ${previewHtml}
          <span class="p-sim-att-meta">
            <span class="p-sim-att-name">${core.esc(a.name)}</span>
            <span class="p-sim-att-size">${_fmtAttBytes(a.sizeBytes)}</span>
          </span>
          <button type="button" class="p-sim-att-rm" data-sim-rm-att="${idx}" aria-label="Remover ${core.esc(a.name)}">&times;</button>
        </span>
      `;
    }).join('');
  }

  function _readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ''));
      fr.onerror = () => reject(new Error('Não foi possível ler o arquivo.'));
      fr.readAsDataURL(file);
    });
  }

  function _readFileAsText(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ''));
      fr.onerror = () => reject(new Error('Não foi possível ler o arquivo de texto.'));
      fr.readAsText(file);
    });
  }

  async function _addSimFiles(ctx, root, fileList) {
    const files = Array.from(fileList || []).filter(Boolean);
    if (!files.length) return 0;
    if (!Array.isArray(ctx.state.simAttachments)) ctx.state.simAttachments = [];
    const atts = ctx.state.simAttachments;
    let added = 0;
    const errors = [];

    for (let i = 0; i < files.length; i += 1) {
      const f = files[i];
      if (atts.length >= _SIM_MAX_ATTS) {
        errors.push(`Limite de ${_SIM_MAX_ATTS} anexos atingido.`);
        break;
      }
      const rawName = String(f.name || '').trim();
      const mime = String(f.type || '').trim().toLowerCase();
      const extFromMime = mime === 'image/png' ? 'png' : mime === 'image/jpeg' ? 'jpg' : mime === 'image/webp' ? 'webp' : mime === 'image/gif' ? 'gif' : mime === 'application/pdf' ? 'pdf' : 'txt';
      const name = rawName || `colado-${atts.length + 1}.${extFromMime}`;
      const lowName = name.toLowerCase();
      let kind = '';
      let normMime = mime;
      if (_SIM_IMAGE_MIMES[mime]) {
        kind = 'image';
      } else if (mime === 'application/pdf' || lowName.endsWith('.pdf')) {
        kind = 'pdf';
        normMime = 'application/pdf';
      } else if (mime === 'text/markdown' || mime === 'text/plain' || mime === 'text/x-markdown' || /\.(md|markdown|txt)$/i.test(lowName)) {
        kind = 'text';
        normMime = mime || (/\.txt$/i.test(lowName) ? 'text/plain' : 'text/markdown');
      } else {
        errors.push(`Formato não suportado: ${name} (use PNG/JPG/WebP/GIF, PDF, .md ou .txt).`);
        continue;
      }

      const fSize = Number(f.size || 0);
      const maxOne = kind === 'text' ? _SIM_MAX_TEXT_BYTES : _SIM_MAX_FILE_BYTES;
      if (fSize > maxOne) {
        errors.push(`${name} excede o limite de ${kind === 'text' ? '200 KB para texto/.md' : '2 MB por arquivo'}.`);
        continue;
      }
      const curTotal = atts.reduce((acc, a) => acc + Number(a.sizeBytes || 0), 0);
      if (curTotal + fSize > _SIM_MAX_TOTAL_BYTES) {
        errors.push(`${name} ultrapassa o limite total de 4 MB.`);
        continue;
      }

      try {
        if (kind === 'text') {
          const textContent = await _readFileAsText(f);
          atts.push({
            name,
            mime: normMime,
            kind,
            sizeBytes: fSize || textContent.length,
            textContent,
            dataBase64: '',
            previewUrl: '',
          });
        } else {
          const dataUrl = await _readFileAsDataUrl(f);
          const b64Idx = dataUrl.indexOf(';base64,');
          const b64 = b64Idx >= 0 ? dataUrl.slice(b64Idx + 8) : '';
          atts.push({
            name,
            mime: normMime,
            kind,
            sizeBytes: fSize || Math.round((b64.length * 3) / 4),
            textContent: '',
            dataBase64: b64,
            previewUrl: kind === 'image' ? dataUrl : '',
          });
        }
        added += 1;
      } catch (err) {
        errors.push(`${name}: ${String(err.message || err)}`);
      }
    }

    _renderSimAttachments(ctx, root);
    if (errors.length && ctx.showToast) {
      ctx.showToast({ title: 'Alguns anexos foram ignorados', body: errors[0], tone: 'warn' });
    }
    return added;
  }

  function _copyTextWithFallback(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(() => {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      });
    }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
    return Promise.resolve();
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
        <div class="p-table-wrap"><table class="p-table"><thead><tr>${core.thTip('Pool', 'th_pool')}${core.thTip('Autonomia atual', 'th_runway_now')}${core.thTip('Autonomia projetada', 'th_runway_proj')}${core.thTip('Risco antes do reset', 'th_breach_risk')}</tr></thead><tbody class="tabular">${rows}</tbody></table></div>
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
        <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Tarefa</th>${core.thTip('Modelo sugerido', 'th_model')}${core.thTip('Custo est.', 'th_cost_est')}${core.thTip('Impacto 5h', 'th_impact_5h')}</tr></thead><tbody class="tabular">${rows}</tbody></table></div>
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

      const attSummary = Array.isArray(data.attachments_summary) ? data.attachments_summary : [];
      const attTokens = Number(data.attachments_est_tokens || 0);
      const attBadgeHtml = attSummary.length
        ? `<span class="p-pill p-pill-neutral" style="margin-top:4px;display:inline-flex">+${attSummary.length} anexo(s) (~${attTokens >= 1000 ? `${(attTokens / 1000).toFixed(1)}k` : attTokens} tokens incluídos)</span>`
        : '';

      box.innerHTML = `
      ${aiAnalysisHtml}
      <div class="p-row-between">
        <div>
          <div class="p-subtle" style="font-size:12px">Recomendação para esta tarefa</div>
          <div style="font-size:14px;font-weight:600;margin-top:2px">
            Usar <span style="color:var(--brand-ink)">${core.esc(recName)}</span> na conta ${core.esc(activeAcc)} · ${safeToRun ? 'cabe com folga antes do reset' : 'considere aliviar ou trocar de conta'}
          </div>
          ${data.auto_summary ? `<div class="p-subtle" style="font-size:11.5px;margin-top:3px">${core.esc(data.auto_summary)}</div>` : ''}
          ${attBadgeHtml}
        </div>
        <span class="p-pill ${safeToRun ? 'p-pill-ok' : 'p-pill-warn'}">${safeToRun ? 'Seguro para rodar' : 'Atenção de cota'}</span>
      </div>
      <div class="p-grid-3" style="gap:10px">
        <div class="p-panel p-panel-compact" data-tip="plan_cost_5h" tabindex="0">
          <div class="p-subtle p-tip-lbl" style="font-size:12px">Custo esperado na cota 5h<span class="p-tip-i" aria-hidden="true">i</span></div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px">${q50.toFixed(1)}% <span class="p-subtle" style="font-size:12px;font-weight:400">até ${q85.toFixed(1)}% se complicar</span></div>
        </div>
        <div class="p-panel p-panel-compact" data-tip="plan_after_quota" tabindex="0">
          <div class="p-subtle p-tip-lbl" style="font-size:12px">Cota depois de rodar<span class="p-tip-i" aria-hidden="true">i</span></div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px">${afterQuota.toFixed(1)}% <span style="font-size:12px;font-weight:400;color:${safeToRun ? 'var(--ok)' : 'var(--warn)'}">${safeToRun ? 'folga confortável' : 'perto do limite'}</span></div>
        </div>
        <div class="p-panel p-panel-compact" data-tip="plan_first_pass" tabindex="0">
          <div class="p-subtle p-tip-lbl" style="font-size:12px">Chance de acertar de 1ª<span class="p-tip-i" aria-hidden="true">i</span></div>
          <div class="tabular" style="font-size:18px;font-weight:600;margin-top:3px;color:${fpPct >= 85 ? 'var(--ok)' : 'var(--warn)'}">${fpPct}%</div>
        </div>
      </div>
      ${rowsHtml ? `
        <div class="p-table-wrap">
          <table class="p-table">
            <thead><tr>${core.thTip('Modelo', 'th_model')}${core.thTip('Perfil', 'th_profile')}${core.thTip('Custo típico', 'th_cost_typical')}${core.thTip('Se complicar', 'th_cost_p85')}${core.thTip('Acerto 1ª', 'th_first_pass')}${core.thTip('Veredito', 'th_verdict')}</tr></thead>
            <tbody class="tabular">${rowsHtml}</tbody>
          </table>
        </div>
      ` : ''}
    `;
  }

  function _shortParetoLabel(item) {
    let raw = String((item && item.model) || '').trim();
    if (!raw) return 'Modelo';
    const simplifyToken = (s) =>
      String(s || '')
        .replace(/^Gemini\s+4\s+/i, '')
        .replace(/^Gemini\s+/i, 'Gem ')
        .replace(/^Claude\s+/i, '')
        .replace(/\bMedium\b/gi, 'Med')
        .replace(/\bHydrogen\b/gi, 'Hydr')
        .replace(/\bCarbon\b/gi, 'Carb')
        .replace(/\bXhigh\b/gi, 'XHigh')
        .replace(/\bSonnet\b/gi, 'Son')
        .replace(/\s+/g, ' ')
        .trim();
    if (/^(Orquestrador|Enxame|Swarm)\s*\(/i.test(raw)) {
      const inner = raw.replace(/^[^(]+\(/, '').replace(/\)\s*$/, '');
      const parts = inner.split(/\s*(?:→|->|\+)\s*/).map(simplifyToken).filter(Boolean);
      const prefix = /^Orquestrador/i.test(raw) ? 'Orq.' : 'Multi';
      raw = parts.length ? `${prefix} ${parts.join('→')}` : prefix;
    } else {
      raw = simplifyToken(raw);
    }
    if (raw.length > 22) {
      const cut = raw.slice(0, 21).replace(/\s+\S*$/, '');
      raw = (cut.length >= 10 ? cut : raw.slice(0, 20)).trim() + '…';
    }
    return raw;
  }

  function _paretoKindMeta(kind) {
    if (kind === 'subagents') return { label: 'Com subagentes', color: 'var(--warn)', symbol: '◆' };
    if (kind === 'multi') return { label: 'Vários agentes', color: 'var(--pred)', symbol: '▲' };
    return { label: 'Agente único', color: 'var(--brand)', symbol: '●' };
  }

  function _formatParetoCost(val, metric) {
    const core = ns.core;
    const n = Number(val || 0);
    if (metric === 'quota') {
      if (n <= 0) return '0%';
      if (n >= 10) return `${n.toFixed(0)}%`;
      if (n >= 1) return `${n.toFixed(1)}%`;
      return `${n.toFixed(2)}%`;
    }
    return core.fmtUsd(n);
  }

  function _paretoCostVal(item, metric) {
    if (!item) return 0;
    return metric === 'quota' ? Number(item.quota_pct || 0) : Number(item.avg_cost_usd || 0);
  }

  function _paretoComparisonText(item, rec, metric) {
    if (!item) return '';
    if (item.recommended) {
      return 'Melhor equilíbrio recomendado para este tipo de tarefa.';
    }
    if (!rec || rec.id === item.id) {
      return item.isParetoOptimal ? 'Na fronteira ideal de custo-benefício.' : 'Abaixo da fronteira ideal.';
    }
    const cItem = _paretoCostVal(item, metric);
    const cRec = _paretoCostVal(rec, metric);
    const dAcc = Math.round(item.accuracy_pct - rec.accuracy_pct);
    const accStr = dAcc === 0 ? 'mesmo acerto' : (dAcc > 0 ? `+${dAcc}pp de acerto` : `${dAcc}pp de acerto`);
    let costStr = 'custo semelhante';
    if (cRec > 0 && cItem > 0) {
      const ratio = cItem / cRec;
      if (ratio >= 1.15) costStr = `${ratio.toFixed(1)}× mais caro`;
      else if (ratio <= 0.85) costStr = `${Math.round((1 - ratio) * 100)}% mais barato`;
    }
    return `vs. recomendado (${rec.model}): ${costStr} · ${accStr}.`;
  }

  function _paretoShapeSvg(kind, cx, cy, r, fill, isWarm) {
    const stroke = isWarm ? fill : 'var(--surface)';
    const sw = isWarm ? 1.8 : 1.5;
    const fillOp = isWarm ? '0.42' : '0.94';
    const dash = isWarm ? ' stroke-dasharray="2.6 2"' : '';
    if (kind === 'subagents') {
      const d = r * 1.18;
      const pts = `${cx.toFixed(1)},${(cy - d).toFixed(1)} ${(cx + d).toFixed(1)},${cy.toFixed(1)} ${cx.toFixed(1)},${(cy + d).toFixed(1)} ${(cx - d).toFixed(1)},${cy.toFixed(1)}`;
      return `<polygon class="p-pareto-shape" points="${pts}" fill="${fill}" fill-opacity="${fillOp}" stroke="${stroke}" stroke-width="${sw}"${dash} />`;
    }
    if (kind === 'multi') {
      const h = r * 1.25;
      const w = r * 1.18;
      const pts = `${cx.toFixed(1)},${(cy - h).toFixed(1)} ${(cx + w).toFixed(1)},${(cy + h * 0.8).toFixed(1)} ${(cx - w).toFixed(1)},${(cy + h * 0.8).toFixed(1)}`;
      return `<polygon class="p-pareto-shape" points="${pts}" fill="${fill}" fill-opacity="${fillOp}" stroke="${stroke}" stroke-width="${sw}"${dash} />`;
    }
    return `<circle class="p-pareto-shape" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" fill-opacity="${fillOp}" stroke="${stroke}" stroke-width="${sw}"${dash} />`;
  }

  function _boxOverlapArea(a, b) {
    const ox = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
    const oy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
    return ox * oy;
  }

  function _placeParetoLabels(placedPoints, plotBox, fixedObstacles) {
    const placedLabels = [];
    const showPctInLabel = placedPoints.length <= 8;
    // Prioritize recommended and Pareto-optimal points first
    const order = placedPoints
      .map((p, idx) => ({ p, idx }))
      .sort((a, b) => {
        if (a.p.recommended !== b.p.recommended) return a.p.recommended ? -1 : 1;
        if (a.p.isParetoOptimal !== b.p.isParetoOptimal) return a.p.isParetoOptimal ? -1 : 1;
        return (b.p.samples || 0) - (a.p.samples || 0);
      });

    const results = new Array(placedPoints.length);
    const pointBoxes = placedPoints.map((p) => ({
      id: p.id,
      x: p.cx - p.r - 4,
      y: p.cy - p.r - 4,
      w: (p.r + 4) * 2,
      h: (p.r + 4) * 2,
    }));

    order.forEach(({ p, idx }) => {
      const text = showPctInLabel ? `${p.shortLabel} (${Math.round(p.accuracy_pct)}%)` : p.shortLabel;
      const lw = Math.max(46, Math.round(text.length * 6.55 + 10));
      const lh = 17;
      const r = p.r;
      const candidates = [
        { tx: p.cx + r + 8, ty: p.cy + 4, anchor: 'start', bx: p.cx + r + 6, by: p.cy - 9, distPen: 0 },
        { tx: p.cx - r - 8, ty: p.cy + 4, anchor: 'end', bx: p.cx - r - 6 - lw, by: p.cy - 9, distPen: 2 },
        { tx: p.cx, ty: p.cy - r - 9, anchor: 'middle', bx: p.cx - lw / 2, by: p.cy - r - 22, distPen: 4 },
        { tx: p.cx, ty: p.cy + r + 16, anchor: 'middle', bx: p.cx - lw / 2, by: p.cy + r + 3, distPen: 5 },
        { tx: p.cx + r + 7, ty: p.cy - r - 6, anchor: 'start', bx: p.cx + r + 5, by: p.cy - r - 19, distPen: 6 },
        { tx: p.cx + r + 7, ty: p.cy + r + 14, anchor: 'start', bx: p.cx + r + 5, by: p.cy + r + 1, distPen: 7 },
        { tx: p.cx - r - 7, ty: p.cy - r - 6, anchor: 'end', bx: p.cx - r - 5 - lw, by: p.cy - r - 19, distPen: 8 },
        { tx: p.cx - r - 7, ty: p.cy + r + 14, anchor: 'end', bx: p.cx - r - 5 - lw, by: p.cy + r + 1, distPen: 9 },
        // Extended candidates (use leader line)
        { tx: p.cx + r + 20, ty: p.cy - 22, anchor: 'start', bx: p.cx + r + 18, by: p.cy - 35, distPen: 26, leader: true },
        { tx: p.cx + r + 20, ty: p.cy + 28, anchor: 'start', bx: p.cx + r + 18, by: p.cy + 15, distPen: 28, leader: true },
        { tx: p.cx - r - 20, ty: p.cy - 22, anchor: 'end', bx: p.cx - r - 18 - lw, by: p.cy - 35, distPen: 30, leader: true },
        { tx: p.cx - r - 20, ty: p.cy + 28, anchor: 'end', bx: p.cx - r - 18 - lw, by: p.cy + 15, distPen: 32, leader: true },
        { tx: p.cx, ty: p.cy - r - 28, anchor: 'middle', bx: p.cx - lw / 2, by: p.cy - r - 41, distPen: 34, leader: true },
        { tx: p.cx, ty: p.cy + r + 35, anchor: 'middle', bx: p.cx - lw / 2, by: p.cy + r + 22, distPen: 36, leader: true },
      ];

      let best = candidates[0];
      let bestCost = Infinity;

      candidates.forEach((c) => {
        const box = { x: c.bx, y: c.by, w: lw, h: lh };
        let cost = c.distPen;
        // Bounds penalty
        if (box.x < plotBox.x + 2) cost += (plotBox.x + 2 - box.x) * 45 + 900;
        if (box.x + box.w > plotBox.x + plotBox.w - 2) cost += (box.x + box.w - (plotBox.x + plotBox.w - 2)) * 45 + 900;
        if (box.y < plotBox.y + 2) cost += (plotBox.y + 2 - box.y) * 45 + 900;
        if (box.y + box.h > plotBox.y + plotBox.h - 2) cost += (box.y + box.h - (plotBox.y + plotBox.h - 2)) * 45 + 900;
        // Overlap with already placed labels
        for (let i = 0; i < placedLabels.length; i++) {
          const area = _boxOverlapArea(box, placedLabels[i]);
          if (area > 0) cost += area * 14 + 450;
        }
        // Overlap with any marker
        for (let i = 0; i < pointBoxes.length; i++) {
          const area = _boxOverlapArea(box, pointBoxes[i]);
          if (area > 0) cost += area * 10 + 300;
        }
        // Overlap with fixed badges (e.g. Zona ideal)
        for (let i = 0; i < fixedObstacles.length; i++) {
          const area = _boxOverlapArea(box, fixedObstacles[i]);
          if (area > 0) cost += area * 6 + 180;
        }
        if (cost < bestCost) {
          bestCost = cost;
          best = c;
        }
      });

      const finalBox = { x: best.bx, y: best.by, w: lw, h: lh };
      placedLabels.push(finalBox);
      results[idx] = {
        text,
        tx: best.tx,
        ty: best.ty,
        anchor: best.anchor,
        box: finalBox,
        leader: Boolean(best.leader),
      };
    });

    return results;
  }

  function _updateParetoInspector(root) {
    const core = ns.core;
    const el = root.querySelector('#pareto-inspector');
    if (!el) return;
    const layout = _paretoState.lastLayout;
    const selId = _paretoState.selectedId;
    if (!selId || !layout || !layout.byId || !layout.byId[selId]) {
      el.hidden = true;
      el.innerHTML = '';
      return;
    }
    const p = layout.byId[selId];
    const km = _paretoKindMeta(p.armKind);
    const comp = _paretoComparisonText(p, layout.recommended, layout.metric);
    const costLabel = p.quota_pct > 0
      ? `${_formatParetoCost(p.quota_pct, 'quota')} cota 5h · ${core.fmtUsd(p.avg_cost_usd)}`
      : core.fmtUsd(p.avg_cost_usd);
    const yieldTxt = p.tasks_per_cycle ? `~${p.tasks_per_cycle} tarefas/ciclo` : '';

    el.hidden = false;
    el.innerHTML = `
      <div class="p-stack-xs" style="min-width:220px;flex:1">
        <div class="p-row" style="gap:6px;flex-wrap:wrap">
          <span style="color:${km.color};font-size:12px">${km.symbol}</span>
          <strong>${core.esc(p.model)}</strong>
          ${p.recommended ? '<span class="p-pill p-pill-ok">Recomendado</span>' : ''}
          ${p.isParetoOptimal && !p.recommended ? '<span class="p-pill p-pill-brand">Fronteira ideal</span>' : ''}
          ${p.isWarmStart ? '<span class="p-pill p-pill-neutral">Estimado</span>' : ''}
          <span class="p-subtle tabular">${Math.round(p.accuracy_pct)}% acerto · ${core.esc(costLabel)}${yieldTxt ? ` · ${yieldTxt}` : ''}</span>
        </div>
        <div class="p-muted" style="font-size:11.5px">${core.esc(comp)}</div>
      </div>
      <div class="p-row" style="gap:6px;flex-shrink:0">
        <button type="button" class="p-btn p-btn-primary p-btn-sm" data-pareto-sim="${core.esc(p.id)}">Testar no simulador</button>
        <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-pareto-clear="1">Limpar</button>
      </div>
    `;
  }

  function _applyParetoFocus(root, hoverId) {
    const core = ns.core;
    const svg = root.querySelector('#pareto-svg');
    const pop = root.querySelector('#pareto-popover');
    const stage = root.querySelector('#pareto-stage');
    const layout = _paretoState.lastLayout;
    if (!svg || !layout) return;

    const focusId = hoverId || null;
    const activeId = focusId || _paretoState.selectedId || null;
    svg.classList.toggle('has-focus', Boolean(activeId));

    svg.querySelectorAll('[data-pareto-id]').forEach((g) => {
      const id = g.getAttribute('data-pareto-id');
      g.classList.toggle('is-active', Boolean(focusId && id === focusId));
      g.classList.toggle('is-selected', Boolean(_paretoState.selectedId && id === _paretoState.selectedId));
    });
    svg.querySelectorAll('[data-pareto-lbl-id]').forEach((g) => {
      const id = g.getAttribute('data-pareto-lbl-id');
      g.classList.toggle('is-active', Boolean(focusId && id === focusId));
      g.classList.toggle('is-selected', Boolean(_paretoState.selectedId && id === _paretoState.selectedId));
    });
    root.querySelectorAll('#bandit-ranking-body tr[data-pareto-row]').forEach((tr) => {
      const id = tr.getAttribute('data-pareto-row');
      tr.classList.toggle('is-pareto-hl', Boolean(activeId && id === activeId));
    });

    const ch = svg.querySelector('#pareto-crosshair');
    const targetPt = activeId && layout.byId ? layout.byId[activeId] : null;
    if (ch) {
      if (!targetPt) {
        ch.style.display = 'none';
      } else {
        ch.style.display = '';
        const hx = ch.querySelector('#pareto-ch-h');
        const vx = ch.querySelector('#pareto-ch-v');
        const yTag = ch.querySelector('#pareto-ch-y-lbl');
        const xTag = ch.querySelector('#pareto-ch-x-lbl');
        const yBg = ch.querySelector('#pareto-ch-y-bg');
        const xBg = ch.querySelector('#pareto-ch-x-bg');
        if (hx) {
          hx.setAttribute('x1', layout.padL);
          hx.setAttribute('x2', targetPt.cx.toFixed(1));
          hx.setAttribute('y1', targetPt.cy.toFixed(1));
          hx.setAttribute('y2', targetPt.cy.toFixed(1));
        }
        if (vx) {
          vx.setAttribute('x1', targetPt.cx.toFixed(1));
          vx.setAttribute('x2', targetPt.cx.toFixed(1));
          vx.setAttribute('y1', targetPt.cy.toFixed(1));
          vx.setAttribute('y2', (layout.padT + layout.plotH).toFixed(1));
        }
        const yTxt = `${Math.round(targetPt.accuracy_pct)}%`;
        const xTxt = _formatParetoCost(targetPt.costVal, layout.metric);
        if (yTag) {
          yTag.setAttribute('x', (layout.padL - 8).toFixed(1));
          yTag.setAttribute('y', (targetPt.cy + 3.5).toFixed(1));
          yTag.textContent = yTxt;
        }
        if (yBg) {
          yBg.setAttribute('x', (layout.padL - 44).toFixed(1));
          yBg.setAttribute('y', (targetPt.cy - 9).toFixed(1));
        }
        const xClamped = Math.max(layout.padL + 26, Math.min(layout.padL + layout.plotW - 26, targetPt.cx));
        if (xTag) {
          xTag.setAttribute('x', xClamped.toFixed(1));
          xTag.setAttribute('y', (layout.padT + layout.plotH + 17).toFixed(1));
          xTag.textContent = xTxt;
        }
        if (xBg) {
          xBg.setAttribute('x', (xClamped - 28).toFixed(1));
          xBg.setAttribute('y', (layout.padT + layout.plotH + 5).toFixed(1));
        }
      }
    }

    if (pop && stage) {
      const popPt = focusId && layout.byId ? layout.byId[focusId] : null;
      if (!popPt) {
        pop.classList.remove('is-open');
        pop.setAttribute('aria-hidden', 'true');
      } else {
        const km = _paretoKindMeta(popPt.armKind);
        const comp = _paretoComparisonText(popPt, layout.recommended, layout.metric);
        const accRound = Math.round(popPt.accuracy_pct);
        const accTone = popPt.samples === 0 ? 'var(--ink-2)' : (accRound >= 85 ? 'var(--ok)' : (accRound >= 75 ? 'var(--warn)' : 'var(--danger)'));
        const costMain = popPt.quota_pct > 0 ? _formatParetoCost(popPt.quota_pct, 'quota') : '—';
        const usdMain = popPt.avg_cost_usd > 0 ? core.fmtUsd(popPt.avg_cost_usd) : '—';
        const yieldMain = popPt.tasks_per_cycle ? `~${popPt.tasks_per_cycle} / ciclo` : '—';
        const samplesMain = popPt.samples > 0 ? `${popPt.samples} tarefas` : 'Estimativa inicial';

        pop.innerHTML = `
          <div class="p-row-between" style="gap:6px;align-items:flex-start">
            <div style="min-width:0">
              <div style="font-weight:700;font-size:12.5px;color:var(--ink);line-height:1.25">${core.esc(popPt.model)}</div>
              <div class="p-subtle" style="font-size:11px;margin-top:2px"><span style="color:${km.color}">${km.symbol}</span> ${core.esc(km.label)} · ${core.esc(popPt.tierLabel)}</div>
            </div>
            ${popPt.recommended ? '<span class="p-pill p-pill-ok" style="flex-shrink:0">Recomendado</span>' : (popPt.isParetoOptimal ? '<span class="p-pill p-pill-brand" style="flex-shrink:0">Fronteira</span>' : '')}
          </div>
          <div class="p-pareto-pop-grid">
            <div><span class="p-pareto-pop-k">Acerto de 1ª</span><span class="p-pareto-pop-v" style="color:${accTone}">${accRound}%${popPt.isWarmStart ? ' (est.)' : ''}</span></div>
            <div><span class="p-pareto-pop-k">Cota 5h / tarefa</span><span class="p-pareto-pop-v">${core.esc(costMain)}</span></div>
            <div><span class="p-pareto-pop-k">Equiv. USD</span><span class="p-pareto-pop-v">${core.esc(usdMain)}</span></div>
            <div><span class="p-pareto-pop-k">Rendimento</span><span class="p-pareto-pop-v">${core.esc(yieldMain)}</span></div>
          </div>
          <div class="p-pareto-pop-delta">
            <div>${core.esc(comp)}</div>
            <div class="p-subtle" style="margin-top:3px;font-size:10.5px">Amostras: ${core.esc(samplesMain)} · Clique para fixar</div>
          </div>
        `;
        pop.setAttribute('aria-hidden', 'false');
        pop.classList.add('is-open');

        // Position relative to stage using rendered SVG dimensions
        const stageRect = stage.getBoundingClientRect();
        const svgRect = svg.getBoundingClientRect();
        const pxX = (svgRect.left - stageRect.left) + (popPt.cx / layout.vbW) * svgRect.width;
        const pxY = (svgRect.top - stageRect.top) + (popPt.cy / layout.vbH) * svgRect.height;
        const popW = pop.offsetWidth || 280;
        const popH = pop.offsetHeight || 150;
        let left = pxX + 16;
        if (left + popW > stageRect.width - 10) {
          left = pxX - popW - 16;
        }
        left = Math.max(10, Math.min(stageRect.width - popW - 10, left));
        let top = pxY - popH / 2;
        if (top < 8) top = 8;
        if (top + popH > stageRect.height - 8) top = Math.max(8, stageRect.height - popH - 8);
        pop.style.left = `${Math.round(left)}px`;
        pop.style.top = `${Math.round(top)}px`;
      }
    }
  }

  function _renderParetoSvg(root, points) {
    const core = ns.core;
    const svg = root.querySelector('#pareto-svg');
    if (!svg) return;
    const rawList = Array.isArray(points)
      ? points.filter((p) => Number.isFinite(Number(p.accuracy_pct)) && (Number.isFinite(Number(p.quota_pct)) || Number.isFinite(Number(p.avg_cost_usd))))
      : [];
    _paretoState.lastPoints = rawList;

    // Update legend counts & chip states
    const counts = { single: 0, subagents: 0, multi: 0 };
    rawList.forEach((p) => {
      const k = p.armKind || 'single';
      counts[k] = (counts[k] || 0) + 1;
    });
    root.querySelectorAll('[data-pareto-cnt]').forEach((el) => {
      const k = el.getAttribute('data-pareto-cnt');
      el.textContent = String(counts[k] || 0);
    });
    root.querySelectorAll('[data-pareto-kind]').forEach((btn) => {
      const k = btn.getAttribute('data-pareto-kind');
      const on = Boolean(_paretoState.kinds[k]);
      const empty = (counts[k] || 0) === 0;
      btn.classList.toggle('is-active', on && !empty);
      btn.classList.toggle('is-muted', !on || empty);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });

    // Resolve X metric (prefer quota % when available)
    const hasQuota = rawList.some((p) => Number(p.quota_pct || 0) > 0);
    const hasUsd = rawList.some((p) => Number(p.avg_cost_usd || 0) > 0);
    let metric = _paretoState.xMetric;
    if (metric === 'auto') metric = hasQuota ? 'quota' : 'usd';
    if (metric === 'quota' && !hasQuota && hasUsd) metric = 'usd';
    if (metric === 'usd' && !hasUsd && hasQuota) metric = 'quota';

    const xSeg = root.querySelector('#pareto-x-metric-seg');
    if (xSeg) {
      xSeg.hidden = !(hasQuota && hasUsd);
      xSeg.querySelectorAll('[data-pareto-xmetric]').forEach((b) => {
        const act = b.getAttribute('data-pareto-xmetric') === metric;
        b.classList.toggle('active', act);
        b.classList.toggle('is-active', act);
      });
    }
    root.querySelectorAll('[data-pareto-yscale]').forEach((b) => {
      const act = b.getAttribute('data-pareto-yscale') === _paretoState.yScale;
      b.classList.toggle('active', act);
      b.classList.toggle('is-active', act);
    });

    const visible = rawList.filter((p) => _paretoState.kinds[p.armKind || 'single']);

    if (!rawList.length) {
      _paretoState.lastLayout = null;
      _updateParetoInspector(root);
      svg.innerHTML = `<text x="440" y="158" text-anchor="middle" fill="var(--ink-3)" font-size="13.5">Sem amostras suficientes ainda para traçar o mapa.</text>`;
      return;
    }
    if (!visible.length) {
      _paretoState.lastLayout = null;
      _updateParetoInspector(root);
      svg.innerHTML = `<text x="440" y="158" text-anchor="middle" fill="var(--ink-3)" font-size="13.5">Nenhum modelo visível com os filtros selecionados na legenda.</text>`;
      return;
    }

    const vbW = 880, vbH = 310;
    const padL = 62, padR = 28, padT = 26, padB = 46;
    const plotW = vbW - padL - padR;
    const plotH = vbH - padT - padB;

    const costs = visible.map((p) => Math.max(0, _paretoCostVal(p, metric)));
    const accs = visible.map((p) => Math.max(0, Math.min(100, Number(p.accuracy_pct || 0))));

    const rawMaxCost = Math.max(...costs, metric === 'quota' ? 0.5 : 0.05);
    const xMin = 0;
    const xMax = rawMaxCost * 1.12;

    let yMin = 0;
    let yMax = 100;
    if (_paretoState.yScale === 'zoom') {
      const minAcc = Math.min(...accs);
      const maxAcc = Math.max(...accs);
      yMin = Math.max(0, Math.floor((minAcc - 9) / 5) * 5);
      yMax = Math.min(100, Math.ceil((maxAcc + 4) / 5) * 5);
      if (yMax - yMin < 20) {
        yMin = Math.max(0, yMax - 20);
      }
      if (yMax < 95 && maxAcc > 85) yMax = 100;
    }

    const xToPx = (v) => padL + 14 + (Math.max(0, v - xMin) / Math.max(1e-6, xMax - xMin)) * (plotW - 28);
    const yToPx = (a) => padT + (1 - (Math.max(yMin, Math.min(yMax, a)) - yMin) / Math.max(1, yMax - yMin)) * plotH;

    // Compute Pareto frontier (non-dominated points: lower cost + higher accuracy)
    const enriched = visible.map((p) => {
      const costVal = Math.max(0, _paretoCostVal(p, metric));
      const acc = Math.max(0, Math.min(100, Number(p.accuracy_pct || 0)));
      const samples = Number(p.samples || 0);
      const baseR = 6 + Math.min(4.2, Math.sqrt(samples) * 0.62) + (p.recommended ? 1.4 : 0);
      return Object.assign({}, p, {
        costVal,
        accuracy_pct: acc,
        shortLabel: _shortParetoLabel(p),
        cx: xToPx(costVal),
        cy: yToPx(acc),
        r: baseR,
        isParetoOptimal: false,
      });
    });

    const sortedForPareto = enriched.slice().sort((a, b) => {
      if (Math.abs(a.costVal - b.costVal) > 1e-6) return a.costVal - b.costVal;
      return b.accuracy_pct - a.accuracy_pct;
    });
    const frontier = [];
    let bestAccSoFar = -1;
    sortedForPareto.forEach((p) => {
      if (p.accuracy_pct > bestAccSoFar + 0.05) {
        p.isParetoOptimal = true;
        frontier.push(p);
        bestAccSoFar = p.accuracy_pct;
      }
    });

    // Dynamic Ideal Zone (upper-left quadrant)
    const idealCostEdge = xMin + (xMax - xMin) * 0.44;
    const idealAccFloor = Math.max(yMin + (yMax - yMin) * 0.45, Math.min(84, yMax - 12));
    const idealX = padL + 4;
    const idealY = padT + 4;
    const idealW = Math.max(120, xToPx(idealCostEdge) - idealX);
    const idealH = Math.max(46, Math.min(plotH * 0.56, yToPx(idealAccFloor) - idealY));
    const idealBadgeObstacle = { x: idealX + 6, y: idealY + 4, w: 185, h: 20 };

    // Label collision avoidance
    const plotBox = { x: padL, y: padT, w: plotW, h: plotH };
    const placedLabels = _placeParetoLabels(enriched, plotBox, [idealBadgeObstacle]);

    // Axis ticks
    const yTickCount = 4;
    const yTicks = [];
    for (let i = 0; i <= yTickCount; i++) {
      const val = yMin + ((yMax - yMin) * i) / yTickCount;
      yTicks.push({ val: Math.round(val), py: yToPx(val) });
    }
    const xTickCount = 4;
    const xTicks = [];
    for (let i = 0; i <= xTickCount; i++) {
      const val = xMin + ((xMax - xMin) * i) / xTickCount;
      xTicks.push({ val, px: xToPx(val), label: _formatParetoCost(val, metric) });
    }

    const gridSvg = yTicks.map((t, i) => `
      <line x1="${padL}" y1="${t.py.toFixed(1)}" x2="${padL + plotW}" y2="${t.py.toFixed(1)}" stroke="currentColor" stroke-opacity="${i === 0 ? '0.18' : '0.08'}"${i === 0 ? '' : ' stroke-dasharray="4 4"'} />
      <text x="${padL - 10}" y="${(t.py + 3.5).toFixed(1)}" text-anchor="end" fill="var(--ink-3)" font-size="11" class="tabular">${t.val}%</text>
    `).join('') + xTicks.map((t, i) => `
      ${i > 0 ? `<line x1="${t.px.toFixed(1)}" y1="${padT}" x2="${t.px.toFixed(1)}" y2="${padT + plotH}" stroke="currentColor" stroke-opacity="0.06" stroke-dasharray="3 4" />` : ''}
      <text x="${t.px.toFixed(1)}" y="${padT + plotH + 17}" text-anchor="middle" fill="var(--ink-3)" font-size="11" class="tabular">${core.esc(t.label)}</text>
    `).join('');

    const frontierSvg = frontier.length >= 2
      ? `<polyline points="${frontier.map((p) => `${p.cx.toFixed(1)},${p.cy.toFixed(1)}`).join(' ')}" fill="none" stroke="var(--ok)" stroke-width="1.8" stroke-dasharray="5 4" stroke-opacity="0.62" stroke-linecap="round" stroke-linejoin="round" />`
      : '';

    const labelsSvg = enriched.map((p, idx) => {
      const lb = placedLabels[idx];
      if (!lb) return '';
      const lx1 = p.cx;
      const ly1 = p.cy;
      const lx2 = lb.anchor === 'start' ? lb.box.x : (lb.anchor === 'end' ? lb.box.x + lb.box.w : lb.box.x + lb.box.w / 2);
      const ly2 = lb.box.y + lb.box.h / 2;
      const leaderLine = lb.leader
        ? `<line x1="${lx1.toFixed(1)}" y1="${ly1.toFixed(1)}" x2="${lx2.toFixed(1)}" y2="${ly2.toFixed(1)}" stroke="var(--ink-3)" stroke-opacity="0.38" stroke-width="1" stroke-dasharray="2 2" />`
        : '';
      return `
        <g class="p-pareto-lbl-grp" data-pareto-lbl-id="${core.esc(p.id)}">
          ${leaderLine}
          <rect x="${(lb.box.x - 2).toFixed(1)}" y="${lb.box.y.toFixed(1)}" width="${(lb.box.w + 4).toFixed(1)}" height="${lb.box.h}" rx="4" fill="var(--surface-2)" fill-opacity="0.78" />
          <text x="${lb.tx.toFixed(1)}" y="${lb.ty.toFixed(1)}" text-anchor="${lb.anchor}" fill="${p.recommended ? 'var(--ink)' : 'var(--ink-2)'}" font-size="11.5" font-weight="${p.recommended ? '600' : '450'}">${core.esc(lb.text)}</text>
        </g>
      `;
    }).join('');

    const pointsSvg = enriched.map((p) => {
      const km = _paretoKindMeta(p.armKind);
      const recHalo = p.recommended
        ? `<circle cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="${(p.r + 5).toFixed(1)}" fill="var(--ok)" fill-opacity="0.16" stroke="var(--ok)" stroke-width="2" />`
        : '';
      const shape = _paretoShapeSvg(p.armKind, p.cx, p.cy, p.r, km.color, p.isWarmStart);
      const ariaLbl = `${p.model}, acerto ${Math.round(p.accuracy_pct)}%, custo ${_formatParetoCost(p.costVal, metric)}`;
      return `
        <g class="p-pareto-pt" data-pareto-id="${core.esc(p.id)}" tabindex="0" role="button" aria-label="${core.esc(ariaLbl)}">
          ${recHalo}
          ${shape}
          <circle cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="${Math.max(15, p.r + 7).toFixed(1)}" fill="transparent" />
        </g>
      `;
    }).join('');

    const xAxisTitle = metric === 'quota'
      ? 'Menor cota 5h por tarefa → Maior custo de cota'
      : 'Menor custo equivalente (US$) → Maior custo';

    svg.innerHTML = `
      <rect x="${idealX.toFixed(1)}" y="${idealY.toFixed(1)}" width="${idealW.toFixed(1)}" height="${idealH.toFixed(1)}" rx="10" fill="var(--ok-soft)" opacity="0.62" stroke="var(--ok)" stroke-opacity="0.24" />
      <text x="${(idealX + 10).toFixed(1)}" y="${(idealY + 16).toFixed(1)}" fill="var(--ok)" font-size="11" font-weight="600">Zona ideal (barato + confiável)</text>
      ${gridSvg}
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="currentColor" stroke-opacity="0.2" />
      <line x1="${padL}" y1="${padT + plotH}" x2="${padL + plotW}" y2="${padT + plotH}" stroke="currentColor" stroke-opacity="0.2" />
      ${frontierSvg}
      <g id="pareto-crosshair" style="display:none;pointer-events:none">
        <line id="pareto-ch-h" stroke="var(--brand)" stroke-opacity="0.55" stroke-width="1.2" stroke-dasharray="3 3" />
        <line id="pareto-ch-v" stroke="var(--brand)" stroke-opacity="0.55" stroke-width="1.2" stroke-dasharray="3 3" />
        <rect id="pareto-ch-y-bg" width="38" height="18" rx="4" fill="var(--brand)" />
        <text id="pareto-ch-y-lbl" text-anchor="end" fill="#fff" font-size="10.5" font-weight="600" class="tabular"></text>
        <rect id="pareto-ch-x-bg" width="56" height="18" rx="4" fill="var(--brand)" />
        <text id="pareto-ch-x-lbl" text-anchor="middle" fill="#fff" font-size="10.5" font-weight="600" class="tabular"></text>
      </g>
      ${labelsSvg}
      ${pointsSvg}
      <text x="${(padL + plotW / 2).toFixed(1)}" y="${vbH - 8}" text-anchor="middle" fill="var(--ink-3)" font-size="11.5">${core.esc(xAxisTitle)}</text>
      <text x="16" y="${(padT + plotH / 2).toFixed(1)}" text-anchor="middle" fill="var(--ink-3)" font-size="11.5" transform="rotate(-90 16 ${(padT + plotH / 2).toFixed(1)})">Acerto de 1ª (%)</text>
    `;

    const byId = {};
    let recommended = null;
    enriched.forEach((p) => {
      byId[p.id] = p;
      if (p.recommended) recommended = p;
    });
    if (_paretoState.selectedId && !byId[_paretoState.selectedId]) {
      _paretoState.selectedId = null;
    }
    _paretoState.lastLayout = { vbW, vbH, padL, padT, plotW, plotH, metric, byId, recommended };
    _updateParetoInspector(root);
    _applyParetoFocus(root, _paretoState.hoveredId && byId[_paretoState.hoveredId] ? _paretoState.hoveredId : null);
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
        const aaOnGuide = !(ctx.state && ctx.state.settings && ctx.state.settings.benchmarks && ctx.state.settings.benchmarks.artificialAnalysisEnabled === false);
        const mmList = (aaOnGuide && ctx.state && ctx.state.modelMatrixData && Array.isArray(ctx.state.modelMatrixData.models)) ? ctx.state.modelMatrixData.models : [];
        const iiByModel = {};
        mmList.forEach((m) => {
          if (m && m.model_id && m.benchmarks && m.benchmarks.intelligence_index != null) {
            iiByModel[String(m.model_id).toLowerCase()] = Number(m.benchmarks.intelligence_index);
          }
        });
        grid.innerHTML = guides.slice(0, 9).map((g) => {
          const isSel = g.key === selectedKey;
          const qTxt = g.quotaPerTask != null && Number(g.quotaPerTask) > 0
            ? `~${Number(g.quotaPerTask).toFixed(1)}% / tarefa`
            : copy.humanizeTier(g.tier);
          const hitTxt = g.hitPct != null ? `${g.hitPct}% acerto 1ª` : copy.humanizeTier(g.tier);
          const hitColor = g.hitPct == null ? 'var(--ok)' : (g.hitPct >= 85 ? 'var(--ok)' : (g.hitPct >= 75 ? 'var(--warn)' : 'var(--danger)'));
          const gIi = g.modelId ? iiByModel[String(g.modelId).toLowerCase()] : null;
          const gIiBadge = gIi != null ? `<span class="p-pill p-pill-ok tabular" style="font-size:10px;padding:1px 6px">II ${gIi.toFixed(1)}</span>` : '';
          return `
            <button type="button" class="p-rec-card ${isSel ? 'selected is-active' : ''}" data-select-archetype="${core.esc(g.key)}">
              <div class="p-row-between">
                <span class="p-muted" style="font-size:12px;font-weight:500">${core.esc(g.label)}</span>
                <span class="p-subtle tabular" style="font-size:12px">${g.samples} tarefas</span>
              </div>
              <div class="p-row-between" style="gap:6px"><span style="font-size:14px;font-weight:600">${core.esc(g.displayModel)}</span>${gIiBadge}</div>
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
      const isSwarm = r.arm_kind === 'swarm' || mid.indexOf('swarm:') === 0;
      const armKind = isSwarm ? 'multi' : (isOrch ? 'subagents' : 'single');
      let modelTitle = core.modelLabel(mid);
      if (isOrch || isSwarm) {
        const parts = mid.replace(/^(?:orch|swarm):/i, '').split('+');
        if (parts.length === 2) {
          modelTitle = `${isSwarm ? 'Vários agentes' : 'Orquestrador'} (${core.modelLabel(parts[0])} → ${core.modelLabel(parts[1])})`;
        } else if (r.display_label) {
          modelTitle = String(r.display_label).replace(/^Orchestrator/i, 'Orquestrador');
        }
      }
      return {
        id: mid || `row-${idx}`,
        model_id: mid,
        armKind,
        model: modelTitle,
        tier: r.tier || 'T2',
        tierLabel: isSwarm ? 'Vários agentes' : (isOrch ? 'Orquestrador' : copy.humanizeTier(r.tier || 'T2')),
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
            <tr data-pareto-row="${core.esc(r.id)}"${r.samples === 0 ? ' style="opacity:0.72"' : ''}>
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

    _paretoState.activeArchetypeKey = activeGuide ? activeGuide.key : '';
    _paretoState.activeArchetypeLabel = activeGuide ? activeGuide.label : '';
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
            const activeGemRw = predRunway.gemini || {};
            const activeWinWk = core.getAccountQuotaWindows(globalState, activeId, 'gemini').winWeekly || {};
            const actWkPct = activeWinWk.estimated_remaining_pct != null ? Number(activeWinWk.estimated_remaining_pct) : NaN;
            const actWkDays = Number(activeGemRw.weekly_days_to_exhaust_p50 || 0);
            const fbDays100 = (actWkDays > 0 && Number.isFinite(actWkPct) && actWkPct > 0) ? (actWkDays / (actWkPct / 100)) : 0;
            const wkRwInfo = copy.humanizeWeeklyRunway
              ? copy.humanizeWeeklyRunway(isActive ? rw : null, winWk, fbDays100)
              : { text: '', tone: 'neutral' };
            const wkDur = wkPct <= 0
              ? 'Esgotada (0%)'
              : (wkRwInfo.text ? `${wkRwInfo.text} (${Math.round(wkPct)}%)` : `${Math.round(wkPct)}% restante`);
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

      const matrixFilterBtn = ev.target.closest('[data-matrix-filter]');
      if (matrixFilterBtn) {
        ctx.state.matrixFilter = matrixFilterBtn.getAttribute('data-matrix-filter') || 'active';
        root.querySelectorAll('[data-matrix-filter]').forEach((b) => {
          const act = b === matrixFilterBtn;
          b.classList.toggle('active', act);
          b.classList.toggle('is-active', act);
        });
        if (ctx.state.modelMatrixData) {
          _renderModelMatrix(ctx, root, ctx.state.modelMatrixData);
        }
        return;
      }

      if (ev.target.closest('#matrix-ai-refresh-btn')) {
        const wrap = root.querySelector('#matrix-refresh-prompt-wrap');
        const box = root.querySelector('#matrix-refresh-prompt-box');
        let promptText = (ctx.state.modelMatrixData && ctx.state.modelMatrixData.refresh_prompt) || '';
        if (!promptText && ctx.transport && ctx.transport.refreshModels) {
          try {
            const res = await ctx.transport.refreshModels();
            promptText = (res && (res.fallbackPrompt || res.prompt)) || '';
          } catch (_) {}
        }
        if (box) box.value = promptText || 'Execute update_model_matrix com o catálogo atualizado.';
        if (wrap) wrap.hidden = false;
        if (promptText && navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(promptText).then(() => {
            if (ctx.showToast) ctx.showToast({ title: 'Prompt copiado', body: 'Cole no chat do agente para atualizar a Matriz de Modelos.', tone: 'ok' });
          }).catch(() => {});
        }
        return;
      }

      if (ev.target.closest('#matrix-copy-prompt-select-btn')) {
        const box = root.querySelector('#matrix-refresh-prompt-box');
        if (box) {
          box.focus();
          box.select();
          try { document.execCommand('copy'); } catch (_) {}
          if (ctx.showToast) ctx.showToast({ title: 'Prompt selecionado', body: 'Use Ctrl+C para copiar se necessário.', tone: 'ok' });
        }
        return;
      }

      if (ev.target.closest('#matrix-close-prompt-btn')) {
        const wrap = root.querySelector('#matrix-refresh-prompt-wrap');
        if (wrap) wrap.hidden = true;
        return;
      }

      if (ev.target.closest('#matrix-price-sync-btn')) {
        const psBtn = ev.target.closest('#matrix-price-sync-btn');
        if (ctx.openPriceSyncModal) ctx.openPriceSyncModal(null, psBtn);
        return;
      }

      if (ev.target.closest('#matrix-aa-config-btn')) {
        const panel = root.querySelector('#matrix-aa-panel');
        if (panel) panel.hidden = !panel.hidden;
        return;
      }

      if (ev.target.closest('#matrix-aa-save-btn')) {
        const inp = root.querySelector('#matrix-aa-key-input');
        const keyVal = String((inp && inp.value) || '').trim();
        if (!keyVal) {
          if (ctx.showToast) ctx.showToast('Cole a API key gratuita do Artificial Analysis antes de salvar.', 'warn');
          return;
        }
        if (ctx.transport && ctx.transport.updateSettings) {
          try {
            await ctx.transport.updateSettings({ benchmarks: { artificialAnalysisApiKey: keyVal } });
            if (inp) inp.value = '';
            if (ctx.showToast) ctx.showToast({ title: 'Chave AA salva', body: 'Buscando Intelligence Index do Artificial Analysis...', tone: 'ok' });
            await _loadModelMatrix(ctx, root, { force: true, forceAa: true });
          } catch (_) {
            if (ctx.showToast) ctx.showToast('Erro ao salvar API key do Artificial Analysis.', 'warn');
          }
        }
        return;
      }

      if (ev.target.closest('#matrix-aa-refresh-btn')) {
        await _loadModelMatrix(ctx, root, { force: true, forceAa: true });
        if (ctx.showToast) ctx.showToast({ title: 'Benchmarks atualizados', body: 'Consulta ao Artificial Analysis concluída.', tone: 'ok' });
        return;
      }

      if (ev.target.closest('#matrix-aa-clear-btn')) {
        if (ctx.transport && ctx.transport.updateSettings) {
          try {
            await ctx.transport.updateSettings({ benchmarks: { clearArtificialAnalysisApiKey: true } });
            if (ctx.showToast) ctx.showToast({ title: 'Chave AA removida', body: 'A chave salva foi apagada.', tone: 'ok' });
            await _loadModelMatrix(ctx, root, { force: true });
          } catch (_) {}
        }
        return;
      }

      const resetBtn = ev.target.closest('#matrix-reset-btn');
      if (resetBtn) {
        if (!_matrixResetArmed) {
          _matrixResetArmed = true;
          resetBtn.textContent = 'Confirmar restauração?';
          if (_matrixResetTimer) clearTimeout(_matrixResetTimer);
          _matrixResetTimer = setTimeout(() => {
            _matrixResetArmed = false;
            resetBtn.textContent = 'Restaurar Padrão';
          }, 5000);
          return;
        }
        _matrixResetArmed = false;
        if (_matrixResetTimer) clearTimeout(_matrixResetTimer);
        resetBtn.textContent = 'Restaurar Padrão';
        if (ctx.transport && ctx.transport.resetModelMatrix) {
          try {
            await ctx.transport.resetModelMatrix();
            if (ctx.showToast) ctx.showToast({ title: 'Matriz restaurada', body: 'Catálogo padrão do plugin reativado.', tone: 'ok' });
            await _loadModelMatrix(ctx, root, { force: true });
            if (ctx.refresh) ctx.refresh();
          } catch (_) {
            if (ctx.showToast) ctx.showToast('Não foi possível restaurar a matriz padrão', 'warn');
          }
        }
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
        _paretoState.selectedId = null;
        _paretoState.hoveredId = null;
        if (ctx.rerender) ctx.rerender();
        return;
      }

      // Pareto Efficiency Chart controls & point/row interactions
      const pYScale = ev.target.closest('[data-pareto-yscale]');
      if (pYScale) {
        _paretoState.yScale = pYScale.getAttribute('data-pareto-yscale') || 'zoom';
        _renderParetoSvg(root, _paretoState.lastPoints);
        return;
      }

      const pXMetric = ev.target.closest('[data-pareto-xmetric]');
      if (pXMetric) {
        _paretoState.xMetric = pXMetric.getAttribute('data-pareto-xmetric') || 'quota';
        _renderParetoSvg(root, _paretoState.lastPoints);
        return;
      }

      const pKindBtn = ev.target.closest('[data-pareto-kind]');
      if (pKindBtn) {
        const k = pKindBtn.getAttribute('data-pareto-kind');
        if (k && Object.prototype.hasOwnProperty.call(_paretoState.kinds, k)) {
          _paretoState.kinds[k] = !_paretoState.kinds[k];
          const anyOn = Object.keys(_paretoState.kinds).some((key) => _paretoState.kinds[key]);
          if (!anyOn) {
            _paretoState.kinds.single = true;
            _paretoState.kinds.subagents = true;
            _paretoState.kinds.multi = true;
          }
          _renderParetoSvg(root, _paretoState.lastPoints);
        }
        return;
      }

      const pClearBtn = ev.target.closest('[data-pareto-clear]');
      if (pClearBtn) {
        _paretoState.selectedId = null;
        _updateParetoInspector(root);
        _applyParetoFocus(root, _paretoState.hoveredId);
        return;
      }

      const pSimBtn = ev.target.closest('[data-pareto-sim]');
      if (pSimBtn) {
        const sid = pSimBtn.getAttribute('data-pareto-sim');
        const layout = _paretoState.lastLayout;
        const pt = layout && layout.byId && layout.byId[sid];
        setSubTab(ctx, 'sim');
        const execSel = root.querySelector('#sim-exec-sel');
        if (execSel && pt) {
          const exVal = pt.armKind === 'multi' ? 'swarm' : (pt.armKind === 'subagents' ? 'subagents' : 'single');
          execSel.value = exVal;
        }
        const catSel = root.querySelector('#sim-cat-sel');
        if (catSel && _paretoState.activeArchetypeKey) {
          const hasOpt = Array.from(catSel.options || []).some((o) => o.value === _paretoState.activeArchetypeKey);
          if (hasOpt) catSel.value = _paretoState.activeArchetypeKey;
        }
        const promptEl = root.querySelector('#sim-prompt-text');
        if (promptEl) {
          promptEl.focus();
          if (promptEl.scrollIntoView) promptEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
        if (ctx.showToast && pt) {
          ctx.showToast({
            title: 'Simulador pronto para comparar',
            body: `Execução ajustada para ${pt.model}. Cole sua tarefa para estimar o custo.`,
            tone: 'info',
          });
        }
        return;
      }

      const pPt = ev.target.closest('[data-pareto-id]');
      if (pPt) {
        const pid = pPt.getAttribute('data-pareto-id');
        _paretoState.selectedId = _paretoState.selectedId === pid ? null : pid;
        _updateParetoInspector(root);
        _applyParetoFocus(root, _paretoState.hoveredId);
        return;
      }

      const pRow = ev.target.closest('#bandit-ranking-body tr[data-pareto-row]');
      if (pRow) {
        const pid = pRow.getAttribute('data-pareto-row');
        _paretoState.selectedId = _paretoState.selectedId === pid ? null : pid;
        _updateParetoInspector(root);
        _applyParetoFocus(root, _paretoState.hoveredId);
        return;
      }

      if (ev.target && ev.target.closest('#pareto-svg') && !ev.target.closest('[data-pareto-id]')) {
        if (_paretoState.selectedId) {
          _paretoState.selectedId = null;
          _updateParetoInspector(root);
          _applyParetoFocus(root, null);
        }
        return;
      }

      const aiRefreshBtn = ev.target.closest('#ai-hist-refresh-btn');
      if (aiRefreshBtn) {
        _loadAiHistory(ctx, root, { force: true, buttonEl: aiRefreshBtn });
        return;
      }

      const rateBtn = ev.target.closest('[data-ai-rate]');
      if (rateBtn && ctx.transport && ctx.transport.rateAiAnalysis) {
        const aid = Number(rateBtn.getAttribute('data-ai-rate') || 0);
        const val = Number(rateBtn.getAttribute('data-ai-val') || 0);
        if (aid > 0) {
          // 0ms optimistic rating update so list responds immediately without flicker
          if (ctx.state.aiHistory && Array.isArray(ctx.state.aiHistory.items)) {
            const targetItem = ctx.state.aiHistory.items.find((it) => Number(it.id) === aid);
            if (targetItem) {
              const prevVal = Number(targetItem.user_rating || 0);
              targetItem.user_rating = val;
              const stObj = ctx.state.aiHistory.stats || {};
              if (prevVal === 1) stObj.positive_count = Math.max(0, Number(stObj.positive_count || 0) - 1);
              if (prevVal === -1) stObj.negative_count = Math.max(0, Number(stObj.negative_count || 0) - 1);
              if (val === 1) stObj.positive_count = Number(stObj.positive_count || 0) + 1;
              if (val === -1) stObj.negative_count = Number(stObj.negative_count || 0) + 1;
              ctx.state.aiHistory.stats = stObj;
              _renderAiHistory(ctx, root, true);
            }
          }
          try {
            await ctx.transport.rateAiAnalysis(aid, val);
            ctx.state._aiHistoryDirty = true;
            _loadAiHistory(ctx, root, { force: true });
          } catch (_) {
            _loadAiHistory(ctx, root, { force: true });
          }
        }
        return;
      }

      const rmAttBtn = ev.target.closest('[data-sim-rm-att]');
      if (rmAttBtn) {
        const idx = Number(rmAttBtn.getAttribute('data-sim-rm-att'));
        if (Array.isArray(ctx.state.simAttachments) && idx >= 0 && idx < ctx.state.simAttachments.length) {
          ctx.state.simAttachments.splice(idx, 1);
          _renderSimAttachments(ctx, root);
        }
        return;
      }

      if (ev.target.closest('#sim-clear-atts-btn')) {
        ctx.state.simAttachments = [];
        _renderSimAttachments(ctx, root);
        return;
      }

      if (ev.target.closest('#sim-attach-btn')) {
        const inp = root.querySelector('#sim-file-input');
        if (inp) {
          inp.value = '';
          inp.click();
        }
        return;
      }

      if (ev.target.closest('#sim-copy-btn')) {
        const btn = ev.target.closest('#sim-copy-btn');
        const ta = root.querySelector('#sim-prompt-text');
        const txt = String((ta && ta.value) || '').trim();
        if (!txt) {
          if (ctx.showToast) ctx.showToast({ title: 'Nada para copiar', body: 'Digite ou cole um prompt na caixa primeiro.', tone: 'info' });
          return;
        }
        _copyTextWithFallback(txt).then(() => {
          const prev = btn.textContent;
          btn.textContent = 'Copiado!';
          setTimeout(() => { btn.textContent = prev || 'Copiar'; }, 1500);
        }).catch(() => {
          if (ctx.showToast) ctx.showToast({ title: 'Não foi possível copiar', body: 'Selecione o texto e use Ctrl+C.', tone: 'warn' });
        });
        return;
      }

      if (ev.target.closest('#sim-paste-btn')) {
        const ta = root.querySelector('#sim-prompt-text');
        (async () => {
          let handled = false;
          if (navigator.clipboard && navigator.clipboard.read) {
            try {
              const items = await navigator.clipboard.read();
              const pastedFiles = [];
              let pastedText = '';
              for (let i = 0; i < items.length; i += 1) {
                const it = items[i];
                const imgType = (it.types || []).find((t) => _SIM_IMAGE_MIMES[t]);
                if (imgType) {
                  const blob = await it.getType(imgType);
                  const ext = imgType.split('/')[1] || 'png';
                  pastedFiles.push(new File([blob], `print-${Date.now()}.${ext}`, { type: imgType }));
                } else if (!pastedText && (it.types || []).includes('text/plain')) {
                  const tBlob = await it.getType('text/plain');
                  pastedText = await tBlob.text();
                }
              }
              if (pastedFiles.length) {
                await _addSimFiles(ctx, root, pastedFiles);
                handled = true;
              }
              if (pastedText && ta) {
                const cur = ta.value || '';
                ta.value = cur ? `${cur}\n${pastedText}` : pastedText;
                ta.focus();
                handled = true;
              }
            } catch (_) {}
          }
          if (!handled && navigator.clipboard && navigator.clipboard.readText) {
            try {
              const t = await navigator.clipboard.readText();
              if (t && ta) {
                const cur = ta.value || '';
                ta.value = cur ? `${cur}\n${t}` : t;
                ta.focus();
                handled = true;
              }
            } catch (_) {}
          }
          if (!handled) {
            if (ta) ta.focus();
            if (ctx.showToast) {
              ctx.showToast({
                title: 'Use Ctrl+V direto na caixa',
                body: 'O navegador bloqueou a leitura direta; dê Ctrl+V na caixa para colar texto ou prints.',
                tone: 'info',
              });
            }
          }
        })();
        return;
      }

      if (ev.target.closest('#sim-refiner-refresh-btn')) {
        const btn = ev.target.closest('#sim-refiner-refresh-btn');
        if (ns.refinerUi && ns.refinerUi.fetchModels) {
          ns.refinerUi.fetchModels(root, ctx, { listOnly: true, buttonEl: btn });
        }
        return;
      }

      if (ev.target.closest('#sim-refiner-config-btn')) {
        if (ctx.switchTab) ctx.switchTab('ajustes');
        setTimeout(() => {
          const el = root.querySelector('#set-refiner-provider');
          if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 80);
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
        const chosenRefModel = String((root.querySelector('#sim-refiner-model-sel') || {}).value || '').trim();
        const chosenRefEffEl = root.querySelector('#sim-refiner-effort-sel');
        const chosenRefEffort = (chosenRefEffEl && chosenRefEffEl.style.display !== 'none')
          ? String(chosenRefEffEl.value || 'auto').trim().toLowerCase()
          : '';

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
        if (useAi && chosenRefModel) payload.refiner_model = chosenRefModel;
        if (useAi && chosenRefEffort) payload.refiner_effort = chosenRefEffort;
        if (mode === 'batch') {
          payload.prompts = rawBatch.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        } else if (mode === 'concurrency') {
          payload.extra_chats = parallelChats;
          if (tier) payload.tier = tier;
        } else {
          payload.prompt_text = rawSingle;
          const simAtts = Array.isArray(ctx.state.simAttachments) ? ctx.state.simAttachments : [];
          if (simAtts.length) {
            payload.attachments = simAtts.map((a) => ({
              name: a.name,
              mime: a.mime,
              kind: a.kind,
              size_bytes: a.sizeBytes,
              data_base64: a.dataBase64 || '',
              text_content: a.textContent || '',
            }));
          }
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
              const effMap = { minimal: 'mínimo', low: 'baixo', medium: 'médio', high: 'alto' };
              const effKey = String(clsR.refiner_effort || '').toLowerCase();
              const effTxt = effMap[effKey] ? ` · esforço ${effMap[effKey]}` : '';
              hint.textContent = `Refinado com IA (${clsR.refiner_model || 'LLM'}${effTxt}${ms > 0 ? ` · ${(ms / 1000).toFixed(1)}s` : ''})`;
            } else if (refSt === 'disabled') {
              hint.textContent = 'IA desativada em Ajustes · estimativa local usada';
            } else {
              hint.textContent = `Fallback local · ${refErr || 'IA indisponível'}`;
            }
          }
          if (useAi) {
            ctx.state._aiHistoryDirty = true;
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
      if (ev.target && (ev.target.id === 'sim-refiner-model-sel' || ev.target.id === 'sim-refiner-effort-sel') && ctx.transport) {
        const helper = ns.refinerUi;
        const modSel = root.querySelector('#sim-refiner-model-sel');
        const effSel = root.querySelector('#sim-refiner-effort-sel');
        const nextModel = String((modSel && modSel.value) || '').trim();
        if (!nextModel) return;
        const curSettings = (ctx.state && ctx.state.settings) || {};
        const curPred = curSettings.predictor || {};
        const curRef = curPred.llmRefiner || {};
        const prov = helper ? helper.normalizeProviderId(curRef.provider) : String(curRef.provider || 'ollama');
        const cap = helper ? helper.detectEffortSupport(prov, nextModel, root._refinerModelInfoMap) : { supports: false, levels: [] };
        let nextEffort = effSel && effSel.style.display !== 'none'
          ? String(effSel.value || curRef.reasoningEffort || 'auto').trim().toLowerCase()
          : String(curRef.reasoningEffort || 'auto').trim().toLowerCase();
        if (!cap.supports || cap.levels.indexOf(nextEffort) < 0) nextEffort = 'auto';

        const prevRef = Object.assign({}, curRef);
        const nextRef = Object.assign({}, curRef, { model: nextModel, reasoningEffort: nextEffort });
        if (!ctx.state.settings) ctx.state.settings = {};
        ctx.state.settings.predictor = Object.assign({}, curPred, { llmRefiner: nextRef });
        if (ctx.state.global && ctx.state.global.settings) {
          ctx.state.global.settings.predictor = ctx.state.settings.predictor;
        }
        root._refinerDirty = false;
        if (modSel) modSel.dataset.renderSig = '';
        if (effSel) effSel.dataset.renderSig = '';
        _syncSimRefinerBar(ctx, root, ctx.state);
        if (ns.viewsAjustes && ns.viewsAjustes.render) {
          ns.viewsAjustes.render(ctx, ctx.state);
        }

        try {
          const res = await ctx.transport.updateSettings({
            predictor: { llmRefiner: { model: nextModel, reasoningEffort: nextEffort } },
          });
          if (res && res.settings) {
            ctx.state.settings = res.settings;
            if (ctx.state.global) ctx.state.global.settings = res.settings;
          }
          if (ctx.showToast) {
            const changedEff = ev.target.id === 'sim-refiner-effort-sel';
            ctx.showToast({
              title: changedEff ? 'Esforço da IA atualizado' : 'Modelo da IA atualizado',
              body: `${nextModel}${cap.supports && nextEffort !== 'auto' ? ` · esforço ${nextEffort}` : ''} sincronizado em todas as telas.`,
              tone: 'ok',
            });
          }
        } catch (err) {
          ctx.state.settings.predictor = Object.assign({}, curPred, { llmRefiner: prevRef });
          _syncSimRefinerBar(ctx, root, ctx.state);
          if (ctx.showToast) {
            ctx.showToast({ title: 'Falha ao salvar modelo de IA', body: String((err && err.message) || err || 'Tente novamente.'), tone: 'danger' });
          }
        }
        return;
      }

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

    // Hover / focus / keyboard sync between Pareto SVG and ranking table
    root.addEventListener('mouseover', (ev) => {
      const target = ev.target && ev.target.closest('[data-pareto-id], #bandit-ranking-body tr[data-pareto-row]');
      if (!target) return;
      const id = target.getAttribute('data-pareto-id') || target.getAttribute('data-pareto-row');
      if (id && id !== _paretoState.hoveredId) {
        _paretoState.hoveredId = id;
        _applyParetoFocus(root, id);
      }
    });

    root.addEventListener('mouseout', (ev) => {
      const fromTarget = ev.target && ev.target.closest('[data-pareto-id], #bandit-ranking-body tr[data-pareto-row]');
      if (!fromTarget) return;
      const toTarget = ev.relatedTarget && ev.relatedTarget.closest && ev.relatedTarget.closest('[data-pareto-id], #bandit-ranking-body tr[data-pareto-row]');
      const fromId = fromTarget.getAttribute('data-pareto-id') || fromTarget.getAttribute('data-pareto-row');
      const toId = toTarget ? (toTarget.getAttribute('data-pareto-id') || toTarget.getAttribute('data-pareto-row')) : null;
      if (fromId !== toId) {
        _paretoState.hoveredId = toId || null;
        _applyParetoFocus(root, _paretoState.hoveredId);
      }
    });

    root.addEventListener('focusin', (ev) => {
      const pt = ev.target && ev.target.closest('[data-pareto-id]');
      if (!pt) return;
      const id = pt.getAttribute('data-pareto-id');
      if (id) {
        _paretoState.hoveredId = id;
        _applyParetoFocus(root, id);
      }
    });

    root.addEventListener('focusout', (ev) => {
      const pt = ev.target && ev.target.closest('[data-pareto-id]');
      if (!pt) return;
      const next = ev.relatedTarget && ev.relatedTarget.closest && ev.relatedTarget.closest('[data-pareto-id]');
      if (!next) {
        _paretoState.hoveredId = null;
        _applyParetoFocus(root, null);
      }
    });

    root.addEventListener('keydown', (ev) => {
      const pt = ev.target && ev.target.closest('[data-pareto-id]');
      if (pt && (ev.key === 'Enter' || ev.key === ' ')) {
        ev.preventDefault();
        const pid = pt.getAttribute('data-pareto-id');
        _paretoState.selectedId = _paretoState.selectedId === pid ? null : pid;
        _updateParetoInspector(root);
        _applyParetoFocus(root, pid);
        return;
      }
      if (ev.key === 'Escape' && (_paretoState.selectedId || _paretoState.hoveredId)) {
        _paretoState.selectedId = null;
        _paretoState.hoveredId = null;
        _updateParetoInspector(root);
        _applyParetoFocus(root, null);
      }
    });

    root.addEventListener('change', (ev) => {
      if (ev.target && ev.target.id === 'sim-file-input') {
        _addSimFiles(ctx, root, ev.target.files);
      }
    });

    root.addEventListener('paste', (ev) => {
      const dz = ev.target && ev.target.closest && ev.target.closest('#sim-dropzone');
      if (!dz) return;
      const cd = ev.clipboardData;
      if (!cd) return;
      const files = [];
      if (cd.items && cd.items.length) {
        for (let i = 0; i < cd.items.length; i += 1) {
          const item = cd.items[i];
          if (item && item.kind === 'file') {
            const f = item.getAsFile();
            if (f) files.push(f);
          }
        }
      } else if (cd.files && cd.files.length) {
        for (let i = 0; i < cd.files.length; i += 1) files.push(cd.files[i]);
      }
      if (files.length) {
        ev.preventDefault();
        _addSimFiles(ctx, root, files);
      }
    });

    let _dragDepth = 0;
    root.addEventListener('dragenter', (ev) => {
      const dz = ev.target && ev.target.closest && ev.target.closest('#sim-dropzone');
      if (!dz) return;
      ev.preventDefault();
      _dragDepth += 1;
      dz.classList.add('is-dragover');
    });

    root.addEventListener('dragover', (ev) => {
      const dz = ev.target && ev.target.closest && ev.target.closest('#sim-dropzone');
      if (!dz) return;
      ev.preventDefault();
      if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'copy';
      dz.classList.add('is-dragover');
    });

    root.addEventListener('dragleave', (ev) => {
      const dz = ev.target && ev.target.closest && ev.target.closest('#sim-dropzone');
      if (!dz) return;
      _dragDepth = Math.max(0, _dragDepth - 1);
      if (_dragDepth === 0) dz.classList.remove('is-dragover');
    });

    root.addEventListener('drop', (ev) => {
      const dz = ev.target && ev.target.closest && ev.target.closest('#sim-dropzone');
      if (!dz) return;
      ev.preventDefault();
      _dragDepth = 0;
      dz.classList.remove('is-dragover');
      if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
        _addSimFiles(ctx, root, ev.dataTransfer.files);
      }
    });

    root.addEventListener('input', (ev) => {
      if (ev.target && ev.target.id === 'matrix-search-input' && ctx.state.modelMatrixData) {
        _renderModelMatrix(ctx, root, ctx.state.modelMatrixData);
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
    const gs = globalState || ctx.state || {};
    const sObj = (gs && gs.settings) || {};
    const aiRefEnabled = Boolean(sObj.predictor && sObj.predictor.llmRefiner && sObj.predictor.llmRefiner.enabled);
    const aaEnabled = !sObj.benchmarks || sObj.benchmarks.artificialAnalysisEnabled !== false;
    const simAiBtn = root.querySelector('#sim-run-ai-btn');
    if (simAiBtn) simAiBtn.hidden = !aiRefEnabled;
    const simRefBar = root.querySelector('#sim-refiner-bar');
    if (simRefBar) simRefBar.hidden = !aiRefEnabled;
    const aiHistTabBtn = root.querySelector('[data-planejar-sub="ai_history"]');
    if (aiHistTabBtn) aiHistTabBtn.hidden = !aiRefEnabled;
    const aaCfgBtn = root.querySelector('#matrix-aa-config-btn');
    if (aaCfgBtn) aaCfgBtn.hidden = !aaEnabled;
    const aaPanelEl = root.querySelector('#matrix-aa-panel');
    if (aaPanelEl && !aaEnabled) aaPanelEl.hidden = true;
    const desiredSub = (!aiRefEnabled && ctx.state.planejarSub === 'ai_history') ? 'sim' : (ctx.state.planejarSub || 'sim');
    setSubTab(ctx, desiredSub, { fromRender: true });
    _syncSimRefinerBar(ctx, root, gs);
    _renderModelsGuide(ctx, root, globalState || {});
    _renderRunway(root, globalState || {});
    const simRes = (ctx.state && ctx.state.lastSimResult) || {};
    const blocksEl = root.querySelector('#sim-blocks-preview');
    if (blocksEl && Array.isArray(simRes.suggested_blocks)) {
      blocksEl.innerHTML = simRes.suggested_blocks.map((b) => '<div class="p-pill p-pill-neutral">' + core.esc(b.label || b.id || 'Bloco') + '</div>').join('');
    }
  }

  function syncRefinerControls(root) {
    if (!root) return;
    const modSel = root.querySelector('#sim-refiner-model-sel');
    const effSel = root.querySelector('#sim-refiner-effort-sel');
    if (modSel) modSel.dataset.renderSig = '';
    if (effSel) effSel.dataset.renderSig = '';
    _syncSimRefinerBar(null, root, { settings: { predictor: { llmRefiner: { provider: (root.querySelector('#set-refiner-provider') || {}).value, model: (root.querySelector('#set-refiner-model') || {}).value, reasoningEffort: (root.querySelector('#set-refiner-effort') || {}).value, enabled: Boolean((root.querySelector('#set-refiner-enabled') || {}).checked) } } } });
  }

  function ensureAiHistoryLoaded(ctx, opts) {
    if (!ctx || !ctx.root) return;
    if (ctx.state && ctx.state._aiHistoryLoaded && ctx.state.aiHistory && !(opts && opts.force) && !ctx.state._aiHistoryDirty) {
      _renderAiHistory(ctx, ctx.root);
      return;
    }
    _loadAiHistory(ctx, ctx.root, opts || {});
  }

  ns.viewsPlanejar = { template, bind, render, setSubTab, syncRefinerControls, ensureAiHistoryLoaded };
})();
