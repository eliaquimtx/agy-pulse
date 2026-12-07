/* Live DOM Portal Manager — moves [data-module-id] nodes without cloning or duplicating #id */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function _resolveSourceTab(moduleId) {
    const id = String(moduleId || '').trim();
    if (!id) return '';
    if (ns.modeCatalog && typeof ns.modeCatalog.getBlock === 'function') {
      const meta = ns.modeCatalog.getBlock(id);
      if (meta && meta.portalSource && meta.portalSource.tab) {
        return String(meta.portalSource.tab);
      }
    }
    if (id.indexOf('ajustes_') === 0) return 'ajustes';
    if (id.indexOf('hoje_') === 0) return 'hoje';
    if (id.indexOf('planejar_') === 0) return 'planejar';
    if (id.indexOf('historico_') === 0) return 'historico';
    if (id.indexOf('contas_') === 0) return 'contas';
    if (id.indexOf('diag_') === 0) return 'diagnostico';
    return '';
  }

  function createPortalManager(rootEl) {
    const mounted = Object.create(null);

    function mountInto(moduleId, slotEl) {
      const id = String(moduleId || '').trim();
      if (!id || !slotEl || !rootEl) return false;

      const existing = mounted[id];
      if (existing && existing.node) {
        if (existing.node.parentNode !== slotEl) {
          slotEl.appendChild(existing.node);
        }
        return true;
      }

      const selector = '[data-module-id="' + id + '"]';
      const node = rootEl.querySelector ? rootEl.querySelector(selector) : null;
      if (!node || !node.parentNode) return false;

      const marker = document.createComment('portal-home:' + id);
      node.parentNode.insertBefore(marker, node);
      slotEl.appendChild(node);

      mounted[id] = {
        id: id,
        node: node,
        marker: marker,
        sourceTab: _resolveSourceTab(id),
      };
      return true;
    }

    function restore(moduleId) {
      const id = String(moduleId || '').trim();
      const entry = id ? mounted[id] : null;
      if (!entry) return false;
      delete mounted[id];
      if (entry.marker && entry.marker.parentNode) {
        entry.marker.parentNode.insertBefore(entry.node, entry.marker);
        entry.marker.parentNode.removeChild(entry.marker);
      }
      return true;
    }

    function restoreAll() {
      const ids = Object.keys(mounted);
      for (let i = 0; i < ids.length; i += 1) {
        restore(ids[i]);
      }
    }

    function isMounted(moduleId) {
      const id = String(moduleId || '').trim();
      return Boolean(id && mounted[id]);
    }

    function getActiveSourceTabs() {
      const seen = Object.create(null);
      const out = [];
      const ids = Object.keys(mounted);
      for (let i = 0; i < ids.length; i += 1) {
        const tab = mounted[ids[i]].sourceTab;
        if (tab && !seen[tab]) {
          seen[tab] = true;
          out.push(tab);
        }
      }
      return out;
    }

    function getMountedIds() {
      return Object.keys(mounted);
    }

    function preserveDuring(sourceTab, rebuildFn) {
      const tab = String(sourceTab || '').trim();
      const saved = [];
      if (tab) {
        const ids = Object.keys(mounted);
        for (let i = 0; i < ids.length; i += 1) {
          const id = ids[i];
          const entry = mounted[id];
          if (entry && entry.sourceTab === tab) {
            const slot = entry.node ? entry.node.parentNode : null;
            saved.push({ id: id, slot: slot });
            delete mounted[id];
            if (entry.node && entry.node.parentNode) {
              entry.node.parentNode.removeChild(entry.node);
            }
            if (entry.marker && entry.marker.parentNode) {
              entry.marker.parentNode.removeChild(entry.marker);
            }
          }
        }
      }
      try {
        if (typeof rebuildFn === 'function') rebuildFn();
      } finally {
        for (let j = 0; j < saved.length; j += 1) {
          if (saved[j].slot) {
            mountInto(saved[j].id, saved[j].slot);
          }
        }
      }
    }

    return {
      mountInto: mountInto,
      restore: restore,
      restoreAll: restoreAll,
      isMounted: isMounted,
      getActiveSourceTabs: getActiveSourceTabs,
      getMountedIds: getMountedIds,
      preserveDuring: preserveDuring,
    };
  }

  ns.modePortal = {
    createPortalManager: createPortalManager,
  };
})();
