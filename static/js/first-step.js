/* FEATURE-WAVE-2026-11-09 (Item 1): the Instant First Step on
   the homepages (EN static site/index.html, ES templates/
   es_index.html). Three plain questions — what happened, what
   kind of device or system, how urgent — and the Go link lands
   on the booking page with the matching service pre-selected,
   riding the ELEVATION-F1 estimator contract exactly: state
   travels ONLY as /book?svc=<slug> (ES: /es/reservar?svc=),
   the slug is validated server-side against the price book,
   and nothing is stored, sent, or logged from this script —
   it makes no network calls at all. Every slug below is one of
   the 16 price-book slugs (PRICES_SERVICES via _service_slug);
   the mapping is pinned by tests/test_feature_wave_site_
   2026_11_09.py against the server vocabulary. Without JS the
   link is the plain booking page — the questions are an aid,
   never a gate. */
(function () {
  var MAP = {
    hacked: "account-recovery",
    virus: "virus-malware-removal",
    slow: "computer-tune-up-cleanup",
    wontstart: "os-reinstall-delete-reinstall",
    newsetup: "new-computer-setup-data-transfer",
    wifi: "home-network-wi-fi-setup",
    protect: "cybersecurity-consulting",
    pentest: "penetration-testing",
    install: "security-camera-installation",
    forensics: "digital-forensics",
    unsure: "it-services"
  };
  function slugFor(problem, device, urgency) {
    var slug = MAP[problem] || MAP.unsure;
    if (problem === "install" && device === "doors") {
      slug = "access-control-installation";
    }
    if (urgency === "now" &&
        (problem === "hacked" || problem === "virus")) {
      /* An active compromise is incident response, whatever the
         entry symptom was. */
      slug = "incident-response";
    }
    return slug;
  }
  if (typeof window !== "undefined") {
    window.__firstStep = { slugFor: slugFor, MAP: MAP };
  }
  var go = document.getElementById("fs-go");
  if (!go) return;
  var es = (document.documentElement.lang || "en")
    .toLowerCase().indexOf("es") === 0;
  var base = es ? "/es/reservar" : "/book";
  function val(id) {
    var el = document.getElementById(id);
    return el ? el.value : "";
  }
  function update() {
    var slug = slugFor(val("fs-problem"), val("fs-device"),
                       val("fs-urgency"));
    go.setAttribute("href", base + "?svc=" + encodeURIComponent(slug));
  }
  ["fs-problem", "fs-device", "fs-urgency"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("change", update);
  });
  update();
})();
