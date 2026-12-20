// ---- v1.9.0 refresh wiring: no auto-download on open; per-model cycle stamps ----
(function () {
  function $(id) { return document.getElementById(id); }
  var asOf = $("pvAsOf"), btn = $("btnRefresh"), back = $("btnBaked"), prog = $("pvRefreshProg"), st = $("pvRefreshStatus");
  if (!asOf || !btn) return;
  var PVd; try { PVd = JSON.parse($("pv-data").textContent); } catch (e) { return; }
  var cycles = {}; try { cycles = JSON.parse($("pv190-cycles").textContent); } catch (e) {}
  var live = window.__PV_LIVE;
  var AUTO_KEY = "pv187-auto", TRY_KEY = "pv187-try", RETRY_MIN = 30, IDLE_APPLY_S = 15;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function J(id) { try { return JSON.parse($(id).textContent); } catch (e) { return null; } }
  function ct(iso) {
    var d = new Date(iso); if (!iso || !isFinite(d.getTime())) return "";
    var p = {}; new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", hour12: true }).formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
    return p.weekday + " " + p.month + " " + p.day + ", " + p.hour + (p.minute !== "00" ? ":" + p.minute : "") + " " + p.dayPeriod + " CT";
  }
  function shortStamp(c) {
    if (!c || !c.init_iso_utc) return "";
    var d = new Date(c.init_iso_utc);
    var mo = d.getUTCMonth() + 1, da = d.getUTCDate(), hr = String(c.hour_utc != null ? c.hour_utc : d.getUTCHours()).padStart(2, "0");
    return mo + "/" + da + " " + hr + "Z";
  }
  function ageH(iso) { var t = Date.parse(iso); return isFinite(t) ? (Date.now() - t) / 3600e3 : NaN; }
  function ageTxt(h) { return !isFinite(h) ? "" : h < 48 ? Math.max(0, Math.round(h)) + " h old" : Math.floor(h / 24) + " days old"; }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  function cycleStampRow() {
    var parts = [];
    ["gfs", "ifs", "aifs", "gefs"].forEach(function (k) {
      var c = cycles[k];
      if (!c) return;
      var label = k === "ifs" ? "IFS" : k === "aifs" ? "AIFS" : k === "gefs" ? "GEFS" : "GFS";
      var fb = c.fallback ? " *" : "";
      parts.push('<span class="pv190-cycle" title="' + esc((c.label_utc || "") + fb) + '">' + label + " " + esc(shortStamp(c)) + fb + "</span>");
    });
    return parts.length ? '<div class="pv190-cycles">' + parts.join("") + "</div>" : "";
  }

  function render() {
    var main = PVd.cycle.init_iso_utc, hm = ageH(main);
    asOf.title = "GFS run " + PVd.cycle.label_utc + " · " + PVd.cycle.label_ct;
    asOf.innerHTML = '<b class="' + (hm > 48 ? "pv187-old" : "") + '">Data as of GFS ' + esc(ct(main)) + "</b> · " + esc(ageTxt(hm)) +
      ' · <span class="src baked">built-in snapshot (GitHub Actions)</span>' + cycleStampRow();
  }

  if (live) {
    back.hidden = false;
    st.textContent = "Showing NOAA data saved in this browser (" + live.download_mb.toFixed(1) + " MB, fetched " + live.fetched_at_ct + ").";
  } else if (window.__PV_LIVE_ERROR) { st.textContent = window.__PV_LIVE_ERROR; st.classList.add("err"); }
  else { st.textContent = "Built-in data from NOAA/ECMWF open data (refreshed by GitHub Actions). Press Refresh from NOAA only when you want live GFS/GEFS in this browser."; }

  var autoOn = lsGet(AUTO_KEY) === "on";
  var lab = document.createElement("label"); lab.className = "pv187-auto"; lab.title = "Off by default in v1.9. When on, checks NOAA on open and may download ~105 MB.";
  lab.innerHTML = '<input type="checkbox" id="chkAutoRefresh"> Update automatically';
  back.parentNode.insertBefore(lab, back.nextSibling);
  var chk = $("chkAutoRefresh"); chk.checked = autoOn;
  chk.addEventListener("change", function () { autoOn = chk.checked; lsSet(AUTO_KEY, autoOn ? "on" : "off"); });

  btn.title = "Download the newest NOAA GFS/GEFS data now (~105 MB). Only runs when you click — not on page open.";
  btn.textContent = "Refresh GFS now";

  back.addEventListener("click", function () {
    try { sessionStorage.setItem("pv187-noauto", "1"); } catch (e) {}
    Promise.resolve(window.PV187Clear && PV187Clear()).then(function () { location.reload(); });
  });

  async function pvDeflate(u8) { if (typeof CompressionStream !== "function") return { z: 0, b: u8 }; return { z: 1, b: new Uint8Array(await new Response(new Blob([u8]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer()) }; }
  function b64(u8) { var s = "", CH = 0x8000; for (var i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH)); return btoa(s); }

  async function save(out) {
    var store = { ver: "1.9.0", date: out.date, cycle: out.cycle, init_utc: out.init_utc, label_utc: out.label_utc, label_ct: out.label_ct,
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
    try { localStorage.setItem("pv187-live", JSON.stringify(store)); } catch (e) { sessionStorage.setItem("pv15-live", JSON.stringify(store)); }
    return "browser";
  }
  function applyNow() { try { sessionStorage.setItem("pv16-scroll", String(window.scrollY)); } catch (e) {} location.reload(); }

  var busy = false;
  btn.addEventListener("click", function () { doRefresh(false); });

  async function doRefresh(manual) {
    if (busy || !window.PVRefresh || !window.PVGrib2) return;
    busy = true; btn.disabled = true; prog.hidden = false; prog.value = 0; st.classList.remove("err");
    var forced = (location.search.match(/[?&]refreshCycle=(\d{8})(\d{2})/) || null);
    try {
      var gasCfg = J("pv18-gas");
      var out = await PVRefresh.run({ decode: PVGrib2.decode, cycle: forced ? { date: forced[1], cycle: forced[2] } : null, gas: gasCfg, gefs: true,
        onProgress: function (t, f) { st.textContent = t; prog.value = f; } });
      await save(out);
      prog.hidden = true;
      st.textContent = "Done: " + out.download_mb.toFixed(1) + " MB. Redrawing…";
      applyNow();
    } catch (e) {
      busy = false; prog.hidden = true; btn.disabled = false;
      st.classList.add("err");
      st.textContent = "Refresh did not finish (" + (e && e.message ? e.message : e) + ").";
    }
  }

  window.PV187Refresh = { run: doRefresh, render: render };
  try { render(); } catch (e) { console.warn("Data as of: " + e.message); }
  window.addEventListener("load", function () { try { render(); } catch (e) {} });
  // v1.9.0: never auto-download NOAA on page open (manual Refresh GFS now only).
})();