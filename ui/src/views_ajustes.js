(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  function template() {
    return (
      '<div class="p-view" id="ajustes-root">' +
      '  <div class="p-grid-2">' +
      '    <section class="p-panel p-stack-lg">' +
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
      '        <span class="p-pill p-pill-ok" id="matrix-ttl-badge">Atualizado</span>' +
      '      </div>' +
      '      <div id="tiers-list" class="p-stack-sm"></div>' +
      '      <div class="p-row-actions">' +
      '        <button type="button" class="p-btn p-btn-sm" id="set-sync-prices">Sincronizar preços</button>' +
      '        <button type="button" class="p-btn p-btn-soft p-btn-sm" id="set-search-models">Pesquisar modelos novos</button>' +
      '      </div>' +
      '    </section>' +
      '  </div>' +
      '  <section class="p-panel p-stack-lg">' +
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
      '          <select class="p-select" id="set-soundPreset"><option value="soft">Chime suave · 50%</option><option value="double">Duplo · 55%</option><option value="chime">Sino · 50%</option><option value="none">Silencioso</option></select>' +
      '        </div>' +
      '      </div>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack">' +
      '    <div class="p-panel-head">' +
      '      <div><h3 class="p-panel-title-sm">Análise profunda com IA (opcional)</h3><p class="p-section-sub">Refina o simulador usando um modelo local (Ollama) ou API própria. Nenhum texto bruto é salvo no banco.</p></div>' +
      '      <div class="p-row-actions">' +
      '        <label class="p-switch" title="Ativar análise profunda com IA"><input type="checkbox" id="set-refiner-enabled"><span class="p-switch-track"></span></label>' +
      '        <button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-refiner-btn">Salvar IA</button>' +
      '      </div>' +
      '    </div>' +
      '    <div class="p-grid-2" style="gap:10px">' +
      '      <label class="p-field"><span>Provedor</span><select class="p-select" id="set-refiner-provider" aria-label="Provedor"><option value="ollama">Ollama (Local)</option><option value="gemini_api">Gemini API</option><option value="openai_compatible">OpenAI-compatible</option></select></label>' +
      '      <label class="p-field"><span>Modelo</span><div class="p-row-nowrap"><input class="p-input" id="set-refiner-model" style="flex:1" placeholder="qwen2.5:1.5b" aria-label="Modelo" /><button type="button" class="p-btn p-btn-sm" id="set-test-refiner">Testar</button></div></label>' +
      '      <label class="p-field" id="set-refiner-endpoint-wrap"><span>Endereço (Ollama / OpenAI-compatible)</span><input class="p-input" id="set-refiner-endpoint" placeholder="127.0.0.1:11434" aria-label="Endereço" /></label>' +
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

  function _syncRefinerProviderUI(root, refinerState, userChanged) {
    var provEl = root.querySelector('#set-refiner-provider');
    var prov = String((provEl && provEl.value) || 'ollama').toLowerCase();
    var endpointWrap = root.querySelector('#set-refiner-endpoint-wrap');
    var apiKeyWrap = root.querySelector('#set-refiner-apikey-wrap');
    var apiKeyLabel = root.querySelector('#set-refiner-apikey-label');
    var apiKeyInput = root.querySelector('#set-refiner-apikey');
    var apiKeyBadge = root.querySelector('#set-refiner-apikey-badge');
    var apiKeyStatus = root.querySelector('#set-refiner-apikey-status');
    var apiKeyClear = root.querySelector('#set-refiner-apikey-clear');
    var advWrap = root.querySelector('#set-refiner-adv-wrap');
    var modelEl = root.querySelector('#set-refiner-model');

    var isGemini = prov === 'gemini_api';
    var isCloud = isGemini || prov === 'openai_compatible';
    if (endpointWrap) endpointWrap.style.display = isGemini ? 'none' : '';
    if (apiKeyWrap) apiKeyWrap.style.display = isCloud ? '' : 'none';
    if (advWrap) advWrap.style.display = isCloud ? '' : 'none';
    if (apiKeyLabel) {
      apiKeyLabel.textContent = isGemini ? 'API Key (Gemini API)' : 'API Key (OpenAI-compatible · opcional)';
    }
    if (modelEl) {
      modelEl.placeholder = isGemini ? 'gemini-2.5-flash' : (prov === 'openai_compatible' ? 'gpt-4o-mini' : 'qwen2.5:1.5b');
      if (userChanged) {
        var curModel = String(modelEl.value || '').trim().toLowerCase();
        if (isGemini && (!curModel || curModel.indexOf('qwen') === 0 || curModel.indexOf('llama') === 0)) {
          modelEl.value = 'gemini-2.5-flash';
        } else if (prov === 'ollama' && (!curModel || curModel.indexOf('gemini-') === 0)) {
          modelEl.value = 'qwen2.5:1.5b';
        }
      }
    }

    var ref = refinerState || {};
    var hasKey = Boolean(ref.hasApiKey);
    var hint = String(ref.apiKeyHint || '');
    var storage = String(ref.apiKeyStorage || 'none');
    var envName = String(ref.apiKeyEnvVar || 'GEMINI_API_KEY');
    var envPresent = Boolean(ref.envKeyPresent);

    if (apiKeyClear) apiKeyClear.style.display = hasKey ? '' : 'none';
    if (apiKeyInput) {
      apiKeyInput.placeholder = hasKey
        ? ('Chave salva (' + (hint || '••••') + ') — cole outra para substituir')
        : (isGemini ? 'Cole sua chave Gemini API (ex: AIza...)' : 'Cole sua API key (fica oculta após salvar)');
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
  }

  function _collectSettingsPayload(root, ctx) {
    var curNotif = (ctx.state && ctx.state.settings && ctx.state.settings.notifications) || {};
    var curPred = (ctx.state && ctx.state.settings && ctx.state.settings.predictor) || {};
    var hotkeyVal = String((root.querySelector('#set-globalHotkey') || {}).value || '').trim();
    var soundPreset = (root.querySelector('#set-soundPreset') || {}).value || 'soft';
    var typedApiKey = String((root.querySelector('#set-refiner-apikey') || {}).value || '').trim();
    var refinerPatch = Object.assign({}, curPred.llmRefiner || {}, {
      enabled: Boolean((root.querySelector('#set-refiner-enabled') || {}).checked),
      provider: (root.querySelector('#set-refiner-provider') || {}).value || 'ollama',
      endpoint: (root.querySelector('#set-refiner-endpoint') || {}).value || '',
      model: (root.querySelector('#set-refiner-model') || {}).value || '',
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
        soundVolume: soundPreset === 'double' ? 0.55 : 0.5,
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
      })
    };
  }

  function bind(ctx) {
    var root = ctx.root;
    var saveHandler = function (title) {
      var payload = _collectSettingsPayload(root, ctx);
      if (ctx.applyTheme) ctx.applyTheme(payload.themeMode);
      if (!ctx.transport || !ctx.transport.updateSettings) return;
      ctx.transport.updateSettings(payload).then(function () {
        var keyEl = root.querySelector('#set-refiner-apikey');
        if (keyEl) keyEl.value = '';
        if (ctx.showToast) ctx.showToast({ title: title, body: 'Aplicadas no Dashboard, Side Panel e Popup.', tone: 'ok' });
        ctx.refresh();
      }).catch(function () {
        if (ctx.showToast) ctx.showToast({ title: 'Erro ao salvar preferências', body: 'Tente novamente em instantes.', tone: 'danger' });
      });
    };

    var provSel = root.querySelector('#set-refiner-provider');
    if (provSel) {
      provSel.addEventListener('change', function () {
        var curRef = (ctx.state && ctx.state.settings && ctx.state.settings.predictor && ctx.state.settings.predictor.llmRefiner) || {};
        _syncRefinerProviderUI(root, curRef, true);
      });
    }

    var clearKeyBtn = root.querySelector('#set-refiner-apikey-clear');
    if (clearKeyBtn) {
      clearKeyBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        ctx.transport.updateSettings({ predictor: { llmRefiner: { clearApiKey: true } } }).then(function () {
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
    if (saveBtn) saveBtn.addEventListener('click', function () { saveHandler('Preferências salvas'); });
    var saveAlertsBtn = root.querySelector('#set-save-alerts-btn');
    if (saveAlertsBtn) saveAlertsBtn.addEventListener('click', function () { saveHandler('Alertas salvos'); });
    var saveRefinerBtn = root.querySelector('#set-save-refiner-btn');
    if (saveRefinerBtn) saveRefinerBtn.addEventListener('click', function () { saveHandler('Configuração de IA salva'); });
    var refinerToggle = root.querySelector('#set-refiner-enabled');
    if (refinerToggle) refinerToggle.addEventListener('change', function () { saveHandler(refinerToggle.checked ? 'Análise com IA ativada' : 'Análise com IA desativada'); });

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

    var testSound = root.querySelector('#set-test-sound');
    if (testSound) {
      testSound.addEventListener('click', function () {
        var preset = (root.querySelector('#set-soundPreset') || {}).value || 'soft';
        var vol = preset === 'double' ? 0.55 : 0.5;
        core.playNotificationSound(preset, vol);
        if (ctx.showToast) ctx.showToast({ title: 'Alerta de teste', body: 'Este é o estilo visual dos cards flutuantes.', tone: 'pred' });
      });
    }

    var testRefiner = root.querySelector('#set-test-refiner');
    if (testRefiner) {
      testRefiner.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.testLlmRefiner) return;
        var typedKey = String((root.querySelector('#set-refiner-apikey') || {}).value || '').trim();
        var reqPayload = {
          provider: (root.querySelector('#set-refiner-provider') || {}).value || 'ollama',
          endpoint: (root.querySelector('#set-refiner-endpoint') || {}).value || '',
          model: (root.querySelector('#set-refiner-model') || {}).value || '',
          api_key_env_var: (root.querySelector('#set-refiner-apikey-env') || {}).value || 'GEMINI_API_KEY'
        };
        if (typedKey) {
          reqPayload.api_key = typedKey;
        }
        ctx.transport.testLlmRefiner(reqPayload).then(function (res) {
          if (ctx.showToast) ctx.showToast({ title: res && res.ok ? 'Conexão OK' : 'Sem resposta', body: (res && (res.message || res.error)) || 'Teste concluído.', tone: res && res.ok ? 'ok' : 'warn' });
        }).catch(function () {
          if (ctx.showToast) ctx.showToast({ title: 'Falha ao testar conexão de IA', body: 'Verifique o provedor, modelo e chave configurada.', tone: 'danger' });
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

    var themeVal = s.themeMode || 'auto';
    setVal('set-themeMode', themeVal === 'system' ? 'auto' : themeVal);
    setVal('set-lambdaProfile', s.lambdaProfile || 'auto');
    setVal('set-inlineFooterMode', s.inlineFooterMode || 'alerts_only');
    setChk('set-autoLaunchPopup', s.autoLaunchPopup);
    setVal('set-globalHotkey', s.globalHotkey || 'Ctrl+Alt+P');
    setVal('set-soundPreset', nCfg.soundPreset || 'soft');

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

    var refiner = pCfg.llmRefiner || {};
    var normProv = String(refiner.provider || 'ollama').toLowerCase();
    if (normProv === 'gemini') normProv = 'gemini_api';
    if (normProv === 'openai') normProv = 'openai_compatible';
    setChk('set-refiner-enabled', refiner.enabled);
    setVal('set-refiner-provider', normProv);
    setVal('set-refiner-endpoint', refiner.endpoint || '');
    setVal('set-refiner-model', refiner.model || '');
    setVal('set-refiner-apikey-env', refiner.apiKeyEnvVar || 'GEMINI_API_KEY');
    _syncRefinerProviderUI(root, refiner, false);

    var ttlBadge = root.querySelector('#matrix-ttl-badge');
    if (ttlBadge && state.model_matrix_health) {
      var mh = state.model_matrix_health;
      var needsUpdate = Boolean(mh.ttl_expired || mh.needs_attention);
      ttlBadge.textContent = needsUpdate ? 'Precisa atualizar' : 'Atualizado';
      ttlBadge.className = 'p-pill ' + (needsUpdate ? 'p-pill-warn' : 'p-pill-ok');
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
  }

  ns.viewsAjustes = { template: template, bind: bind, render: render };
})();
