(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  function template() {
    return (
      '<section class="p-stack" id="ajustes-root">' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Preferências gerais</div>' +
      '    <div class="p-grid-2">' +
      '      <label class="p-field"><span>Tema</span><select class="p-select" id="set-themeMode"><option value="auto">Sistema</option><option value="light">Claro</option><option value="dark">Escuro</option></select></label>' +
      '      <label class="p-field"><span>Prioridade de uso</span><select class="p-select" id="set-lambdaProfile"><option value="balanced">Equilibrado</option><option value="frugal">Economizar cota</option><option value="quality">Máxima qualidade</option></select></label>' +
      '      <label class="p-field"><span>Rodapé inline no chat</span><select class="p-select" id="set-inlineFooterMode"><option value="always">Sempre</option><option value="compact">Compacto</option><option value="off">Desativado</option></select></label>' +
      '      <label class="p-field"><span>Alertas proativos</span><select class="p-select" id="set-proactiveNotificationMode"><option value="always">Sempre</option><option value="smart">Inteligentes</option><option value="quiet">Silencioso</option></select></label>' +
      '      <label class="p-chip p-clickable"><input type="checkbox" id="set-autoLaunchPopup"> Abrir HUD Popup automaticamente</label>' +
      '      <div class="p-row" style="gap:8px"><label class="p-chip p-clickable"><input type="checkbox" id="set-globalHotkeyEnabled"> Atalho global</label><input class="p-input" id="set-globalHotkey" style="width:140px" placeholder="Ctrl+Alt+P"></div>' +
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
      '      <label class="p-field"><span>Som de alerta</span><select class="p-select" id="set-soundPreset"><option value="soft">Suave</option><option value="chime">Sino</option><option value="double">Duplo</option><option value="urgent">Urgente</option><option value="none">Mudo</option></select></label>' +
      '      <label class="p-field"><span>Volume</span><input type="range" id="set-soundVolume" class="p-range" min="0" max="100" value="55"></label>' +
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
        var curNotif = (ctx.state && ctx.state.settings && ctx.state.settings.notifications) || {};
        var volPct = Number((root.querySelector('#set-soundVolume') || {}).value || 55);
        var payload = {
          themeMode: (root.querySelector('#set-themeMode') || {}).value || 'auto',
          lambdaProfile: (root.querySelector('#set-lambdaProfile') || {}).value || 'balanced',
          inlineFooterMode: (root.querySelector('#set-inlineFooterMode') || {}).value || 'always',
          proactiveNotificationMode: (root.querySelector('#set-proactiveNotificationMode') || {}).value || 'always',
          autoLaunchPopup: Boolean((root.querySelector('#set-autoLaunchPopup') || {}).checked),
          globalHotkeyEnabled: Boolean((root.querySelector('#set-globalHotkeyEnabled') || {}).checked),
          globalHotkey: (root.querySelector('#set-globalHotkey') || {}).value || 'Ctrl+Alt+P',
          notifications: Object.assign({}, curNotif, {
            soundPreset: (root.querySelector('#set-soundPreset') || {}).value || 'soft',
            soundVolume: Math.max(0, Math.min(1, volPct / 100))
          })
        };
        if (ctx.applyTheme) ctx.applyTheme(payload.themeMode);
        if (!ctx.transport || !ctx.transport.updateSettings) return;
        ctx.transport.updateSettings(payload).then(function () {
          if (ctx.showToast) ctx.showToast('Preferências salvas', 'ok');
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao salvar preferências', 'danger');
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
        if (!ctx.transport || !ctx.transport.refreshModels) return;
        ctx.transport.refreshModels().then(function (res) {
          var promptText = res && res.prompt ? res.prompt : '';
          if (promptText && navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(promptText).catch(function () {});
            if (ctx.showToast) ctx.showToast({ title: 'Prompt de atualização copiado', body: 'Cole no chat para pesquisar e atualizar o catálogo de modelos.', tone: 'ok' });
          } else if (ctx.showToast) {
            ctx.showToast({ title: 'Verificação de catálogo pronta', body: (res && res.message) || 'Use o comando de atualização no chat.', tone: 'info' });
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
        var vol = Number((root.querySelector('#set-soundVolume') || {}).value || 55) / 100;
        core.playNotificationSound(preset, vol);
        if (ctx.showToast) ctx.showToast('Teste de notificação sonora', 'info');
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var s = state.settings || {};
    var nCfg = s.notifications || {};

    var setVal = function (id, val) {
      var el = root.querySelector('#' + id);
      if (el && val !== undefined && val !== null) el.value = String(val);
    };
    var setChk = function (id, val) {
      var el = root.querySelector('#' + id);
      if (el) el.checked = Boolean(val);
    };

    var themeVal = s.themeMode || s.theme_mode || 'auto';
    setVal('set-themeMode', themeVal === 'system' ? 'auto' : themeVal);
    setVal('set-lambdaProfile', s.lambdaProfile || s.lambda_profile || 'balanced');
    setVal('set-inlineFooterMode', s.inlineFooterMode || s.inline_footer_mode || 'always');
    setVal('set-proactiveNotificationMode', s.proactiveNotificationMode || s.proactive_notification_mode || 'always');
    setChk('set-autoLaunchPopup', s.autoLaunchPopup ?? s.auto_launch_popup);
    setChk('set-globalHotkeyEnabled', s.globalHotkeyEnabled ?? s.global_hotkey_enabled);
    setVal('set-globalHotkey', s.globalHotkey || s.global_hotkey || 'Ctrl+Alt+P');
    setVal('set-soundPreset', nCfg.soundPreset || s.sound_preset || 'soft');
    var volRaw = nCfg.soundVolume != null ? (Number(nCfg.soundVolume) <= 1 ? Math.round(Number(nCfg.soundVolume) * 100) : Math.round(Number(nCfg.soundVolume))) : 55;
    setVal('set-soundVolume', volRaw);

    var ttlBadge = root.querySelector('#matrix-ttl-badge');
    if (ttlBadge && state.model_matrix_health) {
      var mh = state.model_matrix_health;
      ttlBadge.textContent = mh.stale ? 'Precisa atualizar' : 'Atualizado';
      ttlBadge.className = 'p-badge ' + (mh.stale ? 'p-badge-warn' : 'p-badge-ok');
    }

    var tiersList = root.querySelector('#tiers-list');
    if (tiersList) {
      var tiersRaw = state.tiers || {};
      var tierEntries = Array.isArray(tiersRaw)
        ? tiersRaw.map(function (t) { return { key: t.tier || t.name || '', role: t.role || '', primary: t.primary || t.model || t.primary_model || '' }; })
        : Object.keys(tiersRaw).map(function (k) {
            var obj = tiersRaw[k] || {};
            return { key: k, role: obj.role || '', primary: obj.primary || obj.model || '' };
          });
      tiersList.innerHTML = tierEntries.length
        ? tierEntries.map(function (t) {
          return '<div class="p-row-between" style="padding:6px 0;border-bottom:1px solid var(--border)"><div><strong>' + core.esc(copy.humanizeTier(t.key)) + '</strong>' + (t.role ? ' <span class="p-subtle">· ' + core.esc(t.role) + '</span>' : '') + '</div><span class="p-muted">' + core.esc(core.modelLabel(t.primary)) + '</span></div>';
        }).join('')
        : '<div class="p-muted" style="font-size:12px">Catálogo padrão ativo.</div>';
    }

    var archBody = root.querySelector('#archetype-body');
    if (archBody) {
      var archs = Array.isArray(state.archetype_guide) ? state.archetype_guide : Array.isArray(state.archetypes) ? state.archetypes : [];
      archBody.innerHTML = archs.length
        ? archs.map(function (a) {
          var key = a.task_archetype || a.archetype || a.name || '';
          var mod = a.recommended_model_id || a.recommended_model || '';
          var cnt = a.arm_samples ?? a.samples ?? 0;
          return '<tr><td>' + core.esc(copy.humanizeArchetype(key)) + '</td><td>' + core.esc(core.modelLabel(mod)) + '</td><td class="tabular">' + core.esc(String(cnt)) + '</td></tr>';
        }).join('')
        : '<tr><td colspan="3" class="p-muted" style="text-align:center;padding:12px">Sem dados por tipo de tarefa ainda.</td></tr>';
    }
  }

  ns.viewsAjustes = { template: template, bind: bind, render: render };
})();
