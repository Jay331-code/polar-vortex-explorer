// v1.13.0 — Focus mode: expand button on summary cards and charts opens a full-screen focus view.
(function () {
  "use strict";
  if (window.__pvFocusMode) return;
  window.__pvFocusMode = true;

  var ICON = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="M21 3l-7 7"/><path d="M3 21l7-7"/></svg>';

  function $(id) { return document.getElementById(id); }
  function q(sel, root) { return (root || document).querySelector(sel); }
  function text(el) { return el ? (el.textContent || "").replace(/\s+/g, " ").trim() : ""; }

  // ---------- overlay ----------
  var overlay = null, dialog = null, titleEl = null, closeBtn = null, body = null;
  var state = null; // { kind, opener, scrollY, moved: [{node, placeholder}], group, htmlStyle, bodyStyle }

  function buildOverlay() {
    if (overlay) return;
    overlay = document.createElement("div");
    overlay.className = "pv-focus-overlay";
    overlay.id = "pvFocusOverlay";
    overlay.hidden = true;
    overlay.innerHTML =
      '<div class="pv-focus-dialog" role="dialog" aria-modal="true" aria-labelledby="pvFocusTitle">' +
      '<div class="pv-focus-head"><h2 class="pv-focus-title" id="pvFocusTitle"></h2>' +
      '<button type="button" class="pv-focus-close" id="pvFocusClose" aria-label="Close focus view">\u00d7 Close</button></div>' +
      '<div class="pv-focus-body" id="pvFocusBody"></div></div>';
    document.body.appendChild(overlay);
    dialog = q(".pv-focus-dialog", overlay);
    titleEl = $("pvFocusTitle");
    closeBtn = $("pvFocusClose");
    body = $("pvFocusBody");
    closeBtn.addEventListener("click", function () { closeFocus(); });
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) closeFocus();
    });
    document.addEventListener("keydown", function (e) {
      if (!state) return;
      if (e.key === "Escape" || e.key === "Esc") {
        e.preventDefault();
        e.stopPropagation();
        closeFocus();
      } else if (e.key === "Tab") {
        trapTab(e);
      }
    }, true);
  }

  function trapTab(e) {
    var f = dialog.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
    var list = Array.prototype.filter.call(f, function (el) { return el.offsetParent !== null || el === closeBtn; });
    if (!list.length) return;
    var first = list[0], last = list[list.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    else if (!dialog.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
  }

  function lockScroll() {
    var y = window.scrollY || window.pageYOffset || 0;
    document.documentElement.classList.add("pv-focus-lock");
    document.body.classList.add("pv-focus-lock");
    document.body.style.top = -y + "px";
    return y;
  }
  function unlockScroll(y) {
    document.body.classList.remove("pv-focus-lock");
    document.documentElement.classList.remove("pv-focus-lock");
    document.body.style.top = "";
    window.scrollTo(0, y);
  }

  function redrawSoon() {
    var run = function () {
      try {
        if (window.Chart && Chart.instances) {
          Object.keys(Chart.instances).forEach(function (k) {
            var c = Chart.instances[k];
            try { if (c && typeof c.resize === "function") c.resize(); } catch (_) {}
          });
        }
      } catch (_) {}
      try { if (window.PVGlobeUI && typeof PVGlobeUI.layout === "function") PVGlobeUI.layout(); } catch (_) {}
      // The vertical-view curtain sets a fixed pixel width; clear it first so a narrower
      // container (after closing focus) is measured correctly instead of staying wide.
      try { var vv = $("vvCanvas"); if (vv) vv.style.width = "100%"; } catch (_) {}
      try { window.dispatchEvent(new Event("resize")); } catch (_) {}
    };
    requestAnimationFrame(function () { run(); requestAnimationFrame(run); setTimeout(run, 120); });
  }

  function openShell(title, kind, opener) {
    buildOverlay();
    if (state) closeFocus();
    var y = lockScroll();
    var kb = false;
    try { kb = !!(opener && opener.matches && opener.matches(":focus-visible")); } catch (_) {}
    state = { kind: kind, opener: opener || null, keyboard: kb, scrollY: y, moved: [], group: null };
    titleEl.textContent = title || "Focus view";
    body.innerHTML = "";
    body.className = "pv-focus-body " + (kind === "card" ? "is-card" : "is-visual");
    overlay.hidden = false;
  }

  function openCard(card, title, opener) {
    openShell(title, "card", opener);
    var clone = card.cloneNode(true);
    Array.prototype.forEach.call(clone.querySelectorAll(".pv-focus-btn"), function (b) { b.parentNode.removeChild(b); });
    Array.prototype.forEach.call(clone.querySelectorAll("[id]"), function (el) { el.removeAttribute("id"); });
    clone.removeAttribute("id");
    clone.removeAttribute("tabindex");
    clone.classList.add("pv-focus-card");
    clone.classList.remove("is-outlined");
    body.appendChild(clone);
    closeBtn.focus({ preventScroll: true });
  }

  // Move one node or a list of sibling nodes into the modal body.
  function openVisual(nodes, title, opener, fill) {
    nodes = nodes.filter(function (n) { return !!n; });
    if (!nodes.length) return;
    openShell(title, "visual", opener);
    var host = body;
    if (nodes.length > 1) {
      state.group = document.createElement("div");
      state.group.className = "pv-focus-group";
      body.appendChild(state.group);
      host = state.group;
    }
    nodes.forEach(function (node) {
      var ph = document.createComment("pv-focus-placeholder");
      node.parentNode.insertBefore(ph, node);
      state.moved.push({ node: node, placeholder: ph, style: node.getAttribute("style") });
      if (fill !== false) node.classList.add("pv-focus-fill");
      host.appendChild(node);
    });
    redrawSoon();
    closeBtn.focus({ preventScroll: true });
  }

  function closeFocus() {
    if (!state) return;
    var s = state;
    state = null;
    s.moved.forEach(function (m) {
      m.node.classList.remove("pv-focus-fill");
      if (m.style == null) m.node.removeAttribute("style"); else m.node.setAttribute("style", m.style);
      if (m.placeholder.parentNode) {
        m.placeholder.parentNode.insertBefore(m.node, m.placeholder);
        m.placeholder.parentNode.removeChild(m.placeholder);
      }
    });
    overlay.hidden = true;
    body.innerHTML = "";
    unlockScroll(s.scrollY);
    redrawSoon();
    // Return keyboard focus to the expand button only when the user was navigating by keyboard.
    // Doing it after a mouse/touch close would show the hero stat outline note and shift the page.
    if (s.opener && s.keyboard && document.contains(s.opener)) {
      try { s.opener.focus({ preventScroll: true }); } catch (_) {}
      window.scrollTo(0, s.scrollY);
    }
  }

  window.PVFocus = {
    close: closeFocus,
    isOpen: function () { return !!state; },
    refresh: function () { wireAll(); }
  };

  // ---------- buttons ----------
  function makeBtn(label, key) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pv-focus-btn";
    b.setAttribute("aria-label", "Expand " + label);
    b.setAttribute("title", "Expand to full screen");
    b.setAttribute("data-focus-key", key);
    b.innerHTML = ICON;
    // Don't move keyboard focus on mouse/touch press: focusing a hero-card button shows the
    // globe stat outline note, which shifts the layout between pointerdown and pointerup and
    // makes the click land outside the button. Keyboard focus (Tab) still works.
    b.addEventListener("mousedown", function (e) { e.preventDefault(); });
    // Keep card-level hover/tap handlers (globe stat outlines) from reacting to the button.
    ["pointerup", "pointerdown", "mouseover", "touchstart"].forEach(function (t) {
      b.addEventListener(t, function (e) { e.stopPropagation(); });
    });
    b.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      var spec = b.__pvFocus;
      if (spec) spec.open(b);
    });
    return b;
  }

  function ensureBtn(host, key, label, spec, place) {
    if (!host) return null;
    var b = q(':scope > .pv-focus-btn[data-focus-key="' + key + '"]', host);
    if (!b) {
      b = makeBtn(label, key);
      if (place) place(host, b); else host.appendChild(b);
    }
    b.__pvFocus = spec;
    b.setAttribute("aria-label", "Expand " + label);
    return b;
  }

  function cardLabel(card) {
    var l = q(".label, .lbl", card);
    return text(l) || "card";
  }

  function wireCards() {
    Array.prototype.forEach.call(document.querySelectorAll("#kpis .kpi, .fa-kpis .kpi"), function (card) {
      ensureBtn(card, "card", cardLabel(card), {
        open: function (b) { openCard(card, cardLabel(card), b); }
      });
    });
    Array.prototype.forEach.call(document.querySelectorAll("#gasTotal .gas-chip"), function (chip) {
      ensureBtn(chip, "card", cardLabel(chip), {
        open: function (b) { openCard(chip, cardLabel(chip), b); }
      });
    });
  }

  function boxOf(id) { var c = $(id); return c ? c.closest(".chart-box") || c.parentElement : null; }

  function headingBefore(el) {
    var p = el && el.previousElementSibling;
    while (p && !(p.matches && p.matches("h3, h2"))) p = p.previousElementSibling;
    return p;
  }

  // Put an inline expand button at the right end of a heading (h3), wrapping nothing else.
  function placeInHeading(heading, key, label, spec) {
    if (!heading) return null;
    var row = heading.parentElement && heading.parentElement.classList.contains("pv-focus-headrow") ? heading.parentElement : null;
    if (!row) {
      row = document.createElement("div");
      row.className = "pv-focus-headrow";
      heading.parentNode.insertBefore(row, heading);
      row.appendChild(heading);
    }
    return ensureBtn(row, key, label, spec, function (h, b) { b.classList.add("pv-focus-btn--inline"); h.appendChild(b); });
  }

  function wireCharts() {
    // 1. Vortex globe: move the whole section so model/run/altitude/time controls stay usable.
    var vm = $("vortexMaps");
    if (vm) ensureBtn(vm, "globe", "Vortex globe", {
      open: function (b) { openVisual([vm], "Vortex globe", b, false); }
    }, function (h, b) { h.insertBefore(b, h.firstChild); });

    // 2. Wind live
    var live = $("windLiveBox");
    var head = q("#windCard .wind-card-head");
    if (live && head) ensureBtn(head, "windLive", "Wind at 60°N, 10 hPa — Live", {
      open: function (b) { openVisual([live], "Wind at 60°N, 10 hPa — Live", b); }
    }, function (h, b) { b.classList.add("pv-focus-btn--inline"); h.appendChild(b); });

    // 3. Wind historical (chart + readout + playback controls)
    var hp = $("windHistPanel");
    if (hp) {
      var anchor = $("windHistDesc") || hp.firstElementChild;
      ensureBtn(hp, "windHist", "Wind at 60°N, 10 hPa — Historical", {
        open: function (b) { openVisual([hp], "Wind at 60°N, 10 hPa — Historical", b); }
      }, function (h, b) {
        b.classList.add("pv-focus-btn--inline");
        b.style.alignSelf = "flex-end";
        b.style.margin = "0 0 6px auto";
        b.style.display = "grid";
        h.insertBefore(b, anchor && anchor.parentNode === h ? anchor : h.firstChild);
        h.style.display = ""; 
      });
      // keep the panel's own show/hide behaviour: button lives inside the panel
    }

    // 4. Historical vortex globe
    var h3 = $("hist3dCard");
    if (h3) ensureBtn(h3, "hist3d", "Historical vortex globe", {
      open: function (b) { openVisual([h3], "Historical vortex globe", b, false); }
    }, function (h, b) { h.insertBefore(b, h.firstChild); });

    // 5-11. Chart boxes with an h3 heading above them
    [
      ["gefsPlumeChart", "GEFS 31-member plume"],
      ["fluxChart", "100 hPa wave heat flux"],
      ["sswTrendChart", "GEFS major-SSW chance by model run"],
      ["gasHddChart", "8-city total HDD by day"],
      ["gasCityChart", "15-day HDD by city"],
      ["faErrorChart", "Error by lead time"],
      ["faVsChart", "Forecast vs. actual"]
    ].forEach(function (d) {
      var box = boxOf(d[0]);
      if (!box) return;
      var nodes = [box];
      var headEl = headingBefore(box);
      if (d[0] === "faVsChart") {
        var tg = $("faRunToggles");
        if (tg && tg.parentNode === box.parentNode) { nodes = [tg, box]; }
      }
      if (d[0] === "sswTrendChart") {
        var tb = $("sswTrend");
        if (tb) { nodes = [tb]; headEl = q("h3", tb); }
      }
      var spec = { open: function (b) { openVisual(nodes, d[1], b, nodes.length === 1 && nodes[0] === box); } };
      if (d[0] === "sswTrendChart" && headEl) {
        // heading is inside the moved block; put the button in the heading row, which moves with it (hidden while focused)
        placeInHeading(headEl, d[0], d[1], spec);
      } else {
        placeInHeading(headEl, d[0], d[1], spec);
      }
    });

    // 12. Vertical view: controls + curtain + colorbar
    var vv = $("verticalView");
    if (vv) ensureBtn(vv, "vertical", "Vertical view", {
      open: function (b) {
        var nodes = [q(".vv-bar", vv), $("vvTakeaway"), q(".vv-row", vv), $("vvZeroNote")];
        openVisual(nodes, "Vertical view · 10 days", b, false);
      }
    }, function (h, b) { h.insertBefore(b, h.firstChild); });
  }

  function syncWindButtons() {
    var card = $("windCard");
    var hist = card && card.classList.contains("is-hist");
    var lb = q('.pv-focus-btn[data-focus-key="windLive"]');
    if (lb) lb.hidden = !!hist;
  }

  function wireAll() {
    wireCards();
    wireCharts();
    syncWindButtons();
  }

  function start() {
    wireAll();
    var pending = false;
    var mo = new MutationObserver(function () {
      if (pending) return;
      pending = true;
      requestAnimationFrame(function () {
        pending = false;
        wireCards();
        syncWindButtons();
      });
    });
    ["kpis", "gasTotal", "windCard"].forEach(function (id) {
      var el = $(id);
      if (!el) return;
      if (id === "windCard") mo.observe(el, { attributes: true, attributeFilter: ["class"] });
      else mo.observe(el, { childList: true, subtree: true });
    });
    // late renders (data refresh) — cheap periodic guard
    var n = 0;
    var t = setInterval(function () { wireCards(); syncWindButtons(); if (++n > 20) clearInterval(t); }, 500);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
