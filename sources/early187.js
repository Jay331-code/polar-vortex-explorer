
// v1.8.7: the newest saved Refresh data (kept in this browser between sessions) is swapped in before the page draws.
// Saved data older than the data built into this file is ignored. Map slices are kept in IndexedDB (PV187DB).
window.PV187DB = (function () {
  function open() {
    return new Promise(function (res, rej) {
      if (!window.indexedDB) return rej(new Error("IndexedDB is not available"));
      var r; try { r = indexedDB.open("pv187", 1); } catch (e) { return rej(e); }
      r.onupgradeneeded = function () { r.result.createObjectStore("maps"); };
      r.onsuccess = function () { res(r.result); };
      r.onerror = function () { rej(r.error || new Error("IndexedDB open failed")); };
      r.onblocked = function () { rej(new Error("IndexedDB blocked")); };
    });
  }
  function tx(mode, fn) {
    return open().then(function (db) {
      return new Promise(function (res, rej) {
        var t = db.transaction("maps", mode), q = fn(t.objectStore("maps")), out;
        if (q) q.onsuccess = function () { out = q.result; };
        t.oncomplete = function () { db.close(); res(out); };
        t.onerror = t.onabort = function () { db.close(); rej(t.error || new Error("IndexedDB request failed")); };
      });
    });
  }
  function limit(p, ms) { return Promise.race([p, new Promise(function (_, rej) { setTimeout(function () { rej(new Error("saved maps timed out")); }, ms); })]); }
  return {
    put: function (v) { return limit(tx("readwrite", function (s) { return s.put(v, "gfs-live"); }), 8000); },
    get: function () { return limit(tx("readonly", function (s) { return s.get("gfs-live"); }), 5000); },
    clear: function () { return limit(tx("readwrite", function (s) { return s.delete("gfs-live"); }), 5000); }
  };
})();
window.PV187Clear = function () {
  try { localStorage.removeItem("pv187-live"); } catch (e) {}
  try { sessionStorage.removeItem("pv15-live"); } catch (e) {}
  try { return window.PV187DB.clear().catch(function () {}); } catch (e) { return Promise.resolve(); }
};
(function () {
  function rd(get) { try { return JSON.parse(get() || "null"); } catch (e) { return null; } }
  function ok(x) { return !!(x && x.series && x.series.length && x.init_utc && isFinite(Date.parse(x.init_utc))); }
  var a = rd(function () { return localStorage.getItem("pv187-live"); }), b = rd(function () { return sessionStorage.getItem("pv15-live"); });
  var live = ok(a) && ok(b) ? (Date.parse(b.init_utc) > Date.parse(a.init_utc) ? b : a) : ok(a) ? a : ok(b) ? b : null;
  window.__PV_STORE = null;
  if (!live) return;
  // v1.8.5 item 18 (Option B): a session saved before v1.8.5 without a complete heat-flux record is cleared
  var fluxOk = !!(live.flux && Array.isArray(live.flux.series) && live.flux.series.length && live.flux.cycle && live.flux.cycle.init_iso_utc);
  if (!live.ver && !fluxOk) {
    window.PV187Clear();
    window.__PV_LIVE_OLD = "Saved Refresh data came from an older version and was cleared. Click Refresh for the latest run.";
    return;
  }
  try {
    var pvEl = document.getElementById("pv-data"), vvEl = document.getElementById("pv-vertical");
    var pv = JSON.parse(pvEl.textContent);
    if (pv.cycle && Date.parse(live.init_utc) <= Date.parse(pv.cycle.init_iso_utc)) return;   // the built-in data is as new or newer
    window.__PV_STORE = live;
    pv.baked_cycle = pv.cycle;
    pv.cycle = { date: live.date, hour_utc: +live.cycle, label_utc: live.label_utc, label_ct: live.label_ct, init_iso_utc: live.init_utc };
    pv.series = live.series; pv.kpis = live.kpis;
    pv.fetched_at_ct = live.fetched_at_ct; pv.fetched_at_utc = live.fetched_at_utc;
    pv.source.base_url = "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs." + live.date + "/" + live.cycle + "/atmos";
    if (live.maps && pv.map_runs && pv.map_runs.gfs) {
      var ck = String(+live.cycle);
      window.__PV_MAPRUN_BAKED = { cycle: ck, rec: pv.map_runs.gfs[ck] || null };
      pv.map_runs.gfs[ck] = { init_utc: live.init_utc, init_ct: live.label_ct, date: live.date, cycle: live.cycle, live: true };
      window.__PV_LIVE_MAPS = live.maps.idb ? { idb: true, n: live.maps.n, init_utc: live.init_utc } : { b64: live.maps.b64, n: live.maps.n, z: live.maps.z || 0 };
    }
    pvEl.textContent = JSON.stringify(pv);
    if (live.vertical) {
      var vv = JSON.parse(vvEl.textContent);
      vv.cycle = pv.cycle; vv.u60_ms = live.vertical.u60_ms; vv.t_polar_c = live.vertical.t_polar_c; vv.t_anom_f0_c = live.vertical.t_anom_f0_c;
      vv.valid = live.vertical.valid; vv.fetched_at_ct = live.fetched_at_ct; vv.fetched_at_utc = live.fetched_at_utc;
      vv.source.base_url = pv.source.base_url;
      vvEl.textContent = JSON.stringify(vv);
    }
    window.__PV_LIVE = { label_utc: live.label_utc, label_ct: live.label_ct, fetched_at_ct: live.fetched_at_ct, fetched_at_utc: live.fetched_at_utc, parts: live.parts,
      download_mb: live.download_mb, seconds: live.seconds, requests: live.requests, notes: live.notes || [], flux: live.flux || null, ssw: live.ssw || null,
      init_utc: live.init_utc, saved: live === a ? "browser" : "tab" };
  } catch (e) {
    window.__PV_STORE = null;
    window.PV187Clear();
    window.__PV_LIVE_ERROR = "Saved live data could not be used (" + e.message + "). Showing the built-in data.";
  }
})();

