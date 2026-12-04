/* ADDITIONS2-2026-10-31 (item 2): the 10-minute self-check walk on
   /assessment. One question at a time, scored entirely in this
   browser: the answers are held in a local object, rendered back
   into this page, and never transmitted anywhere. This file makes
   NO network calls of any kind — that is pinned by test (the file
   is grepped for every network API) and is the point of the page:
   nothing you answer leaves this page. */
(function () {
  var LABEL = {
    router: "Router & firewall password", updates: "Automatic updates",
    backups: "Backups, restore-tested", mfa: "Multi-factor authentication",
    passwords: "Unique passwords in a manager", wifi: "Separate guest Wi-Fi",
    locks: "Locks & screen locks", training: "Spotting phishing",
    antivirus: "Protective software", plan: "Incident plan"
  };
  var FIX = {
    router: "Change the router or firewall admin password to a long, unique passphrase, and note where it is kept. The shipped password is printed in a public manual.",
    updates: "Turn on automatic updates for every computer, browser, and the router or firewall itself — then check once that they really are on.",
    backups: "Set up backups that run on their own, keep one copy an attacker in your network cannot reach, and restore a few files as a real test. A backup that has never been restored is a hope, not a backup.",
    mfa: "Turn on multi-factor authentication for email and banking first, then every account that matters — for every person, not just the owner.",
    passwords: "Get a password manager, put every account in it, and change any password that is reused anywhere. Long passphrases beat short complicated ones.",
    wifi: "Put guests and personal phones on their own Wi-Fi network, separate from work computers and records. Most routers can do this in settings today.",
    locks: "Set screens to lock after a few idle minutes, and lock the room or closet that holds the router and network gear. Stop sharing door codes.",
    training: "Practice spotting phishing with everyone who opens email — the checklist below links a free practice round — and make “stop and ask” the house rule.",
    antivirus: "Check every single computer — including the back-office one — for protective software that is installed, running, and current.",
    plan: "Write the one-page plan: who to call first, what to unplug, what not to touch. Put it where people can find it on a bad morning."
  };
  /* Fix-first order: the gaps real attacks walk through first —
     account takeover and unrecoverable data ahead of hygiene. */
  var PRIORITY = ["mfa", "backups", "router", "passwords", "updates",
                  "antivirus", "wifi", "locks", "training", "plan"];

  var steps = Array.prototype.slice.call(
    document.querySelectorAll(".sc-step"));
  if (!steps.length) return;
  var walk = document.getElementById("sc-walk");
  var results = document.getElementById("sc-results");
  var progress = document.getElementById("sc-progress");
  var progressText = document.getElementById("sc-progress-text");
  var backBtn = document.getElementById("sc-back");
  var restartBtn = document.getElementById("sc-restart");
  var answers = {};
  var current = 0;

  function render(i, moveFocus) {
    current = i;
    steps.forEach(function (s, j) { s.hidden = j !== i; });
    progress.value = Object.keys(answers).length;
    progressText.textContent =
      "Question " + (i + 1) + " of " + steps.length;
    backBtn.disabled = i === 0;
    if (moveFocus) {
      var first = steps[i].querySelector(".sc-answer");
      if (first) first.focus();
    }
  }

  function finish() {
    var yes = [], gaps = [];
    steps.forEach(function (s) {
      var k = s.getAttribute("data-key");
      if (answers[k] === "yes") yes.push(k); else gaps.push(k);
    });
    gaps.sort(function (a, b) {
      return PRIORITY.indexOf(a) - PRIORITY.indexOf(b);
    });
    var solid = document.getElementById("sc-solid");
    solid.textContent = "";
    yes.forEach(function (k) {
      var li = document.createElement("li");
      li.textContent = LABEL[k] + " — in place.";
      solid.appendChild(li);
    });
    var fix = document.getElementById("sc-fix");
    fix.textContent = "";
    gaps.forEach(function (k) {
      var li = document.createElement("li");
      var strong = document.createElement("strong");
      strong.textContent = LABEL[k] + ":";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(" " + FIX[k]));
      fix.appendChild(li);
    });
    document.getElementById("sc-solid-wrap").hidden = yes.length === 0;
    document.getElementById("sc-fix-wrap").hidden = gaps.length === 0;
    document.getElementById("sc-all-solid").hidden = gaps.length !== 0;
    var n = yes.length, band = document.getElementById("sc-band");
    if (n >= 9) band.textContent = "Strong basics — the fundamentals are in place.";
    else if (n >= 6) band.textContent = "A solid start — some basics in place, with clear gaps to close.";
    else if (n >= 3) band.textContent = "Several gaps — every one of them closable, in the order below.";
    else band.textContent = "A clear starting point — begin at the top of the list and work down.";
    document.getElementById("sc-count").textContent =
      "You answered yes to " + n + " of " + steps.length +
      ". “Not sure” counts as a gap worth closing — not knowing is itself the finding.";
    walk.hidden = true;
    results.hidden = false;
    results.scrollIntoView({ behavior: "smooth", block: "start" });
    band.focus({ preventScroll: true });
  }

  steps.forEach(function (step) {
    var key = step.getAttribute("data-key");
    var btns = step.querySelectorAll(".sc-answer");
    Array.prototype.forEach.call(btns, function (btn) {
      btn.setAttribute("aria-pressed", "false");
      btn.addEventListener("click", function () {
        answers[key] = btn.getAttribute("data-value");
        Array.prototype.forEach.call(btns, function (b) {
          b.setAttribute("aria-pressed",
                         b === btn ? "true" : "false");
        });
        var idx = steps.indexOf(step);
        if (idx < steps.length - 1) render(idx + 1, true);
        else finish();
      });
    });
  });
  backBtn.addEventListener("click", function () {
    if (current > 0) render(current - 1, true);
  });
  restartBtn.addEventListener("click", function () {
    answers = {};
    steps.forEach(function (s) {
      Array.prototype.forEach.call(
        s.querySelectorAll(".sc-answer"), function (b) {
          b.setAttribute("aria-pressed", "false");
        });
    });
    results.hidden = true;
    walk.hidden = false;
    render(0, true);
  });
  render(0, false);
})();
