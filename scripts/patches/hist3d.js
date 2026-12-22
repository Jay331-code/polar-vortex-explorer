// v1.11.0 — on-demand 3D playback of real Reanalysis 1 polar-vortex events.
// Bundles live in data/historical-3d/ and are fetched only after an event is chosen.
(function () {
  var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var TMP_STOPS = [
    { t: 0.00, c: [16, 8, 56] }, { t: 0.12, c: [38, 30, 150] }, { t: 0.24, c: [30, 84, 210] },
    { t: 0.34, c: [22, 140, 235] }, { t: 0.42, c: [20, 190, 220] }, { t: 0.49, c: [40, 200, 160] },
    { t: 0.56, c: [110, 205, 90] }, { t: 0.63, c: [200, 215, 60] }, { t: 0.70, c: [250, 200, 60] },
    { t: 0.77, c: [248, 150, 50] }, { t: 0.85, c: [230, 90, 50] }, { t: 0.93, c: [200, 40, 60] },
    { t: 1.00, c: [140, 20, 70] }
  ];
  var DIVERGE_STOPS = [
    { t: 0.00, c: [20, 70, 180] }, { t: 0.25, c: [80, 150, 220] }, { t: 0.50, c: [18, 20, 28] },
    { t: 0.75, c: [210, 110, 70] }, { t: 1.00, c: [180, 28, 36] }
  ];
  var TW = 1024, TH = 512;
  var card = document.getElementById("hist3dCard");
  var canvas = document.getElementById("hist3dCanvas");
  if (!card || !canvas) return;

  function $(id) { return document.getElementById(id); }
  function us() { return !window.PVU || !!PVU.mph; }
  function reduced() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function pretty(iso) {
    var p = String(iso || "").split("-");
    if (p.length < 3) return "";
    var dt = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]));
    return DAYS[dt.getUTCDay()] + " " + MON[dt.getUTCMonth()] + " " + dt.getUTCDate() + ", " + dt.getUTCFullYear();
  }
  function lerpColor(stops, t) {
    t = clamp(t, 0, 1);
    var a = stops[0], b = stops[stops.length - 1], i, u;
    for (i = 0; i < stops.length - 1; i++) {
      if (t >= stops[i].t && t <= stops[i + 1].t) { a = stops[i]; b = stops[i + 1]; break; }
    }
    u = (t - a.t) / ((b.t - a.t) || 1);
    return [
      Math.round(a.c[0] + (b.c[0] - a.c[0]) * u),
      Math.round(a.c[1] + (b.c[1] - a.c[1]) * u),
      Math.round(a.c[2] + (b.c[2] - a.c[2]) * u)
    ];
  }
  function fmtTempC(c) {
    if (!isFinite(c)) return "—";
    return us() ? (c * 1.8 + 32).toFixed(1) + " °F" : c.toFixed(1) + " °C";
  }
  function fmtDeltaC(c) {
    if (!isFinite(c)) return "—";
    var v = us() ? c * 1.8 : c, n = Math.abs(v).toFixed(1);
    return (Math.abs(v) < 0.05 ? "" : v < 0 ? "−" : "+") + n + " " + (us() ? "°F" : "°C");
  }
  function fmtH(m) {
    if (!isFinite(m)) return "—";
    return us() ? (m / 1609.344).toFixed(2) + " mi" : (m / 1000).toFixed(2) + " km";
  }

  var catalog = [];
  try {
    var node = $("pv-hist3d-catalog");
    catalog = node ? (JSON.parse(node.textContent).events || []) : [];
  } catch (e) { catalog = []; }
  var byId = {};
  catalog.forEach(function (ev) { byId[ev.id] = ev; });

  var STORE = "pv111-hist3d";
  var field = "t10";
  var speed = 1;
  var loadGen = 0;
  var playing = false;
  var playTimer = null;
  var loaded = null;
  var frame = 0;
  var inRange = false;
  var shownDate = "";
  var zoom = 1;
  var viewLat = 62;
  var viewLon = -40;
  var cache = {};
  var inflight = {};
  var texKey = "";
  var drag = null;
  var horiz = false;

  var tex = document.createElement("canvas");
  tex.width = TW;
  tex.height = TH;
  var texCtx = tex.getContext("2d", { willReadFrequently: true });

  var gl = null;
  var program = null;
  var bufPos = null;
  var bufUv = null;
  var bufIdx = null;
  var nIdx = 0;
  var texId = null;
  var uni = {};
  var mode2d = false;

  function basis(latDeg, lonDeg) {
    var lat = latDeg * Math.PI / 180, lon = lonDeg * Math.PI / 180;
    var d = [Math.cos(lat) * Math.sin(lon), Math.sin(lat), Math.cos(lat) * Math.cos(lon)];
    var up = [-Math.sin(lat) * Math.sin(lon), Math.cos(lat), -Math.sin(lat) * Math.cos(lon)];
    var right = [
      up[1] * d[2] - up[2] * d[1],
      up[2] * d[0] - up[0] * d[2],
      up[0] * d[1] - up[1] * d[0]
    ];
    return { right: right, up: up, d: d };
  }

  function shader(type, src) {
    var sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh) || "shader");
    return sh;
  }

  function initGL() {
    gl = canvas.getContext("webgl", { alpha: true, antialias: true, preserveDrawingBuffer: true });
    if (!gl) throw new Error("no webgl");
    var vs = shader(gl.VERTEX_SHADER, [
      "attribute vec3 aPos;",
      "attribute vec2 aUv;",
      "uniform mat3 uRot;",
      "uniform float uZoom;",
      "varying vec2 vUv;",
      "varying vec3 vView;",
      "void main() {",
      "  vec3 p = uRot * aPos;",
      "  vView = p;",
      "  vUv = aUv;",
      "  gl_Position = vec4(p.xy * uZoom, p.z * 0.2, 1.0);",
      "}"
    ].join("\n"));
    var fs = shader(gl.FRAGMENT_SHADER, [
      "precision mediump float;",
      "varying vec2 vUv;",
      "varying vec3 vView;",
      "uniform sampler2D uTex;",
      "void main() {",
      "  vec3 col = texture2D(uTex, vUv).rgb;",
      "  if (vView.z < 0.0) discard;",
      "  vec3 n = normalize(vView);",
      "  float shade = 0.84 + 0.16 * max(dot(n, normalize(vec3(-0.35, 0.5, 0.8))), 0.0);",
      "  float rim = pow(1.0 - clamp(n.z, 0.0, 1.0), 3.0);",
      "  gl_FragColor = vec4(col * shade + vec3(0.37, 0.78, 0.91) * rim * 0.20, 1.0);",
      "}"
    ].join("\n"));
    program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.bindAttribLocation(program, 0, "aPos");
    gl.bindAttribLocation(program, 1, "aUv");
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || "link");
    uni.rot = gl.getUniformLocation(program, "uRot");
    uni.zoom = gl.getUniformLocation(program, "uZoom");
    uni.tex = gl.getUniformLocation(program, "uTex");
    var stacks = 64, slices = 128;
    var pos = [], uv = [], idx = [], i, j, lat, lon, phi, lam;
    for (i = 0; i <= stacks; i++) {
      lat = 90 - (i / stacks) * 180;
      phi = lat * Math.PI / 180;
      for (j = 0; j <= slices; j++) {
        lon = (j / slices) * 360;
        lam = lon * Math.PI / 180;
        pos.push(Math.cos(phi) * Math.sin(lam), Math.sin(phi), Math.cos(phi) * Math.cos(lam));
        uv.push(j / slices, 1 - i / stacks);
      }
    }
    for (i = 0; i < stacks; i++) {
      for (j = 0; j < slices; j++) {
        var a = i * (slices + 1) + j;
        idx.push(a, a + slices + 1, a + 1, a + 1, a + slices + 1, a + slices + 2);
      }
    }
    bufPos = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, bufPos);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pos), gl.STATIC_DRAW);
    bufUv = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, bufUv);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(uv), gl.STATIC_DRAW);
    bufIdx = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bufIdx);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(idx), gl.STATIC_DRAW);
    nIdx = idx.length;
    texId = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texId);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 1);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  }

  try { initGL(); }
  catch (e) { mode2d = true; gl = null; }

  function banner(text) {
    var el = $("hist3dBanner");
    if (!el) return;
    if (!text) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false;
    el.textContent = text;
  }

  function scaleSpec() {
    var enc = loaded && loaded.fields;
    if (field === "hgt10") {
      var h = enc && enc.hgt10;
      var min = h && isFinite(h.p01) ? h.p01 : 28000;
      var max = h && isFinite(h.p99) ? h.p99 : 32000;
      if (!(max > min)) { min = 28000; max = 32000; }
      return { min: min, max: max, stops: TMP_STOPS, kind: "hgt", title: "Height" };
    }
    if (field === "t850") {
      return { min: -20, max: 20, stops: DIVERGE_STOPS, kind: "anom", title: "Cold air" };
    }
    return { min: -90, max: -20, stops: TMP_STOPS, kind: "temp", title: "Temperature" };
  }

  function displaySample(kelvinOrMeters) {
    var spec = scaleSpec();
    var v = kelvinOrMeters;
    if (spec.kind === "temp") v = kelvinOrMeters - 273.15;
    var t = (v - spec.min) / ((spec.max - spec.min) || 1);
    return lerpColor(spec.stops, t);
  }

  function sampleGrid(arr, lat, lon) {
    var nlat = loaded.grid.nlat, nlon = loaded.grid.nlon;
    lon = ((lon % 360) + 360) % 360;
    var fy = (loaded.grid.lat0 - lat) / Math.abs(loaded.grid.dlat);
    var fx = lon / loaded.grid.dlon;
    var y0 = clamp(Math.floor(fy), 0, nlat - 1);
    var y1 = clamp(y0 + 1, 0, nlat - 1);
    var x0 = ((Math.floor(fx) % nlon) + nlon) % nlon;
    var x1 = (x0 + 1) % nlon;
    var ty = clamp(fy - Math.floor(fy), 0, 1), tx = fx - Math.floor(fx);
    return arr[y0 * nlon + x0] * (1 - tx) * (1 - ty) + arr[y0 * nlon + x1] * tx * (1 - ty) +
      arr[y1 * nlon + x0] * (1 - tx) * ty + arr[y1 * nlon + x1] * tx * ty;
  }

  function fieldArray() {
    if (!loaded || !inRange) return null;
    var fr = loaded.frames[frame];
    if (!fr) return null;
    if (field === "t850") {
      if (!fr.t850a) fr.t850a = zonalAnom(fr.t850);
      return fr.t850a;
    }
    return fr[field];
  }

  function zonalAnom(arr) {
    var nlat = loaded.grid.nlat, nlon = loaded.grid.nlon, out = new Float32Array(arr.length), y, x, s;
    for (y = 0; y < nlat; y++) {
      s = 0;
      for (x = 0; x < nlon; x++) s += arr[y * nlon + x];
      s /= nlon;
      for (x = 0; x < nlon; x++) out[y * nlon + x] = arr[y * nlon + x] - s;
    }
    return out;
  }

  function capMean(arr) {
    var nlat = loaded.grid.nlat, nlon = loaded.grid.nlon, s = 0, w = 0, y, x, lat, wt, row;
    for (y = 0; y < nlat; y++) {
      lat = loaded.grid.lat0 + y * loaded.grid.dlat;
      if (lat < 60) continue;
      wt = Math.max(0.02, Math.cos(lat * Math.PI / 180));
      row = 0;
      for (x = 0; x < nlon; x++) row += arr[y * nlon + x];
      s += (row / nlon) * wt;
      w += wt;
    }
    return w ? s / w : NaN;
  }

  function drawCoasts() {
    var coasts = window.__PVMAP && __PVMAP.coast;
    if (!coasts || !coasts.length) return;
    texCtx.save();
    texCtx.strokeStyle = "rgba(237,239,242,0.62)";
    texCtx.lineWidth = 1.1;
    texCtx.beginPath();
    for (var s = 0; s < coasts.length; s++) {
      var line = coasts[s];
      if (!line || line.length < 2) continue;
      var pen = false;
      for (var k = 0; k < line.length; k++) {
        var pt = line[k];
        if (!pt || pt.length < 2 || !isFinite(pt[0]) || !isFinite(pt[1])) { pen = false; continue; }
        if (k > 0 && Math.abs(line[k - 1][0] - pt[0]) > 180) pen = false;
        var x = (((pt[0] % 360) + 360) % 360) / 360 * TW;
        var y = (90 - pt[1]) / 180 * TH;
        if (!pen) { texCtx.moveTo(x, y); pen = true; }
        else texCtx.lineTo(x, y);
      }
    }
    texCtx.stroke();
    texCtx.restore();
  }

  function drawGraticule() {
    texCtx.save();
    texCtx.strokeStyle = "rgba(255,255,255,0.16)";
    texCtx.lineWidth = 1;
    texCtx.beginPath();
    for (var lon = 0; lon < 360; lon += 30) {
      var x = lon / 360 * TW;
      texCtx.moveTo(x, 0);
      texCtx.lineTo(x, TH);
    }
    for (var lat = -60; lat <= 60; lat += 30) {
      var y = (90 - lat) / 180 * TH;
      texCtx.moveTo(0, y);
      texCtx.lineTo(TW, y);
    }
    texCtx.stroke();
    texCtx.strokeStyle = "rgba(94,200,232,0.95)";
    texCtx.lineWidth = 2;
    texCtx.beginPath();
    var y60 = (90 - 60) / 180 * TH;
    texCtx.moveTo(0, y60);
    texCtx.lineTo(TW, y60);
    texCtx.stroke();
    texCtx.restore();
  }

  function paintTexture() {
    var spec = scaleSpec();
    var arr = fieldArray();
    var img = texCtx.createImageData(TW, TH);
    var data = img.data;
    var y, x, lat, lon, v, c, o;
    for (y = 0; y < TH; y++) {
      lat = 90 - (y + 0.5) / TH * 180;
      for (x = 0; x < TW; x++) {
        lon = (x + 0.5) / TW * 360;
        o = (y * TW + x) * 4;
        if (!arr) {
          var shade = 28 + Math.round(18 * Math.max(0, lat) / 90);
          data[o] = 10; data[o + 1] = 18 + shade / 4; data[o + 2] = 36 + shade / 3; data[o + 3] = 255;
          continue;
        }
        v = sampleGrid(arr, lat, lon);
        if (spec.kind === "temp") v = v - 273.15;
        c = lerpColor(spec.stops, (v - spec.min) / ((spec.max - spec.min) || 1));
        data[o] = c[0]; data[o + 1] = c[1]; data[o + 2] = c[2]; data[o + 3] = 255;
      }
    }
    texCtx.putImageData(img, 0, 0);
    drawGraticule();
    try { drawCoasts(); } catch (e) {}
    if (gl && texId) {
      gl.bindTexture(gl.TEXTURE_2D, texId);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, tex);
    }
  }

  function renderGL() {
    var b = basis(viewLat, viewLon);
    var m = new Float32Array([
      b.right[0], b.up[0], b.d[0],
      b.right[1], b.up[1], b.d[1],
      b.right[2], b.up[2], b.d[2]
    ]);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(program);
    gl.uniformMatrix3fv(uni.rot, false, m);
    gl.uniform1f(uni.zoom, zoom);
    gl.uniform1i(uni.tex, 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texId);
    gl.bindBuffer(gl.ARRAY_BUFFER, bufPos);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, bufUv);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bufIdx);
    gl.drawElements(gl.TRIANGLES, nIdx, gl.UNSIGNED_SHORT, 0);
  }

  function render2d() {
    var s = canvas.width, ctx = canvas.getContext("2d");
    if (!ctx) return;
    var pix = texCtx.getImageData(0, 0, TW, TH).data;
    var out = ctx.createImageData(s, s);
    var b = basis(viewLat, viewLon);
    var y, x, nx, ny, nz, r2, wx, wy, wz, lat, lon, u, v, tx, ty, p, o, shade;
    for (y = 0; y < s; y++) {
      ny = (1 - (y + 0.5) / s * 2) / zoom;
      for (x = 0; x < s; x++) {
        nx = ((x + 0.5) / s * 2 - 1) / zoom;
        o = (y * s + x) * 4;
        r2 = nx * nx + ny * ny;
        if (r2 > 1) { out.data[o + 3] = 0; continue; }
        nz = Math.sqrt(1 - r2);
        wx = nx * b.right[0] + ny * b.up[0] + nz * b.d[0];
        wy = nx * b.right[1] + ny * b.up[1] + nz * b.d[1];
        wz = nx * b.right[2] + ny * b.up[2] + nz * b.d[2];
        lat = Math.asin(clamp(wy, -1, 1));
        lon = Math.atan2(wx, wz);
        if (lon < 0) lon += Math.PI * 2;
        u = lon / (Math.PI * 2);
        v = 0.5 - lat / Math.PI;
        tx = Math.min(TW - 1, Math.max(0, Math.floor(u * TW)));
        ty = Math.min(TH - 1, Math.max(0, Math.floor(v * TH)));
        p = (ty * TW + tx) * 4;
        shade = 0.84 + 0.16 * nz;
        out.data[o] = pix[p] * shade;
        out.data[o + 1] = pix[p + 1] * shade;
        out.data[o + 2] = pix[p + 2] * shade;
        out.data[o + 3] = 255;
      }
    }
    ctx.putImageData(out, 0, 0);
  }

  function drawScale() {
    var spec = scaleSpec();
    var bar = $("hist3dScaleCanvas");
    var ticks = $("hist3dTicks");
    var title = $("hist3dScaleTitle");
    var scale = $("hist3dScale");
    if (!bar || !ticks || !title) return;
    horiz = window.matchMedia("(max-width: 800px)").matches;
    if (scale) scale.classList.toggle("is-h", horiz);
    title.textContent = spec.title;
    var w = horiz ? Math.max(180, Math.floor(($("hist3dStage") || card).clientWidth || 320)) : 16;
    var h = horiz ? 14 : 280;
    bar.width = w;
    bar.height = h;
    var ctx = bar.getContext("2d");
    var i, t, c, label, labels = [], n = 5;
    for (i = 0; i < (horiz ? w : h); i++) {
      t = horiz ? i / (w - 1) : 1 - i / (h - 1);
      c = lerpColor(spec.stops, t);
      ctx.fillStyle = "rgb(" + c[0] + "," + c[1] + "," + c[2] + ")";
      if (horiz) ctx.fillRect(i, 0, 1, h);
      else ctx.fillRect(0, i, w, 1);
    }
    for (i = 0; i < n; i++) {
      t = horiz ? i / (n - 1) : 1 - i / (n - 1);
      var val = spec.min + t * (spec.max - spec.min);
      if (spec.kind === "temp" || spec.kind === "anom") label = spec.kind === "anom" ? fmtDeltaC(val) : fmtTempC(val);
      else label = fmtH(val);
      labels.push("<span>" + label + "</span>");
    }
    ticks.innerHTML = labels.join("");
  }

  function redraw(forceTex) {
    var key = (loaded ? loaded.id : "empty") + "|" + field + "|" + (inRange ? frame : "x") + "|" + (us() ? "us" : "si");
    if (forceTex || key !== texKey) {
      texKey = key;
      paintTexture();
      drawScale();
    }
    if (gl && !mode2d) {
      try { renderGL(); return; }
      catch (e) { mode2d = true; }
    }
    render2d();
  }

  function phaseFor(iso) {
    if (!loaded) return "";
    var phases = loaded.phases || [];
    for (var i = 0; i < phases.length; i++) {
      if (iso >= phases[i].start && iso <= phases[i].end) return phases[i].label;
    }
    return "";
  }

  function syncChrome() {
    var play = $("hist3dPlay");
    var speedBtn = $("hist3dSpeed");
    var scrub = $("hist3dScrub");
    var dateEl = $("hist3dDate");
    var phaseEl = $("hist3dPhase");
    var valueEl = $("hist3dValue");
    var cap = $("hist3dCaption");
    ["Prev", "Next", "Play"].forEach(function (name) {
      var b = $("hist3d" + name);
      if (b) b.disabled = !loaded;
    });
    if (play) {
      play.setAttribute("aria-pressed", playing ? "true" : "false");
      play.textContent = playing ? "⏸" : "▶";
      play.setAttribute("aria-label", playing ? "Pause historical 3D" : "Play historical 3D");
    }
    if (speedBtn) speedBtn.textContent = speed + "×";
    ["t10", "hgt10", "t850"].forEach(function (id) {
      var b = $("hist3dField-" + id);
      if (b) b.setAttribute("aria-pressed", field === id ? "true" : "false");
    });
    if (!loaded) {
      if (dateEl) dateEl.textContent = "No event loaded";
      if (phaseEl) phaseEl.hidden = true;
      if (valueEl) valueEl.textContent = "";
      if (scrub) scrub.disabled = true;
      if (cap) cap.textContent = "Pick a curated event. The chart cursor follows the globe, and the globe follows the chart.";
      banner("Choose an event to load the globe.");
      return;
    }
    if (scrub) {
      scrub.disabled = false;
      scrub.min = "0";
      scrub.max = String(loaded.dates.length - 1);
      scrub.value = String(frame);
      var label = pretty(loaded.dates[frame]) + (inRange ? "" : " (outside this day)");
      scrub.setAttribute("aria-valuetext", label);
    }
    var iso = inRange ? loaded.dates[frame] : shownDate;
    var phase = inRange ? phaseFor(loaded.dates[frame]) : "";
    if (dateEl) dateEl.textContent = pretty(iso || loaded.dates[frame]);
    if (phaseEl) {
      phaseEl.hidden = !phase;
      phaseEl.textContent = phase || "";
    }
    var arr = fieldArray();
    if (valueEl) {
      if (!inRange || !arr) valueEl.textContent = "Outside this event";
      else if (field === "t10") valueEl.textContent = "60–90°N mean " + fmtTempC(capMean(arr) - 273.15);
      else if (field === "hgt10") valueEl.textContent = "60–90°N mean " + fmtH(capMean(arr));
      else valueEl.textContent = "60–90°N cold air " + fmtDeltaC(capMean(arr));
    }
    if (cap) {
      var meta = byId[loaded.id];
      cap.textContent = (meta && meta.summary) || loaded.summary || "";
    }
    persist();
    var src = $("hist3dSrc");
    if (src) {
      src.innerHTML = "Source: <a href=\"https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html\">NOAA PSL NCEP/NCAR Reanalysis 1</a> daily means, " +
        loaded.start + " to " + loaded.end + ". 10 hPa geopotential height and temperature, 850 hPa temperature. " +
        "850 hPa cold air is that day’s temperature minus the average around the same latitude. Quantized real grid samples, not a forecast.";
    }
    if (!inRange) banner(pretty(shownDate) + " is outside this event.");
    else banner("");
  }

  function applyDate(iso, fromChart) {
    shownDate = iso || shownDate;
    if (!loaded) { syncChrome(); redraw(false); return; }
    var i = loaded.dates.indexOf(iso);
    inRange = i >= 0;
    if (inRange) frame = i;
    syncChrome();
    redraw(false);
    if (!fromChart && window.PVHist && inRange) PVHist.setDate(loaded.dates[frame], "hist3d");
  }

  function stopLocal() {
    playing = false;
    if (playTimer) { clearInterval(playTimer); playTimer = null; }
    syncChrome();
  }

  function nearestIndex() {
    if (!loaded) return 0;
    var iso = shownDate || "";
    if (!iso || iso <= loaded.dates[0]) return 0;
    if (iso >= loaded.dates[loaded.dates.length - 1]) return loaded.dates.length - 1;
    var i = loaded.dates.indexOf(iso);
    return i >= 0 ? i : 0;
  }

  function step(dir) {
    if (!loaded) return;
    var j = inRange ? frame + dir : nearestIndex();
    if (j < 0 || j >= loaded.dates.length) { stopLocal(); return; }
    inRange = true;
    frame = j;
    shownDate = loaded.dates[j];
    syncChrome();
    redraw(false);
    if (window.PVHist) PVHist.setDate(shownDate, "hist3d");
  }

  function startLocal() {
    if (!loaded) return;
    if (window.PVHist && PVHist.pause) PVHist.pause();
    if (reduced()) { step(1); return; }
    if (!inRange) {
      frame = nearestIndex();
      inRange = true;
      shownDate = loaded.dates[frame];
      if (window.PVHist) PVHist.setDate(shownDate, "hist3d");
    }
    playing = true;
    syncChrome();
    if (playTimer) clearInterval(playTimer);
    playTimer = setInterval(function () {
      if (!loaded || frame >= loaded.dates.length - 1) { stopLocal(); return; }
      step(1);
    }, Math.round(420 / speed));
  }

  function b64ToU8(b64) {
    var bin = atob(b64), out = new Uint8Array(bin.length), i;
    for (i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function gunzip(u8) {
    if (typeof DecompressionStream !== "function") {
      return Promise.reject(new Error("This browser cannot decompress the event file."));
    }
    var stream = new Blob([u8]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream).arrayBuffer().then(function (buf) { return new Uint8Array(buf); });
  }

  function assertEvent(doc) {
    if (!doc || !doc.grid || !Array.isArray(doc.dates) || !Array.isArray(doc.order) || !doc.fields) {
      throw new Error("Event file is missing its grid or dates.");
    }
    if (typeof doc.n_days === "number" && doc.dates.length !== doc.n_days) {
      throw new Error("Event file day count does not match its dates.");
    }
    var i;
    for (i = 0; i < doc.order.length; i++) {
      var enc = doc.fields[doc.order[i]];
      if (!enc || !isFinite(enc.offset) || !isFinite(enc.scale) || enc.scale < 0) {
        throw new Error("Event file is missing a scale for " + doc.order[i] + ".");
      }
    }
    var height = doc.fields.hgt10;
    if (height && isFinite(height.p01) && isFinite(height.p99) && !(height.p99 > height.p01)) {
      throw new Error("Event file height scale is empty.");
    }
  }

  function decode(doc) {
    assertEvent(doc);
    var nlat = doc.grid.nlat, nlon = doc.grid.nlon, n = doc.dates.length, N = nlat * nlon;
    if (!nlat || !nlon || !n) return Promise.reject(new Error("Event file grid is empty."));
    return gunzip(b64ToU8(doc.payload)).then(function (raw) {
      var need = doc.order.length * n * N;
      if (raw.length !== need) throw new Error("Event file is incomplete.");
      var frames = [];
      var f, k, key, fi, enc, base, off, arr;
      for (f = 0; f < n; f++) frames.push({});
      for (fi = 0; fi < doc.order.length; fi++) {
        key = doc.order[fi];
        enc = doc.fields[key];
        base = fi * n * N;
        for (f = 0; f < n; f++) {
          arr = new Float32Array(N);
          off = base + f * N;
          for (k = 0; k < N; k++) arr[k] = enc.offset + raw[off + k] * enc.scale;
          frames[f][key] = arr;
        }
      }
      return {
        id: doc.id,
        title: doc.title,
        summary: doc.summary,
        start: doc.start,
        end: doc.end,
        peak: doc.peak,
        dates: doc.dates,
        phases: doc.phases,
        grid: doc.grid,
        fields: doc.fields,
        frames: frames
      };
    });
  }

  function loadEvent(id) {
    if (!byId[id]) return Promise.reject(new Error("Unknown event"));
    if (cache[id]) return Promise.resolve(cache[id]);
    if (inflight[id]) return inflight[id];
    banner("Loading " + byId[id].title + "…");
    var file = byId[id].file || (id + ".json");
    inflight[id] = fetch("data/historical-3d/" + file, { credentials: "same-origin" })
      .then(function (res) {
        if (!res.ok) throw new Error("Could not load this event (" + res.status + ").");
        return res.json();
      })
      .then(decode)
      .then(function (ev) {
        cache[id] = ev;
        delete inflight[id];
        return ev;
      })
      .catch(function (err) {
        delete inflight[id];
        throw err;
      });
    return inflight[id];
  }

  function readStore() {
    try {
      var raw = sessionStorage.getItem(STORE);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }
  function persist() {
    try {
      if (!loaded) return;
      sessionStorage.setItem(STORE, JSON.stringify({
        id: loaded.id,
        date: inRange ? loaded.dates[frame] : (shownDate || loaded.dates[frame]),
        field: field
      }));
    } catch (e) {}
  }
  function clearPersist() {
    try { sessionStorage.removeItem(STORE); } catch (e) {}
  }

  function selectEvent(id, preferDate) {
    var sel = $("hist3dEvent");
    var token = ++loadGen;
    if (sel && sel.value !== id) sel.value = id || "";
    if (!id) {
      stopLocal();
      loaded = null;
      inRange = false;
      texKey = "";
      clearPersist();
      syncChrome();
      redraw(true);
      return;
    }
    loadEvent(id).then(function (ev) {
      if (token !== loadGen) return;
      if (($("hist3dEvent") || {}).value !== id) return;
      stopLocal();
      loaded = ev;
      var snap = window.PVHist ? PVHist.get() : null;
      var prefer = preferDate && preferDate >= ev.start && preferDate <= ev.end ? preferDate : "";
      var date = prefer || (snap && snap.date >= ev.start && snap.date <= ev.end ? snap.date : (ev.peak || ev.start));
      if (window.PVHist) PVHist.showRange(ev.start, ev.end, date, "hist3d");
      shownDate = date;
      frame = Math.max(0, ev.dates.indexOf(date));
      inRange = ev.dates.indexOf(date) >= 0;
      texKey = "";
      syncChrome();
      redraw(true);
    }).catch(function (err) {
      if (token !== loadGen) return;
      if (sel) sel.value = loaded ? loaded.id : "";
      banner(err && err.message ? err.message : "Could not load this event.");
    });
  }

  function restoreEvent() {
    var snap = window.PVHist && PVHist.get();
    if (!snap || snap.mode !== "hist" || loaded) return;
    var saved = readStore();
    if (!saved || !saved.id || !byId[saved.id]) return;
    if (saved.field === "t10" || saved.field === "hgt10" || saved.field === "t850") field = saved.field;
    selectEvent(saved.id, saved.date || snap.date);
  }

  function onHist(snap) {
    if (!snap) return;
    var hist = snap.mode === "hist";
    var wasHidden = card.hidden;
    card.hidden = !hist;
    if (!hist) { stopLocal(); return; }
    if (wasHidden) {
      requestAnimationFrame(fit);
      if (!loaded) restoreEvent();
    }
    if (snap.playing && playing) stopLocal();
    if (snap.source === "hist3d") return;
    if (loaded) applyDate(snap.date, true);
    else syncChrome();
  }

  function fillSelect() {
    var sel = $("hist3dEvent");
    if (!sel) return;
    catalog.forEach(function (ev) {
      var opt = document.createElement("option");
      opt.value = ev.id;
      opt.textContent = ev.menu || ev.title;
      sel.appendChild(opt);
    });
  }

  function fit() {
    var stage = $("hist3dStage");
    if (!stage) return;
    var css = Math.max(240, Math.min(560, Math.floor(stage.clientWidth || 480)));
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var px = Math.round(css * dpr);
    if (canvas.width !== px) {
      canvas.width = canvas.height = px;
    }
    redraw(false);
    drawScale();
  }

  function bind() {
    fillSelect();
    var sel = $("hist3dEvent");
    if (sel) sel.addEventListener("change", function () { selectEvent(sel.value); });
    ["t10", "hgt10", "t850"].forEach(function (id) {
      var b = $("hist3dField-" + id);
      if (!b) return;
      b.addEventListener("click", function () {
        field = id;
        texKey = "";
        syncChrome();
        redraw(true);
      });
    });
    var prev = $("hist3dPrev"), next = $("hist3dNext"), play = $("hist3dPlay"), speedBtn = $("hist3dSpeed");
    if (prev) prev.addEventListener("click", function () { stopLocal(); step(-1); });
    if (next) next.addEventListener("click", function () { stopLocal(); step(1); });
    if (play) play.addEventListener("click", function () { if (playing) stopLocal(); else startLocal(); });
    if (speedBtn) speedBtn.addEventListener("click", function () {
      speed = speed === 1 ? 2 : speed === 2 ? 4 : 1;
      if (playing) startLocal();
      else syncChrome();
    });
    var scrub = $("hist3dScrub");
    if (scrub) scrub.addEventListener("input", function () {
      if (!loaded) return;
      var next = clamp(+scrub.value, 0, loaded.dates.length - 1);
      playing = false;
      if (playTimer) { clearInterval(playTimer); playTimer = null; }
      frame = next;
      inRange = true;
      shownDate = loaded.dates[frame];
      syncChrome();
      redraw(false);
      if (window.PVHist) PVHist.setDate(shownDate, "hist3d");
    });
    canvas.addEventListener("pointerdown", function (ev) {
      if (ev.button != null && ev.button !== 0) return;
      try { canvas.setPointerCapture(ev.pointerId); } catch (e) {}
      drag = { id: ev.pointerId, x: ev.clientX, y: ev.clientY };
      canvas.classList.add("is-dragging");
    });
    canvas.addEventListener("pointermove", function (ev) {
      if (!drag || drag.id !== ev.pointerId) return;
      var w = canvas.clientWidth || 1;
      var s = 180 / (w * zoom);
      viewLon -= (ev.clientX - drag.x) * s;
      viewLat = clamp(viewLat + (ev.clientY - drag.y) * s, -80, 89);
      drag.x = ev.clientX;
      drag.y = ev.clientY;
      redraw(false);
    });
    function endDrag(ev) {
      if (drag && ev.pointerId != null && drag.id !== ev.pointerId) return;
      drag = null;
      canvas.classList.remove("is-dragging");
    }
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);
    canvas.addEventListener("wheel", function (ev) {
      ev.preventDefault();
      var dy = ev.deltaY * (ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? 400 : 1);
      zoom = clamp(zoom * Math.exp(-dy * 0.0012), 1, 2.4);
      redraw(false);
    }, { passive: false });
    window.addEventListener("resize", fit);
    if (window.PVHist && PVHist.subscribe) {
      PVHist.subscribe(onHist);
      onHist(PVHist.get());
    }
    ["btnUnitMph", "btnUnitMs"].forEach(function (id) {
      var b = $(id);
      if (b) b.addEventListener("click", function () { persist(); texKey = ""; });
    });
    var themeObs = new MutationObserver(function () { redraw(false); });
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    syncChrome();
    requestAnimationFrame(fit);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
  else bind();
})();
