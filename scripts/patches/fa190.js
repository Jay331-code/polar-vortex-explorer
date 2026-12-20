// v1.9.0 — dynamic Forecast Accuracy UI (injected after summary scalars)
(function () {
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  const vw = FA.verification_window || {};
  const startIso = vw.start_utc || "";
  const endIso = vw.end_utc || "";
  function fmtWin(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
    return new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", month: "short", day: "numeric", year: "numeric" }).format(d);
  }
  const winLabel = (startIso && endIso) ? (fmtWin(startIso) + "–" + fmtWin(endIso)) : "recent verifying mornings";
  var faRuns = FA.runs || [];
  const latestFour = faRuns.slice().sort(function (a, b) {
    return Date.parse(b.init_utc) - Date.parse(a.init_utc);
  }).slice(0, 4);
  const latestSet = {};
  latestFour.forEach(function (r) { latestSet[r.init_utc] = true; });
  var RUN_COLORS = {};
  const palette = ["#5ec8e8", "#60a5fa", "#fbbf24", "#f472b6", "#f3b267", "#c084fc", "#7ee0a8", "#fb7185", "#93c5fd"];
  faRuns.forEach(function (r, i) { RUN_COLORS[r.label] = palette[i % palette.length]; });
  var DEFAULT_ON = {};
  faRuns.forEach(function (r) { DEFAULT_ON[r.label] = !!latestSet[r.init_utc]; });
  if (!Object.keys(DEFAULT_ON).some(function (k) { return DEFAULT_ON[k]; })) {
    faRuns.slice(-4).forEach(function (r) { DEFAULT_ON[r.label] = true; });
  }
  function spreadAtNear(dayOffset) {
    const target = new Date(endIso || Date.now());
    if (!Number.isNaN(target.getTime())) {
      target.setUTCDate(target.getUTCDate() + dayOffset);
      const prefix = target.toISOString().slice(0, 10);
      const rows = FA.shift_table || [];
      for (let i = 0; i < rows.length; i++) {
        if ((rows[i].valid_utc || "").indexOf(prefix) === 0) return rows[i].run_spread_ms;
      }
    }
    return null;
  }
  document.querySelectorAll("#forecastAccuracy .desc").forEach(function (p) {
    if (p.textContent.indexOf("dProg/dt") >= 0 || p.textContent.indexOf("Run-to-run") >= 0) {
      p.textContent = "The table below compares the four most recent consecutive GFS runs at the same valid times (dProg/dt). A tight cluster means the forecast has been stable; a growing spread means later days are less settled.";
    }
  });
  if ($("faMae3Alt")) $("faMae3Alt").textContent = "From " + n3 + " verifying 00Z mornings (" + winLabel + ").";
  if ($("faMae7Alt")) $("faMae7Alt").textContent = "From " + n7 + " verifying 00Z mornings (" + winLabel + ").";
  let takeaway = "Over the last " + (FA.analyses ? FA.analyses.length : n3) +
    " verifying mornings (" + winLabel + "), NOAA's GFS average miss was " +
    fmtMs(mae7, 2) + " m/s at the 7-day lead (n = " + n7 + ") and " +
    fmtMs(mae3, 2) + " m/s at the 3-day lead (n = " + n3 + ").";
  if (mae10 !== null && mae10 !== undefined) {
    takeaway += " At 10 days the average miss is " + fmtMs(mae10, 2) + " m/s (n = " + n10 + ").";
  }
  const spreadD5 = spreadAtNear(5);
  const spreadD10 = spreadAtNear(10);
  if (spreadD5 != null && spreadD10 != null && latestFour.length) {
    takeaway += " The latest four runs stay within " + fmtMs(spreadD5, 2) + " m/s of each other around day 5, widening to " + fmtMs(spreadD10, 2) + " m/s by day 10.";
  }
  takeaway += " Treat the 7-day vortex forecast with reasonable confidence; treat 10 days as a rough guide only.";
  if ($("faTakeaway")) $("faTakeaway").textContent = takeaway;
  const metricsDyn = FA.metrics_by_lead || [];
  if ($("faErrDesc")) $("faErrDesc").textContent = "Mean Absolute Error (MAE) is the average size of the miss, ignoring the sign. Bias is the average signed miss. Each lead was scored on " +
    (metricsDyn[0] ? metricsDyn[0].n : n3) + " verifying 00Z mornings from " + winLabel + ".";
  const shiftCols = latestFour.map(function (r) { return r.init_utc; });
  const headRow = document.querySelector("#faShiftTable thead tr");
  if (headRow && shiftCols.length) {
    headRow.innerHTML = '<th scope="col">Valid time</th>' +
      shiftCols.map(function (init) {
        const r = faRuns.filter(function (x) { return x.init_utc === init; })[0];
        return '<th scope="col">' + (r ? esc(r.label) : utcZ(init)) + "</th>";
      }).join("") + '<th scope="col">Run spread</th>';
  }
  const tbodyFa = document.querySelector("#faShiftTable tbody");
  if (tbodyFa) {
    tbodyFa.textContent = "";
    const minValid = shiftCols.length ? shiftCols[shiftCols.length - 1] : "";
    (FA.shift_table || []).forEach(function (row) {
      if (minValid && row.valid_utc <= minValid) return;
      if (!row.forecasts || !Object.keys(row.forecasts).length) return;
      const tr = document.createElement("tr");
      const tdTime = document.createElement("td");
      tdTime.innerHTML = "<div>" + utcZ(row.valid_utc) + '</div><div class="fa-muted">' + formatCt(row.valid_utc, true) + "</div>";
      tr.appendChild(tdTime);
      shiftCols.forEach(function (init) {
        const td = document.createElement("td");
        const f = row.forecasts && row.forecasts[init];
        td.textContent = f ? (window.PVU ? PVU.t(f.u_ms) : fmtMs(f.u_ms, 2)) : "—";
        if (!f) td.className = "fa-muted";
        tr.appendChild(td);
      });
      const tdSpread = document.createElement("td");
      if (row.run_spread_ms == null) { tdSpread.textContent = "—"; tdSpread.className = "fa-muted"; }
      else {
        tdSpread.textContent = window.PVU ? PVU.t(row.run_spread_ms) : fmtMs(row.run_spread_ms, 2);
        tdSpread.className = row.run_spread_ms >= 1.5 ? "fa-spread" : "fa-tight";
      }
      tr.appendChild(tdSpread);
      tbodyFa.appendChild(tr);
    });
  }
  window.__FA190 = { RUN_COLORS: RUN_COLORS, DEFAULT_ON: DEFAULT_ON, winLabel: winLabel, n3: n3 };
})();
    var RUN_COLORS = window.__FA190.RUN_COLORS;
    var DEFAULT_ON = window.__FA190.DEFAULT_ON;