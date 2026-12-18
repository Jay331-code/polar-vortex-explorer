// Polar Vortex Explorer v1.8.7: paper-method vortex shape (10 hPa) with day counts, zoom toward the pointer, no page
// scroll over the globe, +/- zoom buttons, globe paused off-screen, next-frame preload.
// v1.8.6: isotherms, vortex edge, animated wind flow (v1.8.5), plus the vortex edge wind and
// shape readout under the color scale, color bar hover, wind arrows hidden while the flow runs, and Save image.
// Hooks: the globe module calls PV185.slotChanged(i) when a panel's data changes, PV185.tick(now, dt) once per
// animation frame and PV185.afterRender(i, globe) after each panel draws. Every hook is wrapped in try/catch so a
// failure here can never stop the page; problems are logged to the console and reported in PV185.errors.
(function () {
  "use strict";
  var R_EARTH = 6371e3, D2R = Math.PI / 180;
  // ---- settings (all real units; see the v1.8.5 notes) ----
  var EDGE_MIN_SPEED = 20;     // m/s: mean wind along the edge contour needed to draw it
  var EDGE_MIN_U = 10;         // m/s: mean west-to-east wind along it (a westerly, cyclonic vortex)
  var EDGE_MIN_LEN = 2 * Math.PI * Math.cos(75 * D2R);   // contour length (unit sphere) at least the 75° latitude circle
  var EDGE_LEVELS = 80;        // candidate height contours tested per hemisphere
  var FLOW_HOURS_PER_SEC = 4;  // 1 second of animation = 4 hours of real wind
  var FLOW_K = 16;             // trail points per particle
  var FLOW_STEP_MS = 33;       // trail point spacing
  var LABEL_MERIDIANS = 12, LABEL_MIN_SEP = 9;
  // Shape readout reference values (Seviour, Mitchell and Gray 2013, 10 hPa height moments): displaced when the
  // center is south of 66°N, split-like when the aspect ratio is above 2.4. A second piece counts when it is at least
  // a quarter the size of the largest (v1.8.6 proposal).
  var SHAPE_DISPLACED_LAT = 66, SHAPE_STRETCH = 2.4, SHAPE_PIECE_FRAC = 0.25, SHAPE_MIN_LAT = 20;
  var VERSION = "1.8.7";   // isotherm label anchors: every 30° of longitude, at least 9° apart

  var errors = [];
  function warn(where, e) { var m = where + ": " + (e && e.message ? e.message : String(e)); if (errors.length < 20) errors.push(m); try { console.warn("PV185 " + m); } catch (e2) {} }
  function lsGet(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : v !== "off"; } catch (e) { return d; } }
  function lsSet(k, on) { try { localStorage.setItem(k, on ? "on" : "off"); } catch (e) {} }
  var RM = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var state = { iso: lsGet("pv185-iso", true), edge: lsGet("pv185-edge", true), flow: lsGet("pv185-flow", true) };
  function usUnits() { return !!(window.PVU && PVU.mph); }

  // ---------- grids ----------
  // Index y runs from 90°N (y = 0) to 90°S, x from 0°E eastward; res in degrees.
  function grid(arr, res) { return { a: arr, res: res, nx: Math.round(360 / res), ny: Math.round(180 / res) + 1 }; }
  function bilin(g, lat, lon) {
    lon = ((lon % 360) + 360) % 360;
    var fy = (90 - lat) / g.res, fx = lon / g.res;
    var y0 = Math.max(0, Math.min(g.ny - 1, Math.floor(fy))), y1 = Math.min(g.ny - 1, y0 + 1);
    var x0 = ((Math.floor(fx) % g.nx) + g.nx) % g.nx, x1 = (x0 + 1) % g.nx;
    var ty = Math.max(0, Math.min(1, fy - y0)), tx = fx - Math.floor(fx), a = g.a, nx = g.nx;
    return a[y0 * nx + x0] * (1 - tx) * (1 - ty) + a[y0 * nx + x1] * tx * (1 - ty) + a[y1 * nx + x0] * (1 - tx) * ty + a[y1 * nx + x1] * tx * ty;
  }
  // one 1-2-1 pass in each direction (longitude wraps); used only to draw cleaner contour lines
  function smooth121(g) {
    var nx = g.nx, ny = g.ny, a = g.a, t = new Float32Array(a.length), o = new Float32Array(a.length), x, y;
    for (y = 0; y < ny; y++) for (x = 0; x < nx; x++) t[y * nx + x] = (a[y * nx + (x + nx - 1) % nx] + 2 * a[y * nx + x] + a[y * nx + (x + 1) % nx]) / 4;
    for (y = 0; y < ny; y++) { var ym = Math.max(0, y - 1), yp = Math.min(ny - 1, y + 1); for (x = 0; x < nx; x++) o[y * nx + x] = (t[ym * nx + x] + 2 * t[y * nx + x] + t[yp * nx + x]) / 4; }
    return { a: o, res: g.res, nx: nx, ny: ny };
  }
  // marching squares over rows y0..y1-1; returns [[lat, lon], [lat, lon]] segments
  var CASES = { 1: [2, 3], 2: [1, 2], 3: [1, 3], 4: [0, 1], 5: [0, 1, 2, 3], 6: [0, 2], 7: [0, 3], 8: [0, 3], 9: [0, 2], 10: [0, 3, 1, 2], 11: [0, 1], 12: [1, 3], 13: [1, 2], 14: [2, 3] };
  function contour(g, level, y0, y1) {
    var nx = g.nx, a = g.a, res = g.res, segs = [];
    y0 = y0 == null ? 0 : y0; y1 = y1 == null ? g.ny - 1 : y1;
    function pt(ya, xa, yb, xb) {
      var va = a[ya * nx + (xa % nx)], vb = a[yb * nx + (xb % nx)];
      var t = Math.max(0, Math.min(1, (level - va) / ((vb - va) || 1e-12)));
      return [90 - (ya + t * (yb - ya)) * res, (xa + t * (xb - xa)) * res];
    }
    for (var y = y0; y < y1; y++) {
      for (var x = 0; x < nx; x++) {
        var tl = a[y * nx + x], tr = a[y * nx + (x + 1) % nx], br = a[(y + 1) * nx + (x + 1) % nx], bl = a[(y + 1) * nx + x];
        if (!(tl === tl && tr === tr && br === br && bl === bl)) continue;
        var idx = (tl >= level ? 8 : 0) | (tr >= level ? 4 : 0) | (br >= level ? 2 : 0) | (bl >= level ? 1 : 0);
        var e = CASES[idx]; if (!e) continue;
        for (var k = 0; k < e.length; k += 2) {
          var p = [];
          for (var m = 0; m < 2; m++) {
            var ed = e[k + m];
            p.push(ed === 0 ? pt(y, x, y, x + 1) : ed === 1 ? pt(y, x + 1, y + 1, x + 1) : ed === 2 ? pt(y + 1, x, y + 1, x + 1) : pt(y, x, y + 1, x));
          }
          segs.push(p);
        }
      }
    }
    return segs;
  }
  function xyz(lat, lon) { var p = lat * D2R, l = lon * D2R; return [Math.cos(p) * Math.sin(l), Math.sin(p), Math.cos(p) * Math.cos(l)]; }
  function arc(s) { var a = xyz(s[0][0], s[0][1]), b = xyz(s[1][0], s[1][1]); var d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; return Math.acos(Math.max(-1, Math.min(1, d))); }

  // ---------- V2: isotherms ----------
  // Celsius field. Metric: every 5 °C, labels every 10 °C. US: every 10 °F, labels every 20 °F.
  function isotherms(tmpArr, res, us) {
    var g = smooth121(grid(tmpArr, res)), lo = Infinity, hi = -Infinity, i;
    for (i = 0; i < g.a.length; i++) { var v = g.a[i]; if (v === v) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    var step = us ? 10 : 5, major = us ? 20 : 10, minor = [], majorSegs = [], levels = [];
    var toC = us ? function (f) { return (f - 32) / 1.8; } : function (c) { return c; };
    var dLo = us ? lo * 1.8 + 32 : lo, dHi = us ? hi * 1.8 + 32 : hi;
    for (var d = Math.ceil(dLo / step) * step; d <= dHi; d += step) {
      var segs = contour(g, toC(d));
      var isMajor = Math.abs(d % major) < 1e-6;
      levels.push({ d: d, c: toC(d), major: isMajor, n: segs.length });
      Array.prototype.push.apply(isMajor ? majorSegs : minor, segs);
    }
    // label anchors: where a labeled line crosses fixed meridians, kept at least LABEL_MIN_SEP degrees apart
    var anchors = [];
    for (var m = 0; m < LABEL_MERIDIANS; m++) {
      var lon = 15 + m * (360 / LABEL_MERIDIANS);
      for (var lat = 80; lat > -80; lat -= res) {
        var v0 = bilin(g, lat, lon), v1 = bilin(g, lat - res, lon);
        levels.forEach(function (L) {
          if (!L.major || !((v0 - L.c) * (v1 - L.c) < 0)) return;
          var t = (L.c - v0) / (v1 - v0), la = lat - t * res, p = xyz(la, lon);
          for (var q = 0; q < anchors.length; q++) { var a = anchors[q].p; if (Math.acos(Math.max(-1, Math.min(1, a[0] * p[0] + a[1] * p[1] + a[2] * p[2]))) < LABEL_MIN_SEP * D2R) return; }
          anchors.push({ lat: la, lon: lon, p: p, text: (L.d < 0 ? "\u2212" : "") + Math.abs(Math.round(L.d)) + "\u00B0" });
        });
      }
    }
    return { minor: minor, major: majorSegs, anchors: anchors.slice(0, 90), levels: levels, step: step, unit: us ? "\u00B0F" : "\u00B0C" };
  }

  // ---------- V3: vortex edge ----------
  // The edge is the geopotential-height contour with the strongest average wind along it (a standard
  // vortex-edge method; the jet core marks the edge). Tested per hemisphere poleward of 20°.
  function vortexEdge(slice) {
    var hg = grid(slice.hgt, slice.hgt.res || 2), wg = grid(slice.wspd, slice.wspd.res || 2), ug = grid(slice.u, 4);
    var out = {};
    [["nh", 0, Math.round(70 / hg.res)], ["sh", Math.round(110 / hg.res), hg.ny - 1]].forEach(function (H) {
      var y0 = H[1], y1 = H[2], lo = Infinity, hi = -Infinity;
      for (var y = y0; y <= y1; y++) for (var x = 0; x < hg.nx; x++) { var v = hg.a[y * hg.nx + x]; if (v < lo) lo = v; if (v > hi) hi = v; }
      var best = null;
      for (var k = 1; k < EDGE_LEVELS; k++) {
        var z = lo + (hi - lo) * k / EDGE_LEVELS, segs = contour(hg, z, y0, y1), L = 0, S = 0, U = 0;
        for (var i = 0; i < segs.length; i++) {
          var s = segs[i], len = arc(s), mla = (s[0][0] + s[1][0]) / 2, mlo = (s[0][1] + s[1][1]) / 2;
          L += len; S += len * bilin(wg, mla, mlo); U += len * bilin(ug, mla, mlo);
        }
        if (L < EDGE_MIN_LEN) continue;
        var ms = S / L;
        if (!best || ms > best.meanSpeed) best = { z: z, meanSpeed: ms, meanU: U / L, length: L, segs: segs };
      }
      if (best) best.drawn = best.meanSpeed >= EDGE_MIN_SPEED && best.meanU >= EDGE_MIN_U;
      out[H[0]] = best;
    });
    return out;
  }

  // ---------- v1.8.6: vortex shape (Northern Hemisphere) ----------
  // Region: 2° grid points north of 20°N whose height is below the edge height (the low-height core inside the edge).
  // Pieces: connected groups (longitude wraps; the pole row is one point). Moments use a pole-centered equal-area plane.
  function vortexShape(hgt, res, z) {
    var g = grid(hgt, res), nx = g.nx, yMax = Math.round((90 - SHAPE_MIN_LAT) / res), lab = new Int32Array((yMax + 1) * nx).fill(-1), comps = [];
    function inside(y, x) { return g.a[y * nx + x] < z; }
    for (var y = 0; y <= yMax; y++) for (var x = 0; x < nx; x++) {
      if (lab[y * nx + x] >= 0 || !inside(y, x)) continue;
      var id = comps.length, st = [y * nx + x], c = { area: 0, cells: [] }; lab[y * nx + x] = id;
      while (st.length) {
        var k = st.pop(), cy = (k / nx) | 0, cx = k % nx, lat = 90 - cy * res;
        var w = Math.max(Math.cos(lat * D2R), Math.cos((90 - res / 4) * D2R));
        c.area += w; c.cells.push([lat, cx * res, w]);
        var nb = cy === 0 ? [[1, cx]].concat(Array.from({ length: nx }, function (_, q) { return [0, q]; })) : [[cy - 1, cx], [cy + 1, cx], [cy, (cx + 1) % nx], [cy, (cx + nx - 1) % nx]];
        if (cy === 0) nb = nb.concat([[0, (cx + 1) % nx]]);
        for (var q = 0; q < nb.length; q++) { var ny2 = nb[q][0], nx2 = nb[q][1]; if (ny2 < 0 || ny2 > yMax) continue; var kk = ny2 * nx + nx2; if (lab[kk] < 0 && inside(ny2, nx2)) { lab[kk] = id; st.push(kk); } }
      }
      comps.push(c);
    }
    if (!comps.length) return null;
    comps.sort(function (a, b) { return b.area - a.area; });
    var keep = comps.filter(function (c) { return c.area >= SHAPE_PIECE_FRAC * comps[0].area; });
    var W = 0, mx = 0, my = 0, pts = [];
    keep.forEach(function (c) { c.cells.forEach(function (p) { var r = 2 * Math.sin((90 - p[0]) * D2R / 2), X = r * Math.sin(p[1] * D2R), Y = -r * Math.cos(p[1] * D2R); pts.push([X, Y, p[2]]); W += p[2]; mx += p[2] * X; my += p[2] * Y; }); });
    mx /= W; my /= W;
    var sxx = 0, syy = 0, sxy = 0;
    pts.forEach(function (p) { var dx = p[0] - mx, dy = p[1] - my; sxx += p[2] * dx * dx; syy += p[2] * dy * dy; sxy += p[2] * dx * dy; });
    sxx /= W; syy /= W; sxy /= W;
    var tr = sxx + syy, det = sxx * syy - sxy * sxy, disc = Math.sqrt(Math.max(0, tr * tr / 4 - det)), l1 = tr / 2 + disc, l2 = Math.max(1e-12, tr / 2 - disc);
    var rc = Math.sqrt(mx * mx + my * my), cLat = 90 - 2 * Math.asin(Math.min(1, rc / 2)) / D2R, cLon = Math.atan2(mx, -my) / D2R;
    var cellKm2 = Math.pow(res * D2R * R_EARTH / 1000, 2);
    return { lat: cLat, lon: ((cLon + 540) % 360) - 180, poleKm: (90 - cLat) * D2R * R_EARTH / 1000, aspect: Math.sqrt(l1 / l2), pieces: keep.length,
      areaKm2: W * cellKm2, displaced: cLat < SHAPE_DISPLACED_LAT, stretched: Math.sqrt(l1 / l2) > SHAPE_STRETCH };
  }

  // ---------- v1.8.7: vortex shape by the Seviour, Mitchell and Gray (2013) Z10 method ----------
  // Edge value: zonal-mean 10 hPa height at 60°N (the paper uses the winter-mean value; this page uses each day's own).
  // Region S: grid points north of 20°N with height below the edge value. Moments weight each point by
  // (edge - height) x area, on an equal-area polar plane (the paper refers to Matthewman et al. 2009 for the projection).
  // Displaced: centroid south of 66°N. Split: aspect ratio above 2.4. An event needs either for 7 days or more in a row.
  var PAPER_LAT = 66, PAPER_AR = 2.4, PAPER_DAYS = 7, PAPER_HOURS = [0, 24, 48, 72, 96, 120, 144, 168, 192, 216, 240];
  function paperShape(hgt, res) {
    var g = grid(hgt, res), nx = g.nx, y60 = Math.round(30 / res), yMax = Math.round((90 - SHAPE_MIN_LAT) / res), edge = 0, x, y;
    for (x = 0; x < nx; x++) edge += g.a[y60 * nx + x]; edge /= nx;
    var W = 0, mx = 0, my = 0, pts = [];
    for (y = 0; y <= yMax; y++) {
      var lat = 90 - y * res, area = y === 0 ? Math.PI / 4 : Math.cos(lat * D2R);   // pole row: one cap of radius res/2
      var r = 2 * Math.sin((90 - lat) * D2R / 2);
      for (x = 0; x < (y === 0 ? 1 : nx); x++) {
        var z = y === 0 ? g.a[0] : g.a[y * nx + x]; if (!(z < edge)) continue;
        var w = (edge - z) * area, lon = x * res, X0 = r * Math.sin(lon * D2R), Y0 = -r * Math.cos(lon * D2R);
        pts.push([X0, Y0, w]); W += w; mx += w * X0; my += w * Y0;
      }
    }
    if (!(W > 0)) return null;
    mx /= W; my /= W;
    var sxx = 0, syy = 0, sxy = 0;
    pts.forEach(function (p) { var dx = p[0] - mx, dy = p[1] - my; sxx += p[2] * dx * dx; syy += p[2] * dy * dy; sxy += p[2] * dx * dy; });
    var tr = sxx + syy, disc = Math.sqrt(Math.max(0, (sxx - syy) * (sxx - syy) / 4 + sxy * sxy)), l1 = tr / 2 + disc, l2 = Math.max(1e-15, tr / 2 - disc);
    var rc = Math.sqrt(mx * mx + my * my), cLat = 90 - 2 * Math.asin(Math.min(1, rc / 2)) / D2R, cLon = Math.atan2(mx, -my) / D2R;
    var pieces = 0; try { var vs = vortexShape(hgt, res, edge); pieces = vs ? vs.pieces : 0; } catch (e) {}
    return { edge_m: edge, lat: cLat, lon: ((cLon + 540) % 360) - 180, poleKm: (90 - cLat) * D2R * R_EARTH / 1000, aspect: Math.sqrt(l1 / l2),
      pieces: pieces, displaced: cLat < PAPER_LAT, split: Math.sqrt(l1 / l2) > PAPER_AR };
  }
  function longestRun(flags) { var b = 0, c = 0; flags.forEach(function (f) { c = f ? c + 1 : 0; if (c > b) b = c; }); return b; }
  function paperDays(model, cycle) {
    var x = X(), api = x && x.T.api; if (!api || !api.getSlice) return null;
    var days = [];
    PAPER_HOURS.forEach(function (h) { var sl = api.getSlice(model, cycle, h, 10); if (!sl || !sl.hgt) return; var r = paperShape(sl.hgt, sl.hgt.res || 2); if (r) days.push({ h: h, s: r }); });
    if (!days.length) return null;
    var d = days.map(function (q) { return q.s.displaced; }), p = days.map(function (q) { return q.s.split; });
    return { n: days.length, firstH: days[0].h, lastH: days[days.length - 1].h, displaced: d.filter(Boolean).length, split: p.filter(Boolean).length,
      runDisplaced: longestRun(d), runSplit: longestRun(p), days: days.map(function (q) { return { h: q.h, lat: +q.s.lat.toFixed(1), ar: +q.s.aspect.toFixed(2) }; }) };
  }

  // ---------- page wiring ----------
  function X() { return window.PVGX || null; }
  var cache = new Map();          // slice key + units -> computed lines
  var panels = [{}, {}];          // per panel: labels, flow, last keys
  function cached(key, fn) { if (cache.has(key)) return cache.get(key); var v = fn(); cache.set(key, v); if (cache.size > 24) cache.delete(cache.keys().next().value); return v; }

  function applies(slot) {
    var lv = slot ? String(slot.level) : "", p = slot ? slot.param : "";
    return { iso: p === "tmp", edge: lv === "10" || lv === "50", flow: lv === "10" || lv === "50" };
  }
  function setDim(id, dim, why) {
    var b = document.getElementById(id); if (!b) return;
    if (b.dataset.title0 == null) b.dataset.title0 = b.title || "";
    b.classList.toggle("is-dim", !!dim);
    b.title = dim ? why : (b.dataset.titleLive || b.dataset.title0);
  }
  function updateButtons() {
    var x = X(), T = x && x.T, ok = { iso: false, edge: false, flow: false };
    var flat = !T || T.mode !== "globe";
    (T && T.slots || []).forEach(function (s, i) { if (!s || (T.panels[i] && T.panels[i].panel && T.panels[i].panel.hidden)) return; var a = applies(s); ok.iso = ok.iso || a.iso; ok.edge = ok.edge || a.edge; ok.flow = ok.flow || a.flow; });
    setDim("btnIso", flat || !ok.iso, flat ? "Isotherms need the 3D globe" : "Isotherms show on the Temperature layer");
    setDim("btnEdge", flat || !ok.edge, flat ? "The vortex edge needs the 3D globe" : "The vortex edge shows at 10 hPa and 50 hPa");
    setDim("btnFlow", flat || !ok.flow || RM.matches, flat ? "Wind flow needs the 3D globe" : RM.matches ? "Wind flow is off (reduced motion)" : "Wind flow shows at 10 hPa and 50 hPa");
  }

  function slotChanged(i) {
    var x = X(); if (!x) return;
    var T = x.T, g = T.globes[i], slot = T.slots[i], P = panels[i];
    if (!g || T.mode !== "globe") { updateButtons(); return; }
    var a = applies(slot), sl = slot && slot.slice, us = usUnits();
    P.us = us;
    // V2 isotherms
    try {
      var iso = state.iso && a.iso && sl && sl.tmp ? cached("iso|" + slot.key + "|" + us, function () { return isotherms(sl.tmp, sl.tmp.res || 1, us); }) : null;
      g.setLines("iso185", iso ? iso.minor : null, { plain: true, color: 0xffffff, opacity: 0.28, r: 1.0017, order: 3 });
      g.setLines("iso185M", iso ? iso.major : null, { plain: true, color: 0xffffff, opacity: 0.6, r: 1.0018, order: 3 });
      setLabels(i, iso ? iso.anchors : null);
      P.iso = iso ? { minor: iso.minor.length, major: iso.major.length, labels: iso.anchors.length, step: iso.step, unit: iso.unit } : null;
    } catch (e) { warn("isotherms", e); }
    // V3 vortex edge
    try {
      var ed = state.edge && a.edge && sl && sl.hgt && sl.wspd && sl.u ? cached("edge|" + slot.key.split("|").slice(0, 4).join("|"), function () { return vortexEdge(sl); }) : null;
      var segs = [];
      if (ed) ["nh", "sh"].forEach(function (h) { if (ed[h] && ed[h].drawn) Array.prototype.push.apply(segs, ed[h].segs); });
      g.setLines("edge185Case", segs.length ? segs : null, { color: 0x08090a, width: 5, opacity: 0.55, r: 1.0028, order: 5 });
      g.setLines("edge185", segs.length ? segs : null, { color: 0xffffff, width: 2.5, opacity: 0.95, r: 1.003, order: 6 });
      P.edge = ed ? { nh: brief(ed.nh), sh: brief(ed.sh) } : null;
      P.edgeOn = !!(state.edge && a.edge);
      P.shape = null; P.days = null; P.level = slot ? String(slot.level) : "";
      if (P.edgeOn && P.level === "10" && sl && sl.hgt) {
        var kk = slot.key.split("|");
        P.shape = cached("paper|" + kk.slice(0, 4).join("|"), function () { return paperShape(sl.hgt, sl.hgt.res || 2); });
        P.days = cached("pdays|" + kk[0] + "|" + kk[1], function () { return paperDays(kk[0], kk[1]); });
      }
      P.edgeSpeed = ed && ed.nh && ed.nh.drawn ? ed.nh.meanSpeed : null;
      var b = document.getElementById("btnEdge");
      if (b) {
        var n = ed && ed.nh && ed.nh.drawn ? ed.nh : null, sp = function (v) { return us ? (v * 2.23694).toFixed(0) + " mph" : v.toFixed(0) + " m/s"; };
        b.dataset.titleLive = n ? "Vortex edge: the height line with the strongest average wind (" + sp(n.meanSpeed) + " now in the Northern Hemisphere)" : "Vortex edge: the height line with the strongest average wind. No clear edge in this view.";
      }
    } catch (e) { warn("vortex edge", e); }
    // wind flow
    try { setFlow(i, state.flow && a.flow && !RM.matches && sl && sl.u && sl.v ? sl : null); } catch (e) { warn("wind flow", e); }
    // v1.8.6: the static wind arrows on the Wind speed layer hide while the flow runs
    try { if (g.uniforms && g.uniforms.ovOn) g.uniforms.ovOn.value = P.flow && slot && slot.param === "wspd" ? 0 : 1; } catch (e) { warn("arrows", e); }
    infoDirty = true;
    // v1.8.7 Option D: decode the next daily frame while the browser is idle, so stepping forward is instant
    try { if (slot && slot.key) { var pk = slot.key.split("|"), nh = +pk[2] + 24, api0 = x.T.api; if (api0 && api0.getSlice && nh <= 240) (window.requestIdleCallback || function (f) { return setTimeout(f, 200); })(function () { try { api0.getSlice(pk[0], +pk[1], nh, +pk[3]); } catch (e) {} }); } } catch (e) {}
    updateButtons();
    if (x.en) x.en();
  }
  function brief(b) { return b ? { z_m: Math.round(b.z), meanSpeed_ms: +b.meanSpeed.toFixed(1), meanU_ms: +b.meanU.toFixed(1), length_km: Math.round(b.length * R_EARTH / 1000), segments: b.segs.length, drawn: b.drawn } : null; }

  // ---------- isotherm labels (HTML, positioned after each render) ----------
  function setLabels(i, anchors) {
    var x = X(), P = panels[i], holder = x && x.T.panels[i] && x.T.panels[i].holder;
    if (!holder) return;
    if (!P.labBox) { P.labBox = document.createElement("div"); P.labBox.className = "iso185-labels"; P.labBox.setAttribute("aria-hidden", "true"); holder.appendChild(P.labBox); }
    P.labBox.innerHTML = ""; P.labs = [];
    (anchors || []).forEach(function (an) { var el = document.createElement("div"); el.className = "iso185-lab"; el.textContent = an.text; el.hidden = true; P.labBox.appendChild(el); P.labs.push({ el: el, p: an.p, w: 0 }); });
  }
  function afterRender(i, g) {
    var P = panels[i];
    if (i === 0 || infoDirty) { if (infoDirty) updateInfo(); else { var tg = scaleTargets(); if (tg.some(function (t) { var b = t.el.querySelector(":scope > .pv186-info"); return (!b && t.el.querySelector("canvas") && infoHtml(t.panels)); })) updateInfo(); } }
    if (P.us != null && P.us !== usUnits()) { P.us = usUnits(); cache.forEach(function (v, k) { if (k.indexOf("iso|") === 0) cache.delete(k); }); slotChanged(i); return; }
    if (!P.labs || !P.labs.length || !g.size) return;
    var c = g.cameraDir(), z = window.PVGX && PVGX.zoom ? PVGX.zoom() : 1, n = g.size, placed = [];
    for (var k = 0; k < P.labs.length; k++) {
      var L = P.labs[k], p = L.p, dz = p[0] * c.d.x + p[1] * c.d.y + p[2] * c.d.z, show = false, px = 0, py = 0;
      if (dz > 0.35) {
        px = (p[0] * c.right.x + p[1] * c.right.y + p[2] * c.right.z) * z; py = (p[0] * c.up.x + p[1] * c.up.y + p[2] * c.up.z) * z;
        px = (px + 1) / 2 * n; py = (1 - py) / 2 * n;
        show = px > 16 && py > 10 && px < n - 16 && py < n - 10;
        for (var q = 0; show && q < placed.length; q++) if (Math.abs(placed[q][0] - px) < 36 && Math.abs(placed[q][1] - py) < 14) show = false;
      }
      if (show) { placed.push([px, py]); L.el.style.transform = "translate(" + Math.round(px) + "px," + Math.round(py) + "px) translate(-50%,-50%)"; }
      if (L.el.hidden === show) L.el.hidden = !show;
    }
  }

  // ---------- wind flow ----------
  function setFlow(i, slice) {
    var x = X(), g = x.T.globes[i], P = panels[i];
    if (!slice) { if (P.flow) { P.flow.dispose(); P.flow = null; } return; }
    var dark = x.T.slots[i] && x.T.slots[i].param === "wspd";
    if (!P.flow || P.flow.g !== g) { if (P.flow) P.flow.dispose(); P.flow = new Flow(g, x.three()); }
    P.flow.setField(slice, dark);
  }
  function Flow(g, C) {
    this.g = g; this.N = (g.size || 560) >= 500 ? 2200 : 1300;
    var N = this.N, K = FLOW_K, segs = N * K;
    this.hist = new Float32Array(N * K * 3); this.cur = new Float32Array(N * 3);
    this.age = new Float32Array(N); this.life = new Float32Array(N); this.spd = new Float32Array(N);
    this.head = 0; this.acc = 0; this.filled = 0;
    var geo = new C.Geo();
    geo.setAttribute("position", new C.Attr(new Float32Array(segs * 2 * 3), 3));
    geo.setAttribute("color", new C.Attr(new Float32Array(segs * 2 * 4), 4));
    this.pos = geo.attributes.position; this.col = geo.attributes.color;
    this.lines = new C.LS(geo, new C.LBM({ vertexColors: true, transparent: true, depthTest: true, depthWrite: false }));
    this.lines.renderOrder = 4; this.lines.frustumCulled = false;
    g.scene.add(this.lines);
    for (var p = 0; p < N; p++) this.spawn(p, true);
  }
  Flow.prototype.dispose = function () { try { this.g.scene.remove(this.lines); this.lines.geometry.dispose(); this.lines.material.dispose(); } catch (e) {} };
  Flow.prototype.setField = function (slice, dark) { this.u = grid(slice.u, 4); this.v = grid(slice.v, 4); this.rgb = dark ? [0.04, 0.055, 0.08] : [1, 1, 1]; };
  Flow.prototype.spawn = function (p, first) {
    var d = this.g.cameraDir().d, x, y, z, k = 0;
    do {
      z = Math.random() * 2 - 1; var t = Math.random() * 2 * Math.PI, r = Math.sqrt(1 - z * z); x = r * Math.cos(t); y = z; z = r * Math.sin(t);
      var dd = x * d.x + y * d.y + z * d.z;
      if (dd < 0) { x -= 2 * dd * d.x; y -= 2 * dd * d.y; z -= 2 * dd * d.z; dd = -dd; }
    } while ((dd < 0.12 || Math.abs(y) > 0.9994) && ++k < 8);
    var c = this.cur, h = this.hist, K = FLOW_K;
    c[p * 3] = x; c[p * 3 + 1] = y; c[p * 3 + 2] = z;
    for (var j = 0; j < K; j++) { var o = (p * K + j) * 3; h[o] = x; h[o + 1] = y; h[o + 2] = z; }
    this.life[p] = 1.5 + Math.random() * 2; this.age[p] = first ? Math.random() * this.life[p] : 0;
  };
  Flow.prototype.step = function (dtMs, frozen) {
    var N = this.N, K = FLOW_K, c = this.cur, h = this.hist, S = FLOW_HOURS_PER_SEC * 3600 / R_EARTH * (dtMs / 1000), p;
    if (!frozen) {
      for (p = 0; p < N; p++) {
        this.age[p] += dtMs / 1000;
        var x = c[p * 3], y = c[p * 3 + 1], z = c[p * 3 + 2];
        if (this.age[p] > this.life[p] || Math.abs(y) > 0.9994) { this.spawn(p, false); continue; }
        var lat = Math.asin(y) / D2R, lon = Math.atan2(x, z) / D2R, sl = Math.sin(lon * D2R), cl = Math.cos(lon * D2R), sp = Math.sin(lat * D2R), cp = Math.cos(lat * D2R);
        var u = bilin(this.u, lat, lon), v = bilin(this.v, lat, lon);
        this.spd[p] = Math.sqrt(u * u + v * v);
        x += S * (u * cl - v * sp * sl); y += S * (v * cp); z += S * (-u * sl - v * sp * cl);
        var m = 1 / Math.sqrt(x * x + y * y + z * z); c[p * 3] = x * m; c[p * 3 + 1] = y * m; c[p * 3 + 2] = z * m;
      }
      this.acc += dtMs;
      if (this.acc >= FLOW_STEP_MS) { this.acc %= FLOW_STEP_MS; this.head = (this.head + 1) % K; for (p = 0; p < N; p++) { var o = (p * K + this.head) * 3; h[o] = c[p * 3]; h[o + 1] = c[p * 3 + 1]; h[o + 2] = c[p * 3 + 2]; } }
    }
    // rebuild segments: oldest -> newest trail point, then newest -> current position
    var P = this.pos.array, Cc = this.col.array, R = 1.0045, rgb = this.rgb, w = 0, W = this.W || (this.W = (function () { var a = new Float32Array(K + 1); for (var q = 0; q <= K; q++) a[q] = Math.pow(q / K, 1.3); return a; })());
    for (p = 0; p < N; p++) {
      var age = this.age[p], life = this.life[p], f = Math.min(1, age / 0.3, Math.max(0, (life - age) / 0.4));
      var sa = Math.min(1, 0.35 + this.spd[p] / 40) * f * 0.85;
      for (var j = 0; j < K; j++) {
        var ia = (p * K + (this.head + 1 + j) % K) * 3, ib = j < K - 1 ? (p * K + (this.head + 2 + j) % K) * 3 : -1;
        var ax = h[ia], ay = h[ia + 1], az = h[ia + 2], bx = ib < 0 ? c[p * 3] : h[ib], by = ib < 0 ? c[p * 3 + 1] : h[ib + 1], bz = ib < 0 ? c[p * 3 + 2] : h[ib + 2];
        var a0 = sa * W[j], a1 = sa * W[j + 1], o6 = w * 6, o8 = w * 8;
        P[o6] = ax * R; P[o6 + 1] = ay * R; P[o6 + 2] = az * R; P[o6 + 3] = bx * R; P[o6 + 4] = by * R; P[o6 + 5] = bz * R;
        Cc[o8] = rgb[0]; Cc[o8 + 1] = rgb[1]; Cc[o8 + 2] = rgb[2]; Cc[o8 + 3] = a0; Cc[o8 + 4] = rgb[0]; Cc[o8 + 5] = rgb[1]; Cc[o8 + 6] = rgb[2]; Cc[o8 + 7] = a1;
        w++;
      }
    }
    this.pos.needsUpdate = true; this.col.needsUpdate = true;
  };
  var visible = true;
  function tick(now, dt) {
    var x = X(); if (!x || x.T.mode !== "globe") return false;
    var any = false;
    panels.forEach(function (P, i) {
      if (!P.flow) return;
      var pn = x.T.panels[i]; if (!pn || pn.panel.hidden) return;
      if (!visible || document.hidden) return;
      try { P.flow.step(Math.min(dt || 16, 50), !!x.T.dragging); any = true; } catch (e) { warn("wind flow step", e); P.flow.dispose(); P.flow = null; }
    });
    return any;
  }

  // ---------- v1.8.6: readout under the color scale ----------
  var infoDirty = true, hoverText = "";
  function scaleTargets() {
    var x = X(), T = x && x.T; if (!T) return [];
    var sh = document.getElementById("pvScaleShared"), vis = [0, 1].filter(function (i) { return T.slots[i] && T.panels[i] && T.panels[i].panel && !T.panels[i].panel.hidden; });
    if (sh && !sh.hidden) return [{ el: sh, panels: vis }];
    return vis.map(function (i) { return { el: T.panels[i].scale, panels: [i] }; }).filter(function (t) { return t.el && !t.el.hidden; });
  }
  function fmtDist(km) { return usUnits() ? Math.round(km * 0.621371).toLocaleString("en-US") + " mi" : Math.round(km).toLocaleString("en-US") + " km"; }
  function fmtLL(lat, lon) { if (lat > 89.5) return "the North Pole"; return Math.round(Math.abs(lat)) + "\u00B0" + (lat >= 0 ? "N" : "S") + " " + Math.round(Math.abs(lon)) + "\u00B0" + (lon >= 0 ? "E" : "W"); }
  function panelName(i) { var x = X(), s = x.T.slots[i]; var ms = x.T.api && x.T.api.MODEL_SHORT ? x.T.api.MODEL_SHORT[s.model] || s.model : s.model; return String(ms).toUpperCase() + " \u00B7 " + s.level + " hPa"; }
  function infoHtml(panelsList) {
    var x = X(), out = [], two = panelsList.length > 1;
    panelsList.forEach(function (i) {
      var P = panels[i]; if (!P.edgeOn || x.T.mode !== "globe") return;
      var lines = [];
      if (P.edgeSpeed == null) lines.push("No clear vortex edge in this view");
      else {
        var sp = usUnits() ? (P.edgeSpeed * 2.23694).toFixed(0) + " mph" : P.edgeSpeed.toFixed(0) + " m/s";
        lines.push("Edge \u00B7 avg wind " + sp + " along the line");
      }
      var S = P.shape, D = P.days;
      if (P.level !== "10") lines.push("Shape readout uses 10 hPa (paper method)");
      else if (S) {
        var tags = [];
        if (S.displaced) tags.push("Displaced");
        if (S.split) tags.push("Split");
        lines.push(S.lat > 89.5 ? "Center at the North Pole" : "Center " + fmtLL(S.lat, S.lon) + " \u00B7 " + fmtDist(S.poleKm) + " from pole");
        lines.push("Aspect ratio " + S.aspect.toFixed(1) + " : 1 \u00B7 " + (S.pieces > 1 ? S.pieces + " pieces" : "one piece") + (tags.length ? ' \u00B7 <b class="pv186-tag">' + tags.join(", ") + " today</b>" : ""));
        if (D) {
          var span = "Days " + (D.firstH / 24) + "\u2013" + (D.lastH / 24);
          lines.push(span + ": displaced " + D.displaced + ", split " + D.split + " (event needs " + PAPER_DAYS + " in a row)");
          var ev = []; if (D.runDisplaced >= PAPER_DAYS) ev.push("displaced"); if (D.runSplit >= PAPER_DAYS) ev.push("split");
          if (ev.length) lines.push('<b class="pv186-tag">Meets the ' + ev.join(" and ") + "-event rule</b>");
        }
      }
      out.push('<div class="pv186-blk" title="Shape: Seviour, Mitchell and Gray (2013). Displaced: center south of 66\u00B0N. Split: aspect ratio above 2.4. An event needs either for 7 days or more in a row. Edge for the shape: zonal-mean 10 hPa height at 60\u00B0N on each day (the paper uses the winter mean)."><div class="pv186-h">Vortex' + (two ? " \u00B7 " + panelName(i) : "") + "</div>" + lines.map(function (l) { return "<div>" + l + "</div>"; }).join("") + "</div>");
    });
    return out.join("");
  }
  function ensureBox(el) {
    var b = el.querySelector(":scope > .pv186-info");
    if (!b) { b = document.createElement("div"); b.className = "pv186-info"; b.innerHTML = '<div class="pv186-hover" aria-live="polite"></div><div class="pv186-vx"></div>'; el.appendChild(b); }
    return b;
  }
  function updateInfo() {
    infoDirty = false;
    ["pvScaleShared", "pvScaleA", "pvScaleB"].forEach(function (id) { var el = document.getElementById(id), b = el && el.querySelector(":scope > .pv186-info"); if (b) b.hidden = true; });
    scaleTargets().forEach(function (t) {
      if (!t.el.querySelector("canvas")) { infoDirty = true; return; }   // the color scale draws its canvas first
      var b = ensureBox(t.el), h = infoHtml(t.panels);
      b.querySelector(".pv186-vx").innerHTML = h;
      var hv = b.querySelector(".pv186-hover"); hv.textContent = hoverText; hv.hidden = !hoverText;
      b.hidden = !h && !hoverText;
    });
  }

  // ---------- v1.8.6: color bar hover (touch: drag along the bar) ----------
  function scaleInfo(canvas) {
    var sc = canvas.closest(".pv-scale"); if (!sc) return null;
    var x = X(), T = x && x.T; if (!T) return null;
    var ps = sc.id === "pvScaleB" ? [1] : sc.id === "pvScaleA" ? [0] : [0, 1];
    ps = ps.filter(function (i) { return T.slots[i] && T.panels[i] && !T.panels[i].panel.hidden; });
    return ps.length ? { sc: sc, panels: ps, vertical: sc.classList.contains("is-v") } : null;
  }
  function setHighlight(panelsList, t) {
    var x = X();
    [0, 1].forEach(function (i) { var g = x.T.globes[i]; if (g && g.uniforms && g.uniforms.hlT) g.uniforms.hlT.value = panelsList && panelsList.indexOf(i) >= 0 ? t : -1; });
    if (x.en) x.en();
  }
  function onScale(e) {
    var c = e.target; if (!c || c.tagName !== "CANVAS") return;
    var inf = scaleInfo(c); if (!inf) return;
    var r = c.getBoundingClientRect(); if (!r.width || !r.height) return;
    var t = inf.vertical ? 1 - (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width;
    t = Math.max(0, Math.min(1, t));
    var x = X(), s = x.T.slots[inf.panels[0]], sc = s.scale, v = sc.min + t * (sc.max - sc.min);
    var txt = x.fmt ? x.fmt(s, v) : v.toFixed(1);
    hoverText = (inf.vertical ? "" : "") + "At pointer: " + txt + (x.T.mode === "globe" ? " \u00B7 highlighted on the globe" : "");
    setHighlight(x.T.mode === "globe" ? inf.panels : null, t);
    updateInfo();
  }
  function offScale() { if (!hoverText) return; hoverText = ""; setHighlight(null, -1); updateInfo(); }
  function initScaleHover() {
    var st = document.getElementById("mapStage"); if (!st) return;
    st.addEventListener("pointermove", function (e) { if (e.target && e.target.tagName === "CANVAS" && e.target.closest(".pv-scale")) onScale(e); else if (e.pointerType === "mouse") offScale(); });
    st.addEventListener("pointerdown", function (e) { if (e.target && e.target.tagName === "CANVAS" && e.target.closest(".pv-scale")) { try { e.target.setPointerCapture(e.pointerId); } catch (e2) {} onScale(e); } });
    st.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") offScale(); });
    st.addEventListener("pointercancel", offScale);
    st.addEventListener("pointerleave", offScale);
  }

  // ---------- v1.8.6: Save image (PNG) ----------
  var LAYER = { tmp: "Temperature", wspd: "Wind speed", shape: "Vortex shape", tanom: "Temp anomaly", hanom: "Height anomaly" };
  function visibleRect(el) { if (!el || el.hidden) return null; var cs = getComputedStyle(el); if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0) return null; var r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? r : null; }
  function hiddenUp(el, stop) { for (var e = el; e && e !== stop; e = e.parentElement) { if (e.hidden) return true; var cs = getComputedStyle(e); if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0) return true; } return false; }
  var INLINE = { B: 1, SPAN: 1, I: 1, EM: 1, STRONG: 1 };
  function textBlock(el) {   // a leaf, or a line of text with inline bits such as <b> (drawn as one line)
    if (!el.children.length) return true;
    for (var q = 0; q < el.children.length; q++) if (!INLINE[el.children[q].tagName]) return false;
    for (var n = el.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && n.nodeValue.trim()) return true;
    return false;
  }
  function ctTime(d) {
    var p = {}; new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d).forEach(function (q) { p[q.type] = q.value; });
    return p.year + "-" + p.month + "-" + p.day + " " + (p.hour === "24" ? "00" : p.hour) + p.minute + " CT";
  }
  function saveImage() {
    var x = X(), st = document.getElementById("mapStage"), btn = document.getElementById("btnSaveImg"); if (!x || !st) return;
    try {
      if (x.paint) x.paint();   // fresh frame right before reading pixels
      var R0 = st.getBoundingClientRect(), k = Math.max(2, Math.min(3, window.devicePixelRatio || 1)), pad = 24, foot = [];
      [0, 1].forEach(function (i) {
        var pn = x.T.panels[i], s = x.T.slots[i]; if (!pn || pn.panel.hidden || !s) return;
        var tl = document.getElementById(i ? "mapTitleB" : "mapTitleA"), t = tl && tl.textContent.trim();
        foot.push((t || panelName(i)) + " \u00B7 " + (LAYER[s.param] || s.param));
      });
      var hl = document.getElementById("hourLabel"); if (hl && hl.textContent.trim()) foot.push(hl.textContent.trim());
      var ov = ["iso", "edge", "flow"].filter(function (q) { var b = document.getElementById(q === "iso" ? "btnIso" : q === "edge" ? "btnEdge" : "btnFlow"); return state[q] && b && !b.classList.contains("is-dim"); }).map(function (q) { return { iso: "Isotherms", edge: "Vortex edge", flow: "Wind flow" }[q]; });
      foot.push("Polar Vortex Explorer v" + VERSION + " \u00B7 saved " + ctTime(new Date()) + (ov.length ? " \u00B7 overlays: " + ov.join(", ") : ""));
      var lineH = 18, W = Math.round(R0.width + pad * 2), H = Math.round(R0.height + pad * 2 + foot.length * lineH + 12);
      var cv = document.createElement("canvas"); cv.width = W * k; cv.height = H * k;
      var c = cv.getContext("2d"); c.scale(k, k);
      c.fillStyle = "#0b0f14"; c.fillRect(0, 0, W, H);
      var ox = pad - R0.left, oy = pad - R0.top;
      st.querySelectorAll("canvas").forEach(function (cn) {
        var r = visibleRect(cn); if (!r || hiddenUp(cn, st)) return;
        c.save();
        var clipR = parseFloat(cn.dataset.clipR);
        if (cn.classList.contains("flat-fallback") && clipR) { c.beginPath(); c.arc(r.left + ox + r.width / 2, r.top + oy + r.height / 2, clipR, 0, Math.PI * 2); c.clip(); }
        try { c.drawImage(cn, r.left + ox, r.top + oy, r.width, r.height); } catch (e) { warn("save image canvas", e); }
        c.restore();
      });
      // text on top of the canvases: titles, scale ticks, 60°N, isotherm labels, readout
      st.querySelectorAll("*").forEach(function (el) {
        if (!textBlock(el) || (el.parentElement && el.parentElement !== st && textBlock(el.parentElement) && el.parentElement.children.length) || el.tagName === "CANVAS" || el.closest("button,select,input,.globe-tag")) return;
        var t = (el.textContent || "").trim(); if (!t || hiddenUp(el, st)) return;
        var r = visibleRect(el); if (!r) return;
        var cs = getComputedStyle(el);
        if (cs.textTransform === "uppercase") t = t.toUpperCase();
        c.font = cs.fontStyle + " " + cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
        c.textBaseline = "middle";
        var al = cs.textAlign, tx = al === "center" ? r.left + r.width / 2 : al === "right" || al === "end" ? r.right : r.left;
        c.textAlign = al === "center" ? "center" : al === "right" || al === "end" ? "right" : "left";
        if (cs.textShadow && cs.textShadow !== "none") { c.lineWidth = 3; c.strokeStyle = "rgba(8,9,10,0.85)"; c.strokeText(t, tx + ox, r.top + oy + r.height / 2); }
        c.fillStyle = cs.color; c.fillText(t, tx + ox, r.top + oy + r.height / 2);
      });
      c.textAlign = "left"; c.textBaseline = "middle"; c.font = '500 12px "Roboto Mono", ui-monospace, monospace';
      foot.forEach(function (l, q) { c.fillStyle = q === foot.length - 1 ? "#8A8F98" : "#eef3f8"; c.fillText(l, pad, R0.height + pad * 2 + q * lineH + 6); });
      cv.toBlob(function (b) {
        if (!b) { warn("save image", "the browser returned no image"); return; }
        var a = document.createElement("a"), u = URL.createObjectURL(b);
        a.href = u; a.download = "Polar Vortex Explorer v" + VERSION + " globe " + ctTime(new Date()).replace(" CT", "").replace(/:/g, "") + ".png";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(u); }, 4000);
        if (btn) { btn.classList.add("is-done"); setTimeout(function () { btn.classList.remove("is-done"); }, 1200); }
        window.PV186LastSave = { w: cv.width, h: cv.height, bytes: b.size, foot: foot };
      }, "image/png");
    } catch (e) { warn("save image", e); }
  }
  function initSave() {
    var fs = document.getElementById("btnGlobeFs"); if (!fs || document.getElementById("btnSaveImg")) return;
    var b = document.createElement("button"); b.type = "button"; b.id = "btnSaveImg"; b.title = "Save image (PNG)"; b.setAttribute("aria-label", "Save image as PNG");
    b.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19h14"/></svg>';
    b.addEventListener("click", saveImage);
    fs.parentNode.insertBefore(b, fs);
  }

  // ---------- v1.8.7: zoom toward the pointer, no page scroll over the globe, +/- buttons ----------
  function zoomToward(e, z0, z1) {
    var x = X(); if (!x || !x.Lt || !(z1 > z0)) return;
    var T = x.T, i = -1;
    for (var q = 0; q < 2; q++) { var pn = T.panels[q]; if (pn && pn.holder && !pn.panel.hidden && pn.holder.contains(e.target)) i = q; }
    if (i < 0 || !T.globes[i]) return;
    var s = x.pt(e, i), p = T.globes[i].pick(s.x, s.y); if (!p) return;
    var f = 1 - z0 / z1, L = x.Lt, dl = ((p[1] - L.lon + 540) % 360) - 180;
    L.lat = Math.max(-90, Math.min(90, L.lat + (p[0] - L.lat) * f));
    L.lon = ((L.lon + dl * f + 540) % 360) - 180;
  }
  function initZoom() {
    var st = document.getElementById("mapStage"), x = X(); if (!st) return;
    // wheel over the gaps around the globes (the globe canvases already handle their own wheel)
    st.addEventListener("wheel", function (e) { var y = X(); if (!y || y.T.mode !== "globe" || e.defaultPrevented) return; y.wheel(e); }, { passive: false });
    // Safari trackpad pinch
    var gz = 1;
    st.addEventListener("gesturestart", function (e) { var y = X(); if (!y || y.T.mode !== "globe") return; e.preventDefault(); gz = y.Lt.zoomTarget; }, { passive: false });
    st.addEventListener("gesturechange", function (e) { var y = X(); if (!y || y.T.mode !== "globe") return; e.preventDefault(); y.zoomTo(gz * e.scale); }, { passive: false });
    var fs = document.getElementById("btnGlobeFs"); if (!fs || document.getElementById("btnZoomIn")) return;
    [["btnZoomIn", "Zoom in", 1.3, '<path d="M12 6v12M6 12h12"/>'], ["btnZoomOut", "Zoom out", 1 / 1.3, '<path d="M6 12h12"/>']].forEach(function (d) {
      var b = document.createElement("button"); b.type = "button"; b.id = d[0]; b.title = d[1]; b.setAttribute("aria-label", d[1]);
      b.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">' + d[3] + "</svg>";
      b.addEventListener("click", function () { var y = X(); if (y && y.T.mode === "globe") y.zoomTo(y.Lt.zoomTarget * d[2]); });
      fs.parentNode.insertBefore(b, document.getElementById("btnSaveImg") || fs);
    });
    function zdim() { var y = X(), z = y && y.Lt ? y.Lt.zoomTarget : 1, flat = !y || y.T.mode !== "globe"; var a = document.getElementById("btnZoomIn"), b = document.getElementById("btnZoomOut"); if (a) a.disabled = flat || z >= 2.499; if (b) b.disabled = flat || z <= 1.001; }
    setInterval(zdim, 400); zdim();
  }

  // ---------- buttons ----------
  function initButtons() {
    var grp = document.getElementById("btnCities"); grp = grp && grp.parentNode; if (!grp) return;
    [["btnIso", "iso", "Isotherms", "Lines of equal temperature: every 5 \u00B0C (10 \u00B0F in US units), labeled every 10 \u00B0C (20 \u00B0F)"],
     ["btnEdge", "edge", "Vortex edge", "Vortex edge: the height line with the strongest average wind"],
     ["btnFlow", "flow", "Wind flow", "Animated wind at this level: faster where the wind is stronger. 1 second shows about 4 hours of wind."]].forEach(function (d) {
      if (document.getElementById(d[0])) return;
      var b = document.createElement("button"); b.type = "button"; b.id = d[0]; b.textContent = d[2]; b.title = d[3];
      b.setAttribute("aria-pressed", state[d[1]] ? "true" : "false");
      b.addEventListener("click", function () {
        state[d[1]] = !state[d[1]]; b.setAttribute("aria-pressed", state[d[1]] ? "true" : "false"); lsSet("pv185-" + d[1], state[d[1]]);
        refreshAll();
      });
      grp.appendChild(b);
    });
    if (RM.addEventListener) RM.addEventListener("change", refreshAll);
    safe(initScaleHover, "scale hover")(); safe(initSave, "save button")();
    var card = document.getElementById("globeCard");
    // v1.8.7 item 6: the globe stops drawing and spinning while it is off-screen
    if (card && window.IntersectionObserver) new IntersectionObserver(function (es) { visible = es[0].isIntersecting; var x = X(); if (x) { x.T.offscreen = !visible; if (visible && x.en) x.en(); } }).observe(card);
    safe(initZoom, "zoom")();
    updateButtons();
    refreshAll();   // v1.8.6 F1: the globe may have drawn before these buttons existed
  }
  function refreshAll() { var x = X(); if (!x) return; [0, 1].forEach(function (i) { try { slotChanged(i); } catch (e) { warn("refresh", e); } }); }

  function safe(fn, name) { return function () { try { return fn.apply(null, arguments); } catch (e) { warn(name, e); return false; } }; }
  window.PV185 = window.PV186 = window.PV187 = {
    slotChanged: safe(slotChanged, "slotChanged"), tick: safe(tick, "tick"), afterRender: safe(afterRender, "afterRender"),
    state: state, errors: errors,
    info: function (i) { var P = panels[i || 0]; return { iso: P.iso || null, edge: P.edge || null, shape: P.shape || null, flow: P.flow ? { particles: P.flow.N, trail: FLOW_K } : null }; },
    save: safe(saveImage, "save"), zoomToward: safe(zoomToward, "zoomToward"),
    _test: { grid: grid, bilin: bilin, contour: contour, isotherms: isotherms, vortexEdge: vortexEdge, Flow: Flow, smooth121: smooth121, arc: arc, vortexShape: vortexShape, paperShape: paperShape, longestRun: longestRun }
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", safe(initButtons, "buttons")); else safe(initButtons, "buttons")();
})();
