/* SWEEP1-2026-11-03: the static chrome (homepage, /report-issue,
   /ticket) has no server render, so the active-page highlight the
   app chrome carries (templates/base.html: data-active on the
   group + .active on the link) is applied here from location.pathname.
   The menu link for this page gets .active + aria-current="page";
   its group gets data-active="true"; the Book CTA lights on /book. */
(function () {
  var path = window.location.pathname.replace(/\/+$/, "") || "/";
  /* NAV-HUNT-2026-11-07 B-04: /ticket serves the same form page as
     /report-issue (byte-identical static pair), so it highlights
     the Report an Issue link — deliberately, in both modalities.
     The static markup hard-codes aria-current="page" on that link;
     clear every pre-existing aria-current first so this script is
     the single source of truth for the current page (previously
     /ticket announced Report an Issue as current to assistive tech
     while nothing was visually highlighted). */
  if (path === "/ticket") { path = "/report-issue"; }
  document.querySelectorAll(".site-nav .nav-menu a[aria-current]").forEach(function (a) {
    a.removeAttribute("aria-current");
  });
  document.querySelectorAll(".site-nav .nav-menu a[href^='/']").forEach(function (a) {
    var href = a.getAttribute("href").split("#")[0];
    if (href === path || (href !== "/" && path.indexOf(href + "/") === 0)) {
      a.classList.add("active");
      a.setAttribute("aria-current", "page");
      var group = a.closest(".nav-group");
      if (group) { group.setAttribute("data-active", "true"); }
    }
  });
  var cta = document.querySelector(".site-nav a.nav-cta");
  if (cta && cta.getAttribute("href") === path) {
    cta.classList.add("active");
    cta.setAttribute("aria-current", "page");
  }
})();
