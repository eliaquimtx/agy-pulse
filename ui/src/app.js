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
  var viewsDiagnostico = ns.viewsDiagnostico;
  var viewsAjustes = ns.viewsAjustes;
  var overlays = ns.overlays;

  var TABS = [
    { id: 'hoje', label: 'Hoje', view: viewsHoje },
    { id: 'planejar', label: 'Planejar', view: viewsPlanejar },
    { id: 'historico', label: 'Histórico', view: viewsHistorico },
    { id: 'contas', label: 'Contas', view: viewsContas },
    { id: 'diagnostico', label: 'Diagnóstico', view: viewsDiagnostico },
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
    var appMode = 'simples';
    var prevAppMode = 'simples';
    var uiPrefsInFlight = 0;
    var lastLocalUiPrefsChangeTs = 0;
    var optimisticAppMode = null;
    var optimisticSimplesBlocks = null;
    try {
      var savedMode = window.localStorage ? window.localStorage.getItem('agypulse_app_mode') : '';
      if (savedMode === 'simples' || savedMode === 'completo' || savedMode === 'avancado') {
        appMode = savedMode;
        prevAppMode = savedMode;
      }
    } catch (_) {}
    if (opts.initialState && opts.initialState.settings && opts.initialState.settings.uiPrefs && opts.initialState.settings.uiPrefs.appMode) {
      var initM = opts.initialState.settings.uiPrefs.appMode;
      if (initM === 'simples' || initM === 'completo' || initM === 'avancado') {
        appMode = initM;
        prevAppMode = initM;
      }
    }
    var lastCompletoTab = initialSpec.tab;
    var activeTab = appMode === 'simples'
      ? 'simples_home'
      : (appMode === 'avancado' ? 'avancado_preview' : initialSpec.tab);
    var hostTheme = null;
    var prefsMigrated = false;
    var activeConvId = '';
    var activeWorkspace = '';
    var lastReportedHostCid = '';
    var lastReportedHostWs = '';

    function readRawHostCid() {
      try {
        var sc = window.sidecar;
        var scCid = sc && (sc.conversationId || (sc.context && sc.context.conversationId))
          ? String(sc.conversationId || sc.context.conversationId).trim()
          : '';
        if (scCid) return scCid;
      } catch (_) {}
      try {
        var params = new URLSearchParams(window.location.search || '');
        var pCid = String(params.get('conversationId') || params.get('conversation_id') || '').trim();
        if (pCid) return pCid;
      } catch (_) {}
      return '';
    }

    function readHostContext() {
      var params = new URLSearchParams(window.location.search || '');
      var rawCid = readRawHostCid();
      var cid = String(rawCid || activeConvId || '').trim();
      var ws = String(activeWorkspace || params.get('workspace') || '').trim();
      return { conversationId: cid, workspace: ws };
    }

    function reportHostActiveChat(cid, ws, force) {
      if (surface !== 'aux' || transport.mode !== 'http' || !transport.setActiveChat) return;
      if (!force && document.visibilityState && document.visibilityState !== 'visible') return;
      var cleanCid = String(cid || '').trim();
      var cleanWs = String(ws || '').trim();
      if (!cleanCid) return;
      if (!force && cleanCid === lastReportedHostCid && cleanWs === lastReportedHostWs) return;
      lastReportedHostCid = cleanCid;
      lastReportedHostWs = cleanWs;
      transport.setActiveChat({ conversationId: cleanCid, workspace: cleanWs }).catch(function () {
        lastReportedHostCid = '';
      });
    }

    var ctx = {
      surface: surface,
      root: rootEl,
      transport: transport,
      state: Object.assign({
        selectedPool: 'gemini',
        planejarSub: initialSpec.sub || 'sim',
        simMode: 'single',
        notifTab: 'active',
        notifKind: 'all'
      }, opts.initialState && typeof opts.initialState === 'object' ? opts.initialState : {})
    };

    function applyTheme(mode) {
      return core.applyThemePreference(mode || 'auto', hostTheme);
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
      '      <div class="p-seg p-seg-sm" id="hdr-mode-switcher" role="group" aria-label="Modo de exibição">' +
      '        <button type="button" class="p-seg-btn" data-app-mode="simples">Simples</button>' +
      '        <button type="button" class="p-seg-btn" data-app-mode="completo">Completo</button>' +
      '        <button type="button" class="p-seg-btn" data-app-mode="avancado">Avançado</button>' +
      '      </div>' +
      '      <button type="button" class="p-btn p-btn-sm" id="hdr-alerts-btn" aria-label="Abrir central de alertas">' +
      '        <span>Alertas</span>' +
      '        <span class="p-alert-count tabular is-zero" id="hdr-alerts-count">0</span>' +
      '      </button>' +
      '      <button type="button" class="p-btn p-btn-sm" id="hdr-refresh-btn" title="Atualizar dados">Atualizar</button>' +
      '      <button type="button" class="p-btn p-btn-sm" id="hdr-restart-btn" title="Recarrega módulos Python, reinicia o sidecar e atualiza a interface sem desativar o plugin">↻ Reiniciar</button>' +
      '      <button type="button" class="p-btn p-btn-primary p-btn-sm" id="hdr-hud-btn">Popup HUD</button>' +
      '    </div>' +
      '  </header>' +
      '  <div class="p-sub p-row-between" id="hdr-update-banner" hidden style="margin:0 0 10px;padding:8px 12px;border-color:var(--brand);font-size:12px">' +
      '    <span id="hdr-update-banner-text">Nova versão disponível.</span>' +
      '    <div class="p-row-actions">' +
      '      <button type="button" class="p-btn p-btn-primary p-btn-xs" id="hdr-update-open-btn">Atualizar</button>' +
      '      <button type="button" class="p-btn p-btn-xs" id="hdr-update-dismiss-btn" aria-label="Dispensar aviso">Dispensar</button>' +
      '    </div>' +
      '  </div>' +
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
        var isPaneAct = appMode === 'completo' && t.id === activeTab;
        return '<section class="p-pane' + (isPaneAct ? ' active' : '') + '" id="pane-' + t.id + '"' + (isPaneAct ? '' : ' hidden') + ' role="tabpanel">' + (t.view ? t.view.template() : '') + '</section>';
      }).join('') +
      (ns.viewsSimples ? ns.viewsSimples.template() : '') +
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

    function getTargetPaneId(tabId) {
      if (tabId === 'simples_home') return 'pane-simples';
      if (tabId === 'simples_config') return 'pane-simples-config';
      if (tabId === 'avancado_preview') return 'pane-avancado-preview';
      return 'pane-' + tabId;
    }

    function syncPaneVisibility() {
      var targetPaneId = getTargetPaneId(activeTab);
      rootEl.querySelectorAll('.p-nav-btn').forEach(function (b) {
        var isAct = b.getAttribute('data-tab') === activeTab;
        b.classList.toggle('active', isAct);
        b.setAttribute('aria-selected', isAct ? 'true' : 'false');
      });
      rootEl.querySelectorAll('.p-pane').forEach(function (p) {
        var isAct = p.id === targetPaneId;
        p.classList.toggle('active', isAct);
        p.hidden = !isAct;
      });
    }

    function switchTab(tabId, subTab) {
      if (tabId === 'simples_home' || tabId === 'simples_config' || tabId === 'avancado_preview') {
        activeTab = tabId;
        syncPaneVisibility();
        if (typeof window.requestAnimationFrame === 'function') {
          window.requestAnimationFrame(updateNavIndicator);
        } else {
          updateNavIndicator();
        }
        rerender();
        return;
      }
      if (appMode !== 'completo' && ctx.setAppMode) {
        ctx.setAppMode('completo', { tab: tabId, subTab: subTab });
        return;
      }
      var spec = resolveTabSpec(tabId);
      activeTab = spec.tab;
      lastCompletoTab = activeTab;
      var effectiveSub = subTab || spec.sub;
      if (activeTab === 'planejar' && effectiveSub) {
        ctx.state.planejarSub = effectiveSub;
      }
      try { if (window.localStorage) window.localStorage.setItem('agypulse_tab', activeTab); } catch (_) {}
      syncPaneVisibility();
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
      rerender();
    }

    function updateHeaderBadges() {
      var state = ctx.state || {};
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
    }

    function rerender() {
      var state = ctx.state || {};
      var settings = state.settings || {};
      applyTheme(settings.themeMode || settings.theme_mode || 'auto');
      updateHeaderBadges();
      if (appMode === 'simples') {
        if (ns.viewsSimples) {
          if (activeTab === 'simples_home' && ns.viewsSimples.render) {
            ns.viewsSimples.render(ctx, state);
          } else if (activeTab === 'simples_config' && ns.viewsSimples.renderConfigure) {
            ns.viewsSimples.renderConfigure(ctx, state);
          }
        }
        var activeSourceTabs = (ctx.portal && typeof ctx.portal.getActiveSourceTabs === 'function')
          ? ctx.portal.getActiveSourceTabs()
          : [];
        if (activeSourceTabs.length) {
          TABS.forEach(function (t) {
            if (activeSourceTabs.indexOf(t.id) >= 0 && t.view && t.view.render) {
              t.view.render(ctx, state, state.chatState || state.latest_chat);
            }
          });
          if (activeSourceTabs.indexOf('historico') >= 0 && !state._histPortalLoaded && viewsHistorico && viewsHistorico.loadData) {
            state._histPortalLoaded = true;
            viewsHistorico.loadData(ctx);
          }
          if (activeSourceTabs.indexOf('diagnostico') >= 0 && !state._diagFetched && !state._diagLoading && viewsDiagnostico && viewsDiagnostico.loadData) {
            viewsDiagnostico.loadData(ctx);
          }
          if (ctx.portal && ctx.portal.isMounted && ctx.portal.isMounted('planejar_ai_history') && viewsPlanejar && viewsPlanejar.ensureAiHistoryLoaded) {
            viewsPlanejar.ensureAiHistoryLoaded(ctx);
          }
        }
      } else if (appMode === 'avancado') {
        if (ns.viewsSimples && ns.viewsSimples.renderAvancadoPreview) {
          ns.viewsSimples.renderAvancadoPreview(ctx);
        }
      } else {
        TABS.forEach(function (t) {
          if (t.view && t.view.render) t.view.render(ctx, state, state.chatState || state.latest_chat);
        });
      }
      if (overlays && overlays.renderNotifications) overlays.renderNotifications(ctx, state);
      if (core && typeof core.applyTooltipPrefs === 'function') {
        core.applyTooltipPrefs(settings.uiPrefs && settings.uiPrefs.tooltips, rootEl);
      }
      if (opts.onStateUpdate) opts.onStateUpdate(state);
      updateNavIndicator();
    }

    var refreshInFlight = null;
    var refreshQueued = false;
    var retryTimer = null;

    function refresh() {
      if (refreshInFlight) {
        refreshQueued = true;
        return refreshInFlight;
      }
      var prev = ctx.state || {};
      var hostCtx = readHostContext();
      if (surface === 'aux' && hostCtx.conversationId) {
        reportHostActiveChat(hostCtx.conversationId, hostCtx.workspace, false);
      }
      var pinnedCid = prev.chatPinned ? (prev.selectedChatId || '') : '';
      var targetCid = pinnedCid || (surface === 'aux' ? hostCtx.conversationId : '');
      var targetWs = pinnedCid ? '' : (surface === 'aux' ? hostCtx.workspace : '');

      var startedAt = Date.now();
      var globalP = transport.getGlobal(targetCid).catch(function () { return null; });
      var chatP = (transport.mode === 'http' && transport.getChat)
        ? transport.getChat(targetCid, targetWs).catch(function () { return null; })
        : Promise.resolve(null);

      refreshInFlight = Promise.all([globalP, chatP]).then(function (results) {
        var st = results[0];
        var chatRes = results[1];
        var base = (st && typeof st === 'object') ? st : prev;
        var effectiveChat = (chatRes && (chatRes.conversation_id || (chatRes.contextReport && !chatRes.contextReport.error)))
          ? chatRes
          : (base.latest_chat || prev.chatState || null);
        var protectLocalUiPrefs = uiPrefsInFlight > 0 ||
          startedAt < lastLocalUiPrefsChangeTs ||
          (Date.now() - lastLocalUiPrefsChangeTs < 1200);
        if (protectLocalUiPrefs && (optimisticAppMode || optimisticSimplesBlocks)) {
          var mergedSettings = Object.assign({}, base.settings || prev.settings || {});
          var mergedUiPrefs = Object.assign({}, mergedSettings.uiPrefs || {});
          if (optimisticAppMode) {
            mergedUiPrefs.appMode = optimisticAppMode;
          }
          if (optimisticSimplesBlocks) {
            mergedUiPrefs.simples = Object.assign({}, mergedUiPrefs.simples || {}, {
              blocks: optimisticSimplesBlocks
            });
          }
          mergedSettings.uiPrefs = mergedUiPrefs;
          base = Object.assign({}, base, { settings: mergedSettings });
        } else if (!protectLocalUiPrefs) {
          optimisticAppMode = null;
          optimisticSimplesBlocks = null;
        }
        ctx.state = Object.assign({}, base, {
          chatState: effectiveChat,
          selectedPool: prev.selectedPool || 'gemini',
          planejarSub: prev.planejarSub || 'sim',
          simMode: prev.simMode || 'single',
          pendingSimMode: prev.pendingSimMode || null,
          selectedArchetype: prev.selectedArchetype || '',
          modelsDetail: prev.modelsDetail || 'task',
          selectedChatId: pinnedCid || (effectiveChat && effectiveChat.conversation_id) || prev.selectedChatId || '',
          chatPinned: Boolean(prev.chatPinned),
          notifTab: prev.notifTab || 'active',
          notifKind: prev.notifKind || 'all',
          advDismissed: Boolean(prev.advDismissed),
          pendingPriceUpdates: prev.pendingPriceUpdates || [],
          diagSubTab: prev.diagSubTab || 'contexto',
          diagnostics: prev.diagnostics || null,
          _diagFetched: Boolean(prev._diagFetched),
          _diagLoading: Boolean(prev._diagLoading),
          _diagError: prev._diagError || '',
          _histPortalLoaded: Boolean(prev._histPortalLoaded),
          account_schedule: prev.account_schedule || null,
          _schedLoaded: Boolean(prev._schedLoaded),
          aiHistory: prev.aiHistory || null,
          _aiHistoryLoaded: Boolean(prev._aiHistoryLoaded),
          _aiHistoryDirty: Boolean(prev._aiHistoryDirty),
          _aiHistoryRenderSig: prev._aiHistoryRenderSig || '',
          modelMatrixData: prev.modelMatrixData || null,
          _modelMatrixLoaded: Boolean(prev._modelMatrixLoaded),
          _modelMatrixDirty: Boolean(prev._modelMatrixDirty),
          _modelMatrixRenderSig: prev._modelMatrixRenderSig || '',
          updateStatus: prev.updateStatus || null,
          matrixFilter: prev.matrixFilter || 'active',
          _priceSync: prev._priceSync || null,
          _initialTabLoaded: Boolean(prev._initialTabLoaded),
          lastSimResult: prev.lastSimResult || null
        });
        var remoteMode = ctx.state.settings && ctx.state.settings.uiPrefs && ctx.state.settings.uiPrefs.appMode;
        if (!protectLocalUiPrefs &&
            (remoteMode === 'simples' || remoteMode === 'completo' || remoteMode === 'avancado') &&
            remoteMode !== appMode) {
          applyAppMode(remoteMode, { persist: false });
          return ctx.state;
        }
        if (appMode === 'completo' && !prefsMigrated && !opts.initialTab && !savedTab) {
          prefsMigrated = true;
          var uiTab = ctx.state.settings && ctx.state.settings.uiPrefs && ctx.state.settings.uiPrefs.dashboard && ctx.state.settings.uiPrefs.dashboard.activeTab;
          if (uiTab) {
            var migrated = resolveTabSpec(uiTab);
            if (migrated.tab !== activeTab || migrated.openHow || migrated.sub) {
              switchTab(uiTab);
              return ctx.state;
            }
          }
        }
        rerender();
        if (!ctx.state._initialTabLoaded) {
          ctx.state._initialTabLoaded = true;
          var initTabObj = TABS.filter(function (t) { return t.id === activeTab; })[0];
          if (initTabObj && initTabObj.view && initTabObj.view.loadData) {
            initTabObj.view.loadData(ctx);
          }
        }
        if (!st && !retryTimer) {
          retryTimer = setTimeout(function () {
            retryTimer = null;
            refresh();
          }, 2000);
        }
        return ctx.state;
      }).catch(function () {
        rerender();
      }).finally(function () {
        refreshInFlight = null;
        if (refreshQueued) {
          refreshQueued = false;
          setTimeout(refresh, 150);
        }
      });
      return refreshInFlight;
    }

    ctx.switchTab = switchTab;
    ctx.rerender = rerender;
    ctx.updateHeaderBadges = updateHeaderBadges;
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
    var _priceSyncInFlight = false;
    ctx.openPriceSyncModal = function (diffData, buttonEl) {
      if (!overlays || !overlays.openPriceSyncModal) return;
      if (diffData) {
        overlays.openPriceSyncModal(ctx, diffData);
        return;
      }
      if (_priceSyncInFlight) return;
      _priceSyncInFlight = true;
      var origTxt = buttonEl ? buttonEl.textContent : '';
      if (buttonEl) {
        buttonEl.disabled = true;
        buttonEl.classList.add('is-busy');
        buttonEl.textContent = 'Consultando…';
      }
      transport.previewPriceSync().then(function (data) {
        overlays.openPriceSyncModal(ctx, data || {});
      }).catch(function (err) {
        if (overlays.showToast) overlays.showToast(ctx, { title: 'Falha ao consultar preços', body: String(err.message || err), tone: 'danger' });
      }).finally(function () {
        _priceSyncInFlight = false;
        if (buttonEl) {
          buttonEl.disabled = false;
          buttonEl.classList.remove('is-busy');
          buttonEl.textContent = origTxt || 'Sincronizar Preços';
        }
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

    function renderModeNav() {
      var navEl = rootEl.querySelector('#app-nav');
      if (!navEl) return;
      var items = appMode === 'simples'
        ? [{ id: 'simples_home', label: 'Meu Painel' }, { id: 'simples_config', label: 'Configurar' }]
        : (appMode === 'avancado'
          ? [{ id: 'avancado_preview', label: 'Preview Avançado' }]
          : TABS.map(function (t) { return { id: t.id, label: t.label }; }));
      navEl.innerHTML = '<div class="p-nav-indicator" id="app-nav-indicator"></div>' +
        items.map(function (t) {
          var isAct = t.id === activeTab;
          return '<button type="button" class="p-nav-btn' + (isAct ? ' active' : '') + '" data-tab="' + t.id + '" role="tab" aria-selected="' + (isAct ? 'true' : 'false') + '">' + t.label + '</button>';
        }).join('');
      rootEl.querySelectorAll('#hdr-mode-switcher [data-app-mode]').forEach(function (b) {
        var isAct = b.getAttribute('data-app-mode') === appMode;
        b.classList.toggle('is-active', isAct);
        b.setAttribute('aria-pressed', isAct ? 'true' : 'false');
      });
    }

    function applyAppMode(mode, modeOpts) {
      if (mode !== 'simples' && mode !== 'completo' && mode !== 'avancado') return;
      var mOpts = modeOpts || {};
      var shouldPersist = mOpts.persist !== false;
      if (mode !== appMode) {
        prevAppMode = appMode;
        if (appMode === 'simples' && ctx.portal && ctx.portal.restoreAll) {
          ctx.portal.restoreAll();
        }
        appMode = mode;
      }
      if (shouldPersist) {
        lastLocalUiPrefsChangeTs = Date.now();
        optimisticAppMode = appMode;
      }
      try { if (window.localStorage) window.localStorage.setItem('agypulse_app_mode', appMode); } catch (_) {}
      if (ctx.state) {
        if (!ctx.state.settings) ctx.state.settings = {};
        ctx.state.settings.uiPrefs = Object.assign({}, ctx.state.settings.uiPrefs || {}, { appMode: appMode });
      }
      if (shouldPersist && transport && transport.updateSettings) {
        uiPrefsInFlight += 1;
        Promise.resolve(transport.updateSettings({ uiPrefs: { appMode: appMode } }))
          .catch(function () {})
          .finally(function () {
            uiPrefsInFlight = Math.max(0, uiPrefsInFlight - 1);
            lastLocalUiPrefsChangeTs = Date.now();
          });
      }
      var targetTab = mOpts.tab || (appMode === 'simples' ? 'simples_home' : (appMode === 'avancado' ? 'avancado_preview' : (lastCompletoTab || 'hoje')));
      activeTab = targetTab;
      renderModeNav();
      switchTab(targetTab, mOpts.subTab);
    }

    ctx.portal = ns.modePortal ? ns.modePortal.createPortalManager(rootEl) : null;
    ctx.getState = function () { return ctx.state; };
    ctx.getAppMode = function () { return appMode; };
    ctx.getPreviousMode = function () { return prevAppMode; };
    ctx.render = function () { rerender(); };
    ctx.openTab = function (tabId, subTab) { switchTab(tabId, subTab); };
    ctx.setAppMode = function (mode, modeOpts) {
      applyAppMode(mode, Object.assign({ persist: true }, modeOpts || {}));
    };
    ctx.saveSimplesBlocks = function (blocks) {
      var normalized = ns.modeCatalog ? ns.modeCatalog.normalizeBlocks(blocks) : blocks;
      lastLocalUiPrefsChangeTs = Date.now();
      optimisticSimplesBlocks = normalized;
      if (ctx.state) {
        if (!ctx.state.settings) ctx.state.settings = {};
        var prevPrefs = ctx.state.settings.uiPrefs || {};
        ctx.state.settings.uiPrefs = Object.assign({}, prevPrefs, {
          simples: Object.assign({}, prevPrefs.simples || {}, { blocks: normalized })
        });
      }
      if (transport && transport.updateSettings) {
        uiPrefsInFlight += 1;
        Promise.resolve(transport.updateSettings({ uiPrefs: { simples: { blocks: normalized } } }))
          .catch(function () {})
          .finally(function () {
            uiPrefsInFlight = Math.max(0, uiPrefsInFlight - 1);
            lastLocalUiPrefsChangeTs = Date.now();
          });
      }
      rerender();
    };

    var switcher = rootEl.querySelector('#hdr-mode-switcher');
    if (switcher) {
      switcher.addEventListener('click', function (e) {
        var btn = e.target && e.target.closest ? e.target.closest('[data-app-mode]') : null;
        if (btn) ctx.setAppMode(btn.getAttribute('data-app-mode'));
      });
    }
    if (ns.viewsSimples && ns.viewsSimples.bind) ns.viewsSimples.bind(ctx);
    renderModeNav();
    syncPaneVisibility();
    rerender();

    function hardReloadSurface() {
      var base = window.location.pathname || '/aux';
      var nextParams = new URLSearchParams(window.location.search || '');
      var preserveCid = readRawHostCid() || activeConvId;
      if (surface === 'aux' && preserveCid && !nextParams.get('conversationId')) {
        nextParams.set('conversationId', preserveCid);
      }
      if (surface === 'aux' && activeWorkspace && !nextParams.get('workspace')) {
        nextParams.set('workspace', activeWorkspace);
      }
      nextParams.set('v', String(Date.now()));
      window.location.replace(base + '?' + nextParams.toString());
    }

    function waitForSidecarAndReload() {
      var deadline = Date.now() + 6500;
      (function poll() {
        setTimeout(function () {
          fetch('/api/accounts', { cache: 'no-store' }).then(function (r) {
            if (r && r.ok) {
              hardReloadSurface();
              return;
            }
            if (Date.now() < deadline) poll();
            else hardReloadSurface();
          }).catch(function () {
            if (Date.now() < deadline) poll();
            else hardReloadSurface();
          });
        }, 300);
      })();
    }

    var alertsBtn = rootEl.querySelector('#hdr-alerts-btn');
    if (alertsBtn) alertsBtn.addEventListener('click', ctx.openAlertsDrawer);
    var howBtn = rootEl.querySelector('#hdr-how-btn');
    if (howBtn) howBtn.addEventListener('click', ctx.openHowModal);
    var refBtn = rootEl.querySelector('#hdr-refresh-btn');
    if (refBtn) {
      refBtn.addEventListener('click', function () {
        if (ctx.state) ctx.state._modelMatrixDirty = true;
        refresh();
        var cur = TABS.filter(function (t) { return t.id === activeTab; })[0];
        if (cur && cur.view && cur.view.loadData) cur.view.loadData(ctx);
        if (appMode === 'simples' && ctx.portal && ctx.portal.getActiveSourceTabs) {
          var srcTabs = ctx.portal.getActiveSourceTabs();
          srcTabs.forEach(function (tid) {
            var tObj = TABS.filter(function (t) { return t.id === tid; })[0];
            if (tObj && tObj.view && tObj.view.loadData) tObj.view.loadData(ctx);
          });
          if (ctx.portal.isMounted && ctx.portal.isMounted('planejar_ai_history') && viewsPlanejar && viewsPlanejar.ensureAiHistoryLoaded) {
            viewsPlanejar.ensureAiHistoryLoaded(ctx, { force: true });
          }
        }
      });
    }
    var restartBtn = rootEl.querySelector('#hdr-restart-btn');
    if (restartBtn) {
      restartBtn.addEventListener('click', function () {
        if (!transport.restartPlugin) return;
        restartBtn.disabled = true;
        restartBtn.textContent = 'Reiniciando…';
        if (transport.mode === 'http') {
          transport.restartPlugin({ hard: true }).catch(function () {}).finally(function () {
            waitForSidecarAndReload();
          });
          return;
        }
        transport.restartPlugin().then(function () {
          ctx.showToast({ title: 'Plugin recarregado', body: 'Módulos Python atualizados em memória.', tone: 'ok' });
          var cur = TABS.filter(function (t) { return t.id === activeTab; })[0];
          if (cur && cur.view && cur.view.loadData) cur.view.loadData(ctx);
          return refresh();
        }).catch(function () {
          ctx.showToast({ title: 'Falha ao reiniciar', body: 'Verifique se o servidor está ativo.', tone: 'warn' });
        }).finally(function () {
          restartBtn.disabled = false;
          restartBtn.textContent = '↻ Reiniciar';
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
    if (typeof window.ResizeObserver === 'function') {
      try {
        var ro = new window.ResizeObserver(function () { updateNavIndicator(); });
        ro.observe(rootEl);
      } catch (_) {}
    }

    var onHostTheme = function (theme) {
      hostTheme = theme;
      var pref = (ctx.state && ctx.state.settings && ctx.state.settings.themeMode) || 'auto';
      if (pref === 'auto' || pref === 'system') {
        applyTheme(pref);
      }
    };
    var syncDebounceTimer = null;
    var onSyncEvent = function (ev) {
      if (transport.mode === 'http' && ev && ev.reason === 'plugin_reload') {
        waitForSidecarAndReload();
        return;
      }
      if (syncDebounceTimer) clearTimeout(syncDebounceTimer);
      syncDebounceTimer = setTimeout(function () {
        syncDebounceTimer = null;
        refresh();
      }, 140);
    };
    window.addEventListener('focus', function () {
      if (surface === 'aux') {
        var hc = readHostContext();
        if (hc.conversationId) reportHostActiveChat(hc.conversationId, hc.workspace, true);
      }
      refresh();
    });
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') {
        if (surface === 'aux') {
          var hc = readHostContext();
          if (hc.conversationId) reportHostActiveChat(hc.conversationId, hc.workspace, true);
        }
        refresh();
      }
    });

    // Sidecar active-chat & workspace tracking (propagates instantly across Side Panel & HUD via SSE)
    (function initSidecarContext() {
      if (transport.mode !== 'http') return;
      var initial = readHostContext();
      activeConvId = initial.conversationId;
      activeWorkspace = initial.workspace;
      if (surface === 'aux' && activeConvId) {
        reportHostActiveChat(activeConvId, activeWorkspace, true);
      }
      var sc = window.sidecar;
      if (sc) {
        if (typeof sc.getWorkspaceUris === 'function') {
          try {
            Promise.resolve(sc.getWorkspaceUris()).then(function (uris) {
              if (Array.isArray(uris) && uris[0] && String(uris[0]) !== activeWorkspace) {
                activeWorkspace = String(uris[0]);
                if (surface === 'aux' && activeConvId) reportHostActiveChat(activeConvId, activeWorkspace, true);
                if (!ctx.state.chatPinned) refresh();
              }
            }).catch(function () {});
          } catch (_) {}
        }
        if (typeof sc.onWorkspaceChange === 'function') {
          try {
            sc.onWorkspaceChange(function (next) {
              var nextWs = (Array.isArray(next) && next[0]) ? String(next[0]) : '';
              if (nextWs !== activeWorkspace) {
                activeWorkspace = nextWs;
                if (surface === 'aux' && activeConvId) reportHostActiveChat(activeConvId, activeWorkspace, true);
                if (!ctx.state.chatPinned) refresh();
              }
            });
          } catch (_) {}
        }
        if (typeof sc.onConversationChange === 'function') {
          try {
            sc.onConversationChange(function (nextId) {
              var nextCid = String(nextId || '').trim();
              if (nextCid && nextCid !== activeConvId) {
                activeConvId = nextCid;
                ctx.state.chatPinned = false;
                reportHostActiveChat(activeConvId, activeWorkspace, true);
                refresh();
              }
            });
          } catch (_) {}
        }
      }
      if (surface === 'aux') {
        setInterval(function () {
          var curCid = readRawHostCid();
          if (curCid && curCid !== activeConvId) {
            activeConvId = curCid;
            ctx.state.chatPinned = false;
            reportHostActiveChat(activeConvId, activeWorkspace, true);
            refresh();
          }
        }, 350);
      }
      setInterval(function () {
        if (!document.visibilityState || document.visibilityState === 'visible') {
          refresh();
        }
      }, 15000);
    })();

    applyTheme('auto');
    if (core && typeof core.initTooltips === 'function') {
      core.initTooltips();
    }
    if (core && typeof core.applyTooltipPrefs === 'function') {
      var initTipPrefs = ctx.state && ctx.state.settings && ctx.state.settings.uiPrefs && ctx.state.settings.uiPrefs.tooltips;
      core.applyTooltipPrefs(initTipPrefs, rootEl);
    }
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

    function refreshUpdateBanner(upd) {
      if (upd && typeof upd === 'object') {
        ctx.state.updateStatus = upd;
      }
      var cur = ctx.state.updateStatus || {};
      var banner = rootEl.querySelector('#hdr-update-banner');
      var textEl = rootEl.querySelector('#hdr-update-banner-text');
      if (!banner) return;
      var avail = Boolean(cur.update_available || cur.updateAvailable);
      if (!avail || ctx.state._updateBannerDismissed) {
        banner.hidden = true;
        return;
      }
      if (textEl) {
        textEl.textContent = 'Nova versão v' + String(cur.latest_version || '') + ' disponível (atual: v' + String(cur.current_version || '') + ').';
      }
      banner.hidden = false;
    }
    ctx.refreshUpdateBanner = refreshUpdateBanner;

    var updOpenBtn = rootEl.querySelector('#hdr-update-open-btn');
    if (updOpenBtn) {
      updOpenBtn.addEventListener('click', function () {
        if (appMode !== 'completo') {
          setAppMode('completo');
        }
        switchTab('ajustes');
        var panel = rootEl.querySelector('#ajustes-updates-panel');
        if (panel && typeof panel.scrollIntoView === 'function') {
          panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    }
    var updDismissBtn = rootEl.querySelector('#hdr-update-dismiss-btn');
    if (updDismissBtn) {
      updDismissBtn.addEventListener('click', function () {
        ctx.state._updateBannerDismissed = true;
        refreshUpdateBanner();
      });
    }

    if (transport && typeof transport.getUpdateStatus === 'function') {
      transport.getUpdateStatus().then(function (res) {
        if (res && typeof res === 'object') {
          refreshUpdateBanner(res);
          if (typeof rootEl._renderUpdatePanel === 'function') {
            rootEl._renderUpdatePanel(res);
          }
        }
      }).catch(function () {});
    }

    return ctx;
  }

  ns.app = { mount: mount };

  window.AgyPulseApp = {
    mount: mount,
    apiGet: function (path) { return createTransport('http').get(path); },
    apiPost: function (path, body) { return createTransport('http').post(path, body); },
    esc: core.esc,
    fmtK: core.fmtK,
    fmtSpDateTime: core.fmtSpDateTime
  };
})();
