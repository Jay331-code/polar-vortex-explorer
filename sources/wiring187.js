// ---- v1.8.7 refresh: automatic on open, saved between sessions, one "Data as of" line for the page ----
(function () {
  function $(id) { return document.getElementById(id); }
  var asOf = $("pvAsOf"), btn = $("btnRefresh"), back = $("btnBaked"), prog = $("pvRefreshProg"), st = $("pvRefreshStatus");
  if (!asOf || !btn) return;
  var PVd; try { PVd = JSON.parse($("pv-data").textContent); } catch (e) { return; }
  var live = window.__PV_LIVE;
  var AUTO_KEY = "pv187-auto", TRY_KEY = "pv187-try", AUTO_AGE_H = 6, RETRY_MIN = 30, IDLE_APPLY_S = 15;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function J(id) { try { return JSON.parse($(id).textContent); } catch (e) { return null; } }
  function ct(iso) {
    var d = new Date(iso); if (!iso || !isFinite(d.getTime())) return "";
    var p = {}; new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", hour12: true }).formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
    return p.weekday + " " + p.month + " " + p.day + ", " + p.hour + (p.minute !== "00" ? ":" + p.minute : "") + " " + p.dayPeriod + " CT";
  }
  function ageH(iso) { var t = Date.parse(iso); return isFinite(t) ? (Date.now() - t) / 3600e3 : NaN; }
  function ageTxt(h) { return !isFinite(h) ? "" : h < 48 ? Math.max(0, Math.round(h)) + " h old" : Math.floor(h / 24) + " days old"; }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  // ---------- item 7: "Data as of" banner, with anything not from this run or older than 48 h ----------
  function newestRun(runs) { var best = ""; Object.keys(runs || {}).forEach(function (c) { var t = runs[c].init_utc || ""; if (t > best) best = t; }); return best; }
  function render() {
    var main = PVd.cycle.init_iso_utc, h = ageH(main), x = [];
    var fluxRun = live && live.flux && live.flux.cycle ? live.flux.cycle.init_iso_utc : (function () { var s = J("ssw-data"); return s && s.heat_flux && s.heat_flux.cycle ? s.heat_flux.cycle.init_iso_utc : ""; })();
    if (fluxRun && (fluxRun !== main || ageH(fluxRun) > 48)) x.push("Wave heat flux: " + ct(fluxRun) + " run" + (ageH(fluxRun) > 48 ? " (" + ageTxt(ageH(fluxRun)) + ")" : ""));
    var sswRun = window.PV182 && PV182.SSWR && PV182.SSWR.init_utc;
    if (sswRun && ageH(sswRun) > 48) x.push("SSW odds: GEFS " + ct(sswRun) + " run (" + ageTxt(ageH(sswRun)) + ")");
    if (live && live.parts.indexOf("gas") === -1) x.push("City heating degree days: built-in run (not updated)");
    if (live && live.parts.indexOf("maps") === -1) x.push("GFS maps: built-in run (not updated)");
    var ec = newestRun(PVd.map_runs && PVd.map_runs.ifs);
    if (ec && ageH(ec) > 48) x.push("ECMWF and AIFS maps: " + ct(ec) + " run (" + ageTxt(ageH(ec)) + ", built-in)");
    var hm = ageH(main);
    asOf.title = "GFS run " + PVd.cycle.label_utc + " · " + PVd.cycle.label_ct;
    asOf.innerHTML = '<b class="' + (hm > 48 ? "pv187-old" : "") + '">Data as of GFS ' + esc(ct(main)) + "</b> · " + esc(ageTxt(hm)) + " · " +
      (live ? '<span class="src">updated ' + esc(live.fetched_at_ct) + "</span>" : '<span class="src baked">built-in snapshot</span>') +
      (x.length ? '<span class="pv187-x">' + x.map(function (t) { return '<span class="pv187-chip">' + esc(t) + "</span>"; }).join("") + "</span>" : "");
    // a clear notice on the cards that did not update
    if (live && live.parts.indexOf("flux") === -1) note("fluxCardRunTag");
    if (live && live.parts.indexOf("ssw") === -1) note("sswRunTag");
  }
  function note(id) { var el = $(id); if (!el || el.querySelector(".pv187-nu")) return; var s = document.createElement("span"); s.className = "pv187-nu"; s.textContent = " Not updated"; el.appendChild(s); }

  // ---------- status line ----------
  if (live) {
    back.hidden = false;
    st.textContent = "Showing NOAA data saved in this browser (" + live.download_mb.toFixed(1) + " MB, fetched " + live.fetched_at_ct + ").";
    if (window.__PV_LIVE_MAPS_FAIL) st.textContent += " Saved GFS maps could not be read, so the maps use the built-in run.";
  } else if (window.__PV_LIVE_ERROR) { st.textContent = window.__PV_LIVE_ERROR; st.classList.add("err"); }
  else if (window.__PV_LIVE_OLD) { st.textContent = window.__PV_LIVE_OLD; }   // v1.8.5 item 18

  // ---------- "Update automatically" switch ----------
  var autoOn = lsGet(AUTO_KEY) !== "off";
  var lab = document.createElement("label"); lab.className = "pv187-auto"; lab.title = "When on, the page checks NOAA when it opens and downloads a newer GFS run (about 120 MB) if one is out.";
  lab.innerHTML = '<input type="checkbox" id="chkAutoRefresh"> Update automatically';
  back.parentNode.insertBefore(lab, back.nextSibling);
  var chk = $("chkAutoRefresh"); chk.checked = autoOn;
  chk.addEventListener("change", function () { autoOn = chk.checked; lsSet(AUTO_KEY, autoOn ? "on" : "off"); if (autoOn) maybeAuto(0); });
  btn.title = "Download the newest NOAA data now (about 120 MB). With Update automatically on, this also happens on its own when a newer run is out.";

  back.addEventListener("click", function () {
    try { sessionStorage.setItem("pv187-noauto", "1"); } catch (e) {}
    Promise.resolve(window.PV187Clear && PV187Clear()).then(function () { location.reload(); });
  });
  async function pvDeflate(u8) { if (typeof CompressionStream !== "function") return { z: 0, b: u8 }; return { z: 1, b: new Uint8Array(await new Response(new Blob([u8]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer()) }; }
  function b64(u8) { var s = "", CH = 0x8000; for (var i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH)); return btoa(s); }

  async function save(out) {
    var store = { ver: "1.8.7", date: out.date, cycle: out.cycle, init_utc: out.init_utc, label_utc: out.label_utc, label_ct: out.label_ct,
      fetched_at_ct: out.fetched_at_ct, fetched_at_utc: out.fetched_at_utc, series: out.series, kpis: out.kpis, vertical: out.vertical || null,
      parts: out.parts.slice(), download_mb: out.download_mb, seconds: out.seconds, requests: out.requests,
      maps: null, gas: out.gas || null, ssw: out.ssw || null, flux: out.flux || null,
      errors: { maps: out.mapsError || null, vertical: out.verticalError || null, flux: out.fluxError || null, gas: out.gasError || null, ssw: out.sswError || null } };
    if (out.maps) {
      var d = await pvDeflate(out.maps.bytes);
      try { if (!window.PV187DB) throw new Error("no IndexedDB"); await PV187DB.put({ init_utc: out.init_utc, n: out.maps.n, z: d.z, bytes: d.b }); store.maps = { n: out.maps.n, z: d.z, idb: true }; }
      catch (e) { store.maps = { n: out.maps.n, z: d.z, b64: b64(d.b) }; }
    }
    if (out.ssw && window.PV17 && PV17.addTrendRun) PV17.addTrendRun(out.ssw);
    window.__PV_LAST_REFRESH = store;
    var where = "browser";
    try { localStorage.setItem("pv187-live", JSON.stringify(store)); try { sessionStorage.removeItem("pv15-live"); } catch (e) {} }
    catch (e) {
      if (store.maps && store.maps.b64) { store.maps = null; store.parts = store.parts.filter(function (p) { return p !== "maps"; }); }
      try { localStorage.setItem("pv187-live", JSON.stringify(store)); }
      catch (e2) { where = "tab"; sessionStorage.setItem("pv15-live", JSON.stringify(store)); }   // last resort: lasts until the tab closes
    }
    return where;
  }
  function applyNow() { try { sessionStorage.setItem("pv16-scroll", String(window.scrollY)); } catch (e) {} location.reload(); }

  var busy = false, touched = false, lastInput = Date.now();
  ["pointerdown", "keydown", "wheel", "touchstart"].forEach(function (ev) { window.addEventListener(ev, function () { touched = true; lastInput = Date.now(); }, { passive: true, capture: true }); });
  window.addEventListener("pointermove", function () { lastInput = Date.now(); }, { passive: true, capture: true });

  async function doRefresh(auto) {
    if (busy || !window.PVRefresh || !window.PVGrib2) return;
    busy = true; btn.disabled = true; prog.hidden = false; prog.value = 0; st.classList.remove("err");
    if (auto) lsSet(TRY_KEY, String(Date.now()));
    var forced = (location.search.match(/[?&]refreshCycle=(\d{8})(\d{2})/) || null);
    try {
      var gasCfg = J("pv18-gas");
      var out = await PVRefresh.run({ decode: PVGrib2.decode, cycle: forced ? { date: forced[1], cycle: forced[2] } : null, gas: gasCfg, gefs: true,
        newerThan: auto ? PVd.cycle.init_iso_utc : null,
        onProgress: function (t, f) { st.textContent = (auto ? "Updating to the newest NOAA run · " : "") + t; prog.value = f; } });
      var where = await save(out);
      prog.hidden = true;
      if (!auto || !touched) { st.textContent = "Done: " + out.download_mb.toFixed(1) + " MB. Redrawing with the " + out.label_ct + " run…"; applyNow(); return; }
      st.innerHTML = "New data ready: GFS " + esc(ct(out.init_utc)) + (where === "tab" ? " (kept for this tab only)" : "") + '. <button type="button" id="btnApply187">Update now</button> <span class="pv187-soon">Updates on its own after ' + IDLE_APPLY_S + " s without input.</span>";
      $("btnApply187").addEventListener("click", applyNow);
      var iv = setInterval(function () { if (!document.hidden && Date.now() - lastInput > IDLE_APPLY_S * 1000) { clearInterval(iv); applyNow(); } }, 1000);
    } catch (e) {
      busy = false; prog.hidden = true; btn.disabled = false;
      var msg = e && e.message ? e.message : String(e);
      if (e && e.noNewer) { st.textContent = "Checked NOAA: no newer GFS run yet."; return; }
      if (auto) { st.textContent = "Automatic update did not finish (" + msg + "). Still showing the " + (live ? "saved" : "built-in") + " data from the " + PVd.cycle.label_ct + " run."; return; }
      st.classList.add("err");
      st.textContent = "Refresh did not finish (" + msg + "). Nothing changed: still showing the " + (live ? "saved data from the " : "built-in data from the ") + PVd.cycle.label_ct + " run.";
    }
  }
  btn.addEventListener("click", function () { doRefresh(false); });

  function autoBlocked() {
    if (!autoOn) return "off";
    if (/[?&]auto=0\b/.test(location.search)) return "url";
    if (navigator.onLine === false) return "offline";
    try { if (sessionStorage.getItem("pv187-noauto")) return "built-in chosen"; } catch (e) {}
    if (!(ageH(PVd.cycle.init_iso_utc) >= AUTO_AGE_H)) return "fresh";
    var tr = +lsGet(TRY_KEY) || 0; if (Date.now() - tr < RETRY_MIN * 60e3) return "tried recently";
    return "";
  }
  function maybeAuto(delay) {
    var why = autoBlocked(); window.PV187Auto = { blocked: why || null };
    if (why) return;
    setTimeout(function () { if (!autoBlocked()) doRefresh(true); }, delay);
  }
  window.PV187Refresh = { run: doRefresh, blocked: autoBlocked, render: render };

  // Label sections that Refresh never touches
  [["forecastAccuracy", "Forecast Accuracy: built-in snapshot (verified Nov 2026 runs). Refresh does not update this section."]].forEach(function (p) {
    var sec = $(p[0]); if (!sec) return;
    var h = sec.querySelector("h2"); var n = document.createElement("p"); n.className = "baked-note"; n.textContent = p[1];
    if (h && h.nextSibling) sec.insertBefore(n, h.nextSibling); else sec.appendChild(n);
  });
  try { render(); } catch (e) { console.warn("Data as of: " + e.message); }
  window.addEventListener("load", function () { try { render(); } catch (e) {} });
  function start() { maybeAuto(1500); }
  if (document.readyState === "complete") start(); else window.addEventListener("load", start);
})();
