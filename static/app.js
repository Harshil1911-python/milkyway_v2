(function () {
  'use strict';

  var THEME_KEY = 'milkyway-theme';
  var SIDEBAR_KEY = 'milkyway-sidebar-collapsed';

  function isMac() {
    return /Mac|iPhone|iPad/.test(navigator.platform || '');
  }

  /* ---------- Theme ---------- */
  function applyTheme(theme) {
    if (theme !== 'light' && theme !== 'dark') {
      theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem(THEME_KEY, theme);
    document.querySelectorAll('[data-theme-option]').forEach(function (btn) {
      btn.classList.toggle('active', btn.getAttribute('data-theme-option') === theme);
    });
    // Update chart colors if present
    if (window.__milkywayCharts) {
      try { window.__milkywayCharts.forEach(function (c) { c.update(); }); } catch (e) {}
    }
  }

  function initTheme() {
    var saved = localStorage.getItem(THEME_KEY);
    applyTheme(saved || 'auto');
  }

  /* ---------- Sidebar ---------- */
  function initSidebar() {
    var app = document.getElementById('app');
    var btn = document.getElementById('sidebarToggle');
    if (!app) return;
    if (localStorage.getItem(SIDEBAR_KEY) === '1') app.classList.add('sidebar-collapsed');
    if (btn) {
      btn.addEventListener('click', function () {
        app.classList.toggle('sidebar-collapsed');
        localStorage.setItem(SIDEBAR_KEY, app.classList.contains('sidebar-collapsed') ? '1' : '0');
        // Fix chart overflow after width transition
        setTimeout(function () {
          if (window.__milkywayCharts) {
            window.__milkywayCharts.forEach(function (c) {
              try { c.resize(); } catch (e) {}
            });
          }
          window.dispatchEvent(new Event('resize'));
        }, 240);
      });
    }
  }

  /* ---------- Command palette ---------- */
  var PAGE_ICONS = {
    dashboard: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>',
    memories: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a8 8 0 0 0-8 8c0 5 8 12 8 12s8-7 8-12a8 8 0 0 0-8-8z"/><circle cx="12" cy="10" r="3"/></svg>',
    projects: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>',
    documents: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
    knowledge: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    ais: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>',
    automations: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    mcp: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/></svg>',
    analytics: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    history: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    privacy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>',
    action: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>'
  };
  var PAGES = [
    { type: 'page', title: 'Dashboard', href: '/', keywords: 'home overview', icon: 'dashboard' },
    { type: 'page', title: 'Memories', href: '/memories', keywords: 'memory context', icon: 'memories' },
    { type: 'page', title: 'Hub', href: '/hub', keywords: 'hub qstation station lineup new memories', icon: 'memories' },
    { type: 'page', title: 'Playground', href: '/playground', keywords: 'chat models api', icon: 'ais' },
    { type: 'page', title: 'Projects', href: '/projects', keywords: 'project', icon: 'projects' },
    { type: 'page', title: 'Documents', href: '/documents', keywords: 'files docs', icon: 'documents' },
    { type: 'page', title: 'Knowledge Base', href: '/knowledge', keywords: 'kb knowledge', icon: 'knowledge' },
    { type: 'page', title: 'Search', href: '/search', keywords: 'find', icon: 'search' },
    { type: 'page', title: 'Connected AIs', href: '/ais', keywords: 'ai agents', icon: 'ais' },
    { type: 'page', title: 'Automations', href: '/automations', keywords: 'workflow', icon: 'automations' },
    { type: 'page', title: 'MCP Connections', href: '/mcp', keywords: 'mcp connector', icon: 'mcp' },
    { type: 'page', title: 'Analytics', href: '/analytics', keywords: 'stats charts', icon: 'analytics' },
    { type: 'page', title: 'History', href: '/history', keywords: 'activity log', icon: 'history' },
    { type: 'page', title: 'Privacy & Access', href: '/privacy', keywords: 'security', icon: 'privacy' },
    { type: 'page', title: 'Settings', href: '/settings', keywords: 'preferences theme', icon: 'settings' }
  ];
  var ACTIONS = [
    { type: 'action', title: 'Toggle sidebar', action: 'toggle-sidebar', keywords: 'collapse expand panel' },
    { type: 'action', title: 'Toggle dark mode', action: 'toggle-theme', keywords: 'theme light dark' },
    { type: 'action', title: 'Create memory', href: '/memories', keywords: 'add new save' },
    { type: 'action', title: 'Open health API', href: '/api/health', keywords: 'status' }
  ];

  var cmdkState = { open: false, index: 0, items: [] };

  function openCmdk() {
    var overlay = document.getElementById('cmdkOverlay');
    var input = document.getElementById('cmdkInput');
    if (!overlay) return;
    overlay.classList.add('open');
    cmdkState.open = true;
    cmdkState.index = 0;
    if (input) {
      input.value = '';
      setTimeout(function () { input.focus(); }, 10);
    }
    renderCmdk('');
  }

  function closeCmdk() {
    var overlay = document.getElementById('cmdkOverlay');
    if (overlay) overlay.classList.remove('open');
    cmdkState.open = false;
  }

  function filterItems(q) {
    q = (q || '').trim().toLowerCase();
    function match(list) {
      if (!q) return list.slice();
      return list.filter(function (it) {
        return (it.title + ' ' + (it.keywords || '')).toLowerCase().indexOf(q) !== -1;
      });
    }
    return { pages: match(PAGES), actions: match(ACTIONS) };
  }

  function renderCmdk(q) {
    var list = document.getElementById('cmdkList');
    if (!list) return;
    var groups = filterItems(q);
    cmdkState.items = groups.pages.concat(groups.actions);
    if (!cmdkState.items.length) {
      list.innerHTML = '<div class="cmdk-empty">No results</div>';
      return;
    }
    var html = '';
    if (groups.pages.length) {
      html += '<div class="cmdk-section">Pages</div>';
      groups.pages.forEach(function (it, i) {
        html += cmdkItemHtml(it, i);
      });
    }
    if (groups.actions.length) {
      html += '<div class="cmdk-section">Actions</div>';
      groups.actions.forEach(function (it, i) {
        html += cmdkItemHtml(it, groups.pages.length + i);
      });
    }
    list.innerHTML = html;
    highlightCmdk();
  }

  function cmdkItemHtml(it, idx) {
    var meta = it.type === 'action' ? 'Action' : '';
    var iconKey = it.icon || (it.type === 'action' ? 'action' : 'search');
    var iconSvg = PAGE_ICONS[iconKey] || PAGE_ICONS.search;
    return (
      '<div class="cmdk-item' + (idx === cmdkState.index ? ' active' : '') + '" data-idx="' + idx + '" role="option">' +
      '<span class="icon">' + iconSvg + '</span>' +
      '<span>' + escapeHtml(it.title) + '</span>' +
      (meta ? '<span class="meta">' + meta + '</span>' : '') +
      '</div>'
    );
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }

  function highlightCmdk() {
    var nodes = document.querySelectorAll('#cmdkList .cmdk-item');
    nodes.forEach(function (n, i) {
      n.classList.toggle('active', i === cmdkState.index);
    });
    var active = nodes[cmdkState.index];
    if (active) active.scrollIntoView({ block: 'nearest' });
  }

  function runCmdkItem(it) {
    closeCmdk();
    if (!it) return;
    if (it.action === 'toggle-sidebar') {
      document.getElementById('sidebarToggle') && document.getElementById('sidebarToggle').click();
      return;
    }
    if (it.action === 'toggle-theme') {
      var cur = document.documentElement.getAttribute('data-theme') || 'light';
      applyTheme(cur === 'dark' ? 'light' : 'dark');
      return;
    }
    if (it.href) navigate(it.href);
  }

  function initCmdk() {
    var overlay = document.getElementById('cmdkOverlay');
    var input = document.getElementById('cmdkInput');
    var openBtn = document.getElementById('openCmdk');
    if (openBtn) openBtn.addEventListener('click', openCmdk);
    if (overlay) {
      overlay.addEventListener('click', function (e) {
        if (e.target === overlay) closeCmdk();
      });
    }
    if (input) {
      input.addEventListener('input', function () {
        cmdkState.index = 0;
        renderCmdk(input.value);
      });
      input.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          cmdkState.index = Math.min(cmdkState.index + 1, cmdkState.items.length - 1);
          highlightCmdk();
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          cmdkState.index = Math.max(cmdkState.index - 1, 0);
          highlightCmdk();
        } else if (e.key === 'Enter') {
          e.preventDefault();
          runCmdkItem(cmdkState.items[cmdkState.index]);
        } else if (e.key === 'Escape') {
          e.preventDefault();
          closeCmdk();
        }
      });
    }
    document.addEventListener('click', function (e) {
      var item = e.target.closest && e.target.closest('#cmdkList .cmdk-item');
      if (item) {
        var idx = parseInt(item.getAttribute('data-idx'), 10);
        runCmdkItem(cmdkState.items[idx]);
      }
    });
  }

  /* ---------- SPA navigation ---------- */
  function showProgress(on) {
    var el = document.getElementById('spaProgress');
    if (!el) return;
    var bar = el.querySelector('.bar');
    if (on) {
      bar.style.width = '70%';
    } else {
      bar.style.width = '100%';
      setTimeout(function () { bar.style.width = '0'; }, 200);
    }
  }

  var _prefetchCache = Object.create(null);
  var _prefetchInflight = Object.create(null);

  function prefetch(url) {
    try {
      if (!url || url.indexOf('/api/') === 0) return;
      if (_prefetchCache[url] || _prefetchInflight[url]) return;
      _prefetchInflight[url] = true;
      fetch(url, { headers: { 'X-Requested-With': 'MilkywaySPA' }, credentials: 'same-origin', cache: 'no-store' })
        .then(function (r) {
          if (!r.ok) throw new Error('prefetch failed');
          return r.text();
        })
        .then(function (html) {
          _prefetchCache[url] = html;
          // keep last ~12 pages
          var keys = Object.keys(_prefetchCache);
          if (keys.length > 12) delete _prefetchCache[keys[0]];
        })
        .catch(function () {})
        .finally(function () { delete _prefetchInflight[url]; });
    } catch (e) {}
  }

  function navigate(url, push) {
    if (push === undefined) push = true;
    if (!url || url.indexOf('/api/') === 0) {
      window.location.href = url;
      return;
    }
    // full reload for form-only flows still ok
    showProgress(true);
    var cached = _prefetchCache[url];
    var fetchPromise = cached
      ? Promise.resolve(cached)
      : fetch(url, { headers: { 'X-Requested-With': 'MilkywaySPA' }, credentials: 'same-origin', cache: 'no-store' })
          .then(function (r) {
            if (!r.ok) throw new Error('nav failed');
            return r.text();
          })
          .then(function (html) {
            _prefetchCache[url] = html;
            return html;
          });
    fetchPromise
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var nextMain = doc.getElementById('page-root');
        var curMain = document.getElementById('page-root');
        if (nextMain && curMain) {
          curMain.innerHTML = nextMain.innerHTML;
          document.title = doc.title || document.title;
          // Re-run inline scripts from the new page (SPA used to drop them)
          nextMain.querySelectorAll('script').forEach(function (oldScript) {
            var s = document.createElement('script');
            if (oldScript.src) s.src = oldScript.src;
            else s.textContent = oldScript.textContent;
            curMain.appendChild(s);
          });
          // update active nav
          var path = new URL(url, window.location.origin).pathname;
          document.querySelectorAll('.nav-item').forEach(function (a) {
            var href = a.getAttribute('href');
            var active = href === path || (href !== '/' && path.indexOf(href) === 0);
            a.classList.toggle('active', active);
          });
          if (push) history.pushState({ spa: true }, '', url);
          // Don't keep a long-lived HTML snapshot (local template edits must appear)
          try { delete _prefetchCache[url]; } catch (e) {}
          initPageScripts();
          window.scrollTo(0, 0);
        } else {
          window.location.href = url;
        }
      })
      .catch(function () {
        window.location.href = url;
      })
      .finally(function () {
        showProgress(false);
      });
  }

  function initSpaLinks() {
    // Local/dev: data-spa="0" → normal full page loads so template edits always show
    var spaOn = (document.documentElement.getAttribute('data-spa') || '1') !== '0';
    if (!spaOn) {
      return;
    }
    document.addEventListener('click', function (e) {
      var a = e.target.closest && e.target.closest('a[href]');
      if (!a) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (a.target === '_blank' || a.hasAttribute('download')) return;
      var href = a.getAttribute('href');
      if (!href || href.charAt(0) === '#' || href.indexOf('mailto:') === 0) return;
      if (href.indexOf('http') === 0 && href.indexOf(window.location.origin) !== 0) return;
      // let POST-style delete links that need full navigation still work if data-full
      if (a.hasAttribute('data-full-reload')) return;
      // only same-origin app paths
      try {
        var u = new URL(href, window.location.origin);
        if (u.origin !== window.location.origin) return;
        if (u.pathname.indexOf('/static/') === 0) return;
      } catch (err) {
        return;
      }
      e.preventDefault();
      navigate(href);
    });
    // Prefetch on hover / focus for near-instant SPA switches
    function maybePrefetch(e) {
      var a = e.target.closest && e.target.closest('a[href]');
      if (!a || a.hasAttribute('data-full-reload')) return;
      var href = a.getAttribute('href');
      if (!href || href.charAt(0) === '#' || href.indexOf('/api/') === 0) return;
      try {
        var u = new URL(href, window.location.origin);
        if (u.origin !== window.location.origin) return;
        if (u.pathname.indexOf('/static/') === 0) return;
        prefetch(u.pathname + u.search);
      } catch (err) {}
    }
    document.addEventListener('mouseover', maybePrefetch, { passive: true });
    document.addEventListener('focusin', maybePrefetch, { passive: true });
    window.addEventListener('popstate', function () {
      navigate(window.location.pathname + window.location.search, false);
    });
  }

  /* ---------- Dashboard charts ---------- */


  function attachChartHoverStats(chart, kind) {
    if (!chart || !chart.canvas || chart.__hoverTip) return;
    chart.__hoverTip = true;
    var card = chart.canvas.closest('.chart-card');
    if (!card) return;
    card.style.position = 'relative';
    var tip = document.createElement('div');
    tip.className = 'chart-hover-tip';
    card.appendChild(tip);
    chart.canvas.addEventListener('mousemove', function (e) {
      var points = chart.getElementsAtEventForMode(e, 'index', { intersect: false }, true);
      if (!points || !points.length) { tip.classList.remove('show'); return; }
      var idx = points[0].index;
      var label = (chart.data.labels || [])[idx] || '';
      var val = (chart.data.datasets[0] && chart.data.datasets[0].data[idx]) || 0;
      if (kind === 'memory') {
        tip.innerHTML = '<strong>' + label + '</strong><span>Memories: <b>' + val + '</b></span><span>Cumulative store size</span>';
      } else {
        tip.innerHTML = '<strong>' + label + '</strong><span>Activity / searches: <b>' + val + '</b></span><span>Daily system events</span>';
      }
      var rect = card.getBoundingClientRect();
      tip.style.left = Math.min(card.clientWidth - 160, Math.max(8, e.clientX - rect.left + 12)) + 'px';
      tip.style.top = Math.max(8, e.clientY - rect.top - 56) + 'px';
      tip.classList.add('show');
    });
    chart.canvas.addEventListener('mouseleave', function () { tip.classList.remove('show'); });
  }

  function enableChartWheelZoom(chart) {
    if (!chart || !chart.canvas || chart.__wheelZoom) return;
    chart.__wheelZoom = true;
    var canvas = chart.canvas;
    // Store original scale bounds for double-click reset
    chart.__zoomOrigin = null;
    function captureOrigin() {
      var xScale = chart.scales && chart.scales.x;
      var yScale = chart.scales && chart.scales.y;
      if (!xScale || !yScale) return;
      if (!chart.__zoomOrigin) {
        chart.__zoomOrigin = {
          xmin: xScale.min, xmax: xScale.max,
          ymin: yScale.min, ymax: yScale.max
        };
      }
    }
    function applyZoom(e, factor) {
      captureOrigin();
      var xScale = chart.scales && chart.scales.x;
      var yScale = chart.scales && chart.scales.y;
      if (!xScale || !yScale) return;
      var mx = canvas.clientWidth ? (e.offsetX / canvas.clientWidth) : 0.5;
      var my = canvas.clientHeight ? (e.offsetY / canvas.clientHeight) : 0.5;
      var xRange = xScale.max - xScale.min;
      var yRange = yScale.max - yScale.min;
      if (!isFinite(xRange) || !isFinite(yRange) || xRange === 0) return;
      var nxRange = Math.max(xRange / factor, 1e-6);
      var nyRange = Math.max(yRange / factor, 1e-6);
      var xCenter = xScale.min + xRange * mx;
      var yCenter = yScale.min + yRange * (1 - my);
      xScale.options.min = xCenter - nxRange * mx;
      xScale.options.max = xCenter + nxRange * (1 - mx);
      yScale.options.min = Math.max(0, yCenter - nyRange * (1 - my));
      yScale.options.max = yCenter + nyRange * my;
      chart.update('none');
    }
    // Wheel over chart zooms the graph only (never the page)
    canvas.addEventListener('wheel', function (e) {
      e.preventDefault();
      e.stopPropagation();
      var dy = e.deltaY;
      var magnitude = Math.min(Math.abs(dy) / 100, 1.5);
      var factor = dy > 0 ? (1 - 0.12 * magnitude) : (1 + 0.12 * magnitude);
      if (factor < 0.7) factor = 0.7;
      if (factor > 1.35) factor = 1.35;
      applyZoom(e, factor);
    }, { passive: false });
    // Double-click resets zoom
    canvas.addEventListener('dblclick', function (e) {
      e.preventDefault();
      var o = chart.__zoomOrigin;
      var xScale = chart.scales && chart.scales.x;
      var yScale = chart.scales && chart.scales.y;
      if (!xScale || !yScale) return;
      if (o) {
        xScale.options.min = o.xmin;
        xScale.options.max = o.xmax;
        yScale.options.min = o.ymin;
        yScale.options.max = o.ymax;
      } else {
        xScale.options.min = undefined;
        xScale.options.max = undefined;
        yScale.options.min = undefined;
        yScale.options.max = undefined;
      }
      chart.update();
    });
  }

  function zoomChartByFactor(chart, factor, anchorX, anchorY) {
    if (!chart || !chart.scales) return;
    var xScale = chart.scales.x;
    var yScale = chart.scales.y;
    if (!xScale || !yScale) return;
    if (!chart.__zoomOrigin) {
      chart.__zoomOrigin = {
        xmin: xScale.min, xmax: xScale.max,
        ymin: yScale.min, ymax: yScale.max
      };
    }
    var mx = (typeof anchorX === 'number') ? anchorX : 0.5;
    var my = (typeof anchorY === 'number') ? anchorY : 0.5;
    var xRange = xScale.max - xScale.min;
    var yRange = yScale.max - yScale.min;
    if (!isFinite(xRange) || !isFinite(yRange) || xRange === 0) return;
    var nxRange = Math.max(xRange / factor, 1e-6);
    var nyRange = Math.max(yRange / factor, 1e-6);
    var xCenter = xScale.min + xRange * mx;
    var yCenter = yScale.min + yRange * (1 - my);
    xScale.options.min = xCenter - nxRange * mx;
    xScale.options.max = xCenter + nxRange * (1 - mx);
    yScale.options.min = Math.max(0, yCenter - nyRange * (1 - my));
    yScale.options.max = yCenter + nyRange * my;
    chart.update('none');
  }

  function resetChartZoom(chart) {
    if (!chart || !chart.scales) return;
    var xScale = chart.scales.x;
    var yScale = chart.scales.y;
    var o = chart.__zoomOrigin;
    if (o) {
      xScale.options.min = o.xmin;
      xScale.options.max = o.xmax;
      yScale.options.min = o.ymin;
      yScale.options.max = o.ymax;
    } else {
      xScale.options.min = undefined;
      xScale.options.max = undefined;
      yScale.options.min = undefined;
      yScale.options.max = undefined;
    }
    chart.update();
  }

  function wireChartZoomButtons() {
    document.querySelectorAll('.chart-zoom-controls').forEach(function (el) {
      if (el.__wired) return;
      el.__wired = true;
      var canvasId = el.getAttribute('data-chart');
      el.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-zoom]');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        var charts = window.__milkywayCharts || [];
        var chart = charts.find(function (c) {
          return c && c.canvas && c.canvas.id === canvasId;
        });
        if (!chart) return;
        var action = btn.getAttribute('data-zoom');
        if (action === 'in') zoomChartByFactor(chart, 1.25);
        else if (action === 'out') zoomChartByFactor(chart, 0.8);
        else if (action === 'reset') resetChartZoom(chart);
      });
    });
  }

  function chartColors() {
    var dark = document.documentElement.getAttribute('data-theme') === 'dark';
    return {
      grid: dark ? 'rgba(255,255,255,0.06)' : 'rgba(30,27,46,0.06)',
      text: dark ? '#b0a9c4' : '#5b5670',
      accent: dark ? '#9b7dff' : '#7c5cfc',
      accent2: dark ? '#5eead4' : '#14b8a6'
    };
  }

  function initCharts() {
    if (typeof Chart === 'undefined') return;
    var memCanvas = document.getElementById('memoryChart');
    var reqCanvas = document.getElementById('requestsChart');
    if (!memCanvas && !reqCanvas) return;

    window.__milkywayCharts = window.__milkywayCharts || [];
    // destroy old
    window.__milkywayCharts.forEach(function (c) { try { c.destroy(); } catch (e) {} });
    window.__milkywayCharts = [];

    fetch('/api/charts')
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var c = chartColors();
        if (memCanvas) {
          var chart = new Chart(memCanvas, {
            type: 'line',
            data: {
              labels: data.memory_labels || [],
              datasets: [{
                label: 'Memories',
                data: data.memory_counts || [],
                borderColor: c.accent,
                backgroundColor: c.accent + '33',
                fill: true,
                tension: 0.35,
                pointRadius: 3
              }]
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: {
                x: { ticks: { color: c.text }, grid: { color: c.grid } },
                y: { beginAtZero: true, ticks: { color: c.text, precision: 0 }, grid: { color: c.grid } }
              }
            }
          });
          window.__milkywayCharts.push(chart);
          // Zoom only when expanded in lightbox — not on small dashboard charts
          attachChartHoverStats(chart, 'memory');
        }
        if (reqCanvas) {
          var chart2 = new Chart(reqCanvas, {
            type: 'bar',
            data: {
              labels: data.request_labels || [],
              datasets: [{
                label: 'Activity',
                data: data.request_counts || [],
                backgroundColor: c.accent2,
                borderRadius: 6
              }]
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: {
                x: { ticks: { color: c.text }, grid: { display: false } },
                y: { beginAtZero: true, ticks: { color: c.text, precision: 0 }, grid: { color: c.grid } }
              }
            }
          });
          window.__milkywayCharts.push(chart2);
          // Zoom only when expanded in lightbox — not on small dashboard charts
          attachChartHoverStats(chart2, 'activity');
        }
      })
      .catch(function () {});
  }

  function initProfileModal() {
    function openProfileModal() {
      var modal = document.getElementById('profileModal');
      if (modal) modal.classList.add('open');
    }
    function closeProfileModal() {
      var modal = document.getElementById('profileModal');
      if (modal) modal.classList.remove('open');
    }
    var openBtn = document.getElementById('openProfileModal');
    var openBtnDash = document.getElementById('openProfileModalDash');
    var closeBtn = document.getElementById('closeProfileModal');
    var cancelBtn = document.getElementById('cancelProfileModal');
    var modal = document.getElementById('profileModal');
    if (openBtn) openBtn.onclick = openProfileModal;
    if (openBtnDash) openBtnDash.onclick = openProfileModal;
    if (closeBtn) closeBtn.onclick = closeProfileModal;
    if (cancelBtn) cancelBtn.onclick = closeProfileModal;
    if (modal) {
      modal.onclick = function (e) {
        if (e.target === modal) closeProfileModal();
      };
    }
    var photoInput = document.getElementById('photoInput');
    var preview = document.getElementById('photoPreview');
    if (photoInput && preview) {
      photoInput.onchange = function () {
        if (this.files && this.files[0]) preview.src = URL.createObjectURL(this.files[0]);
      };
    }
  }

  function initThemeButtons() {
    document.querySelectorAll('[data-theme-option]').forEach(function (btn) {
      btn.onclick = function () {
        applyTheme(btn.getAttribute('data-theme-option'));
      };
    });
  }


  /* ---------- Chart lightbox (click to enlarge + zoom) ---------- */
  var __lbChart = null;
  var __lbZoom = 1;
  var __lbConfig = null;

  function openChartLightbox(title, config) {
    var box = document.getElementById('chartLightbox');
    var titleEl = document.getElementById('chartLightboxTitle');
    var canvas = document.getElementById('chartLightboxCanvas');
    if (!box || !canvas || typeof Chart === 'undefined') return;
    if (titleEl) titleEl.textContent = title || 'Chart';
    __lbZoom = 1;
    __lbConfig = JSON.parse(JSON.stringify(config));
    if (__lbChart) { try { __lbChart.destroy(); } catch (e) {} __lbChart = null; }
    box.classList.add('open');
    box.setAttribute('aria-hidden', 'false');
    // slight delay so canvas has size
    setTimeout(function () {
      var ctx = canvas.getContext('2d');
      var conf = JSON.parse(JSON.stringify(__lbConfig));
      conf.options = conf.options || {};
      conf.options.responsive = true;
      conf.options.maintainAspectRatio = false;
      __lbChart = new Chart(ctx, conf);
      // Enable scale zoom only inside the expanded lightbox
      enableChartWheelZoom(__lbChart);
      applyLbZoom();
    }, 40);
  }

  function applyLbZoom() {
    var wrap = document.querySelector('.chart-lightbox-canvas-wrap');
    if (!wrap) return;
    wrap.style.transform = 'scale(' + __lbZoom + ')';
    wrap.style.transformOrigin = 'center top';
  }

  function closeChartLightbox() {
    var box = document.getElementById('chartLightbox');
    if (box) {
      box.classList.remove('open');
      box.setAttribute('aria-hidden', 'true');
    }
    if (__lbChart) { try { __lbChart.destroy(); } catch (e) {} __lbChart = null; }
    __lbConfig = null;
    __lbZoom = 1;
  }

  function initChartLightbox() {
    var closeBtn = document.getElementById('chartLightboxClose');
    var zin = document.getElementById('chartZoomIn');
    var zout = document.getElementById('chartZoomOut');
    var box = document.getElementById('chartLightbox');
    if (closeBtn) closeBtn.onclick = closeChartLightbox;
    if (box) {
      box.onclick = function (e) {
        if (e.target === box) closeChartLightbox();
      };
    }
    if (zin) zin.onclick = function () {
      if (__lbChart) {
        zoomChartByFactor(__lbChart, 1.25);
      } else {
        __lbZoom = Math.min(2.5, __lbZoom + 0.2);
        applyLbZoom();
      }
    };
    if (zout) zout.onclick = function () {
      if (__lbChart) {
        zoomChartByFactor(__lbChart, 0.8);
      } else {
        __lbZoom = Math.max(0.6, __lbZoom - 0.2);
        applyLbZoom();
      }
    };
  }

  function wireChartCards() {
    document.querySelectorAll('.chart-card').forEach(function (card) {
      if (card.__wired) return;
      card.__wired = true;
      card.addEventListener('click', function () {
        var canvas = card.querySelector('canvas');
        if (!canvas || !window.__milkywayCharts) return;
        var chart = window.__milkywayCharts.find(function (c) { return c && c.canvas === canvas; });
        if (!chart) return;
        var title = (card.querySelector('h3') || {}).textContent || 'Chart';
        var config = {
          type: chart.config.type,
          data: JSON.parse(JSON.stringify(chart.data)),
          options: JSON.parse(JSON.stringify(chart.options || {}))
        };
        openChartLightbox(title, config);
      });
    });
  }



  function initPlayground() {
    var input = document.getElementById('pgInput');
    if (!input) return;
    var send = document.getElementById('pgSend');
    var messages = document.getElementById('pgMessages');
    var stage = document.getElementById('pgStage');
    var apiModal = document.getElementById('apiKeyModal');
    var openApi = document.getElementById('openApiKeyModal');
    var saveApi = document.getElementById('saveApiKey');
    var cancelApi = document.getElementById('cancelApiKey');
    var keyInput = document.getElementById('apiKeyInput');
    var resVal = document.getElementById('resVal');
    var resMinus = document.getElementById('resMinus');
    var resPlus = document.getElementById('resPlus');

    if (keyInput) keyInput.value = localStorage.getItem('milkyway-api-key') || '';
    if (openApi && apiModal) openApi.onclick = function () { apiModal.classList.add('open'); };
    if (cancelApi && apiModal) cancelApi.onclick = function () { apiModal.classList.remove('open'); };
    if (apiModal) apiModal.onclick = function (e) { if (e.target === apiModal) apiModal.classList.remove('open'); };
    if (saveApi && keyInput) {
      saveApi.onclick = function () {
        localStorage.setItem('milkyway-api-key', keyInput.value.trim());
        localStorage.setItem('milkyway-api-provider', (document.getElementById('apiProvider') || {}).value || 'openai');
        if (apiModal) apiModal.classList.remove('open');
      };
    }
    document.querySelectorAll('.pg-chip').forEach(function (btn) {
      btn.onclick = function () {
        input.value = btn.getAttribute('data-prompt') || btn.textContent;
        input.focus();
      };
    });
    function appendMsg(role, text) {
      if (!messages) return;
      messages.hidden = false;
      var div = document.createElement('div');
      div.className = 'pg-msg ' + role;
      div.innerHTML = '<div class="role">' + role + '</div><div>' + String(text).replace(/</g,'&lt;') + '</div>';
      messages.appendChild(div);
      messages.scrollTop = messages.scrollHeight;
    }
    function doSend() {
      var q = (input.value || '').trim();
      if (!q) return;
      appendMsg('you', q);
      input.value = '';
      var key = localStorage.getItem('milkyway-api-key') || '';
      var model = (document.getElementById('pgModel') || {}).value || 'claude-sonnet';
      if (!key) {
        appendMsg('assistant', 'Add an API key to run live model calls. Meanwhile, search your local memories from the Search page or save context in Memory Space.');
        return;
      }
      var shared = [];
      document.querySelectorAll('.pg-ns-check:checked').forEach(function (c) { shared.push(c.value); });
      var shareMem = (document.getElementById('pgShareMemories') || {}).checked;
      appendMsg('assistant', 'Using ' + model + ' with ' + (shareMem ? 'shared memories' : 'no memory share') +
        (shared.length ? (' and namespaces: ' + shared.join(', ')) : '') +
        '. Context is available to connected AIs for this session.');
    }
    if (send) send.onclick = doSend;
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); doSend(); }
    });
    var n = 10;
    function setRes(v) { n = Math.max(1, Math.min(50, v)); if (resVal) resVal.textContent = String(n); }
    if (resMinus) resMinus.onclick = function () { setRes(n - 1); };
    if (resPlus) resPlus.onclick = function () { setRes(n + 1); };
    document.querySelectorAll('.pg-mode-switch button').forEach(function (b) {
      b.onclick = function () {
        document.querySelectorAll('.pg-mode-switch button').forEach(function (x) { x.classList.remove('active'); });
        b.classList.add('active');
        var mode = document.getElementById('pgMode');
        if (mode) mode.value = b.getAttribute('data-mode') || 'agentic';
      };
    });
  }

  function initMemoriesPage() {
    // --- current memories list + wizard (SPA-safe) ---
    var wiz = document.getElementById('memWizard');
    var form = document.getElementById('memWizardForm');
    var titleEl = document.getElementById('mwTitle');
    var idEl = document.getElementById('mwId');
    var contentEl = document.getElementById('mwContent');
    var nsEl = document.getElementById('mwNamespace');
    var projEl = document.getElementById('mwProject');
    var titleError = document.getElementById('mwTitleError');
    var wizTitle = document.getElementById('memWizardTitle');
    var wizSub = document.getElementById('memWizardSub');
    var search = document.getElementById('memSearchList');
    var table = document.getElementById('memTable');

    if (search && table && !search.__wired) {
      search.__wired = true;
      search.addEventListener('input', function () {
        var q = (search.value || '').trim().toLowerCase();
        table.querySelectorAll('tbody tr[data-search]').forEach(function (row) {
          var hay = row.getAttribute('data-search') || '';
          row.style.display = (!q || hay.indexOf(q) !== -1) ? '' : 'none';
        });
      });
    }

    function openAdd() {
      if (!form || !wiz) return;
      form.action = '/memories/add';
      if (wizTitle) wizTitle.textContent = 'Add Memory';
      if (wizSub) wizSub.textContent = 'Create a new shared memory entry';
      if (titleEl) titleEl.value = '';
      if (idEl) {
        idEl.value = 'milk_' + Math.random().toString(16).slice(2, 10);
        idEl.readOnly = true;
      }
      if (contentEl) contentEl.value = '';
      if (nsEl && nsEl.options.length) nsEl.selectedIndex = 0;
      if (projEl) projEl.value = 'General';
      if (titleError) titleError.hidden = true;
      wiz.hidden = false;
      wiz.setAttribute('aria-hidden', 'false');
      setTimeout(function () { if (titleEl) titleEl.focus(); }, 40);
    }
    function openEdit(btn) {
      if (!form || !wiz || !btn) return;
      var id = btn.getAttribute('data-id');
      form.action = '/memories/edit/' + id;
      if (wizTitle) wizTitle.textContent = 'Edit Memory';
      if (wizSub) wizSub.textContent = 'Update this memory entry';
      if (titleEl) titleEl.value = btn.getAttribute('data-title') || '';
      if (idEl) {
        idEl.value = btn.getAttribute('data-mid') || '';
        idEl.readOnly = true;
      }
      if (contentEl) contentEl.value = btn.getAttribute('data-content') || '';
      var ns = btn.getAttribute('data-namespace') || '';
      if (nsEl) {
        for (var i = 0; i < nsEl.options.length; i++) {
          if (nsEl.options[i].value === ns) { nsEl.selectedIndex = i; break; }
        }
      }
      if (projEl) projEl.value = btn.getAttribute('data-project') || 'General';
      if (titleError) titleError.hidden = true;
      wiz.hidden = false;
      wiz.setAttribute('aria-hidden', 'false');
      setTimeout(function () { if (titleEl) titleEl.focus(); }, 40);
    }
    function closeWiz() {
      if (wiz) {
        wiz.hidden = true;
        wiz.setAttribute('aria-hidden', 'true');
      }
    }

    var openBtn = document.getElementById('openMemWizard');
    var openEmpty = document.getElementById('openMemWizardEmpty');
    if (openBtn) openBtn.onclick = openAdd;
    if (openEmpty) openEmpty.onclick = openAdd;
    var cancel = document.getElementById('mwCancel');
    if (cancel) cancel.onclick = closeWiz;
    if (wiz && !wiz.__wired) {
      wiz.__wired = true;
      wiz.addEventListener('click', function (e) { if (e.target === wiz) closeWiz(); });
    }
    document.querySelectorAll('.mem-edit-btn').forEach(function (btn) {
      btn.onclick = function () { openEdit(btn); };
    });

    var fetchBtn = document.getElementById('mwFetchBtn');
    var fetchUrl = document.getElementById('mwFetchUrl');
    var fetchStatus = document.getElementById('mwFetchStatus');
    if (fetchBtn && !fetchBtn.__wired) {
      fetchBtn.__wired = true;
      fetchBtn.addEventListener('click', function () {
        var url = (fetchUrl && fetchUrl.value || '').trim();
        if (!url) {
          if (fetchStatus) { fetchStatus.hidden = false; fetchStatus.textContent = 'Enter a URL'; }
          return;
        }
        if (fetchStatus) { fetchStatus.hidden = false; fetchStatus.textContent = 'Fetching…'; }
        fetch('/api/fetch-url', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: url })
        }).then(function (r) { return r.json(); }).then(function (data) {
          if (data.error) {
            if (fetchStatus) fetchStatus.textContent = data.error;
            return;
          }
          if (data.title && titleEl && !titleEl.value) titleEl.value = data.title;
          if (data.content && contentEl) {
            contentEl.value = (contentEl.value ? contentEl.value + '\n\n' : '') + data.content;
          }
          if (fetchStatus) fetchStatus.textContent = 'Imported';
        }).catch(function () {
          if (fetchStatus) fetchStatus.textContent = 'Could not fetch URL';
        });
      });
    }

    if (form && !form.__wired) {
      form.__wired = true;
      form.addEventListener('submit', function (e) {
        if (titleEl && !(titleEl.value || '').trim()) {
          e.preventDefault();
          if (titleError) titleError.hidden = false;
          titleEl.focus();
        }
      });
    }

    // legacy panel support
    var makeBtn = document.getElementById('openMakeMemory');
    var emptyMake = document.getElementById('emptyMakeMemory');
    var cancelBtn = document.getElementById('cancelMakeMemory');
    var panel = document.getElementById('makeMemoryPanel');
    if (makeBtn && panel) {
      makeBtn.onclick = function () {
        panel.hidden = false;
        var input = panel.querySelector('input[name="title"]');
        if (input) setTimeout(function () { input.focus(); }, 50);
      };
    }
    if (emptyMake && panel) emptyMake.onclick = makeBtn && makeBtn.onclick;
    if (cancelBtn && panel) cancelBtn.onclick = function () { panel.hidden = true; };

    // Hub ask box
    var qsAsk = document.getElementById('qsAsk');
    var qsInput = document.getElementById('qsInput');
    var qsOut = document.getElementById('qsOut');
    if (qsAsk && qsInput && qsOut) {
      qsAsk.onclick = function () {
        var q = (qsInput.value || '').trim();
        qsOut.textContent = q ? ('Queued: ' + q) : 'Enter a question first';
      };
    }
  }


  function initNamespacesUI() {
    var modal = document.getElementById('nsModal');
    if (!modal) return;
    function openM() {
      modal.classList.add('open');
      modal.setAttribute('aria-hidden', 'false');
      var first = modal.querySelector('input[name="name"]');
      if (first) setTimeout(function () { first.focus(); }, 50);
    }
    function closeM() {
      modal.classList.remove('open');
      modal.setAttribute('aria-hidden', 'true');
    }
    document.querySelectorAll('[data-open-ns-modal]').forEach(function (btn) {
      btn.onclick = function (e) {
        e.preventDefault();
        e.stopPropagation();
        openM();
      };
    });
    var closeBtn = document.getElementById('closeNsModal');
    var cancelBtn = document.getElementById('cancelNsModal');
    if (closeBtn) closeBtn.onclick = function (e) { e.preventDefault(); closeM(); };
    if (cancelBtn) cancelBtn.onclick = function (e) { e.preventDefault(); closeM(); };
    modal.onclick = function (e) { if (e.target === modal) closeM(); };
    document.addEventListener('keydown', function nsEsc(e) {
      if (e.key === 'Escape' && modal.classList.contains('open')) closeM();
    });
    var toggle = document.getElementById('createMemToggle');
    var fields = document.getElementById('newMemFields');
    if (toggle && fields) {
      toggle.onchange = function () { fields.hidden = !toggle.checked; };
    }
    var search = document.getElementById('nsSearch');
    if (search) {
      search.oninput = function () {
        var q = (search.value || '').toLowerCase().trim();
        document.querySelectorAll('#nsTable tbody tr[data-name]').forEach(function (tr) {
          var name = tr.getAttribute('data-name') || '';
          tr.style.display = (!q || name.indexOf(q) !== -1) ? '' : 'none';
        });
      };
    }
  }

  function initPageScripts() {
    initProfileModal();
    initNamespacesUI();
    initThemeButtons();
    initCharts();
    initChartLightbox();
    initMemoriesPage();
    initPlayground();
    // wire after charts may async-load
    setTimeout(wireChartCards, 400);
    setTimeout(wireChartCards, 1200);
  }

  /* ---------- Shortcuts ---------- */
  document.addEventListener('keydown', function (e) {
    var meta = e.metaKey || e.ctrlKey;
    // Cmd/Ctrl + K → command palette
    if (meta && (e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      if (cmdkState.open) closeCmdk();
      else openCmdk();
      return;
    }
    // Cmd/Ctrl + B → sidebar
    if (meta && (e.key === 'b' || e.key === 'B')) {
      e.preventDefault();
      var t = document.getElementById('sidebarToggle');
      if (t) t.click();
      return;
    }
    // Escape
    if (e.key === 'Escape') {
      closeCmdk();
      closeChartLightbox();
      var modal = document.getElementById('profileModal');
      if (modal) modal.classList.remove('open');
    }
  });

  // boot
  initTheme();
  document.addEventListener('DOMContentLoaded', function () {
    initSidebar();
    initCmdk();
    initSpaLinks();
    initPageScripts();
    // update kbd hint for non-mac
    document.querySelectorAll('.kbd-mod').forEach(function (el) {
      el.textContent = isMac() ? '⌘' : 'Ctrl';
    });
    // hide + on mac between mod and K when using symbol
    document.querySelectorAll('.kbd-plus').forEach(function (el) {
      el.style.display = isMac() ? 'none' : 'inline';
    });
  });

  // expose
  window.Milkyway = { navigate: navigate, openCmdk: openCmdk, applyTheme: applyTheme };
})();
