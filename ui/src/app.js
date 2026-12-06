(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;
  var createTransport = ns.createTransport;
  var viewsHoje = ns.viewsHoje;
  var viewsPlanejar = ns.viewsPlanejar;
  var viewsHistorico = ns.viewsHistorico;
  var viewsContas = ns.viewsContas;
  var viewsAjustes = ns.viewsAjustes;
  var overlays = ns.overlays;

  var TABS = [
    { id: 'hoje', label: 'Hoje', view: viewsHoje },
    { id: 'planejar', label: 'Planejar', view: viewsPlanejar },
    { id: 'historico', label: 'Histórico', view: viewsHistorico },
    { id: 'contas', label: 'Contas', view: viewsContas },
    { id: 'ajustes', label: 'Ajustes', view: viewsAjustes }
  ];

  function resolveTabSpec(rawTab) {
    var key = String(rawTab || '').trim().toLowerCase();
    if (!key) return { tab: 'hoje', sub: null, openHow: false };
    if (copy && copy.TAB_MIGRATION && copy.TAB_MIGRATION[key]) {
      var mapped = copy.TAB_MIGRATION[key];
      return {
        tab: mapped.tab || 'hoje',
        sub: mapped.sub || null,
        openHow: Boolean(mapped.openHow)
      };
    }
    var found = TABS.some(function (t) { return t.id === key; });
    return { tab: found ? key : 'hoje', sub: null, openHow: false };
  }

  function mount(options) {
    var opts = options || {};
    var surface = opts.surface || 'dashboard';
    var transport = createTransport(opts.transport || (surface === 'dashboard' ? 'mcp' : 'http'));
    var rootEl = opts.rootEl || document.getElementById('pulse-app-root') || document.getElementById('app-root') || document.body;
    var savedTab = null;
    try {
      savedTab = window.localStorage ? window.localStorage.getItem('agypulse_tab') : null;
    } catch (_) {}
    var initialSpec = resolveTabSpec(opts.initialTab || savedTab);
    var activeTab = initialSpec.tab;
    var hostTheme = null;
    var prefsMigrated = false;

    var ctx = {
      surface: surface,
      root: rootEl,
      transport: transport,
      state: {
        selectedPool: 'gemini',
        planejarSub: initialSpec.sub || 'sim',
        simMode: 'single',
        notifTab: 'active',
        notifKind: 'all'
      }
    };

    function applyTheme(mode) {
      var resolved = core.applyThemePreference(mode || 'auto', hostTheme);
      rootEl.querySelectorAll('[data-hdr-theme]').forEach(function (b) {
        b.classList.toggle('active', b.getAttribute('data-hdr-theme') === resolved);
      });
      return resolved;
    }
    ctx.applyTheme = applyTheme;

    rootEl.classList.add('p-app', 'pulse-ui', 'surface-' + surface, 'pulse-surface-' + surface);
    rootEl.innerHTML =
      '<div class="p-shell">' +
      '  <header class="p-header">' +
      '    <div class="p-brand">' +
      '      <div class="p-brand-mark" aria-hidden="true">AP</div>' +
      '      <div style="min-width:0">' +
      '        <div class="p-brand-title-row">' +
      '          <h1 class="p-brand-title">Agy Pulse</h1>' +
      '          <span class="p-pill p-pill-brand" id="hdr-active-account">—</span>' +
      '        </div>' +
      '        <p class="p-brand-sub p-truncate">Acompanhamento de cota, autonomia e eficiência dos agentes</p>' +
      '      </div>' +
      '    </div>' +
      '    <div class="p-header-actions">' +
      '      <button type="button" class="p-btn p-btn-sm sp-hide-narrow" id="hdr-mode-slot" title="Espaço reservado para o futuro Modo Avançado">' +
      '        <span class="p-muted">Modo Simples</span>' +
      '        <span class="p-mode-tag">Avançado em breve</span>' +
      '      </button>' +
      '      <div class="p-seg" role="group" aria-label="Tema">' +
      '        <button type="button" class="p-seg-btn" data-hdr-theme="light">Claro</button>' +
      '        <button type="button" class="p-seg-btn" data-hdr-theme="dark">Escuro</button>' +
      '      </div>' +
      '      <button type="button" class="p-btn p-btn-sm" id="hdr-alerts-btn" aria-label="Abrir central de alertas">' +
      '        <span>Alertas</span>' +
      '        <span class="p-alert-count tabular is-zero" id="hdr-alerts-count">0</span>' +
      '      </button>' +
      '      <button type="button" class="p-btn p-btn-sm" id="hdr-refresh-btn" title="Atualizar dados">Atualizar</button>' +
      '      <button type="button" class="p-btn p-btn-sm sp-hide-narrow" id="hdr-restart-btn" title="Recarregar módulos Python do plugin">Reiniciar</button>' +
      '      <button type="button" class="p-btn p-btn-primary p-btn-sm" id="hdr-hud-btn">Popup HUD</button>' +
      '    </div>' +
      '  </header>' +
      '  <div class="p-nav-wrap">' +
      '    <nav class="p-nav" id="app-nav" role="tablist" aria-label="Seções principais">' +
      '      <div class="p-nav-indicator" id="app-nav-indicator"></div>' +
      TABS.map(function (t) {
        var isAct = t.id === activeTab;
        return '<button type="button" class="p-nav-btn' + (isAct ? ' active' : '') + '" data-tab="' + t.id + '" role="tab" aria-selected="' + (isAct ? 'true' : 'false') + '">' + t.label + '</button>';
      }).join('') +
      '    </nav>' +
      '    <button type="button" class="p-link-btn" id="hdr-how-btn">Como calculamos?</button>' +
      '  </div>' +
      '  <main class="p-main">' +
      TABS.map(function (t) {
        return '<section class="p-pane' + (t.id === activeTab ? ' active' : '') + '" id="pane-' + t.id + '" role="tabpanel">' + (t.view ? t.view.template() : '') + '</section>';
      }).join('') +
      '  </main>' +
      '</div>' +
      (overlays ? overlays.template() : '');

    function updateNavIndicator() {
      var nav = rootEl.querySelector('#app-nav');
      var ind = rootEl.querySelector('#app-nav-indicator');
      var activeBtn = nav && nav.querySelector('.p-nav-btn.active');
      if (ind && activeBtn) {
        ind.style.width = activeBtn.offsetWidth + 'px';
        ind.style.transform = 'translateX(' + Math.max(0, activeBtn.offsetLeft - 4) + 'px)';
      }
    }

    function switchTab(tabId, subTab) {
      var spec = resolveTabSpec(tabId);
      activeTab = spec.tab;
      var effectiveSub = subTab || spec.sub;
      if (activeTab === 'planejar' && effectiveSub) {
        ctx.state.planejarSub = effectiveSub;
      }
      try { if (window.localStorage) window.localStorage.setItem('agypulse_tab', activeTab); } catch (_) {}
      rootEl.querySelectorAll('.p-nav-btn').forEach(function (b) {
        var isAct = b.getAttribute('data-tab') === activeTab;
        b.classList.toggle('active', isAct);
        b.setAttribute('aria-selected', isAct ? 'true' : 'false');
      });
      rootEl.querySelectorAll('.p-pane').forEach(function (p) {
        p.classList.toggle('active', p.id === 'pane-' + activeTab);
      });
      if (typeof window.requestAnimationFrame === 'function') {
        window.requestAnimationFrame(updateNavIndicator);
      } else {
        updateNavIndicator();
      }
      if (activeTab === 'planejar' && effectiveSub && viewsPlanejar && viewsPlanejar.setSubTab) {
        viewsPlanejar.setSubTab(ctx, effectiveSub);
      }
      if (spec.openHow && overlays && overlays.openHowModal) {
        overlays.openHowModal(ctx);
      }
      var tabObj = TABS.filter(function (t) { return t.id === activeTab; })[0];
      if (tabObj && tabObj.view && tabObj.view.loadData) {
        tabObj.view.loadData(ctx);
      }
    }

    function rerender() {
      var state = ctx.state || {};
      var settings = state.settings || {};
      applyTheme(settings.themeMode || settings.theme_mode || 'auto');

      var accEl = rootEl.querySelector('#hdr-active-account');
      if (accEl) {
        accEl.textContent = core.accountLabel(state, state.active_account_id);
      }
      var alertCnt = rootEl.querySelector('#hdr-alerts-count');
      if (alertCnt) {
        var notifs = core.getNotificationLists(state);
        alertCnt.textContent = String(notifs.unreadCount);
        alertCnt.classList.toggle('is-zero', notifs.unreadCount === 0);
      }
      TABS.forEach(function (t) {
        if (t.view && t.view.render) t.view.render(ctx, state, state.latest_chat);
      });
      if (overlays && overlays.renderNotifications) overlays.renderNotifications(ctx, state);
      if (opts.onStateUpdate) opts.onStateUpdate(state);
      updateNavIndicator();
    }

    function refresh() {
      var convId = ctx.state && ctx.state.selectedChatId ? ctx.state.selectedChatId : '';
      return transport.getGlobal(convId).then(function (st) {
        var prev = ctx.state || {};
        ctx.state = Object.assign({}, st || {}, {
          selectedPool: prev.selectedPool || 'gemini',
          planejarSub: prev.planejarSub || 'sim',
          simMode: prev.simMode || 'single',
          pendingSimMode: prev.pendingSimMode || null,
          selectedArchetype: prev.selectedArchetype || '',
          modelsDetail: prev.modelsDetail || 'task',
          selectedChatId: prev.chatPinned ? prev.selectedChatId : '',
          chatPinned: Boolean(prev.chatPinned),
          notifTab: prev.notifTab || 'active',
          notifKind: prev.notifKind || 'all',
          advDismissed: Boolean(prev.advDismissed),
          pendingPriceUpdates: prev.pendingPriceUpdates || []
        });
        if (!prefsMigrated && !opts.initialTab && !savedTab) {
          prefsMigrated = true;
          var uiTab = ctx.state.settings && ctx.state.settings.uiPrefs && ctx.state.settings.uiPrefs.dashboard && ctx.state.settings.uiPrefs.dashboard.activeTab;
          if (uiTab) {
            var migrated = resolveTabSpec(uiTab);
            if (migrated.tab !== activeTab || migrated.openHow || migrated.sub) {
              switchTab(uiTab);
            }
          }
        }
        rerender();
        return ctx.state;
      }).catch(function () {
        rerender();
      });
    }

    ctx.switchTab = switchTab;
    ctx.rerender = rerender;
    ctx.refresh = refresh;
    ctx.openCalModal = function (accIdOrOpts) {
      if (!overlays || !overlays.openCalModal) return;
      if (typeof accIdOrOpts === 'string') {
        var pool = ctx.state.selectedPool || 'gemini';
        var wins = core.getAccountQuotaWindows(ctx.state, accIdOrOpts, pool);
        var w5 = wins.win5h || {};
        overlays.openCalModal(ctx, {
          accountId: accIdOrOpts,
          accountName: core.accountLabel(ctx.state, accIdOrOpts),
          pool: pool,
          windowType: '5h',
          currentPct: w5.estimated_remaining_pct != null ? Math.round(Number(w5.estimated_remaining_pct)) : '',
          resetSec: w5.reset_remaining_sec != null ? Math.round(Number(w5.reset_remaining_sec)) : ''
        });
        return;
      }
      overlays.openCalModal(ctx, accIdOrOpts || {});
    };
    ctx.openPriceSyncModal = function (diffData) {
      if (!overlays || !overlays.openPriceSyncModal) return;
      if (diffData) {
        overlays.openPriceSyncModal(ctx, diffData);
        return;
      }
      transport.previewPriceSync().then(function (data) {
        overlays.openPriceSyncModal(ctx, data || {});
      }).catch(function (err) {
        if (overlays.showToast) overlays.showToast(ctx, { title: 'Falha ao consultar preços', body: String(err.message || err), tone: 'danger' });
      });
    };
    ctx.openHowModal = function () { if (overlays && overlays.openHowModal) overlays.openHowModal(ctx); };
    ctx.openAlertsDrawer = function () { if (overlays && overlays.openAlertsDrawer) overlays.openAlertsDrawer(ctx); };
    ctx.showToast = function (msgOrObj, kind) { if (overlays && overlays.showToast) overlays.showToast(ctx, msgOrObj, kind); };

    if (overlays && overlays.bind) overlays.bind(ctx);
    TABS.forEach(function (t) {
      if (t.view && t.view.bind) t.view.bind(ctx);
    });

    var nav = rootEl.querySelector('#app-nav');
    if (nav) {
      nav.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-tab]');
        if (btn) switchTab(btn.getAttribute('data-tab'));
      });
    }

    var modeSlot = rootEl.querySelector('#hdr-mode-slot');
    if (modeSlot) {
      modeSlot.addEventListener('click', function () {
        switchTab('ajustes');
        var slot = rootEl.querySelector('#ajustes-advanced-slot');
        if (slot && slot.scrollIntoView) slot.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }

    rootEl.addEventListener('click', function (e) {
      var thBtn = e.target.closest('[data-hdr-theme]');
      if (thBtn) {
        var next = thBtn.getAttribute('data-hdr-theme') || 'dark';
        applyTheme(next);
        if (ctx.state && ctx.state.settings) ctx.state.settings.themeMode = next;
        transport.updateSettings({ themeMode: next }).catch(function () {});
      }
    });

    var alertsBtn = rootEl.querySelector('#hdr-alerts-btn');
    if (alertsBtn) alertsBtn.addEventListener('click', ctx.openAlertsDrawer);
    var howBtn = rootEl.querySelector('#hdr-how-btn');
    if (howBtn) howBtn.addEventListener('click', ctx.openHowModal);
    var refBtn = rootEl.querySelector('#hdr-refresh-btn');
    if (refBtn) refBtn.addEventListener('click', refresh);
    var restartBtn = rootEl.querySelector('#hdr-restart-btn');
    if (restartBtn) {
      restartBtn.addEventListener('click', function () {
        if (!transport.restartPlugin) return;
        restartBtn.disabled = true;
        transport.restartPlugin().then(function () {
          ctx.showToast({ title: 'Plugin recarregado', body: 'Módulos Python atualizados em memória.', tone: 'ok' });
          return refresh();
        }).catch(function () {
          ctx.showToast({ title: 'Falha ao reiniciar', body: 'Verifique se o servidor está ativo.', tone: 'warn' });
        }).finally(function () {
          restartBtn.disabled = false;
        });
      });
    }
    var hudBtn = rootEl.querySelector('#hdr-hud-btn');
    if (hudBtn) {
      hudBtn.addEventListener('click', function () {
        if (transport.togglePopup) {
          transport.togglePopup().catch(function () {});
        }
      });
    }

    window.addEventListener('resize', updateNavIndicator);

    var onHostTheme = function (theme) {
      hostTheme = theme;
      var pref = (ctx.state && ctx.state.settings && ctx.state.settings.themeMode) || 'auto';
      if (pref === 'auto' || pref === 'system') {
        applyTheme(pref);
      }
    };
    var onSyncEvent = function () {
      refresh();
    };

    applyTheme('auto');
    if (typeof window.requestAnimationFrame === 'function') {
      window.requestAnimationFrame(updateNavIndicator);
    } else {
      updateNavIndicator();
    }
    if (initialSpec.openHow && overlays && overlays.openHowModal) {
      overlays.openHowModal(ctx);
    }

    if (typeof transport.init === 'function') {
      transport.init(onHostTheme, onSyncEvent).then(function () {
        return refresh();
      }).catch(function () {
        return refresh();
      });
    } else {
      refresh();
    }

    return ctx;
  }

  window.AgyPulseApp = {
    mount: mount,
    apiGet: function (path) { return createTransport('http').get(path); },
    apiPost: function (path, body) { return createTransport('http').post(path, body); },
    esc: core.esc,
    fmtK: core.fmtK,
    fmtSpDateTime: core.fmtSpDateTime
  };
})();
