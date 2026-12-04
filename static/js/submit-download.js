// DOWNLOAD-SUBMISSIONS-2026-11-26: driver for /submit-download
// (+ /es/enviar-descarga). Talks to the site's JSON APIs only;
// the badge facts are always read server-side from Sentinel
// Command — this file never asserts anything about badges.
(function () {
  "use strict";
  var root = document.getElementById("sub-root");
  var csrf = root ? root.getAttribute("data-csrf") : "";

  function post(url, payload) {
    return fetch(url, {
      method: "POST",
      headers: {"Content-Type": "application/json",
                "X-CSRF-Token": csrf},
      body: JSON.stringify(payload || {})
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(
        function (out) { return {status: r.status, out: out}; });
    });
  }

  function errText(res, fallback) {
    if (res.out && res.out.detail) return res.out.detail;
    return fallback;
  }

  // ---- sign in (with the TOTP second step) ----
  var signinForm = document.getElementById("sub-signin-form");
  var challenge = "";
  if (signinForm) {
    signinForm.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var status = document.getElementById("sub-signin-status");
      var payload;
      if (challenge) {
        payload = {challenge: challenge,
                   code: document.getElementById("sub-code").value};
      } else {
        payload = {
          displayName: document.getElementById("sub-name").value,
          passphrase: document.getElementById("sub-pass").value};
      }
      status.textContent = "…";
      post("/api/submissions/signin", payload).then(function (res) {
        if (res.status === 200 && res.out.ok && res.out.totpRequired) {
          challenge = res.out.challenge;
          document.getElementById("sub-totp-field").hidden = false;
          status.textContent =
            "Enter the code from your authenticator.";
          return;
        }
        if (res.status === 200 && res.out.ok) {
          window.location.reload();
          return;
        }
        status.textContent = errText(res, "Sign-in refused.");
      }).catch(function () {
        status.textContent = "Sign-in failed — try again.";
      });
    });
  }

  // ---- sign out ----
  var signout = document.getElementById("sub-signout");
  if (signout) {
    signout.addEventListener("click", function () {
      post("/api/submissions/signout", {}).then(function () {
        window.location.reload();
      });
    });
  }

  // ---- submission form ----
  var form = document.getElementById("sub-form");
  if (form) {
    var productSel = document.getElementById("sub-product");
    var editionSel = document.getElementById("sub-edition");
    var newBox = document.getElementById("sub-new-edition");
    var newFields = document.getElementById("sub-new-edition-fields");
    var kindSel = document.getElementById("sub-kind");
    var vcField = document.getElementById("sub-vc-field");
    var fileInput = document.getElementById("sub-file");
    var filenameInput = document.getElementById("sub-filename");

    function currentKind() {
      if (newBox.checked) return kindSel.value;
      var opt = editionSel.options[editionSel.selectedIndex];
      return opt ? opt.getAttribute("data-kind") : "";
    }
    function refreshVc() {
      vcField.hidden = currentKind() !== "APK";
    }
    productSel.addEventListener("change", function () {
      var slug = productSel.value;
      Array.prototype.forEach.call(editionSel.options, function (o) {
        if (!o.value) return;
        o.hidden = o.getAttribute("data-product") !== slug;
      });
      editionSel.value = "";
      refreshVc();
    });
    editionSel.addEventListener("change", refreshVc);
    kindSel.addEventListener("change", refreshVc);
    newBox.addEventListener("change", function () {
      newFields.hidden = !newBox.checked;
      editionSel.disabled = newBox.checked;
      refreshVc();
    });
    fileInput.addEventListener("change", function () {
      if (fileInput.files.length) {
        filenameInput.value = fileInput.files[0].name;
      }
    });

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var status = document.getElementById("sub-status");
      var file = fileInput.files[0];
      if (!file) { status.textContent = "Pick the build file."; return; }
      var isNew = newBox.checked;
      var meta = {
        product: productSel.value,
        edition: isNew
          ? document.getElementById("sub-edition-name").value
          : editionSel.value,
        newEdition: isNew,
        kind: isNew ? kindSel.value : undefined,
        version: document.getElementById("sub-version").value,
        versionCode: vcField.hidden ? undefined
          : Number(document.getElementById("sub-vc").value),
        notes: document.getElementById("sub-notes").value,
        filename: filenameInput.value
      };
      status.textContent = "Recording the submission…";
      post("/api/submissions", meta).then(function (res) {
        if (res.status !== 200 || !res.out.ok) {
          status.textContent = errText(res, "Submission refused.");
          return;
        }
        status.textContent = "Sending the file…";
        return fetch("/api/submissions/" + res.out.id + "/file", {
          method: "POST",
          headers: {"Content-Type": "application/octet-stream",
                    "X-CSRF-Token": csrf},
          body: file
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(
            function (out) { return {status: r.status, out: out}; });
        }).then(function (res2) {
          if (res2.status === 200 && res2.out.ok) {
            status.textContent = res2.out.status === "published"
              ? "Published — handed to the release pipeline."
              : "Submitted — waiting for Admin approval.";
            window.setTimeout(function () {
              window.location.reload();
            }, 1200);
          } else {
            status.textContent = errText(res2, "The file was refused.");
          }
        });
      }).catch(function () {
        status.textContent = "Submission failed — try again.";
      });
    });
  }

  // ---- approval queue ----
  var qStatus = document.getElementById("sub-queue-status");
  Array.prototype.forEach.call(
    document.querySelectorAll(".sub-approve"), function (btn) {
      btn.addEventListener("click", function () {
        post("/api/submissions/" + btn.getAttribute("data-id") +
             "/approve", {}).then(function (res) {
          if (res.status === 200 && res.out.ok) {
            window.location.reload();
          } else if (qStatus) {
            qStatus.textContent = errText(res, "Approval refused.");
          }
        });
      });
    });
  Array.prototype.forEach.call(
    document.querySelectorAll(".sub-reject"), function (btn) {
      btn.addEventListener("click", function () {
        var reason = window.prompt(
          "Why is this submission being rejected? The submitter " +
          "reads the reason in the audit trail.");
        if (!reason) return;
        post("/api/submissions/" + btn.getAttribute("data-id") +
             "/reject", {reason: reason}).then(function (res) {
          if (res.status === 200 && res.out.ok) {
            window.location.reload();
          } else if (qStatus) {
            qStatus.textContent = errText(res, "Rejection refused.");
          }
        });
      });
    });
})();
