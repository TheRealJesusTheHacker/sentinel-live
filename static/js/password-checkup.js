/* FEATURE-WAVE-2026-11-09 (Item 25): the Password-Health
   Checkup (/password-checkup, ES /es/revision-de-contrasenas).
   The visitor answers five plain questions about HOW they
   handle passwords — never a password itself: this page has
   no password field, no text field at all, and this script
   makes no network calls, stores nothing, and logs nothing.
   Answers exist only as the checked radios on this page;
   reloading wipes them. The result is guidance, not a grade:
   the top three fixes, in order, drawn from the library's
   password-manager and passkey explainers. */
(function () {
  var FIXES = {
    reuse: {
      weight: 100,
      en: { t: "Give every account its own password",
            b: "Reusing one password — or close versions of it — means one site's breach hands attackers a key they will try on your email and banking automatically. Unique passwords per account is the single highest-value change." },
      es: { t: "Dale a cada cuenta su propia contraseña",
            b: "Reutilizar una contraseña — o versiones parecidas — significa que la filtración de un sitio entrega a los atacantes una llave que probarán automáticamente en tu correo y tu banco. Contraseñas únicas por cuenta es el cambio de mayor valor." }
    },
    manager: {
      weight: 90,
      en: { t: "Start using a password manager",
            b: "A password manager remembers a different long password for every account, so you only memorize one master passphrase. It is what makes unique passwords practical instead of exhausting." },
      es: { t: "Empieza a usar un gestor de contraseñas",
            b: "Un gestor de contraseñas recuerda una contraseña larga y distinta para cada cuenta, así que solo memorizas una frase maestra. Es lo que hace prácticas las contraseñas únicas en vez de agotadoras." }
    },
    written: {
      weight: 80,
      en: { t: "Move written-down passwords into the manager",
            b: "Passwords on paper, in a notes app, or in a spreadsheet are findable by anyone who reaches them. Move them into a password manager, confirm each one works, then destroy the paper and delete the notes." },
      es: { t: "Pasa las contraseñas anotadas al gestor",
            b: "Las contraseñas en papel, en una app de notas o en una hoja de cálculo las puede encontrar quien llegue a ellas. Pásalas a un gestor de contraseñas, confirma que cada una funciona y luego destruye el papel y borra las notas." }
    },
    mfa: {
      weight: 70,
      en: { t: "Turn on multi-factor authentication, email first",
            b: "Multi-factor authentication (MFA) means a stolen password alone is not enough to get in. Turn it on for your email first — email resets everything else — then banking and shopping. Prefer an authenticator app or a passkey over text codes where you have the choice." },
      es: { t: "Activa la autenticación multifactor, primero en el correo",
            b: "La autenticación multifactor (MFA) hace que una contraseña robada no baste para entrar. Actívala primero en tu correo — el correo restablece todo lo demás — y luego en el banco y las compras. Prefiere una app de autenticación o una llave de acceso antes que códigos por SMS cuando puedas elegir." }
    },
    passkey: {
      weight: 40,
      en: { t: "Set up passkeys where they are offered",
            b: "A passkey lives on your device instead of in your memory: nothing to type, nothing to phish, and nothing reused anywhere else. When a site you use offers one, take the two minutes to create it." },
      es: { t: "Configura llaves de acceso donde las ofrezcan",
            b: "Una llave de acceso vive en tu dispositivo en vez de en tu memoria: nada que escribir, nada que puedan pescar con engaños y nada reutilizado en ningún otro lugar. Cuando un sitio que usas la ofrezca, tómate los dos minutos de crearla." }
    }
  };
  /* answers: {reuse, manager, written, mfa, passkey} with the
     radio values from the page ("yes"/"no"/"some"). Returns the
     ordered fix keys, always exactly three: triggered fixes by
     weight, topped up from the standing maintenance order when
     fewer than three trigger. */
  function fixesFor(a) {
    var hit = [];
    if (a.reuse === "yes") hit.push("reuse");
    if (a.manager === "no") hit.push("manager");
    if (a.written === "yes") hit.push("written");
    if (a.mfa === "no" || a.mfa === "some") hit.push("mfa");
    if (a.passkey === "no") hit.push("passkey");
    hit.sort(function (x, y) {
      return FIXES[y].weight - FIXES[x].weight;
    });
    var topup = ["passkey", "mfa", "manager"];
    for (var i = 0; i < topup.length && hit.length < 3; i++) {
      if (hit.indexOf(topup[i]) === -1) hit.push(topup[i]);
    }
    return hit.slice(0, 3);
  }
  if (typeof window !== "undefined") {
    window.__pwCheckup = { fixesFor: fixesFor, FIXES: FIXES };
  }
  var btn = document.getElementById("pw-go");
  var out = document.getElementById("pw-results");
  if (!btn || !out) return;
  var es = (document.documentElement.lang || "en")
    .toLowerCase().indexOf("es") === 0;
  var L = es ? "es" : "en";
  var status = document.getElementById("pw-status");
  function answer(name) {
    var el = document.querySelector(
      'input[name="' + name + '"]:checked');
    return el ? el.value : "";
  }
  btn.addEventListener("click", function () {
    var a = {
      reuse: answer("pw-reuse"), manager: answer("pw-manager"),
      written: answer("pw-written"), mfa: answer("pw-mfa"),
      passkey: answer("pw-passkey")
    };
    var missing = Object.keys(a).some(function (k) { return !a[k]; });
    if (missing) {
      status.textContent = es
        ? "Responde las cinco preguntas primero — falta alguna."
        : "Answer all five questions first — one is still blank.";
      return;
    }
    status.textContent = "";
    var list = document.getElementById("pw-fixes");
    list.textContent = "";
    fixesFor(a).forEach(function (key) {
      var f = FIXES[key][L];
      var li = document.createElement("li");
      var strong = document.createElement("strong");
      strong.textContent = f.t + ":";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(" " + f.b));
      list.appendChild(li);
    });
    out.hidden = false;
    out.scrollIntoView({ behavior: "smooth", block: "start" });
  });
})();
