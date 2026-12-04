/* FEATURE-WAVE-2026-11-09 (Site lane): node rehearsal battery
   for the wave's client-side engines — the scam checker
   (Item 2), the Instant First Step mapping (Item 1), and the
   password checkup's fix ordering (Item 25). Run by
   tests/test_feature_wave_site_2026_11_09.py when node is
   available (the estate rehearsal pattern). Each script is
   loaded with a minimal DOM stub: the engines expose their
   pure cores on window.__* before any DOM wiring, so the
   battery exercises the real shipped code, not a copy. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..");
let failures = 0;
function check(name, cond) {
  if (cond) { console.log("PASS " + name); }
  else { failures++; console.log("FAIL " + name); }
}
function load(rel, lang) {
  const code = fs.readFileSync(path.join(ROOT, rel), "utf8");
  const sandbox = {
    window: {},
    document: {
      documentElement: { lang: lang },
      getElementById: function () { return null; },
      querySelector: function () { return null; }
    },
    console: console
  };
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: rel });
  return sandbox.window;
}

/* ---------------- Item 2: the scam checker ---------------- */
const SCAM16 = null; // (slug vocabulary is pinned in pytest)
let w = load("static/js/scam-check.js", "en");
check("scam: engine exposed (en)", !!w.__scamCheck);
function keys(found) { return found.map(f => f.tell.key); }
let scam = w.__scamCheck.analyse(
  "URGENT: your account will be suspended within 24 hours. " +
  "This is your final notice from the fraud department. Pay " +
  "with gift cards and do not tell anyone. Click here: " +
  "http://paypa1-secure.example.com/login");
let sk = keys(scam);
check("scam: fixture hits urgency", sk.includes("urgency"));
check("scam: fixture hits payment", sk.includes("payment"));
check("scam: fixture hits authority", sk.includes("authority"));
check("scam: fixture hits secrecy", sk.includes("secrecy"));
check("scam: fixture hits links", sk.includes("links"));
check("scam: fixture hits lookalike", sk.includes("lookalike"));
check("scam: fixture is a strong read (>=3 kinds)", scam.length >= 3);
let remote = w.__scamCheck.analyse(
  "This is Microsoft tech support. Your computer is infected. " +
  "Download AnyDesk and let us connect to your computer.");
check("scam: remote-access tell fires", keys(remote).includes("remote"));
let benign = w.__scamCheck.analyse(
  "Hi Ana, thanks for lunch yesterday. The library books are " +
  "due back on Friday, and I left your umbrella by the door.");
check("scam: benign fixture flags nothing", benign.length === 0);

w = load("static/js/scam-check.js", "es");
check("scam: engine exposed (es)", !!w.__scamCheck);
let scamEs = w.__scamCheck.analyse(
  "URGENTE: su cuenta será bloqueada dentro de 24 horas. " +
  "Actúe ahora y pague con tarjetas de regalo. No le diga a " +
  "nadie. Haga clic aquí para verificar.");
let skEs = keys(scamEs);
check("scam ES: urgencia", skEs.includes("urgency"));
check("scam ES: pago", skEs.includes("payment"));
check("scam ES: secreto", skEs.includes("secrecy"));
check("scam ES: enlaces", skEs.includes("links"));
let benignEs = w.__scamCheck.analyse(
  "Hola Ana, gracias por el almuerzo de ayer. Los libros de " +
  "la biblioteca vencen el viernes y dejé tu paraguas junto " +
  "a la puerta.");
check("scam ES: benigno sin marcas", benignEs.length === 0);

/* ---------------- Item 1: the first-step mapping ---------- */
w = load("static/js/first-step.js", "en");
check("first-step: engine exposed", !!w.__firstStep);
const S = w.__firstStep.slugFor;
check("fs: virus/week -> virus-malware-removal",
  S("virus", "computer", "week") === "virus-malware-removal");
check("fs: virus/now -> incident-response",
  S("virus", "computer", "now") === "incident-response");
check("fs: hacked/now -> incident-response",
  S("hacked", "account", "now") === "incident-response");
check("fs: hacked/week -> account-recovery",
  S("hacked", "account", "week") === "account-recovery");
check("fs: install/doors -> access-control-installation",
  S("install", "doors", "week") === "access-control-installation");
check("fs: install/cameras -> security-camera-installation",
  S("install", "cameras", "week") === "security-camera-installation");
check("fs: pentest -> penetration-testing",
  S("pentest", "business", "planning") === "penetration-testing");
check("fs: unsure -> it-services",
  S("unsure", "other", "planning") === "it-services");
check("fs: unknown problem falls back to it-services",
  S("bogus", "other", "week") === "it-services");
const PRICE_BOOK_SLUGS = [
  "penetration-testing", "cybersecurity-consulting",
  "it-services", "computer-network-installation",
  "security-camera-installation", "access-control-installation",
  "data-analysis", "digital-forensics", "incident-response",
  "cybersecurity-education", "account-recovery",
  "os-reinstall-delete-reinstall", "virus-malware-removal",
  "computer-tune-up-cleanup",
  "new-computer-setup-data-transfer", "home-network-wi-fi-setup"
];
check("fs: every mapped slug is a price-book slug",
  Object.values(w.__firstStep.MAP).every(
    s => PRICE_BOOK_SLUGS.includes(s)) &&
  PRICE_BOOK_SLUGS.includes("incident-response"));

/* ---------------- Item 25: the checkup fixes -------------- */
w = load("static/js/password-checkup.js", "en");
check("checkup: engine exposed", !!w.__pwCheckup);
const F = w.__pwCheckup.fixesFor;
check("checkup: worst habits -> reuse, manager, written",
  JSON.stringify(F({ reuse: "yes", manager: "no",
    written: "yes", mfa: "no", passkey: "no" })) ===
  JSON.stringify(["reuse", "manager", "written"]));
check("checkup: clean habits still get three guidance fixes",
  F({ reuse: "no", manager: "yes", written: "no",
      mfa: "yes", passkey: "yes" }).length === 3);
check("checkup: partial MFA ranks mfa above passkey",
  JSON.stringify(F({ reuse: "no", manager: "yes",
    written: "no", mfa: "some", passkey: "no" })) ===
  JSON.stringify(["mfa", "passkey", "manager"]));

console.log(failures === 0 ? "REHEARSAL OK" : "REHEARSAL FAILED");
process.exit(failures === 0 ? 0 : 1);
