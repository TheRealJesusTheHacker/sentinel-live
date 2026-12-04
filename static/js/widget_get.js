// ELEVATION-F8-2026-11-07: Get-the-Widget size picker.
// Choosing a size updates the live preview iframe and the
// copy-paste snippet on the Get-the-Widget pages (EN + ES).
// Without JavaScript both size snippets remain printed on the
// page as static text, so nothing is lost.
(function () {
  var picker = document.getElementById("wg-size");
  if (!picker) return;
  var preview = document.getElementById("wg-size-preview");
  var code = document.getElementById("wg-size-snippet");
  var lang = picker.getAttribute("data-lang") || "en";
  var titles = {
    en: "KC Cyber Weather \u2014 Sentinel Safeguard",
    es: "Clima Cibern\u00e9tico de KC \u2014 Sentinel Safeguard"
  };
  var heights = { "default": "320", "full": "320", "compact": "64" };
  function apply() {
    var size = picker.value;
    var base = "/widget/kc-weather";
    var params = [];
    if (lang === "es") params.push("lang=es");
    if (size !== "default") params.push("size=" + size);
    var path = base + (params.length ? "?" + params.join("&") : "");
    var h = heights[size] || "320";
    if (preview) {
      preview.setAttribute("src", path);
      preview.setAttribute("height", h);
    }
    if (code) {
      code.textContent = '<iframe src="https://sentinelsafeguard.net' +
        path + '" width="360" height="' + h + '" title="' +
        (titles[lang] || titles.en) + '" loading="lazy"></iframe>';
    }
  }
  picker.addEventListener("change", apply);
  apply();
})();
