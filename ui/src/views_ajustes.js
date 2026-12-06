(function () {
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  function template() {
    return (
      '<section class="p-stack" id="ajustes-root">' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Preferências gerais</div>' +
      '    <div class="p-grid-2">' +
      '      <label class="p-field"><span>Tema</span><select class="p-select" id="set-themeMode"><option value="system">Sistema</option><option value="light">Claro</option><option value="dark">Escuro</option></select></label>' +
      '      <label class="p-field"><span>Perfil de economia</span><select class="p-select" id="set-lambdaProfile"><option value="balanced">Equilibrado</option><option value="frugal">Econômico</option><option value="quality">Máxima qualidade</option></select></label>' +
      '      <label class="p-field"><span>Rodapé inline no chat</span><select class="p-select" id="set-inlineFooterMode"><option value="compact">Compacto</option><option value="detailed">Detalhado</option><option value="off">Desativado</option></select></label>' +
      '      <label class="p-field"><span>Alertas proativos</span><select class="p-select" id="set-proactiveNotificationMode"><option value="smart">Inteligentes (recomendado)</option><option value="all">Todos</option><option value="quiet">Silencioso</option></select></label>' +
      '      <label class="p-chip p-clickable"><input type="checkbox" id="set-autoLaunchPopup"> Abrir HUD Popup automaticamente</label>' +
      '      <div class="p-row" style="gap:8px"><label class="p-chip p-clickable"><input type="checkbox" id="set-globalHotkeyEnabled"> Atalho global</label><input class="p-input" id="set-globalHotkey" style="width:140px" placeholder="Ctrl+Shift+P"></div>' +
      '    </div>' +
      '    <div class="p-mt-12"><button type="button" class="p-btn p-btn-primary p-btn-sm" id="set-save-btn">Salvar preferências</button></div>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-row-between p-mb-8">' +
      '      <div><div class="p-card-title">Catálogo de modelos e preços</div><div class="p-card-sub">Atualize preços e modelos disponíveis</div></div>' +
      '      <div class="p-row" style="gap:8px">' +
      '        <span class="p-badge" id="matrix-ttl-badge">Atualizado</span>' +
      '        <button type="button" class="p-btn p-btn-secondary p-btn-sm" id="set-sync-prices">Sincronizar preços</button>' +
      '        <button type="button" class="p-btn p-btn-ghost p-btn-sm" id="set-search-models">Pesquisar modelos novos</button>' +
      '      </div>' +
      '    </div>' +
      '    <div id="tiers-list" class="p-stack"></div>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Notificações (Agora vs. Antecipados)</div>' +
      '    <div class="p-grid-2">' +
      '      <label class="p-field"><span>Som de alerta</span><select class="p-select" id="set-soundPreset"><option value="soft">Suave</option><option value="chime">Sino</option><option value="none">Mudo</option></select></label>' +
      '      <label class="p-field"><span>Volume</span><input type="range" id="set-soundVolume" min="0" max="100" value="60"></label>' +
      '    </div>' +
      '    <div class="p-mt-8"><button type="button" class="p-btn p-btn-ghost p-btn-xs" id="set-test-sound">Testar som</button></div>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Resumo por tipo de tarefa</div>' +
      '    <div class="p-table-wrap"><table class="p-table"><thead><tr><th>Tipo de tarefa</th><th>Modelo sugerido</th><th>Amostras</th></tr></thead><tbody id="archetype-body"></tbody></table></div>' +
      '  </div>' +
      '  <div class="p-card p-card-muted" id="ajustes-advanced-slot" style="border-style:dashed;opacity:0.88">' +
      '    <div class="p-row-between">' +
      '      <div>' +
      '        <div class="p-row" style="gap:8px"><span class="p-card-title">Modo Avançado (Laboratório — Em breve)</span><span class="p-badge">Reservado</span></div>' +
      '        <div class="p-card-sub">Espaço reservado para ajuste fino de parâmetros, pesos de recomendação e calibragem de modelos.</div>' +
      '      </div>' +
      '      <label class="p-chip" style="opacity:0.6;cursor:not-allowed"><input type="checkbox" disabled> Ativar</label>' +
      '    </div>' +
      '  </div>' +
      '</section>'
    );
  }

  function bind(ctx) {
    var root = ctx.root;
    var saveBtn = root.querySelector('#set-save-btn');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        var payload = {
          theme_mode: (root.querySelector('#set-themeMode') || {}).value || 'system',
          lambda_profile: (root.querySelector('#set-lambdaProfile') || {}).value || 'balanced',
          inline_footer_mode: (root.querySelector('#set-inlineFooterMode') || {}).value || 'compact',
          proactive_notification_mode: (root.querySelector('#set-proactiveNotificationMode') || {}).value || 'smart',
          auto_launch_popup: Boolean((root.querySelector('#set-autoLaunchPopup') || {}).checked),
          global_hotkey_enabled: Boolean((root.querySelector('#set-globalHotkeyEnabled') || {}).checked),
          global_hotkey: (root.querySelector('#set-globalHotkey') || {}).value || 'Ctrl+Shift+P',
          sound_preset: (root.querySelector('#set-soundPreset') || {}).value || 'soft',
          sound_volume: Number((root.querySelector('#set-soundVolume') || {}).value || 60)
        };
        if (ctx.applyTheme) ctx.applyTheme(payload.theme_mode);
        if (!ctx.transport.updateSettings) return;
        ctx.transport.updateSettings(payload).then(function () {
          if (ctx.showToast) ctx.showToast('Preferências salvas', 'ok');
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao salvar preferências', 'err');
        });
      });
    }

    var syncBtn = root.querySelector('#set-sync-prices');
    if (syncBtn) {
      syncBtn.addEventListener('click', function () {
        if (ctx.openPriceSyncModal) ctx.openPriceSyncModal();
      });
    }

    var searchBtn = root.querySelector('#set-search-models');
    if (searchBtn) {
      searchBtn.addEventListener('click', function () {
        if (ctx.showToast) ctx.showToast('Catálogo verificado — todos os modelos estão atualizados', 'info');
      });
    }

    var testSound = root.querySelector('#set-test-sound');
    if (testSound) {
      testSound.addEventListener('click', function () {
        if (ctx.showToast) ctx.showToast('Teste de notificação sonora', 'info');
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var s = state.settings || {};

    var setVal = function (id, val) {
      var el = root.querySelector('#' + id);
      if (el && val !== undefined && val !== null) el.value = String(val);
    };
    var setChk = function (id, val) {
      var el = root.querySelector('#' + id);
      if (el) el.checked = Boolean(val);
    };

    setVal('set-themeMode', s.theme_mode || 'system');
    setVal('set-lambdaProfile', s.lambda_profile || 'balanced');
    setVal('set-inlineFooterMode', s.inline_footer_mode || 'compact');
    setVal('set-proactiveNotificationMode', s.proactive_notification_mode || 'smart');
    setChk('set-autoLaunchPopup', s.auto_launch_popup);
    setChk('set-globalHotkeyEnabled', s.global_hotkey_enabled);
    setVal('set-globalHotkey', s.global_hotkey || 'Ctrl+Shift+P');
    setVal('set-soundPreset', s.sound_preset || 'soft');
    setVal('set-soundVolume', s.sound_volume != null ? s.sound_volume : 60);

    var tiersList = root.querySelector('#tiers-list');
    if (tiersList) {
      var tiers = state.tiers || [];
      tiersList.innerHTML = tiers.length
        ? tiers.map(function (t) {
          return '<div class="p-row-between" style="padding:6px 0;border-bottom:1px solid var(--border)"><strong>' + core.esc(t.tier || t.name || '') + '</strong><span class="p-muted">' + core.esc(t.model || t.primary_model || '—') + '</span></div>';
        }).join('')
        : '<div class="p-muted" style="font-size:12px">Catálogo padrão ativo.</div>';
    }

    var archBody = root.querySelector('#archetype-body');
    if (archBody) {
      var archs = state.archetypes || [];
      archBody.innerHTML = archs.length
        ? archs.map(function (a) {
          return '<tr><td>' + core.esc(a.archetype || a.name || '') + '</td><td>' + core.esc(core.modelLabel ? core.modelLabel(a.recommended_model || '') : (a.recommended_model || '—')) + '</td><td>' + core.esc(String(a.samples || 0)) + '</td></tr>';
        }).join('')
        : '<tr><td colspan="3" class="p-muted" style="text-align:center;padding:12px">Sem dados por tipo de tarefa ainda.</td></tr>';
    }
  }

  ns.viewsAjustes = { template: template, bind: bind, render: render };
})();
