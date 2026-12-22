// v1.12.0 — Historical Polar Vortex Chart Mode (1958–2025 + NASA Ozone Watch)
(function () {
  var START = "1958-01-01";
  var R1_END = "2025-12-31";
  var HANDOFF = "2026-03-17"; // replaced from OZ.handoff_date when the NASA file provides one
  var END = R1_END;
  var STORE = "pv110-hist";
  var MPH = (window.PVU && PVU.F) || 2.23694;
  var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var SSW = [
    { id: "ssw2009", date: "2009-01-29", season: 2008, label: "Jan 2009", title: "Jump to Jan 29, 2009 peak reversal" },
    { id: "ssw2018", date: "2018-02-14", season: 2017, label: "Feb 2018", title: "Jump to Feb 14, 2018 peak reversal" },
    { id: "ssw2019", date: "2019-01-10", season: 2018, label: "Jan 2019", title: "Jump to Jan 10, 2019 peak reversal" },
    { id: "ssw2021", date: "2021-01-15", season: 2020, label: "Jan 2021", title: "Jump to Jan 15, 2021 peak reversal" },
    { id: "ssw2023", date: "2023-02-28", season: 2022, label: "Feb 2023", title: "Jump to Feb 28, 2023 peak reversal" }
  ];

  function $(id) { return document.getElementById(id); }
  function pad(n) { return String(n).padStart(2, "0"); }
  function ymdUTC(y, m, d) { return y + "-" + pad(m) + "-" + pad(d); }
  function parseYmd(s) {
    var p = String(s || "").split("-");
    return Date.UTC(+p[0], +p[1] - 1, +p[2]);
  }
  function addDays(s, n) {
    var t = parseYmd(s) + n * 86400000, d = new Date(t);
    return ymdUTC(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate());
  }
  function clampDate(s) {
    if (!s || s < START) return START;
    if (s > END) return END;
    return s;
  }
  function dayIndex(s) { return Math.round((parseYmd(s) - parseYmd(START)) / 86400000); }
  function dateAt(i) { return addDays(START, i); }
  function isWinterMonth(m) { return m === 11 || m === 12 || m <= 4; }
  function isUS() { return !window.PVU || !!PVU.mph; }
  function unit() { return isUS() ? "mph" : "m/s"; }
  function conv(u) {
    if (u == null || !isFinite(u)) return null;
    return isUS() ? u * MPH : u;
  }
  function fmtWind(u) {
    var x = conv(u);
    if (x == null) return "—";
    var s = Math.abs(x).toFixed(1);
    return (x < 0 && +s !== 0 ? "-" : "") + s + " " + unit();
  }
  function shortDate(iso) {
    var m = +String(iso).slice(5, 7), d = +String(iso).slice(8, 10);
    return MON[m - 1] + " " + d;
  }
  function longDate(iso) {
    return shortDate(iso) + ", " + String(iso).slice(0, 4);
  }
  function geosFrom() {
    return OZ && OZ.geos_fp_from ? OZ.geos_fp_from : "";
  }
  function sourceLabel(ds) {
    if (!ds) return "";
    if (ds <= R1_END) return "NCEP/NCAR Reanalysis 1";
    var geos = geosFrom();
    if (geos && ds >= geos) return "GEOS FP · NASA Ozone Watch";
    if (ds > R1_END) return "MERRA-2 · NASA Ozone Watch";
    return "";
  }
  function fullYearStart() {
    return (state.season + 1) + "-01-01";
  }
  function fullYearUnavailable() {
    return fullYearStart() > END;
  }
  function light() { return document.documentElement.getAttribute("data-theme") === "light"; }
  function reduced() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  var histEl = $("pv-hist"), pvEl = $("pv-data"), card = $("windCard");
  if (!histEl || !pvEl || !card) return;
  var HIST, PV;
  try { HIST = JSON.parse(histEl.textContent); PV = JSON.parse(pvEl.textContent); }
  catch (e) { return; }
  if (!HIST || !Array.isArray(HIST.u_ms) || HIST.u_ms.length !== HIST.n_days) return;
  if (HIST.end) R1_END = HIST.end;

  var OZ = null;
  var ozEl = $("pv-ozone");
  if (ozEl && ozEl.textContent && ozEl.textContent.trim() && ozEl.textContent.trim() !== "{}") {
    try {
      var parsedOz = JSON.parse(ozEl.textContent);
      if (parsedOz && Array.isArray(parsedOz.u_ms) && parsedOz.start && parsedOz.end && parsedOz.u_ms.length === parsedOz.n_days) {
        OZ = parsedOz;
      }
    } catch (e) { OZ = null; }
  }

  var U = HIST.u_ms.slice();
  if (OZ && OZ.end > R1_END) {
    var oz0 = dayIndex(OZ.start);
    var r1Last = dayIndex(R1_END);
    var appendFrom = 0;
    if (oz0 <= r1Last) appendFrom = r1Last - oz0 + 1;
    else if (oz0 > r1Last + 1) {
      for (var gap = r1Last + 1; gap < oz0; gap++) U.push(null);
    }
    for (var k = appendFrom; k < OZ.u_ms.length; k++) {
      var ozv = OZ.u_ms[k];
      U.push(typeof ozv === "number" && isFinite(ozv) ? ozv : null);
    }
    if (U.length === dayIndex(OZ.end) + 1) END = OZ.end;
    else { U = HIST.u_ms.slice(); END = R1_END; OZ = null; }
  }
  if (OZ && OZ.handoff_date && /^\d{4}-\d{2}-\d{2}$/.test(OZ.handoff_date)) HANDOFF = OZ.handoff_date;

  var CLIMO = PV.climo || {};
  var byMmdd = {};
  (function () {
    for (var i = 0; i < HIST.u_ms.length; i++) {
      var ds = dateAt(i), key = ds.slice(5);
      (byMmdd[key] || (byMmdd[key] = [])).push(HIST.u_ms[i]);
    }
  })();

  var state = {
    mode: "live",
    season: 2024,
    preset: "winter",
    from: "2024-11-01",
    to: "2025-04-30",
    date: "2024-11-01",
    speed: 1,
    playing: false,
    ssw: null
  };
  var chart = null, playTimer = null, dragging = false;

  function winterRange(startYear) {
    return { from: startYear + "-11-01", to: (startYear + 1) + "-04-30" };
  }
  function seasonForDate(s) {
    var y = +s.slice(0, 4), m = +s.slice(5, 7);
    if (m >= 11) return y;
    if (m <= 4) return y - 1;
    return y - 1;
  }
  function applyPreset() {
    if (state.preset === "winter") {
      var w = winterRange(state.season);
      state.from = w.from; state.to = w.to;
    } else if (state.preset === "year") {
      if (fullYearUnavailable()) {
        state.preset = "winter";
        var fallback = winterRange(state.season);
        state.from = fallback.from; state.to = fallback.to;
      } else {
        var y = state.season + 1;
        state.from = y + "-01-01"; state.to = y + "-12-31";
        if (state.from < START) state.from = START;
        if (state.to > END) state.to = END;
      }
    }
    state.from = clampDate(state.from);
    state.to = clampDate(state.to);
    if (state.from > state.to) { var tmp = state.from; state.from = state.to; state.to = tmp; }
    if (state.date < state.from || state.date > state.to) state.date = state.from;
  }
  function save() {
    try {
      sessionStorage.setItem(STORE, JSON.stringify({
        mode: state.mode, season: state.season, preset: state.preset,
        from: state.from, to: state.to, date: state.date, speed: state.speed, ssw: state.ssw
      }));
    } catch (e) {}
  }
  function restore() {
    try {
      var raw = sessionStorage.getItem(STORE);
      if (!raw) return;
      var o = JSON.parse(raw);
      if (o.mode === "hist" || o.mode === "live") state.mode = o.mode;
      if (o.season) state.season = +o.season;
      if (o.preset) state.preset = o.preset;
      if (o.from) state.from = clampDate(o.from);
      if (o.to) state.to = clampDate(o.to);
      if (o.date) state.date = clampDate(o.date);
      if (o.speed === 1 || o.speed === 2 || o.speed === 4) state.speed = o.speed;
      if (o.ssw) state.ssw = o.ssw;
    } catch (e) {}
  }

  function fillSeasons() {
    var sel = $("histSeason");
    if (!sel) return;
    sel.innerHTML = "";
    var endY = +END.slice(0, 4), endM = +END.slice(5, 7);
    var latest = endM >= 11 ? endY : endY - 1;
    var maxY = OZ ? Math.max(2024, latest) : 2024;
    for (var y = maxY; y >= 1958; y--) {
      var opt = document.createElement("option");
      opt.value = String(y);
      opt.textContent = y + "–" + String(y + 1).slice(2) + " Winter · Nov–Apr";
      sel.appendChild(opt);
    }
  }

  function syncInputs() {
    var from = $("histFrom"), to = $("histTo"), sel = $("histSeason");
    if (sel) sel.value = String(state.season);
    if (from) { from.min = START; from.max = END; from.value = state.from; from.setAttribute("value", state.from); }
    if (to) { to.min = START; to.max = END; to.value = state.to; to.setAttribute("value", state.to); }
    var custom = $("histCustom");
    if (custom) custom.classList.toggle("is-on", state.preset === "custom");
    ["winter", "year", "custom"].forEach(function (p) {
      var b = $("histPreset-" + p);
      if (!b) return;
      b.setAttribute("aria-pressed", state.preset === p ? "true" : "false");
      if (p === "year") {
        var blocked = fullYearUnavailable();
        b.disabled = blocked;
        b.title = blocked
          ? ("No " + (state.season + 1) + " days are in the archive yet. Full Year stays on the winter view.")
          : ("Show calendar year " + (state.season + 1));
      }
    });
    SSW.forEach(function (ev) {
      var b = $(ev.id);
      if (!b) return;
      var on = state.ssw === ev.date;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var speed = $("btnHistSpeed");
    if (speed) speed.textContent = state.speed + "×";
    var play = $("btnHistPlay");
    if (play) {
      play.setAttribute("aria-pressed", state.playing ? "true" : "false");
      play.textContent = state.playing ? "⏸" : "▶";
      play.setAttribute("aria-label", state.playing ? "Pause historical playback" : "Play historical playback");
    }
    var scrub = $("histScrub");
    if (scrub) {
      scrub.min = String(dayIndex(state.from));
      scrub.max = String(dayIndex(state.to));
      scrub.value = String(dayIndex(state.date));
    }
  }

  function percentile(u, key) {
    var samples = byMmdd[key] || [];
    if (!samples.length) return null;
    var n = samples.length, le = 0;
    for (var i = 0; i < n; i++) if (samples[i] <= u) le++;
    return { pct: Math.round(100 * le / n), n: n };
  }
  function ordinal(n) {
    var v = n % 100;
    if (v >= 11 && v <= 13) return n + "th";
    if (n % 10 === 1) return n + "st";
    if (n % 10 === 2) return n + "nd";
    if (n % 10 === 3) return n + "rd";
    return n + "th";
  }

  function updateReadout() {
    var i = dayIndex(state.date), u = U[i], m = +state.date.slice(5, 7);
    var has = u != null && isFinite(u);
    var d = new Date(parseYmd(state.date));
    var dateTxt = DAYS[d.getUTCDay()] + " " + MON[d.getUTCMonth()] + " " + d.getUTCDate() + ", " + d.getUTCFullYear();
    var winter = isWinterMonth(m);
    var reversal = has && winter && u < 0;
    var easterly = has && !winter && u < 0;
    var windEl = $("histWind"), pill = $("histStatus"), dateEl = $("histDate"), deltaEl = $("histDelta");
    var srcEl = $("histSource");
    if (dateEl) dateEl.textContent = dateTxt;
    if (windEl) {
      windEl.textContent = has ? fmtWind(u) : "—";
      windEl.classList.toggle("is-reversal", reversal);
    }
    if (pill) {
      pill.className = "hist-status";
      if (!has) { pill.textContent = "NO DATA"; }
      else if (reversal) { pill.textContent = "REVERSAL"; pill.classList.add("is-reversal"); }
      else if (easterly) { pill.textContent = "EASTERLY"; pill.classList.add("is-easterly"); }
      else { pill.textContent = u < 0 ? "EASTERLY" : "WESTERLY"; pill.classList.add(u < 0 ? "is-easterly" : "is-westerly"); }
    }
    if (srcEl) {
      var lab = sourceLabel(state.date);
      srcEl.textContent = lab;
      srcEl.classList.toggle("is-nasa", lab.indexOf("NASA") !== -1);
    }
    var c = CLIMO[state.date.slice(5)];
    var bits = [];
    if (!has) bits.push("No daily value");
    else if (c && typeof c.mean === "number") {
      var du = u - c.mean, ad = Math.abs(conv(du)).toFixed(1);
      if (+ad === 0) bits.push("near the 1958–2025 normal");
      else bits.push(ad + " " + unit() + (du < 0 ? " below" : " above") + " the 1958–2025 normal");
    }
    var pr = has ? percentile(u, state.date.slice(5)) : null;
    if (pr) bits.push(ordinal(pr.pct) + " percentile of " + pr.n + " years");
    if (deltaEl) deltaEl.textContent = bits.join(" · ");
  }

  function rangeDays() {
    var a = dayIndex(state.from), b = dayIndex(state.to), out = [];
    for (var i = a; i <= b; i++) out.push(i);
    return out;
  }
  function climoAt(i, field) {
    var key = dateAt(i).slice(5), c = CLIMO[key];
    return c && typeof c[field] === "number" ? conv(c[field]) : null;
  }

  function tickLabels(indices, chartWidth) {
    var phone = window.innerWidth <= 430;
    var minSep = 64;
    var maxN = Math.max(2, Math.floor((chartWidth || 320) / minSep));
    var labels = indices.map(function () { return ""; });
    if (!indices.length) return labels;
    var lastX = -1e9;
    var span = Math.max(1, indices.length - 1);
    function xOf(k) { return (k / span) * (chartWidth || 320); }
    function textFor(i, isEnd) {
      var ds = dateAt(i), m = +ds.slice(5, 7), d = +ds.slice(8, 10);
      if (phone) {
        // A short season that ends mid-month would otherwise repeat the month
        // ("Nov  Dec  Dec"). Keep the month on the 1st and date the last day.
        if (isEnd && d !== 1) return MON[m - 1] + " " + d;
        return MON[m - 1];
      }
      if (indices.length > 200) {
        // Long ranges label the 1st as "Dec 2026". The last day must not add a
        // second bare "Dec" beside that.
        if (isEnd && d !== 1) return MON[m - 1] + " " + d;
        return MON[m - 1] + (d === 1 ? " " + ds.slice(0, 4) : "");
      }
      return MON[m - 1] + " " + d;
    }
    var candidates = [];
    for (var k = 0; k < indices.length; k++) {
      var ds = dateAt(indices[k]);
      var d = +ds.slice(8, 10), m = +ds.slice(5, 7);
      if (k === 0 || k === indices.length - 1 || d === 1 || (phone && d === 1) || (!phone && (d === 1 || d === 15))) {
        candidates.push(k);
      }
    }
    if (candidates.indexOf(0) < 0) candidates.unshift(0);
    if (candidates.indexOf(indices.length - 1) < 0) candidates.push(indices.length - 1);
    var shown = 0;
    candidates.forEach(function (k) {
      var x = xOf(k);
      var isEnd = k === indices.length - 1;
      if (shown && x - lastX < minSep && !isEnd) return;
      var text = textFor(indices[k], isEnd);
      if (isEnd && shown) {
        for (var p = k - 1; p >= 0; p--) {
          if (!labels[p]) continue;
          if (labels[p] === text || x - lastX < minSep) labels[p] = "";
          break;
        }
      }
      if (!text) return;
      labels[k] = text;
      if (!(isEnd && x - lastX < minSep)) { lastX = x; shown++; }
    });
    if (shown > maxN + 2) {
      // already spaced by 64px; keep as is
    }
    return labels;
  }

  function themeColors() {
    var L = light();
    return {
      tick: L ? "#5d636c" : "#8A8F98",
      grid: L ? "rgba(0,0,0,0.06)" : "rgba(255,255,255,0.06)",
      band: L ? "rgba(17,20,24,0.08)" : "rgba(255,255,255,0.08)",
      mean: L ? "rgba(17,20,24,0.45)" : "rgba(238,243,248,0.48)",
      zero: "#F87171",
      cyan: "#38BDF8",
      play: L ? "#111418" : "#EDEFF2"
    };
  }

  function plateColor() {
    function parse(c) {
      var m = String(c || "").match(/rgba?\(([^)]+)\)/);
      if (!m) return null;
      var p = m[1].split(",").map(function (s) { return parseFloat(s); });
      if (p.length < 3 || p.some(function (n) { return !isFinite(n); })) return null;
      return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
    }
    var stack = [];
    var node = $("windCard") || document.body;
    while (node) {
      var parsed = parse(getComputedStyle(node).backgroundColor);
      if (parsed && parsed.a > 0.01) stack.push(parsed);
      if (parsed && parsed.a >= 0.99) break;
      node = node.parentElement;
    }
    if (!stack.length) return light() ? "#ffffff" : "#08090A";
    var acc = stack[stack.length - 1];
    for (var i = stack.length - 2; i >= 0; i--) {
      var s = stack[i], a = s.a;
      acc = {
        r: s.r * a + acc.r * (1 - a),
        g: s.g * a + acc.g * (1 - a),
        b: s.b * a + acc.b * (1 - a),
        a: 1
      };
    }
    function hex(v) {
      var h = Math.max(0, Math.min(255, Math.round(v))).toString(16);
      return h.length < 2 ? "0" + h : h;
    }
    return "#" + hex(acc.r) + hex(acc.g) + hex(acc.b);
  }

  function drawChip(ctx, text, x, baselineY, align, baseline, fill, plate) {
    ctx.save();
    ctx.font = "650 11px ui-sans-serif, system-ui, sans-serif";
    ctx.textAlign = align;
    ctx.textBaseline = baseline;
    var tw = ctx.measureText(text).width;
    var th = 12;
    var padX = 4, padY = 2;
    var left = align === "right" ? x - tw : align === "center" ? x - tw / 2 : x;
    var top = baseline === "bottom" ? baselineY - th : baseline === "middle" ? baselineY - th / 2 : baselineY;
    ctx.fillStyle = plate;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(left - padX, top - padY, tw + padX * 2, th + padY * 2, 4);
    else ctx.rect(left - padX, top - padY, tw + padX * 2, th + padY * 2);
    ctx.fill();
    ctx.fillStyle = fill;
    ctx.fillText(text, x, baselineY);
    ctx.restore();
    return tw;
  }

  var playheadPlugin = {
    id: "pvHistPlayhead",
    afterDraw: function (ch) {
      var xs = ch.scales.x, ys = ch.scales.y;
      if (!xs || !ys) return;
      var idx = dayIndex(state.date) - dayIndex(state.from);
      if (idx < 0) return;
      var x = xs.getPixelForValue(idx);
      var u = conv(U[dayIndex(state.date)]);
      var ctx = ch.ctx, col = themeColors();
      ctx.save();
      ctx.beginPath();
      ctx.strokeStyle = col.play;
      ctx.lineWidth = 1.2;
      ctx.moveTo(x, ys.top);
      ctx.lineTo(x, ys.bottom);
      ctx.stroke();
      if (u != null) {
        var y = ys.getPixelForValue(u);
        ctx.beginPath();
        ctx.fillStyle = u < 0 && isWinterMonth(+state.date.slice(5, 7)) ? "#F87171" : "#38BDF8";
        ctx.arc(x, y, 4.5, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
      if (0 >= ys.min && 0 <= ys.max) {
        var zy = ys.getPixelForValue(0);
        var plate = plateColor();
        var zeroText = "0 " + unit() + " REVERSAL";
        ctx.font = "650 11px ui-sans-serif, system-ui, sans-serif";
        var zeroW = ctx.measureText(zeroText).width;
        var above = zy - 4;
        var chipTop = above - 12 - 2;
        var baseline = "bottom";
        var chipY = above;
        if (chipTop < ys.top + 1) {
          baseline = "top";
          chipY = Math.min(ys.bottom - 14, zy + 4);
        }
        var chipX = xs.left + 8;
        if (chipX + zeroW + 8 > xs.right) chipX = Math.max(xs.left + 2, xs.right - zeroW - 8);
        drawChip(ctx, zeroText, chipX, chipY, "left", baseline, "#F87171", plate);
      }
      var hand = dayIndex(HANDOFF);
      var fromI = dayIndex(state.from), toI = dayIndex(state.to);
      if (hand >= fromI && hand <= toI) {
        var hx = xs.getPixelForValue(hand - fromI);
        ctx.save();
        ctx.setLineDash([2, 3]);
        ctx.strokeStyle = light() ? "rgba(122, 91, 46, 0.95)" : "rgba(243, 178, 103, 0.95)";
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(hx, ys.top);
        ctx.lineTo(hx, ys.bottom);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.font = "600 10px ui-sans-serif, system-ui, sans-serif";
        ctx.textBaseline = "top";
        var label = shortDate(HANDOFF);
        var tw = ctx.measureText(label).width;
        var gap = 6;
        var lx = hx - gap;
        ctx.textAlign = "right";
        if (lx - tw < xs.left + 2) {
          ctx.textAlign = "left";
          lx = Math.min(hx + gap, xs.right - tw - 2);
        }
        var plate = plateColor();
        var ly = ys.top + 3;
        ctx.lineJoin = "round";
        ctx.strokeStyle = plate;
        ctx.lineWidth = 3;
        ctx.strokeText(label, lx, ly);
        ctx.fillStyle = light() ? "#7a5b2e" : "#F3B267";
        ctx.fillText(label, lx, ly);
        ctx.restore();
      }
    }
  };

  function buildChart() {
    var canvas = $("windHistChart");
    if (!canvas || typeof Chart === "undefined") return;
    if (chart) { chart.destroy(); chart = null; }
    var indices = rangeDays();
    var col = themeColors();
    var labels = tickLabels(indices, canvas.parentNode ? canvas.parentNode.clientWidth : 320);
    var p10 = indices.map(function (i) { return climoAt(i, "p10"); });
    var p90 = indices.map(function (i) { return climoAt(i, "p90"); });
    var mean = indices.map(function (i) { return climoAt(i, "mean"); });
    var wind = indices.map(function (i) {
      return dateAt(i) > HANDOFF ? null : conv(U[i]);
    });
    var windNasa = indices.map(function (i) {
      return dateAt(i) < HANDOFF ? null : conv(U[i]);
    });
    chart = new Chart(canvas, {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          { label: "p10", data: p10, borderColor: "transparent", backgroundColor: "transparent", borderWidth: 0, pointRadius: 0, fill: false, tension: 0.15 },
          { label: "p10–p90", data: p90, borderColor: "transparent", backgroundColor: col.band, borderWidth: 0, pointRadius: 0, fill: "-1", tension: 0.15 },
          { label: "normal", data: mean, borderColor: col.mean, borderDash: [6, 4], borderWidth: 1.6, pointRadius: 0, fill: false, tension: 0.15 },
          {
            label: "u",
            data: wind,
            borderColor: col.cyan,
            borderWidth: 2,
            pointRadius: 0,
            fill: false,
            tension: 0.15,
            segment: {
              borderColor: function (ctx) {
                var y0 = ctx.p0.parsed.y, y1 = ctx.p1.parsed.y;
                if (y0 == null || y1 == null) return "#38BDF8";
                return (y0 < 0 || y1 < 0) ? "#F87171" : "#38BDF8";
              }
            }
          },
          {
            label: "u-nasa",
            data: windNasa,
            borderColor: col.cyan,
            borderWidth: 2,
            borderDash: [5, 4],
            pointRadius: 0,
            fill: false,
            tension: 0.15,
            spanGaps: false,
            segment: {
              borderColor: function (ctx) {
                var y0 = ctx.p0.parsed.y, y1 = ctx.p1.parsed.y;
                if (y0 == null || y1 == null) return "#38BDF8";
                return (y0 < 0 || y1 < 0) ? "#F87171" : "#38BDF8";
              }
            }
          },
          { label: "zero", data: indices.map(function () { return 0; }), borderColor: col.zero, borderWidth: 1.4, borderDash: [5, 4], pointRadius: 0, fill: false }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
        scales: {
          x: {
            grid: { color: col.grid },
            ticks: {
              color: col.tick, maxRotation: 0, autoSkip: false,
              callback: function (v, i) { return labels[i] || ""; }
            }
          },
          y: {
            grid: { color: col.grid },
            ticks: { color: col.tick, callback: function (v) { return v + " " + unit(); } }
          }
        }
      },
      plugins: [playheadPlugin]
    });
  }

  var listeners = [];
  function snapshot() {
    return {
      mode: state.mode,
      date: state.date,
      from: state.from,
      to: state.to,
      season: state.season,
      preset: state.preset,
      playing: state.playing,
      speed: state.speed,
      ssw: state.ssw
    };
  }
  function emit(source) {
    var snap = snapshot();
    snap.source = source || "chart";
    listeners.forEach(function (fn) {
      try { fn(snap); } catch (e) {}
    });
  }
  function setDate(s, keepSsw, source) {
    var next = clampDate(s);
    if ((next < state.from || next > state.to) && source === "hist3d") {
      state.preset = "custom";
      if (next < state.from) state.from = next;
      if (next > state.to) state.to = next;
      state.date = next;
      state.season = seasonForDate(state.date);
      state.ssw = null;
      refreshAll();
      emit(source);
      return;
    }
    state.date = next;
    if (state.date < state.from) state.date = state.from;
    if (state.date > state.to) state.date = state.to;
    if (!keepSsw) {
      var hit = SSW.filter(function (ev) { return ev.date === state.date; })[0];
      state.ssw = hit ? hit.date : null;
    }
    syncInputs();
    updateReadout();
    if (chart) chart.update("none");
    save();
    emit(source);
  }

  function refreshAll() {
    applyPreset();
    syncInputs();
    updateReadout();
    if (state.mode === "hist") buildChart();
    save();
    emit();
  }

  function setMode(mode) {
    state.mode = mode === "hist" ? "hist" : "live";
    card.classList.toggle("is-hist", state.mode === "hist");
    var liveBtn = $("btnWindLive"), histBtn = $("btnWindHist"), tag = $("windWinTag");
    if (liveBtn) liveBtn.setAttribute("aria-pressed", state.mode === "live" ? "true" : "false");
    if (histBtn) histBtn.setAttribute("aria-pressed", state.mode === "hist" ? "true" : "false");
    if (tag) tag.textContent = state.mode === "hist" ? ("1958–" + END.slice(0, 4)) : "16 days";
    if (state.mode === "hist") {
      stopPlay();
      refreshAll();
    } else {
      stopPlay();
      var live = window.Chart && Chart.getChart && Chart.getChart("windChart");
      if (live) try { live.resize(); } catch (e) {}
    }
    save();
    emit();
  }

  function stopPlay() {
    state.playing = false;
    if (playTimer) { clearInterval(playTimer); playTimer = null; }
    syncInputs();
    emit();
  }
  function step(dir) {
    var next = addDays(state.date, dir);
    if (next < state.from || next > state.to) { stopPlay(); return; }
    setDate(next);
  }
  function startPlay() {
    if (reduced()) { step(1); return; }
    state.playing = true;
    syncInputs();
    if (playTimer) clearInterval(playTimer);
    playTimer = setInterval(function () {
      if (state.date >= state.to) { stopPlay(); return; }
      step(1);
    }, Math.round(120 / state.speed));
    emit();
  }

  function pointerToDate(ev) {
    if (!chart) return;
    var rect = chart.canvas.getBoundingClientRect();
    var x = (ev.clientX != null ? ev.clientX : (ev.touches && ev.touches[0] && ev.touches[0].clientX)) - rect.left;
    var xs = chart.scales.x;
    var v = xs.getValueForPixel(x);
    var idx = Math.round(v);
    var days = rangeDays();
    if (idx < 0) idx = 0;
    if (idx > days.length - 1) idx = days.length - 1;
    setDate(dateAt(days[idx]));
  }

  function applyCustomFromInputs() {
    var fromEl = $("histFrom"), toEl = $("histTo");
    var a = clampDate(fromEl && fromEl.value ? fromEl.value : state.from);
    var b = clampDate(toEl && toEl.value ? toEl.value : state.to);
    if (a > b) { var t = a; a = b; b = t; }
    state.preset = "custom";
    state.from = a; state.to = b;
    if (state.date < state.from || state.date > state.to) state.date = state.from;
    state.ssw = null;
    if (fromEl) { fromEl.value = state.from; fromEl.setAttribute("value", state.from); }
    if (toEl) { toEl.value = state.to; toEl.setAttribute("value", state.to); }
    refreshAll();
  }

  function jumpSsw(ev) {
    state.mode = "hist";
    state.season = ev.season;
    state.preset = "winter";
    applyPreset();
    state.date = ev.date;
    state.ssw = ev.date;
    setMode("hist");
    setDate(ev.date, true);
  }

  function showRange(from, to, date, source) {
    stopPlay();
    state.mode = "hist";
    state.preset = "custom";
    state.from = clampDate(from);
    state.to = clampDate(to);
    if (state.from > state.to) { var swap = state.from; state.from = state.to; state.to = swap; }
    state.date = clampDate(date || state.from);
    if (state.date < state.from) state.date = state.from;
    if (state.date > state.to) state.date = state.to;
    state.ssw = null;
    state.season = seasonForDate(state.date);
    setMode("hist");
    setDate(state.date, true, source || "hist3d");
  }

  window.PVHist = {
    get: snapshot,
    setDate: function (s, source) { setDate(s, false, source || "hist3d"); },
    showRange: showRange,
    pause: function () { stopPlay(); },
    subscribe: function (fn) {
      listeners.push(fn);
      return function () {
        var i = listeners.indexOf(fn);
        if (i >= 0) listeners.splice(i, 1);
      };
    }
  };

  function syncLegend() {
    var solid = $("histLegendSolid");
    var dash = $("histLegendDash");
    var desc = $("windHistDesc");
    var geos = geosFrom();
    if (solid) solid.textContent = "Solid through " + longDate(HANDOFF);
    if (dash) {
      var bit = "NASA Ozone Watch";
      if (geos) bit += ": MERRA-2 through " + shortDate(addDays(geos, -1)) + ", GEOS FP from " + shortDate(geos);
      dash.textContent = bit;
    }
    if (desc) {
      desc.textContent = "Daily 60°N 10 hPa west-to-east wind. NOAA/NCEP–NCAR Reanalysis 1 covers 1958–2025. From January 2026 the series continues with NASA Ozone Watch, and the line turns dashed after " + longDate(HANDOFF) + ". Winter reversals (Nov–Apr) are marked REVERSAL; May–Oct easterlies are the usual summer flow.";
    }
  }

  function bind() {
    fillSeasons();
    restore();
    applyPreset();
    syncLegend();
    var liveBtn = $("btnWindLive"), histBtn = $("btnWindHist");
    if (liveBtn) liveBtn.addEventListener("click", function () { setMode("live"); });
    if (histBtn) histBtn.addEventListener("click", function () { setMode("hist"); });
    var sel = $("histSeason");
    if (sel) sel.addEventListener("change", function () {
      state.season = +sel.value;
      if (state.preset === "custom") state.preset = "winter";
      state.ssw = null;
      refreshAll();
    });
    ["winter", "year", "custom"].forEach(function (p) {
      var b = $("histPreset-" + p);
      if (!b) return;
      b.addEventListener("click", function () {
        if (p === "year" && fullYearUnavailable()) return;
        state.preset = p;
        state.ssw = null;
        if (p === "custom") {
          var custom = $("histCustom");
          if (custom) custom.classList.add("is-on");
          syncInputs();
          save();
          return;
        }
        refreshAll();
      });
    });
    var fromEl = $("histFrom"), toEl = $("histTo");
    if (fromEl) fromEl.addEventListener("change", applyCustomFromInputs);
    if (toEl) toEl.addEventListener("change", applyCustomFromInputs);
    SSW.forEach(function (ev) {
      var b = $(ev.id);
      if (b) b.addEventListener("click", function () { jumpSsw(ev); });
    });
    var prev = $("btnHistPrev"), next = $("btnHistNext"), play = $("btnHistPlay"), speed = $("btnHistSpeed");
    if (prev) prev.addEventListener("click", function () { stopPlay(); step(-1); });
    if (next) next.addEventListener("click", function () { stopPlay(); step(1); });
    if (play) play.addEventListener("click", function () {
      if (state.playing) stopPlay();
      else startPlay();
    });
    if (speed) speed.addEventListener("click", function () {
      state.speed = state.speed === 1 ? 2 : state.speed === 2 ? 4 : 1;
      if (state.playing) startPlay();
      else syncInputs();
      save();
    });
    var scrub = $("histScrub");
    if (scrub) scrub.addEventListener("input", function () { stopPlay(); setDate(dateAt(+scrub.value)); });
    var canvas = $("windHistChart");
    if (canvas) {
      canvas.addEventListener("pointerdown", function (ev) { dragging = true; canvas.setPointerCapture(ev.pointerId); pointerToDate(ev); });
      canvas.addEventListener("pointermove", function (ev) { if (dragging) pointerToDate(ev); });
      canvas.addEventListener("pointerup", function () { dragging = false; });
      canvas.addEventListener("pointercancel", function () { dragging = false; });
    }
    window.addEventListener("resize", function () { if (state.mode === "hist") buildChart(); });
    var obs = new MutationObserver(function () { if (state.mode === "hist") buildChart(); updateReadout(); });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    ["btnUnitMph", "btnUnitMs"].forEach(function (id) {
      var b = $(id);
      if (b) b.addEventListener("click", save);
    });
    setMode(state.mode);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
  else bind();
})();
