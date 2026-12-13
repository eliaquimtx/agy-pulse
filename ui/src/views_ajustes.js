(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  function template() {
    return (
      '<div class="p-view" id="ajustes-root">' +
      '  <div class="p-grid-2">' +
      '    <section class="p-panel p-stack-lg" data-module-id="ajustes_general">' +
      '      <h2 class="p-panel-title">Preferências gerais</h2>' +
      '      <div class="p-stack">' +
      '        <div class="p-setting-row">' +
      '          <div><div style="font-size:12.5px;font-weight:600">Aparência</div><div class="p-subtle" style="font-size:12px">Sincroniza com o Antigravity ou fixa Claro/Escuro</div></div>' +
      '          <select class="p-select" id="set-themeMode"><option value="auto">Seguir sistema</option><option value="light">Claro</option><option value="dark">Escuro</option></select>' +
      '        </div>' +
      '        <div class="p-setting-row">' +
      '          <div><div style="font-size:12.5px;font-weight:600">Prioridade das recomendações</div><div class="p-subtle" style="font-size:12px">Equilíbrio entre economizar cota e qualidade</div></div>' +
      '          <select class="p-select" id="set-lambdaProfile"><option value="auto">Auto (inteligente)</option><option value="balanced">Equilibrado</option><option value="frugal">Economizar cota</option><option value="quality">Máxima qualidade</option></select>' +
      '        </div>' +
      '        <div class="p-setting-row">' +
      '          <div><div style="font-size:12.5px;font-weight:600">Abrir Popup HUD automaticamente</div><div class="p-subtle" style="font-size:12px">Inicia a janela flutuante junto com o Antigravity</div></div>' +
      '          <label class="p-switch"><input type="checkbox" id="set-autoLaunchPopup"><span class="p-switch-track"></span></label>' +
      '        </div>' +
      '        <div class="p-setting-row">' +
      '          <div><div style="font-size:12.5px;font-weight:600">Atalho global do Popup</div><div class="p-subtle" style="font-size:12px">Mostra ou oculta a janela em qualquer tela</div></div>' +
      '          <input class="p-input tabular" id="set-globalHotkey" style="width:118px;text-align:center" placeholder="Ctrl+Alt+P">' +
      '        </div>' +
      '        <div class="p-setting-row">' +
      '          <div><div style="font-size:12.5px;font-weight:600">Resumo discreto no chat</div><div class="p-subtle" style="font-size:12px">Exibe aviso compacto quando houver desalinhamento</div></div>' +
      '          <select class="p-select" id="set-inlineFooterMode"><option value="off">Desligado</option><option value="alerts_only">Só em alertas</option><option value="always">Sempre</option></select>' +
      '        </div>' +
      '      </div>' +
      '      <div style="display:flex;justify-content:flex-end">' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-btn">Salvar preferências</button>' +
      '      </div>' +
      '    </section>' +
      '    <section class="p-panel p-stack-lg">' +
      '      <div class="p-panel-head">' +
      '        <div><h2 class="p-panel-title">Catálogo de modelos e preços</h2><p class="p-section-sub">Usado para calcular economia e comparar modelos.</p></div>' +
      '        <div class="p-row-actions" style="gap:6px">' +
      '          <span class="p-pill p-pill-neutral" id="matrix-source-badge">Padrão</span>' +
      '          <span class="p-pill p-pill-ok" id="matrix-ttl-badge">Atualizado</span>' +
      '        </div>' +
      '      </div>' +
      '      <div id="tiers-list" class="p-stack-sm"></div>' +
      '      <div class="p-row-actions">' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-open-matrix">Abrir Matriz de Modelos</button>' +
      '        <button type="button" class="p-btn p-btn-sm" id="set-sync-prices">Sincronizar preços</button>' +
      '        <button type="button" class="p-btn p-btn-soft p-btn-sm" id="set-search-models">Pesquisar modelos novos</button>' +
      '      </div>' +
      '    </section>' +
      '  </div>' +
      '  <section class="p-panel p-stack-lg" id="ajustes-alerts-panel" data-module-id="ajustes_alerts">' +
      '    <div class="p-panel-head">' +
      '      <div><h2 class="p-panel-title">Alertas e notificações</h2><p class="p-section-sub">Sincronizado entre Dashboard, Side Panel e Popup HUD.</p></div>' +
      '      <div class="p-row-actions">' +
      '        <button type="button" class="p-btn p-btn-sm" id="set-test-sound">Testar alerta</button>' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-alerts-btn">Salvar alertas</button>' +
      '      </div>' +
      '    </div>' +
      '    <div class="p-grid-2">' +
      '      <div class="p-sub p-stack-sm">' +
      '        <div style="font-size:12px;font-weight:600">Alertas de agora (reativos)</div>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Cota 5h ou semanal baixa (aviso 25% · crítico 10%)</span><input type="checkbox" id="set-notif-quota" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Chat na zona de compactação (≥ 75%)</span><input type="checkbox" id="set-notif-ctx" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Modelo acima do necessário para a tarefa</span><input type="checkbox" id="set-notif-overkill" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Atividade detectada após cota 0%</span><input type="checkbox" id="set-notif-anomaly" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Lembrar de calibrar cota antiga</span><input type="checkbox" id="set-notif-stale" checked></label>' +
      '      </div>' +
      '      <div class="p-sub p-stack-sm" style="border-color:var(--pred-border)">' +
      '        <div class="p-row-between"><span style="font-size:12px;font-weight:600;color:var(--pred)">Alertas antecipados (previsões)</span><span class="p-pill p-pill-pred">Inteligente</span></div>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Cota pode acabar antes do reset</span><input type="checkbox" id="set-pred-runway" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Cota sobrando perto de expirar</span><input type="checkbox" id="set-pred-surplus" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Aviso antecipado de /compact (turnos restantes)</span><input type="checkbox" id="set-pred-compact" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Possível loop de retrabalho detectado</span><input type="checkbox" id="set-pred-rework" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Deriva de saúde do modelo (CUSUM / latência)</span><input type="checkbox" id="set-pred-drift" data-v2-alert="modelHealthDrift" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Rotação recomendada entre contas</span><input type="checkbox" id="set-pred-rotation" data-v2-alert="accountRotation" checked></label>' +
      '        <div class="p-setting-row" style="font-size:12px;padding-top:4px">' +
      '          <span class="p-muted">Som e Não Perturbe (22:00–08:00)</span>' +
      '          <select class="p-select" id="set-soundPreset"><option value="soft">Chime suave · 50%</option><option value="double">Duplo · 55%</option><option value="chime">Sino · 50%</option><option value="glass">Cristal · 50%</option><option value="bong">Bong · 50%</option><option value="urgent">Urgente · 60%</option><option value="none">Silencioso</option></select>' +
      '        </div>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Notificações nativas do sistema (Windows / macOS)</span><input type="checkbox" id="set-notif-os-enabled" checked></label>' +
      '        <label class="p-setting-row" style="font-size:12px"><span>Som nas notificações do sistema</span><input type="checkbox" id="set-notif-os-sound" checked></label>' +
      '        <div class="p-setting-row" style="font-size:12px;padding-top:4px">' +
      '          <span class="p-muted">Valide a entrega nativa do SO</span>' +
      '          <button type="button" class="p-btn p-btn-xs" id="set-test-os-notif">Testar notificação do sistema</button>' +
      '        </div>' +
      '      </div>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack-lg" id="ajustes-tooltips-panel" data-module-id="ajustes_tooltips">' +
      '    <div class="p-panel-head">' +
      '      <div><h2 class="p-panel-title">Tooltips e explicações</h2><p class="p-section-sub">Escolha se as explicações aparecem, como são ativadas e quais itens ficam ligados.</p></div>' +
      '      <div class="p-row-actions">' +
      '        <label class="p-switch" title="Ligar ou desligar todos os tooltips"><input type="checkbox" id="set-tooltips-enabled" checked><span class="p-switch-track"></span></label>' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-tooltips-btn">Salvar tooltips</button>' +
      '      </div>' +
      '    </div>' +
      '    <div id="set-tooltips-body" class="p-stack">' +
      '      <div class="p-setting-row">' +
      '        <div><div style="font-size:12.5px;font-weight:600">Como ativar o tooltip</div><div class="p-subtle" style="font-size:12px">Abre ao passar o mouse no card inteiro, só ao passar no ícone "i" ou só ao clicar no "i"</div></div>' +
      '        <select class="p-select" id="set-tooltips-trigger">' +
      '          <option value="card_hover">Card inteiro (hover ou clique)</option>' +
      '          <option value="icon_hover">Só ao passar o mouse no "i"</option>' +
      '          <option value="icon_click">Só ao clicar no "i"</option>' +
      '        </select>' +
      '      </div>' +
      '      <div class="p-tt-toolbar">' +
      '        <span class="p-pill p-pill-neutral tabular" id="set-tooltips-count">0 de 0 ativos</span>' +
      '        <input type="search" class="p-input p-tt-search" id="set-tooltips-search" placeholder="Filtrar explicação por nome..." aria-label="Filtrar tooltips">' +
      '        <div class="p-row-actions">' +
      '          <button type="button" class="p-btn p-btn-xs" id="set-tooltips-all-on">Ligar todos</button>' +
      '          <button type="button" class="p-btn p-btn-xs" id="set-tooltips-all-off">Desligar todos</button>' +
      '        </div>' +
      '      </div>' +
      '      <div id="set-tooltips-groups" class="p-tt-groups"></div>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack" data-module-id="ajustes_ai_refiner">' +
      '    <div class="p-panel-head">' +
      '      <div><h3 class="p-panel-title-sm">Análise profunda com IA (opcional)</h3><p class="p-section-sub">Refina o simulador usando um modelo local (Ollama) ou API própria. Nenhum texto bruto é salvo no banco.</p></div>' +
      '      <div class="p-row-actions">' +
      '        <label class="p-switch" title="Ativar análise profunda com IA"><input type="checkbox" id="set-refiner-enabled"><span class="p-switch-track"></span></label>' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-refiner-btn">Salvar IA</button>' +
      '      </div>' +
      '    </div>' +
      '    <div class="p-grid-2" style="gap:10px">' +
      '      <label class="p-field"><span>Provedor</span><select class="p-select" id="set-refiner-provider" aria-label="Provedor"><option value="ollama">Ollama (Local)</option><option value="gemini_api">Gemini API (Google)</option><option value="openrouter">OpenRouter</option><option value="anthropic">Claude (Anthropic)</option><option value="groq">Groq</option><option value="xai">Grok (xAI)</option><option value="huggingface">Hugging Face</option><option value="openai_compatible">OpenAI-compatible</option></select></label>' +
      '      <label class="p-field"><span>Modelo</span><div class="p-row-nowrap"><select class="p-select" id="set-refiner-model-select" aria-label="Selecionar modelo disponível" style="display:none;flex:1;min-width:0"></select><input class="p-input" id="set-refiner-model" list="set-refiner-models-list" style="flex:1;min-width:0" placeholder="qwen2.5:1.5b" aria-label="Modelo" /><button type="button" class="p-btn p-btn-sm" id="set-list-refiner-models" title="Buscar lista de modelos disponíveis no provedor">Listar</button><button type="button" class="p-btn p-btn-sm" id="set-test-refiner">Testar</button></div><datalist id="set-refiner-models-list"></datalist><div id="set-refiner-models-hint" class="p-subtle" style="font-size:11px;margin-top:3px;display:none"></div></label>' +
      '      <label class="p-field" id="set-refiner-endpoint-wrap"><span>Endereço (Ollama / OpenAI-compatible)</span><input class="p-input" id="set-refiner-endpoint" placeholder="127.0.0.1:11434" aria-label="Endereço" /></label>' +
      '      <label class="p-field" id="set-refiner-effort-wrap" style="display:none"><span>Esforço de raciocínio</span><select class="p-select" id="set-refiner-effort" aria-label="Esforço de raciocínio"></select><div id="set-refiner-effort-hint" class="p-subtle" style="font-size:11px;margin-top:3px">Define o quanto o modelo raciocina antes de classificar. Mínimo/Baixo é mais rápido; Alto é mais profundo.</div></label>' +
      '      <div class="p-field" id="set-refiner-apikey-wrap" style="grid-column:1 / -1;display:none">' +
      '        <div class="p-row-between" style="margin-bottom:4px">' +
      '          <span id="set-refiner-apikey-label">API Key (Gemini API)</span>' +
      '          <span id="set-refiner-apikey-badge" class="p-pill p-pill-neutral" style="font-size:11px">Não configurada</span>' +
      '        </div>' +
      '        <div class="p-row-nowrap" style="gap:8px">' +
      '          <input type="password" class="p-input" id="set-refiner-apikey" style="flex:1" autocomplete="off" spellcheck="false" placeholder="Cole sua API key (fica oculta e protegida após salvar)" aria-label="API Key" />' +
      '          <button type="button" class="p-btn p-btn-sm" id="set-refiner-apikey-clear" style="display:none">Remover chave</button>' +
      '        </div>' +
      '        <div id="set-refiner-apikey-status" class="p-subtle" style="font-size:11.5px;margin-top:4px">Salva localmente de forma protegida (criptografada no usuário do sistema) e nunca reexibida em texto plano.</div>' +
      '      </div>' +
      '    </div>' +
      '    <details id="set-refiner-adv-wrap" style="margin-top:2px;font-size:12px">' +
      '      <summary class="p-subtle" style="cursor:pointer;user-select:none">Opções avançadas (variável de ambiente como fallback)</summary>' +
      '      <div style="margin-top:8px;max-width:360px">' +
      '        <label class="p-field"><span>Variável de ambiente da API key</span><input class="p-input" id="set-refiner-apikey-env" placeholder="GEMINI_API_KEY" aria-label="Variável de ambiente da API key" /></label>' +
      '      </div>' +
      '    </details>' +
      '  </section>' +
      '  <section class="p-panel p-stack" id="ajustes-stop-escalate-panel" data-module-id="ajustes_stop_escalate">' +
      '    <div class="p-panel-head">' +
      '      <div><h2 class="p-panel-title">Interrupção automática em loops (Stop &amp; Escalate)</h2><p class="p-section-sub">Desativado por padrão. Quando ligado, instrui o agente em execução a pausar a tarefa, explicar o erro e gerar um prompt de handoff (Novo Chat ou /compact) com o modelo sugerido.</p></div>' +
      '      <div class="p-row-nowrap" style="gap:8px;align-items:center">' +
      '        <span class="p-pill p-pill-neutral" id="set-stop-escalate-badge">Desativado</span>' +
      '        <label class="p-switch" title="Ativar/desativar interrupção automática em loops"><input type="checkbox" id="set-stop-escalate-enabled" aria-label="Ativar interrupção automática em loops" /><span class="p-switch-track"></span></label>' +
      '      </div>' +
      '    </div>' +
      '    <div id="set-stop-escalate-confirm" class="p-sub p-stack" hidden style="border:1px solid var(--warn, #d97706);background:rgba(217,119,6,0.08);padding:10px 12px;border-radius:8px;gap:8px">' +
      '      <div style="font-size:12px;line-height:1.45"><strong>Atenção antes de ativar:</strong> o plugin pode interpretar sinais locais de erro ou gasto alto de tokens como loop e pedir ao agente que <strong>interrompa o chat atual</strong> e sugira migrar para outro modelo. Falsos positivos podem pausar conversas que não precisavam ser encerradas.</div>' +
      '      <div class="p-row-actions" style="gap:8px">' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-stop-escalate-confirm-btn">Entendi os riscos — ativar</button>' +
      '        <button type="button" class="p-btn p-btn-soft p-btn-sm" id="set-stop-escalate-cancel-btn">Cancelar</button>' +
      '      </div>' +
      '    </div>' +
      '    <div id="set-stop-escalate-active-note" class="p-subtle" hidden style="font-size:11.5px">Ativo: em loops críticos de erro, oscilação de edições ou perda de convergência, o agente será instruído a pausar e gerar o prompt de escalação. Desative aqui se notar interrupções indevidas.</div>' +
      '  </section>' +
      '  <section class="p-panel p-stack" id="ajustes-aa-panel" data-module-id="ajustes_benchmarks_aa">' +
      '    <div class="p-panel-head">' +
      '      <div><h2 class="p-panel-title">Benchmarks externos · Artificial Analysis API v2</h2><p class="p-section-sub">Opcional (tier gratuito em artificialanalysis.ai). Preenche o Intelligence Index e Coding Index na Matriz de Modelos e no Sincronizador de Preços.</p></div>' +
      '      <div class="p-row-nowrap" style="gap:8px;align-items:center">' +
      '        <span class="p-pill p-pill-neutral" id="set-aa-status-badge">Não configurada</span>' +
      '        <label class="p-switch" title="Ativar/desativar Benchmarks Artificial Analysis"><input type="checkbox" id="set-aa-enabled" checked aria-label="Ativar benchmarks Artificial Analysis" /><span class="p-switch-track"></span></label>' +
      '      </div>' +
      '    </div>' +
      '    <div class="p-row-nowrap" style="gap:6px">' +
      '      <input type="password" class="p-input" id="set-aa-apikey" style="flex:1" autocomplete="off" spellcheck="false" placeholder="Cole sua API key gratuita do Artificial Analysis (ou use ARTIFICIAL_ANALYSIS_API_KEY)" aria-label="API Key do Artificial Analysis" />' +
      '      <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-aa-save-btn">Salvar chave</button>' +
      '      <button type="button" class="p-btn p-btn-soft p-btn-sm" id="set-aa-clear-btn" hidden>Remover</button>' +
      '    </div>' +
      '    <div class="p-row-between" style="flex-wrap:wrap;gap:6px">' +
      '      <span id="set-aa-hint" class="p-subtle" style="font-size:11.5px">Salva criptografada localmente (DPAPI/Keychain) com cache de 6h para respeitar o limite diário da API.</span>' +
      '      <button type="button" class="p-link-btn" id="set-aa-open-matrix-btn" style="font-size:11.5px">Abrir Matriz de Modelos</button>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack-lg" id="ajustes-updates-panel" data-module-id="ajustes_updates">' +
      '    <div class="p-panel-head">' +
      '      <div><h2 class="p-panel-title">Atualizações do plugin</h2><p class="p-section-sub">Verifica novas versões no GitHub Releases mantendo seus dados locais intactos.</p></div>' +
      '      <span class="p-pill p-pill-neutral" id="upd-status-badge">Não verificado</span>' +
      '    </div>' +
      '    <div class="p-grid-2">' +
      '      <div class="p-sub p-row-between" style="font-size:12px"><span class="p-muted">Versão instalada</span><strong class="tabular" id="upd-current-version">—</strong></div>' +
      '      <div class="p-sub p-row-between" style="font-size:12px"><span class="p-muted">Última versão</span><strong class="tabular" id="upd-latest-version">—</strong></div>' +
      '    </div>' +
      '    <div class="p-sub" id="upd-release-notes" hidden style="font-size:12px;white-space:pre-wrap;max-height:140px;overflow:auto"></div>' +
      '    <div class="p-row-actions">' +
      '      <button type="button" class="p-btn p-btn-sm" id="upd-check-btn">Verificar agora</button>' +
      '      <button type="button" class="p-btn p-btn-primary p-btn-sm" id="upd-apply-btn" hidden>Atualizar agora</button>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack" id="ajustes-advanced-slot" style="border-style:dashed;border-color:var(--border-strong)">' +
      '    <div class="p-row-between">' +
      '      <div class="p-row" style="gap:10px"><h2 class="p-panel-title">Modo Avançado (Laboratório)</h2><span class="p-pill p-pill-neutral">Espaço reservado · Em breve</span></div>' +
      '      <label class="p-switch" title="Disponível em uma fase futura"><input type="checkbox" disabled><span class="p-switch-track"></span></label>' +
      '    </div>' +
      '    <p class="p-muted" style="margin:0;font-size:12px">Estrutura já prevista na interface para quem quiser controle total no futuro — sem poluir a experiência diária hoje:</p>' +
      '    <div class="p-grid-3" style="opacity:0.74;font-size:12px">' +
      '      <div class="p-sub"><strong>Parâmetros de calibração</strong><div class="p-subtle" style="margin-top:3px">Pesos de economia, suavização de ritmo e sensibilidade de previsão</div></div>' +
      '      <div class="p-sub"><strong>Métricas detalhadas de auditoria</strong><div class="p-subtle" style="margin-top:3px">Margem de erro detalhada, intervalos de confiança e auditoria por etapa</div></div>' +
      '      <div class="p-sub"><strong>Regras customizadas</strong><div class="p-subtle" style="margin-top:3px">Overrides manuais por modelo, projeto, teto de contexto e pools</div></div>' +
      '    </div>' +
      '  </section>' +
      '</div>'
    );
  }

  var REFINER_PROVIDERS = {
    ollama: {
      label: 'Ollama (Local)',
      needsEndpoint: true,
      needsKey: false,
      defaultModel: 'qwen2.5:1.5b',
      endpointPlaceholder: '127.0.0.1:11434',
      envVar: '',
      keyPlaceholder: ''
    },
    gemini_api: {
      label: 'Gemini API',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'gemini-3.5-flash-lite',
      endpointPlaceholder: '',
      envVar: 'GEMINI_API_KEY',
      keyPlaceholder: 'Cole sua chave Gemini API (ex: AIza...)'
    },
    openrouter: {
      label: 'OpenRouter',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'google/gemini-2.5-flash',
      endpointPlaceholder: '',
      envVar: 'OPENROUTER_API_KEY',
      keyPlaceholder: 'Cole sua chave OpenRouter (ex: sk-or-...)'
    },
    anthropic: {
      label: 'Claude (Anthropic)',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'claude-haiku-4-5',
      endpointPlaceholder: '',
      envVar: 'ANTHROPIC_API_KEY',
      keyPlaceholder: 'Cole sua chave Anthropic (ex: sk-ant-...)'
    },
    groq: {
      label: 'Groq',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'llama-3.1-8b-instant',
      endpointPlaceholder: '',
      envVar: 'GROQ_API_KEY',
      keyPlaceholder: 'Cole sua chave Groq (ex: gsk_...)'
    },
    xai: {
      label: 'Grok (xAI)',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'grok-3-mini',
      endpointPlaceholder: '',
      envVar: 'XAI_API_KEY',
      keyPlaceholder: 'Cole sua chave xAI (ex: xai-...)'
    },
    huggingface: {
      label: 'Hugging Face',
      needsEndpoint: false,
      needsKey: true,
      defaultModel: 'Qwen/Qwen2.5-7B-Instruct',
      endpointPlaceholder: '',
      envVar: 'HF_TOKEN',
      keyPlaceholder: 'Cole seu token Hugging Face (ex: hf_...)'
    },
    openai_compatible: {
      label: 'OpenAI-compatible',
      needsEndpoint: true,
      needsKey: true,
      keyOptional: true,
      defaultModel: 'gpt-4o-mini',
      endpointPlaceholder: 'api.openai.com/v1',
      envVar: 'OPENAI_API_KEY',
      keyPlaceholder: 'Cole sua API key (fica oculta após salvar)'
    }
  };

  function _normalizeProviderId(raw) {
    var p = String(raw || 'ollama').trim().toLowerCase();
    if (p === 'gemini' || p === 'google') return 'gemini_api';
    if (p === 'claude' || p === 'anthropic_api') return 'anthropic';
    if (p === 'open_router' || p === 'open-router') return 'openrouter';
    if (p === 'grok' || p === 'x.ai' || p === 'xai_api') return 'xai';
    if (p === 'groq_api') return 'groq';
    if (p === 'hf' || p === 'hugging_face' || p === 'hugging-face') return 'huggingface';
    if (p === 'openai' || p === 'openai-compatible') return 'openai_compatible';
    return REFINER_PROVIDERS[p] ? p : 'ollama';
  }

  function _isDefaultModelName(modelStr) {
    var cur = String(modelStr || '').trim().toLowerCase();
    if (!cur) return true;
    var keys = Object.keys(REFINER_PROVIDERS);
    for (var i = 0; i < keys.length; i++) {
      if (REFINER_PROVIDERS[keys[i]].defaultModel.toLowerCase() === cur) return true;
    }
    return cur === 'qwen2.5:3b' || cur.indexOf('qwen2.5:') === 0;
  }

  var EFFORT_LABELS = {
    auto: 'Automático (padrão do provedor)',
    minimal: 'Mínimo (mais rápido / econômico)',
    low: 'Baixo',
    medium: 'Médio',
    high: 'Alto (análise mais profunda)'
  };

  var EFFORT_SHORT_LABELS = {
    auto: 'Esforço: Auto',
    minimal: 'Esforço: Mínimo',
    low: 'Esforço: Baixo',
    medium: 'Esforço: Médio',
    high: 'Esforço: Alto'
  };

  function _detectClientEffortSupport(providerId, modelId, infoMap) {
    var mid = String(modelId || '').trim();
    var info = infoMap && mid && infoMap[mid];
    if (info && typeof info.supports_effort === 'boolean') {
      return {
        supports: info.supports_effort,
        levels: Array.isArray(info.effort_levels) && info.effort_levels.length ? info.effort_levels : ['auto', 'minimal', 'low', 'medium', 'high']
      };
    }
    var prov = _normalizeProviderId(providerId);
    var low = mid.toLowerCase();
    var full = ['auto', 'minimal', 'low', 'medium', 'high'];
    var pro = ['auto', 'low', 'medium', 'high'];
    if (!low) return { supports: false, levels: [] };
    if (prov === 'gemini_api') {
      if (low.indexOf('gemini-3') === 0 || low.indexOf('gemini-4') === 0 || low.indexOf('gemini-2.5') === 0 || low.indexOf('gemma-4') === 0 || low === 'gemini-flash-latest' || low === 'gemini-flash-lite-latest' || low === 'gemini-pro-latest') {
        return { supports: true, levels: (low.indexOf('-pro') >= 0 && low.indexOf('flash') < 0) ? pro : full };
      }
      return { supports: false, levels: [] };
    }
    if (prov === 'anthropic') {
      if (/claude-(3[.-]7|sonnet-4|opus-4|haiku-4-5|4)/.test(low)) return { supports: true, levels: full };
      return { supports: false, levels: [] };
    }
    if (prov === 'openrouter') {
      if (/(gemini-2\.5|gemini-3|gemini-4|claude-3\.7|claude-sonnet-4|claude-opus-4|claude-haiku-4\.5|deepseek-r1|qwen3|qwq|\/o1|\/o3|\/o4|gpt-5|gpt-oss|grok-3-mini|grok-4)/.test(low)) {
        return { supports: true, levels: full };
      }
      return { supports: false, levels: [] };
    }
    if (prov === 'xai') {
      if (low.indexOf('grok-3-mini') >= 0) return { supports: true, levels: ['auto', 'low', 'high'] };
      if (low.indexOf('grok-4') >= 0 && low.indexOf('fast') < 0) return { supports: true, levels: pro };
      return { supports: false, levels: [] };
    }
    if (prov === 'groq') {
      if (/(qwen3|qwen-qwq|deepseek-r1|gpt-oss)/.test(low)) return { supports: true, levels: full };
      return { supports: false, levels: [] };
    }
    if (prov === 'ollama') {
      if (/(qwen3|deepseek-r1|qwq|gpt-oss|gemma4|gemma-4|magistral|cogito|phi4-reasoning)/.test(low)) return { supports: true, levels: full };
      return { supports: false, levels: [] };
    }
    if (prov === 'openai_compatible' || prov === 'huggingface') {
      if (/(^|[\/:-])(o1|o3|o4|gpt-5|gpt-oss|deepseek-r1|qwen3|qwq)/.test(low)) return { supports: true, levels: full };
      return { supports: false, levels: [] };
    }
    return { supports: false, levels: [] };
  }

  function _syncRefinerEffortUI(root, preferredVal) {
    var wrap = root.querySelector('#set-refiner-effort-wrap');
    var sel = root.querySelector('#set-refiner-effort');
    if (!wrap || !sel) return;
    var prov = _normalizeProviderId((root.querySelector('#set-refiner-provider') || {}).value);
    var modelVal = String((root.querySelector('#set-refiner-model') || {}).value || '').trim();
    var cap = _detectClientEffortSupport(prov, modelVal, root._refinerModelInfoMap);
    if (!cap.supports || !cap.levels.length) {
      wrap.style.display = 'none';
      return;
    }
    var cur = String(preferredVal != null ? preferredVal : (sel.value || 'auto')).trim().toLowerCase();
    if (cap.levels.indexOf(cur) < 0) cur = 'auto';
    sel.innerHTML = cap.levels.map(function (lvl) {
      var lbl = EFFORT_LABELS[lvl] || lvl;
      return '<option value="' + core.esc(lvl) + '"' + (lvl === cur ? ' selected' : '') + '>' + core.esc(lbl) + '</option>';
    }).join('');
    sel.value = cur;
    wrap.style.display = '';
  }

  function _buildRefinerSelectOptions(infos, curVal, opts) {
    var options = opts || {};
    var list = Array.isArray(infos) ? infos.filter(function (x) { return x && x.id; }) : [];
    var cur = String(curVal || '').trim();
    var hasCur = !cur || list.some(function (it) { return it.id === cur; });
    var freeItems = list.filter(function (x) { return Boolean(x.free_tier); });
    var paidItems = list.filter(function (x) { return !x.free_tier; });
    var optHtml = function (it) {
      var suffix = it.free_pool && !options.compact ? ('  [' + it.free_pool + ']') : (it.free_tier && options.compact ? ' (grátis)' : '');
      return '<option value="' + core.esc(it.id) + '"' + (it.id === cur ? ' selected' : '') + '>' + core.esc(it.id + suffix) + '</option>';
    };
    var bodyOpts = '';
    if (!hasCur && cur) {
      bodyOpts += '<option value="' + core.esc(cur) + '" selected>' + core.esc(cur + (list.length ? ' (atual)' : '')) + '</option>';
    }
    if (freeItems.length && paidItems.length) {
      bodyOpts +=
        '<optgroup label="Tier gratuito (' + freeItems.length + ')">' + freeItems.map(optHtml).join('') + '</optgroup>' +
        '<optgroup label="Outros / Pago (' + paidItems.length + ')">' + paidItems.map(optHtml).join('') + '</optgroup>';
    } else if (freeItems.length) {
      bodyOpts += '<optgroup label="Tier gratuito (' + freeItems.length + ')">' + freeItems.map(optHtml).join('') + '</optgroup>';
    } else {
      bodyOpts += list.map(optHtml).join('');
    }
    if (options.includePlaceholder) {
      var freeHeader = freeItems.length ? (' · ' + freeItems.length + ' grátis') : '';
      return '<option value="">Selecionar modelo (' + list.length + ' disponíveis' + freeHeader + ')…</option>' + bodyOpts;
    }
    return bodyOpts || '<option value="">Sem modelo configurado</option>';
  }

  function _populateRefinerModelsUI(root, models, providerId, modelInfos) {
    var infos = Array.isArray(modelInfos) && modelInfos.length
      ? modelInfos.filter(function (x) { return x && x.id; })
      : (Array.isArray(models) ? models.filter(Boolean).map(function (m) { return { id: m, free_tier: false, free_pool: '' }; }) : []);
    var dl = root.querySelector('#set-refiner-models-list');
    var sel = root.querySelector('#set-refiner-model-select');
    var hintEl = root.querySelector('#set-refiner-models-hint');
    var modelEl = root.querySelector('#set-refiner-model');
    var curVal = String((modelEl && modelEl.value) || '').trim();
    var infoById = {};
    infos.forEach(function (it) { infoById[it.id] = it; });
    root._refinerModelInfoMap = infoById;

    if (dl) {
      dl.innerHTML = infos.map(function (it) {
        return '<option value="' + core.esc(it.id) + '">' + core.esc(it.free_pool || '') + '</option>';
      }).join('');
    }
    if (sel) {
      if (infos.length) {
        var freeItems = infos.filter(function (x) { return Boolean(x.free_tier); });
        sel.innerHTML =
          _buildRefinerSelectOptions(infos, curVal, { includePlaceholder: false, compact: false }) +
          '<option value="__custom__">Outro modelo (digitar manualmente)…</option>';
        var useCustom = Boolean(root._refinerCustomModelMode);
        sel.style.display = useCustom ? 'none' : '';
        if (modelEl) modelEl.style.display = useCustom ? '' : 'none';
        if (hintEl) {
          var curInfo = infoById[curVal];
          hintEl.style.display = '';
          if (useCustom) {
            hintEl.innerHTML = 'Modo manual ativo (' + infos.length + ' modelo(s) disponíveis). <button type="button" class="p-link-btn" id="set-refiner-back-to-list" style="font-size:11px">Voltar à lista</button>';
          } else if (curInfo && curInfo.free_pool) {
            hintEl.textContent = (curInfo.free_tier ? 'Tier gratuito: ' : 'Cota/tier: ') + curInfo.free_pool + ' · ' + infos.length + ' modelo(s) na lista.';
          } else {
            hintEl.textContent = infos.length + ' modelo(s) carregado(s)' + (freeItems.length ? (' (' + freeItems.length + ' com tier gratuito no topo)') : '') + '.';
          }
        }
      } else {
        root._refinerCustomModelMode = false;
        sel.innerHTML = '';
        sel.style.display = 'none';
        if (modelEl) modelEl.style.display = '';
        if (hintEl) {
          hintEl.style.display = 'none';
          hintEl.textContent = '';
        }
      }
    }
    root._refinerModelsCache = root._refinerModelsCache || {};
    if (providerId && infos.length) {
      root._refinerModelsCache[providerId] = infos;
    }
    _syncRefinerEffortUI(root, null);
    if (ns.viewsPlanejar && ns.viewsPlanejar.syncRefinerControls) {
      ns.viewsPlanejar.syncRefinerControls(root);
    }
  }

  function _fetchRefinerModels(root, ctx, opts) {
    var options = opts || {};
    if (!ctx.transport || !ctx.transport.testLlmRefiner) return Promise.resolve(null);
    var savedRef = (ctx.state && ctx.state.settings && ctx.state.settings.predictor && ctx.state.settings.predictor.llmRefiner) || {};
    var provDom = (root.querySelector('#set-refiner-provider') || {}).value;
    var prov = _normalizeProviderId(options.provider || (root._refinerDirty ? provDom : (savedRef.provider || provDom)));
    var typedKey = String((root.querySelector('#set-refiner-apikey') || {}).value || '').trim();
    var reqPayload = {
      provider: prov,
      endpoint: (root._refinerDirty ? ((root.querySelector('#set-refiner-endpoint') || {}).value || '') : (savedRef.endpoint || (root.querySelector('#set-refiner-endpoint') || {}).value || '')),
      model: (root._refinerDirty ? ((root.querySelector('#set-refiner-model') || {}).value || '') : (savedRef.model || (root.querySelector('#set-refiner-model') || {}).value || '')),
      api_key_env_var: (root.querySelector('#set-refiner-apikey-env') || {}).value || savedRef.apiKeyEnvVar || (REFINER_PROVIDERS[prov] && REFINER_PROVIDERS[prov].envVar) || 'GEMINI_API_KEY'
    };
    if (typedKey) reqPayload.api_key = typedKey;
    var btn = options.buttonEl || null;
    var origLabel = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; if (!options.keepButtonLabel) btn.textContent = 'Buscando…'; }
    return ctx.transport.testLlmRefiner(reqPayload).then(function (res) {
      if (btn) { btn.disabled = false; btn.textContent = origLabel; }
      var models = res && Array.isArray(res.models) ? res.models : [];
      var infos = res && Array.isArray(res.model_infos) ? res.model_infos : [];
      if (models.length || infos.length) {
        _populateRefinerModelsUI(root, models, prov, infos);
      }
      if (!options.silent && ctx.showToast) {
        ctx.showToast({
          title: res && res.ok ? (options.listOnly ? (models.length + ' modelo(s) encontrados') : 'Conexão OK') : 'Sem resposta',
          body: (res && (res.message || res.error)) || 'Verificação concluída.',
          tone: res && res.ok ? 'ok' : 'warn'
        });
      }
      return res;
    }).catch(function () {
      if (btn) { btn.disabled = false; btn.textContent = origLabel; }
      if (!options.silent && ctx.showToast) {
        ctx.showToast({ title: 'Falha ao consultar provedor', body: 'Verifique o provedor, endereço e chave configurada.', tone: 'danger' });
      }
      return null;
    });
  }

  function _syncRefinerProviderUI(root, refinerState, userChanged) {
    var provEl = root.querySelector('#set-refiner-provider');
    var prov = _normalizeProviderId(provEl && provEl.value);
    var meta = REFINER_PROVIDERS[prov] || REFINER_PROVIDERS.ollama;
    var endpointWrap = root.querySelector('#set-refiner-endpoint-wrap');
    var endpointEl = root.querySelector('#set-refiner-endpoint');
    var apiKeyWrap = root.querySelector('#set-refiner-apikey-wrap');
    var apiKeyLabel = root.querySelector('#set-refiner-apikey-label');
    var apiKeyInput = root.querySelector('#set-refiner-apikey');
    var apiKeyBadge = root.querySelector('#set-refiner-apikey-badge');
    var apiKeyStatus = root.querySelector('#set-refiner-apikey-status');
    var apiKeyClear = root.querySelector('#set-refiner-apikey-clear');
    var advWrap = root.querySelector('#set-refiner-adv-wrap');
    var envEl = root.querySelector('#set-refiner-apikey-env');
    var modelEl = root.querySelector('#set-refiner-model');

    if (endpointWrap) endpointWrap.style.display = meta.needsEndpoint ? '' : 'none';
    if (endpointEl && meta.endpointPlaceholder) endpointEl.placeholder = meta.endpointPlaceholder;
    if (apiKeyWrap) apiKeyWrap.style.display = meta.needsKey ? '' : 'none';
    if (advWrap) advWrap.style.display = meta.needsKey ? '' : 'none';
    if (apiKeyLabel) {
      apiKeyLabel.textContent = 'API Key (' + meta.label + (meta.keyOptional ? ' · opcional' : '') + ')';
    }
    if (modelEl) {
      modelEl.placeholder = meta.defaultModel;
      if (userChanged && _isDefaultModelName(modelEl.value)) {
        modelEl.value = meta.defaultModel;
      }
    }
    if (envEl) {
      envEl.placeholder = meta.envVar || 'GEMINI_API_KEY';
      if (userChanged && meta.envVar) {
        envEl.value = meta.envVar;
      }
    }

    var ref = refinerState || {};
    var savedProv = _normalizeProviderId(ref.provider);
    var sameSavedProv = savedProv === prov;
    var hasKey = Boolean(ref.hasApiKey) && sameSavedProv;
    var hint = sameSavedProv ? String(ref.apiKeyHint || '') : '';
    var storage = sameSavedProv ? String(ref.apiKeyStorage || 'none') : 'none';
    var envName = String((envEl && envEl.value) || meta.envVar || ref.apiKeyEnvVar || 'GEMINI_API_KEY');
    var envPresent = sameSavedProv && Boolean(ref.envKeyPresent);

    if (apiKeyClear) apiKeyClear.style.display = Boolean(ref.hasApiKey) ? '' : 'none';
    if (apiKeyInput) {
      apiKeyInput.placeholder = hasKey
        ? ('Chave salva (' + (hint || '••••') + ') — cole outra para substituir')
        : (meta.keyPlaceholder || 'Cole sua API key (fica oculta após salvar)');
    }
    if (apiKeyBadge) {
      if (hasKey) {
        apiKeyBadge.textContent = 'Chave salva · oculta';
        apiKeyBadge.className = 'p-pill p-pill-ok';
      } else if (envPresent) {
        apiKeyBadge.textContent = 'Via ' + envName;
        apiKeyBadge.className = 'p-pill p-pill-ok';
      } else {
        apiKeyBadge.textContent = 'Não configurada';
        apiKeyBadge.className = 'p-pill p-pill-warn';
      }
    }
    if (apiKeyStatus) {
      if (hasKey) {
        var protLabel = storage === 'dpapi' ? 'protegida via criptografia do sistema (DPAPI)' : 'protegida localmente';
        apiKeyStatus.textContent = 'Chave ativa (' + (hint || '••••') + ') · ' + protLabel + '. Nunca é reexibida em texto plano.';
      } else if (envPresent) {
        apiKeyStatus.textContent = 'Detectada na variável de ambiente ' + envName + '. Você também pode colar uma chave acima para sobrescrever.';
      } else {
        apiKeyStatus.textContent = 'Cole sua API key acima e clique em Salvar IA. Ela fica oculta e protegida localmente.';
      }
    }
    _syncRefinerEffortUI(root, userChanged ? 'auto' : null);
  }

  function _getTooltipGroups() {
    var dict = (copy && copy.TOOLTIPS) || {};
    var baseGroups = (copy && Array.isArray(copy.TOOLTIP_GROUPS)) ? copy.TOOLTIP_GROUPS : [];
    var covered = {};
    var groups = [];
    baseGroups.forEach(function (g) {
      var keys = (g.keys || []).filter(function (k) {
        if (!dict[k] || covered[k]) return false;
        covered[k] = true;
        return true;
      });
      if (keys.length) groups.push({ id: g.id, label: g.label, keys: keys });
    });
    var extra = Object.keys(dict).filter(function (k) { return !covered[k]; });
    if (extra.length) {
      groups.push({ id: 'outros', label: 'Outros', keys: extra });
    }
    return groups;
  }

  function _syncTooltipUiCounters(root) {
    var enabledEl = root.querySelector('#set-tooltips-enabled');
    var bodyEl = root.querySelector('#set-tooltips-body');
    var triggerEl = root.querySelector('#set-tooltips-trigger');
    var masterOn = !enabledEl || Boolean(enabledEl.checked);
    if (bodyEl) bodyEl.classList.toggle('is-disabled', !masterOn);
    if (triggerEl) triggerEl.disabled = !masterOn;

    var allChecks = root.querySelectorAll('#set-tooltips-groups input[data-tt-key]');
    var total = allChecks.length;
    var active = 0;
    for (var i = 0; i < total; i++) {
      if (allChecks[i].checked) active += 1;
    }
    var countEl = root.querySelector('#set-tooltips-count');
    if (countEl) {
      countEl.textContent = masterOn
        ? (active + ' de ' + total + ' ativos')
        : ('Todos desligados (' + total + ')');
    }

    var groupEls = root.querySelectorAll('#set-tooltips-groups .p-tt-group');
    for (var g = 0; g < groupEls.length; g++) {
      var grp = groupEls[g];
      var items = grp.querySelectorAll('input[data-tt-key]');
      var gTotal = items.length;
      var gOn = 0;
      for (var j = 0; j < gTotal; j++) {
        if (items[j].checked) gOn += 1;
      }
      var gChk = grp.querySelector('input[data-tt-group]');
      if (gChk) {
        gChk.checked = gOn === gTotal && gTotal > 0;
        gChk.indeterminate = gOn > 0 && gOn < gTotal;
      }
      var gBadge = grp.querySelector('[data-tt-group-count]');
      if (gBadge) gBadge.textContent = gOn + '/' + gTotal;
    }
  }

  function _renderTooltipsChecklist(root, tooltipPrefs) {
    var host = root.querySelector('#set-tooltips-groups');
    if (!host) return;
    var dict = (copy && copy.TOOLTIPS) || {};
    var groups = _getTooltipGroups();
    var norm = (core && core.normalizeTooltipPrefs)
      ? core.normalizeTooltipPrefs(tooltipPrefs)
      : { enabled: true, trigger: 'card_hover', disabledKeys: [] };
    var disabledMap = {};
    norm.disabledKeys.forEach(function (k) { disabledMap[k] = true; });

    if (!host.dataset.built) {
      host.dataset.built = '1';
      host.innerHTML = groups.map(function (g) {
        var itemsHtml = g.keys.map(function (k) {
          var spec = dict[k] || {};
          var title = spec.title || k;
          var desc = spec.what || '';
          var searchBlob = (title + ' ' + desc + ' ' + k).toLowerCase();
          return (
            '<label class="p-tt-item" data-tt-search="' + core.esc(searchBlob) + '">' +
              '<input type="checkbox" data-tt-key="' + core.esc(k) + '"' + (disabledMap[k] ? '' : ' checked') + '>' +
              '<span class="p-tt-item-txt">' +
                '<span class="p-tt-item-title">' + core.esc(title) + '</span>' +
                (desc ? '<span class="p-tt-item-desc">' + core.esc(desc) + '</span>' : '') +
              '</span>' +
            '</label>'
          );
        }).join('');
        return (
          '<details class="p-tt-group" data-tt-group-wrap="' + core.esc(g.id) + '">' +
            '<summary class="p-tt-group-head">' +
              '<label class="p-tt-group-toggle" data-tt-stop="1">' +
                '<input type="checkbox" data-tt-group="' + core.esc(g.id) + '">' +
                '<span>' + core.esc(g.label) + '</span>' +
              '</label>' +
              '<span class="p-pill p-pill-neutral tabular" data-tt-group-count="1">0/0</span>' +
            '</summary>' +
            '<div class="p-tt-list">' + itemsHtml + '</div>' +
          '</details>'
        );
      }).join('');
      host.querySelectorAll('[data-tt-stop="1"]').forEach(function (lbl) {
        lbl.addEventListener('click', function (e) { e.stopPropagation(); });
      });
    } else {
      var boxes = host.querySelectorAll('input[data-tt-key]');
      for (var i = 0; i < boxes.length; i++) {
        var key = boxes[i].getAttribute('data-tt-key');
        boxes[i].checked = !disabledMap[key];
      }
    }
    _syncTooltipUiCounters(root);
  }

  function _collectTooltipsPrefs(root) {
    var enabledEl = root.querySelector('#set-tooltips-enabled');
    var triggerEl = root.querySelector('#set-tooltips-trigger');
    var disabledKeys = [];
    var boxes = root.querySelectorAll('#set-tooltips-groups input[data-tt-key]');
    for (var i = 0; i < boxes.length; i++) {
      if (!boxes[i].checked) {
        var k = boxes[i].getAttribute('data-tt-key');
        if (k) disabledKeys.push(k);
      }
    }
    return {
      enabled: !enabledEl || Boolean(enabledEl.checked),
      trigger: (triggerEl && triggerEl.value) || 'card_hover',
      disabledKeys: disabledKeys
    };
  }

  function _collectSettingsPayload(root, ctx) {
    var curNotif = (ctx.state && ctx.state.settings && ctx.state.settings.notifications) || {};
    var curPred = (ctx.state && ctx.state.settings && ctx.state.settings.predictor) || {};
    var curUiPrefs = (ctx.state && ctx.state.settings && ctx.state.settings.uiPrefs) || {};
    var hotkeyVal = String((root.querySelector('#set-globalHotkey') || {}).value || '').trim();
    var soundPreset = (root.querySelector('#set-soundPreset') || {}).value || 'soft';
    var typedApiKey = String((root.querySelector('#set-refiner-apikey') || {}).value || '').trim();
    var refinerPatch = Object.assign({}, curPred.llmRefiner || {}, {
      enabled: Boolean((root.querySelector('#set-refiner-enabled') || {}).checked),
      provider: (root.querySelector('#set-refiner-provider') || {}).value || 'ollama',
      endpoint: (root.querySelector('#set-refiner-endpoint') || {}).value || '',
      model: (root.querySelector('#set-refiner-model') || {}).value || '',
      reasoningEffort: (root.querySelector('#set-refiner-effort') || {}).value || 'auto',
      apiKeyEnvVar: (root.querySelector('#set-refiner-apikey-env') || {}).value || 'GEMINI_API_KEY'
    });
    delete refinerPatch.hasApiKey;
    delete refinerPatch.apiKeyStorage;
    delete refinerPatch.envKeyPresent;
    delete refinerPatch.clearApiKey;
    if (typedApiKey) {
      refinerPatch.apiKey = typedApiKey;
    } else {
      delete refinerPatch.apiKey;
    }
    var tooltipsPrefs = _collectTooltipsPrefs(root);
    return {
      themeMode: (root.querySelector('#set-themeMode') || {}).value || 'auto',
      lambdaProfile: (root.querySelector('#set-lambdaProfile') || {}).value || 'auto',
      inlineFooterMode: (root.querySelector('#set-inlineFooterMode') || {}).value || 'alerts_only',
      autoLaunchPopup: Boolean((root.querySelector('#set-autoLaunchPopup') || {}).checked),
      globalHotkeyEnabled: Boolean(hotkeyVal),
      globalHotkey: hotkeyVal || 'Ctrl+Alt+P',
      notifications: Object.assign({}, curNotif, {
        soundEnabled: soundPreset !== 'none',
        soundPreset: soundPreset,
        soundVolume: soundPreset === 'urgent' ? 0.6 : (soundPreset === 'double' ? 0.55 : 0.5),
        osNotificationsEnabled: Boolean((root.querySelector('#set-notif-os-enabled') || {}).checked),
        osSoundEnabled: Boolean((root.querySelector('#set-notif-os-sound') || {}).checked),
        categories: Object.assign({}, curNotif.categories || {}, {
          quotaLow: Boolean((root.querySelector('#set-notif-quota') || {}).checked),
          contextCompact: Boolean((root.querySelector('#set-notif-ctx') || {}).checked),
          modelMismatch: Boolean((root.querySelector('#set-notif-overkill') || {}).checked),
          quotaAnomaly: Boolean((root.querySelector('#set-notif-anomaly') || {}).checked),
          calibrationStale: Boolean((root.querySelector('#set-notif-stale') || {}).checked),
          quotaRunwayRisk: Boolean((root.querySelector('#set-pred-runway') || {}).checked),
          quotaSurplus: Boolean((root.querySelector('#set-pred-surplus') || {}).checked),
          contextForecast: Boolean((root.querySelector('#set-pred-compact') || {}).checked),
          reworkLoopRisk: Boolean((root.querySelector('#set-pred-rework') || {}).checked),
          modelHealthDrift: Boolean((root.querySelector('#set-pred-drift') || {}).checked),
          accountRotation: Boolean((root.querySelector('#set-pred-rotation') || {}).checked)
        })
      }),
      predictor: Object.assign({}, curPred, {
        llmRefiner: refinerPatch
      }),
      uiPrefs: Object.assign({}, curUiPrefs, {
        tooltips: tooltipsPrefs
      })
    };
  }

  function bind(ctx) {
    var root = ctx.root;
    var saveHandler = function (title, btnEl) {
      var payload = _collectSettingsPayload(root, ctx);
      if (ctx.applyTheme) ctx.applyTheme(payload.themeMode);
      if (core && typeof core.applyTooltipPrefs === 'function' && payload.uiPrefs && payload.uiPrefs.tooltips) {
        core.applyTooltipPrefs(payload.uiPrefs.tooltips, root);
      }
      if (!ctx.transport || !ctx.transport.updateSettings) return;
      var origLabel = btnEl ? btnEl.textContent : '';
      if (btnEl) {
        btnEl.disabled = true;
        btnEl.classList.add('is-busy');
        btnEl.textContent = 'Salvando…';
      }
      ctx.transport.updateSettings(payload).then(function (res) {
        root._generalDirty = false;
        root._alertsDirty = false;
        root._tooltipsDirty = false;
        root._refinerDirty = false;
        if (res && res.settings && typeof res.settings === 'object') {
          ctx.state.settings = res.settings;
          if (ctx.state.global && typeof ctx.state.global === 'object') {
            ctx.state.global.settings = res.settings;
          }
        }
        var keyEl = root.querySelector('#set-refiner-apikey');
        if (keyEl) keyEl.value = '';
        if (ctx.rerender) ctx.rerender();
        if (ctx.showToast) ctx.showToast({ title: title, body: 'Aplicadas no Dashboard, Side Panel e Popup.', tone: 'ok' });
        if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
      }).catch(function () {
        if (ctx.showToast) ctx.showToast({ title: 'Erro ao salvar preferências', body: 'Tente novamente em instantes.', tone: 'danger' });
      }).finally(function () {
        if (btnEl) {
          btnEl.disabled = false;
          btnEl.classList.remove('is-busy');
          btnEl.textContent = origLabel;
        }
      });
    };

    var markDirty = function (flag, selectors) {
      selectors.forEach(function (sel) {
        var el = root.querySelector(sel);
        if (!el) return;
        el.addEventListener('input', function () { root[flag] = true; });
        el.addEventListener('change', function () { root[flag] = true; });
      });
    };
    markDirty('_generalDirty', ['#set-themeMode', '#set-lambdaProfile', '#set-autoLaunchPopup', '#set-globalHotkey', '#set-inlineFooterMode']);
    markDirty('_alertsDirty', ['#set-notif-quota', '#set-notif-ctx', '#set-notif-overkill', '#set-notif-anomaly', '#set-notif-stale', '#set-pred-runway', '#set-pred-surplus', '#set-pred-compact', '#set-pred-rework', '#set-pred-drift', '#set-pred-rotation', '#set-soundPreset', '#set-notif-os-enabled', '#set-notif-os-sound']);
    markDirty('_refinerDirty', ['#set-refiner-provider', '#set-refiner-model', '#set-refiner-effort', '#set-refiner-endpoint', '#set-refiner-apikey', '#set-refiner-apikey-env']);

    var provSel = root.querySelector('#set-refiner-provider');
    if (provSel) {
      provSel.addEventListener('change', function () {
        root._refinerDirty = true;
        var curRef = (ctx.state && ctx.state.settings && ctx.state.settings.predictor && ctx.state.settings.predictor.llmRefiner) || {};
        _syncRefinerProviderUI(root, curRef, true);
        var nextProv = _normalizeProviderId(provSel.value);
        var cached = (root._refinerModelsCache && root._refinerModelsCache[nextProv]) || [];
        _populateRefinerModelsUI(root, null, nextProv, cached);
        if (nextProv === 'ollama' && !cached.length) {
          _fetchRefinerModels(root, ctx, { silent: true });
        }
      });
    }

    var modelSel = root.querySelector('#set-refiner-model-select');
    if (modelSel) {
      modelSel.addEventListener('change', function () {
        if (!modelSel.value) return;
        var modelEl = root.querySelector('#set-refiner-model');
        var hintEl = root.querySelector('#set-refiner-models-hint');
        if (modelSel.value === '__custom__') {
          root._refinerCustomModelMode = true;
          modelSel.style.display = 'none';
          if (modelEl) {
            modelEl.style.display = '';
            modelEl.focus();
            modelEl.select();
          }
          if (hintEl) {
            hintEl.style.display = '';
            hintEl.innerHTML = 'Digite o ID do modelo desejado. <button type="button" class="p-link-btn" id="set-refiner-back-to-list" style="font-size:11px">Voltar à lista</button>';
          }
          return;
        }
        root._refinerCustomModelMode = false;
        if (modelEl) {
          modelEl.value = modelSel.value;
          root._refinerDirty = true;
        }
        var info = root._refinerModelInfoMap && root._refinerModelInfoMap[modelSel.value];
        if (hintEl && info && info.free_pool) {
          hintEl.style.display = '';
          hintEl.textContent = (info.free_tier ? 'Tier gratuito: ' : 'Cota/tier: ') + info.free_pool;
        }
        _syncRefinerEffortUI(root, null);
      });
    }

    var hintWrap = root.querySelector('#set-refiner-models-hint');
    if (hintWrap) {
      hintWrap.addEventListener('click', function (ev) {
        if (!ev.target || !ev.target.closest('#set-refiner-back-to-list')) return;
        ev.preventDefault();
        root._refinerCustomModelMode = false;
        var provNow = _normalizeProviderId((root.querySelector('#set-refiner-provider') || {}).value);
        var cached = (root._refinerModelsCache && root._refinerModelsCache[provNow]) || [];
        if (cached.length) {
          _populateRefinerModelsUI(root, null, provNow, cached);
        }
      });
    }

    var modelInputEl = root.querySelector('#set-refiner-model');
    if (modelInputEl) {
      modelInputEl.addEventListener('input', function () {
        _syncRefinerEffortUI(root, null);
      });
      modelInputEl.addEventListener('change', function () {
        _syncRefinerEffortUI(root, null);
      });
    }

    var apiKeyEl = root.querySelector('#set-refiner-apikey');
    if (apiKeyEl) {
      var _keyTimer = null;
      apiKeyEl.addEventListener('change', function () {
        var val = String(apiKeyEl.value || '').trim();
        if (val.length < 12) return;
        if (_keyTimer) clearTimeout(_keyTimer);
        _keyTimer = setTimeout(function () {
          _fetchRefinerModels(root, ctx, { silent: true });
        }, 250);
      });
    }

    var clearKeyBtn = root.querySelector('#set-refiner-apikey-clear');
    if (clearKeyBtn) {
      clearKeyBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        ctx.transport.updateSettings({ predictor: { llmRefiner: { clearApiKey: true } } }).then(function () {
          root._refinerDirty = false;
          var keyEl = root.querySelector('#set-refiner-apikey');
          if (keyEl) keyEl.value = '';
          if (ctx.showToast) ctx.showToast({ title: 'API key removida', body: 'A chave salva localmente foi apagada.', tone: 'ok' });
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast({ title: 'Erro ao remover chave', body: 'Não foi possível atualizar as configurações.', tone: 'danger' });
        });
      });
    }

    var saveBtn = root.querySelector('#set-save-btn');
    if (saveBtn) saveBtn.addEventListener('click', function () { saveHandler('Preferências salvas', saveBtn); });
    var saveAlertsBtn = root.querySelector('#set-save-alerts-btn');
    if (saveAlertsBtn) saveAlertsBtn.addEventListener('click', function () { saveHandler('Alertas salvos', saveAlertsBtn); });
    var saveTooltipsBtn = root.querySelector('#set-save-tooltips-btn');
    if (saveTooltipsBtn) saveTooltipsBtn.addEventListener('click', function () { saveHandler('Tooltips salvos', saveTooltipsBtn); });
    var saveRefinerBtn = root.querySelector('#set-save-refiner-btn');
    if (saveRefinerBtn) saveRefinerBtn.addEventListener('click', function () { saveHandler('Configuração de IA salva', saveRefinerBtn); });
    var refinerToggle = root.querySelector('#set-refiner-enabled');
    if (refinerToggle) refinerToggle.addEventListener('change', function () { saveHandler(refinerToggle.checked ? 'Análise com IA ativada' : 'Análise com IA desativada'); });

    var ttEnabledEl = root.querySelector('#set-tooltips-enabled');
    if (ttEnabledEl) {
      ttEnabledEl.addEventListener('change', function () {
        root._tooltipsDirty = true;
        _syncTooltipUiCounters(root);
      });
    }
    var ttTriggerEl = root.querySelector('#set-tooltips-trigger');
    if (ttTriggerEl) {
      ttTriggerEl.addEventListener('change', function () {
        root._tooltipsDirty = true;
      });
    }
    var ttAllOnBtn = root.querySelector('#set-tooltips-all-on');
    if (ttAllOnBtn) {
      ttAllOnBtn.addEventListener('click', function () {
        root._tooltipsDirty = true;
        if (ttEnabledEl) ttEnabledEl.checked = true;
        root.querySelectorAll('#set-tooltips-groups input[data-tt-key]').forEach(function (chk) { chk.checked = true; });
        _syncTooltipUiCounters(root);
      });
    }
    var ttAllOffBtn = root.querySelector('#set-tooltips-all-off');
    if (ttAllOffBtn) {
      ttAllOffBtn.addEventListener('click', function () {
        root._tooltipsDirty = true;
        root.querySelectorAll('#set-tooltips-groups input[data-tt-key]').forEach(function (chk) { chk.checked = false; });
        _syncTooltipUiCounters(root);
      });
    }
    var ttSearchEl = root.querySelector('#set-tooltips-search');
    if (ttSearchEl) {
      ttSearchEl.addEventListener('input', function () {
        var q = String(ttSearchEl.value || '').trim().toLowerCase();
        root.querySelectorAll('#set-tooltips-groups .p-tt-group').forEach(function (grp) {
          var matches = 0;
          grp.querySelectorAll('.p-tt-item').forEach(function (item) {
            var blob = String(item.getAttribute('data-tt-search') || '');
            var hit = !q || blob.indexOf(q) >= 0;
            item.hidden = !hit;
            if (hit) matches += 1;
          });
          grp.hidden = Boolean(q && matches === 0);
          if (q && matches > 0) grp.open = true;
        });
      });
    }
    var ttGroupsHost = root.querySelector('#set-tooltips-groups');
    if (ttGroupsHost) {
      ttGroupsHost.addEventListener('change', function (e) {
        var target = e.target;
        if (!target) return;
        if (target.hasAttribute('data-tt-group')) {
          root._tooltipsDirty = true;
          var wrap = target.closest('.p-tt-group');
          if (wrap) {
            var checked = Boolean(target.checked);
            wrap.querySelectorAll('input[data-tt-key]').forEach(function (chk) { chk.checked = checked; });
          }
          _syncTooltipUiCounters(root);
        } else if (target.hasAttribute('data-tt-key')) {
          root._tooltipsDirty = true;
          _syncTooltipUiCounters(root);
        }
      });
    }

    var openMatrixBtn = root.querySelector('#set-open-matrix');
    if (openMatrixBtn) {
      openMatrixBtn.addEventListener('click', function () {
        if (ctx.state) ctx.state.planejarSub = 'matrix';
        if (ctx.navigate) {
          ctx.navigate('planejar', { sub: 'matrix' });
        } else if (ctx.setTab) {
          ctx.setTab('planejar', { sub: 'matrix' });
        }
        if (ns.viewsPlanejar && ns.viewsPlanejar.setSubTab) {
          ns.viewsPlanejar.setSubTab(ctx, 'matrix', { force: true });
        }
      });
    }

    var syncBtn = root.querySelector('#set-sync-prices');
    if (syncBtn) syncBtn.addEventListener('click', function () { if (ctx.openPriceSyncModal) ctx.openPriceSyncModal(); });

    var searchBtn = root.querySelector('#set-search-models');
    if (searchBtn) {
      searchBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.refreshModels) return;
        ctx.transport.refreshModels().then(function (res) {
          var promptText = res && (res.fallbackPrompt || res.prompt) ? (res.fallbackPrompt || res.prompt) : '';
          if (promptText && navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(promptText).catch(function () {});
            if (ctx.showToast) ctx.showToast({ title: 'Prompt copiado', body: 'Cole no chat para revisar novos modelos disponíveis.', tone: 'ok' });
          } else if (ctx.showToast) {
            ctx.showToast({ title: 'Verificação pronta', body: (res && res.message) || 'Use o comando de atualização no chat.', tone: 'ok' });
          }
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Não foi possível iniciar a pesquisa de modelos', 'warn');
        });
      });
    }

    var soundPresetSelect = root.querySelector('#set-soundPreset');
    if (soundPresetSelect) {
      soundPresetSelect.addEventListener('change', function () {
        var preset = soundPresetSelect.value || 'soft';
        if (preset !== 'none') {
          var vol = preset === 'urgent' ? 0.6 : (preset === 'double' ? 0.55 : 0.5);
          core.playNotificationSound(preset, vol);
        }
      });
    }

    var testSound = root.querySelector('#set-test-sound');
    if (testSound) {
      testSound.addEventListener('click', function () {
        var preset = (root.querySelector('#set-soundPreset') || {}).value || 'soft';
        var vol = preset === 'urgent' ? 0.6 : (preset === 'double' ? 0.55 : 0.5);
        core.playNotificationSound(preset, vol);
        if (ctx.showToast) ctx.showToast({ title: 'Alerta de teste', body: 'Este é o estilo visual dos cards flutuantes.', tone: 'pred' });
      });
    }

    var testOsNotif = root.querySelector('#set-test-os-notif');
    if (testOsNotif) {
      testOsNotif.addEventListener('click', function () {
        var preset = (root.querySelector('#set-soundPreset') || {}).value || 'double';
        var vol = preset === 'urgent' ? 0.6 : (preset === 'double' ? 0.55 : 0.5);
        var playSound = Boolean((root.querySelector('#set-notif-os-sound') || {}).checked) && preset !== 'none';
        var payload = {
          title: 'Agy Pulse',
          body: 'Notificação nativa de teste do sistema operacional.',
          soundPreset: preset,
          soundVolume: vol,
          playSound: playSound
        };
        var sendPromise = (ctx.transport && typeof ctx.transport.testOsNotification === 'function')
          ? ctx.transport.testOsNotification(payload)
          : fetch('/api/notifications/test-os', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }).then(function (r) { return r.json(); });
        Promise.resolve(sendPromise).then(function (res) {
          if (ctx.showToast) {
            ctx.showToast(res && res.ok ? 'Notificação nativa enviada.' : 'Não foi possível enviar notificação nativa.', res && res.ok ? 'ok' : 'warn');
          }
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Falha ao testar notificação nativa.', 'warn');
        });
      });
    }

    var listRefinerBtn = root.querySelector('#set-list-refiner-models');
    if (listRefinerBtn) {
      listRefinerBtn.addEventListener('click', function () {
        _fetchRefinerModels(root, ctx, { listOnly: true, buttonEl: listRefinerBtn });
      });
    }

    var testRefiner = root.querySelector('#set-test-refiner');
    if (testRefiner) {
      testRefiner.addEventListener('click', function () {
        _fetchRefinerModels(root, ctx, { listOnly: false, buttonEl: testRefiner });
      });
    }

    function _renderUpdatePanel(upd) {
      var data = upd || (ctx.state && ctx.state.updateStatus) || {};
      var fallbackVer = (ctx.state && ctx.state.global && ctx.state.global.plugin_version)
        || (ctx.state && ctx.state.plugin_version)
        || '';
      var curVer = data.current_version || fallbackVer;
      var curEl = root.querySelector('#upd-current-version');
      var latEl = root.querySelector('#upd-latest-version');
      var badge = root.querySelector('#upd-status-badge');
      var notesEl = root.querySelector('#upd-release-notes');
      var applyBtn = root.querySelector('#upd-apply-btn');
      if (curEl) curEl.textContent = curVer ? ('v' + String(curVer).replace(/^v/i, '')) : '—';
      if (latEl) latEl.textContent = data.latest_version ? ('v' + String(data.latest_version).replace(/^v/i, '')) : '—';
      var avail = Boolean(data.update_available || data.updateAvailable);
      if (badge) {
        if (data.error === 'offline') {
          badge.textContent = 'Offline / Sem release';
          badge.className = 'p-pill p-pill-warn';
        } else if (avail) {
          badge.textContent = 'Atualização disponível';
          badge.className = 'p-pill p-pill-brand';
        } else if (data.latest_version) {
          badge.textContent = 'Atualizado';
          badge.className = 'p-pill p-pill-ok';
        }
      }
      if (notesEl) {
        var notes = String(data.release_notes || '').trim();
        notesEl.textContent = notes;
        notesEl.hidden = !notes;
      }
      if (applyBtn) {
        applyBtn.hidden = !avail;
      }
    }
    root._renderUpdatePanel = _renderUpdatePanel;

    var updCheckBtn = root.querySelector('#upd-check-btn');
    if (updCheckBtn) {
      updCheckBtn.addEventListener('click', function () {
        updCheckBtn.disabled = true;
        var origLabel = updCheckBtn.textContent;
        updCheckBtn.textContent = 'Verificando...';
        var checkPromise = (ctx.transport && typeof ctx.transport.checkUpdates === 'function')
          ? ctx.transport.checkUpdates({ force: true })
          : fetch('/api/update/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: true }) }).then(function (r) { return r.json(); });
        Promise.resolve(checkPromise).then(function (res) {
          if (res && typeof res === 'object') {
            ctx.state.updateStatus = res;
            _renderUpdatePanel(res);
            if (ctx.refreshUpdateBanner) ctx.refreshUpdateBanner(res);
            if (ctx.showToast) {
              if (res.error === 'offline') {
                ctx.showToast('Sem conexão ou nenhuma release publicada ainda.', 'warn');
              } else if (res.update_available) {
                ctx.showToast('Nova versão v' + res.latest_version + ' disponível.', 'ok');
              } else {
                ctx.showToast('Plugin já está na última versão (v' + (res.current_version || '') + ').', 'ok');
              }
            }
          }
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Falha ao verificar atualizações.', 'warn');
        }).finally(function () {
          updCheckBtn.disabled = false;
          updCheckBtn.textContent = origLabel;
        });
      });
    }

    var stopEscChk = root.querySelector('#set-stop-escalate-enabled');
    var stopEscConfirmBox = root.querySelector('#set-stop-escalate-confirm');
    var stopEscConfirmBtn = root.querySelector('#set-stop-escalate-confirm-btn');
    var stopEscCancelBtn = root.querySelector('#set-stop-escalate-cancel-btn');
    if (stopEscChk) {
      stopEscChk.addEventListener('change', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        if (stopEscChk.checked) {
          stopEscChk.checked = false;
          if (stopEscConfirmBox) stopEscConfirmBox.hidden = false;
          return;
        }
        if (stopEscConfirmBox) stopEscConfirmBox.hidden = true;
        ctx.transport.updateSettings({ stopEscalateNudgeEnabled: false }).then(function () {
          if (ctx.showToast) ctx.showToast({ title: 'Stop & Escalate desativado', body: 'O plugin não enviará instruções de interrupção automática aos agentes.', tone: 'ok' });
          if (ctx.refresh) ctx.refresh();
        }).catch(function () {
          stopEscChk.checked = true;
          if (ctx.showToast) ctx.showToast({ title: 'Erro ao salvar ajuste', body: 'Não foi possível atualizar a configuração.', tone: 'danger' });
        });
      });
    }
    if (stopEscConfirmBtn) {
      stopEscConfirmBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        if (stopEscConfirmBox) stopEscConfirmBox.hidden = true;
        ctx.transport.updateSettings({ stopEscalateNudgeEnabled: true }).then(function () {
          if (stopEscChk) stopEscChk.checked = true;
          if (ctx.showToast) ctx.showToast({ title: 'Stop & Escalate ativado', body: 'O agente será instruído a pausar e sugerir escalação em loops críticos.', tone: 'warn' });
          if (ctx.refresh) ctx.refresh();
        }).catch(function () {
          if (stopEscChk) stopEscChk.checked = false;
          if (ctx.showToast) ctx.showToast({ title: 'Erro ao ativar', body: 'Não foi possível salvar a configuração.', tone: 'danger' });
        });
      });
    }
    if (stopEscCancelBtn) {
      stopEscCancelBtn.addEventListener('click', function () {
        if (stopEscConfirmBox) stopEscConfirmBox.hidden = true;
        if (stopEscChk) stopEscChk.checked = false;
      });
    }

    var aaEnabledChk = root.querySelector('#set-aa-enabled');
    if (aaEnabledChk) {
      aaEnabledChk.addEventListener('change', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        var nextOn = Boolean(aaEnabledChk.checked);
        ctx.transport.updateSettings({ benchmarks: { artificialAnalysisEnabled: nextOn } }).then(function () {
          if (ctx.state) {
            ctx.state._modelMatrixDirty = true;
            ctx.state._modelMatrixRenderSig = '';
          }
          if (ctx.showToast) ctx.showToast({ title: nextOn ? 'Benchmarks AA ativados' : 'Benchmarks AA desativados', body: nextOn ? 'Exibindo Intelligence Index na Matriz de Modelos.' : 'Botões e badges do AA ocultados.', tone: 'ok' });
          if (ctx.refresh) ctx.refresh();
        }).catch(function () {
          aaEnabledChk.checked = !nextOn;
          if (ctx.showToast) ctx.showToast('Erro ao atualizar preferência do Artificial Analysis.', 'warn');
        });
      });
    }

    var aaSaveBtn = root.querySelector('#set-aa-save-btn');
    if (aaSaveBtn) {
      aaSaveBtn.addEventListener('click', function () {
        var inp = root.querySelector('#set-aa-apikey');
        var val = String((inp && inp.value) || '').trim();
        if (!val) {
          if (ctx.showToast) ctx.showToast('Cole a API key gratuita do Artificial Analysis antes de salvar.', 'warn');
          return;
        }
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        aaSaveBtn.disabled = true;
        ctx.transport.updateSettings({ benchmarks: { artificialAnalysisApiKey: val } }).then(function () {
          if (inp) inp.value = '';
          if (ctx.state) {
            ctx.state._modelMatrixDirty = true;
            ctx.state._modelMatrixRenderSig = '';
          }
          if (ctx.showToast) ctx.showToast({ title: 'Chave AA salva', body: 'Sincronizada com a Matriz de Modelos.', tone: 'ok' });
          if (ctx.refresh) ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao salvar API key do Artificial Analysis.', 'warn');
        }).finally(function () {
          aaSaveBtn.disabled = false;
        });
      });
    }

    var aaClearBtn = root.querySelector('#set-aa-clear-btn');
    if (aaClearBtn) {
      aaClearBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        aaClearBtn.disabled = true;
        ctx.transport.updateSettings({ benchmarks: { clearArtificialAnalysisApiKey: true } }).then(function () {
          if (ctx.state) {
            ctx.state._modelMatrixDirty = true;
            ctx.state._modelMatrixRenderSig = '';
          }
          if (ctx.showToast) ctx.showToast({ title: 'Chave AA removida', body: 'A chave salva foi apagada.', tone: 'ok' });
          if (ctx.refresh) ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao remover chave AA.', 'warn');
        }).finally(function () {
          aaClearBtn.disabled = false;
        });
      });
    }

    var aaOpenMatrixBtn = root.querySelector('#set-aa-open-matrix-btn');
    if (aaOpenMatrixBtn) {
      aaOpenMatrixBtn.addEventListener('click', function () {
        if (ctx.openTab) ctx.openTab('planejar', 'matrix');
        else if (ctx.switchTab) ctx.switchTab('planejar', 'matrix');
      });
    }

    var updApplyBtn = root.querySelector('#upd-apply-btn');
    if (updApplyBtn) {
      updApplyBtn.addEventListener('click', function () {
        updApplyBtn.disabled = true;
        var origLabel = updApplyBtn.textContent;
        updApplyBtn.textContent = 'Atualizando...';
        var zipUrl = (ctx.state && ctx.state.updateStatus && ctx.state.updateStatus.zip_url) || '';
        var applyPromise = (ctx.transport && typeof ctx.transport.applyUpdate === 'function')
          ? ctx.transport.applyUpdate({ zip_url: zipUrl })
          : fetch('/api/update/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ zip_url: zipUrl }) }).then(function (r) { return r.json(); });
        Promise.resolve(applyPromise).then(function (res) {
          if (res && res.ok) {
            if (ctx.showToast) ctx.showToast('Atualizado para v' + (res.new_version || '') + '. Reiniciando...', 'ok');
            if (ctx.transport && typeof ctx.transport.restartPlugin === 'function') {
              return ctx.transport.restartPlugin({ hard: true }).catch(function () {});
            }
            return fetch('/api/plugin/restart', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ hard: true }) }).catch(function () {});
          }
          if (ctx.showToast) ctx.showToast('Falha na atualização: ' + String((res && res.error) || 'erro desconhecido'), 'warn');
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao aplicar atualização.', 'warn');
        }).finally(function () {
          updApplyBtn.disabled = false;
          updApplyBtn.textContent = origLabel;
        });
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var s = state.settings || {};
    var nCfg = s.notifications || {};
    var pCfg = s.predictor || {};

    var setVal = function (id, val) { var el = root.querySelector('#' + id); if (el && val !== undefined && val !== null) el.value = String(val); };
    var setChk = function (id, val) { var el = root.querySelector('#' + id); if (el) el.checked = Boolean(val); };

    if (!root._generalDirty) {
      var themeVal = s.themeMode || 'auto';
      setVal('set-themeMode', themeVal === 'system' ? 'auto' : themeVal);
      setVal('set-lambdaProfile', s.lambdaProfile || 'auto');
      setVal('set-inlineFooterMode', s.inlineFooterMode || 'alerts_only');
      setChk('set-autoLaunchPopup', s.autoLaunchPopup);
      setVal('set-globalHotkey', s.globalHotkey || 'Ctrl+Alt+P');
    }

    if (!root._alertsDirty) {
      setVal('set-soundPreset', nCfg.soundPreset || 'soft');
      setChk('set-notif-os-enabled', nCfg.osNotificationsEnabled !== false);
      setChk('set-notif-os-sound', nCfg.osSoundEnabled !== false);
      var cats = nCfg.categories || {};
      setChk('set-notif-quota', cats.quotaLow !== false);
      setChk('set-notif-ctx', cats.contextCompact !== false);
      setChk('set-notif-overkill', cats.modelMismatch !== false);
      setChk('set-notif-anomaly', cats.quotaAnomaly !== false);
      setChk('set-notif-stale', cats.calibrationStale !== false);
      setChk('set-pred-runway', cats.quotaRunwayRisk !== false);
      setChk('set-pred-surplus', cats.quotaSurplus !== false);
      setChk('set-pred-compact', cats.contextForecast !== false);
      setChk('set-pred-rework', cats.reworkLoopRisk !== false);
      setChk('set-pred-drift', cats.modelHealthDrift !== false);
      setChk('set-pred-rotation', cats.accountRotation !== false);
    }

    if (!root._tooltipsDirty) {
      var ttRaw = s.uiPrefs && s.uiPrefs.tooltips;
      var ttNorm = (core && core.normalizeTooltipPrefs)
        ? core.normalizeTooltipPrefs(ttRaw)
        : { enabled: true, trigger: 'card_hover', disabledKeys: [] };
      setChk('set-tooltips-enabled', ttNorm.enabled);
      setVal('set-tooltips-trigger', ttNorm.trigger);
      _renderTooltipsChecklist(root, ttNorm);
    }

    var refiner = pCfg.llmRefiner || {};
    if (!root._refinerDirty) {
      var normProv = _normalizeProviderId(refiner.provider);
      setChk('set-refiner-enabled', refiner.enabled);
      setVal('set-refiner-provider', normProv);
      setVal('set-refiner-endpoint', refiner.endpoint || '');
      setVal('set-refiner-model', refiner.model || '');
      setVal('set-refiner-apikey-env', refiner.apiKeyEnvVar || (REFINER_PROVIDERS[normProv] && REFINER_PROVIDERS[normProv].envVar) || 'GEMINI_API_KEY');
      var selMod = root.querySelector('#set-refiner-model-select');
      if (selMod && selMod.options && selMod.options.length > 1) {
        var curMod = String(refiner.model || '').trim();
        var hasOpt = Array.prototype.some.call(selMod.options, function (o) { return o.value === curMod; });
        selMod.value = hasOpt ? curMod : '';
      }
      _syncRefinerEffortUI(root, refiner.reasoningEffort || 'auto');
    }
    _syncRefinerProviderUI(root, refiner, false);
    if (!root._refinerDirty) {
      _syncRefinerEffortUI(root, refiner.reasoningEffort || 'auto');
    }
    var activeProv = _normalizeProviderId((root.querySelector('#set-refiner-provider') || {}).value);
    var autoKey = activeProv + '|' + String(refiner.endpoint || '') + '|' + (refiner.hasApiKey ? '1' : '0');
    if (root._refinerAutoFetchedKey !== autoKey) {
      if (activeProv === 'ollama' || refiner.hasApiKey || refiner.envKeyPresent) {
        root._refinerAutoFetchedKey = autoKey;
        _fetchRefinerModels(root, ctx, { silent: true });
      }
    }

    var ttlBadge = root.querySelector('#matrix-ttl-badge');
    if (ttlBadge && state.model_matrix_health) {
      var mh = state.model_matrix_health;
      var needsUpdate = Boolean(mh.ttl_expired || mh.needs_attention);
      ttlBadge.textContent = needsUpdate ? 'Precisa atualizar' : 'Atualizado';
      ttlBadge.className = 'p-pill ' + (needsUpdate ? 'p-pill-warn' : 'p-pill-ok');
    }
    var srcBadge = root.querySelector('#matrix-source-badge');
    if (srcBadge && state.model_matrix_health) {
      var src = String(state.model_matrix_health.source || 'bundled').toLowerCase();
      var isCustom = src === 'user_override' || src === 'override' || src === 'custom';
      srcBadge.textContent = isCustom ? 'Customizada' : 'Padrão';
      srcBadge.className = 'p-pill ' + (isCustom ? 'p-pill-info' : 'p-pill-neutral');
    }

    var tiersList = root.querySelector('#tiers-list');
    if (tiersList) {
      var tiersRaw = state.tiers || {};
      var tierEntries = Object.keys(tiersRaw).map(function (k) {
        var obj = tiersRaw[k] || {};
        var models = [obj.primary].concat(Array.isArray(obj.escalation) ? obj.escalation.slice(0, 1) : []).filter(Boolean).map(core.modelLabel).join(' · ');
        return { key: k, models: models || '—' };
      });
      tiersList.innerHTML = tierEntries.length
        ? tierEntries.map(function (t) {
          return '<div class="p-sub p-row-between" style="padding:10px 13px;font-size:12px"><div><strong>' + core.esc(copy.humanizeTier(t.key)) + '</strong> <span class="p-subtle">· ' + core.esc(t.key) + '</span></div><span class="p-muted">' + core.esc(t.models) + '</span></div>';
        }).join('')
        : '<div class="p-muted" style="font-size:12px">Catálogo padrão ativo.</div>';
    }

    var stopEscOn = Boolean(s.stopEscalateNudgeEnabled);
    var stopEscEl = root.querySelector('#set-stop-escalate-enabled');
    if (stopEscEl) stopEscEl.checked = stopEscOn;
    var stopEscBadge = root.querySelector('#set-stop-escalate-badge');
    if (stopEscBadge) {
      stopEscBadge.textContent = stopEscOn ? 'Ativado · Experimental' : 'Desativado';
      stopEscBadge.className = stopEscOn ? 'p-pill p-pill-warn' : 'p-pill p-pill-neutral';
    }
    var stopEscNote = root.querySelector('#set-stop-escalate-active-note');
    if (stopEscNote) stopEscNote.hidden = !stopEscOn;
    var stopEscBox = root.querySelector('#set-stop-escalate-confirm');
    if (stopEscBox && stopEscOn) stopEscBox.hidden = true;

    var bmCfg = s.benchmarks || {};
    var aaOn = bmCfg.artificialAnalysisEnabled !== false;
    var aaEnabledEl = root.querySelector('#set-aa-enabled');
    if (aaEnabledEl) aaEnabledEl.checked = aaOn;
    var aaBadge = root.querySelector('#set-aa-status-badge');
    var aaClear = root.querySelector('#set-aa-clear-btn');
    if (aaBadge) {
      var hasSaved = Boolean(bmCfg.hasArtificialAnalysisKey || bmCfg.hasArtificialAnalysisApiKey);
      var hasEnv = Boolean(bmCfg.artificialAnalysisEnvPresent || bmCfg.envArtificialAnalysisApiKeyPresent);
      if (!aaOn) {
        aaBadge.textContent = 'Desativado';
        aaBadge.className = 'p-pill p-pill-neutral';
      } else if (hasSaved) {
        aaBadge.textContent = 'Chave salva';
        aaBadge.className = 'p-pill p-pill-ok';
      } else if (hasEnv) {
        aaBadge.textContent = 'Via variável de ambiente';
        aaBadge.className = 'p-pill p-pill-info';
      } else {
        aaBadge.textContent = 'Não configurada';
        aaBadge.className = 'p-pill p-pill-neutral';
      }
    }
    if (aaClear) {
      aaClear.hidden = !Boolean(bmCfg.hasArtificialAnalysisKey || bmCfg.hasArtificialAnalysisApiKey);
    }

    if (typeof root._renderUpdatePanel === 'function') {
      root._renderUpdatePanel(
        (ctx.state && ctx.state.updateStatus) || (state.plugin_version ? { current_version: state.plugin_version } : {})
      );
    }
  }

  ns.refinerUi = {
    PROVIDERS: REFINER_PROVIDERS,
    EFFORT_LABELS: EFFORT_LABELS,
    EFFORT_SHORT_LABELS: EFFORT_SHORT_LABELS,
    normalizeProviderId: _normalizeProviderId,
    detectEffortSupport: _detectClientEffortSupport,
    buildSelectOptions: _buildRefinerSelectOptions,
    fetchModels: _fetchRefinerModels
  };

  ns.viewsAjustes = { template: template, bind: bind, render: render };
})();
