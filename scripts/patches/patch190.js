// v1.9.0 — dismiss chart detail banners on scroll / outside tap (iPhone fix)
(function () {
  function dismissChartDetail() {
    document.querySelectorAll(".pv186-hover").forEach(function (el) {
      el.textContent = "";
      el.hidden = true;
    });
    document.querySelectorAll(".pv186-info").forEach(function (box) {
      var hv = box.querySelector(".pv186-hover");
      var vx = box.querySelector(".pv186-vx");
      if (!hv || hv.hidden) box.hidden = true;
      else if (vx && !vx.children.length) box.hidden = !hv.textContent;
    });
    if (window.PV187Scale && typeof PV187Scale.offScale === "function") PV187Scale.offScale();
  }
  ["scroll", "touchmove", "wheel"].forEach(function (ev) {
    window.addEventListener(ev, dismissChartDetail, { passive: true, capture: true });
    document.addEventListener(ev, dismissChartDetail, { passive: true, capture: true });
  });
  document.addEventListener("touchstart", function (e) {
    if (!e.target.closest(".pv-scale")) dismissChartDetail();
  }, { passive: true, capture: true });
  document.addEventListener("pointerdown", function (e) {
    if (!e.target.closest(".pv-scale")) dismissChartDetail();
  }, { capture: true });
})();