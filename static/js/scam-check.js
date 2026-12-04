/* ADDITIONS3-2026-10-31 (item 9): the "Is this a scam?" checker
   on /tools#scam-check. FEATURE-WAVE-2026-11-09 (Item 2): the
   checker gains its Spanish twin (/es/es-una-estafa) — TELLS_ES
   below mirrors the English rule set in Spanish — an eighth
   tell (the remote-access ask, the payload of the tech-support
   scam the library explainer documents), and verdict wording
   in the wave's honest register ("shows signs of a scam" /
   "no scam signs found in what you pasted" — never "safe").
   The pasted message is analysed entirely in this browser,
   against the tell patterns below: the text is never
   transmitted anywhere and never stored — this file makes NO
   network calls of any kind, and that is pinned by test (the
   file is grepped for every network API name, and for HTML
   sinks). Results are rendered with textContent /
   createElement only, and the highlighted copy of the
   visitor's own message is built the same safe way, node by
   node — pasted text is data here, never markup.
   The rules are deterministic: the same text always earns the
   same read, on every device, with no model anywhere in the
   path. */
(function () {
  var BRAND_DOMAINS = {
    paypal: "paypal.com", apple: "apple.com", amazon: "amazon.com",
    microsoft: "microsoft.com", netflix: "netflix.com",
    google: "google.com", chase: "chase.com", walmart: "walmart.com",
    facebook: "facebook.com", instagram: "instagram.com"
  };

  var LOOKALIKE_PATTERNS = [
    /\b(paypa1|amaz0n|arnazon|app1e|micros0ft|netf1ix|g00gle|faceb00k|we11sfargo)\b/gi,
    /\b[a-z0-9-]*(paypal|apple|amazon|microsoft|netflix|google|chase|walmart|facebook|instagram)[a-z0-9-]*-(secure|security|verify|verification|login|support|help|billing|alerts?)[a-z0-9-]*\.[a-z]{2,}\b/gi,
    /\b(secure|verify|login|account|billing|support|update|confirm)-[a-z0-9-]+\.[a-z]{2,}\b/gi
  ];
  var LINK_PATTERNS = [
    /https?:\/\/[^\s)]+/gi, /\bwww\.[^\s)]+/gi,
    /\b(bit\.ly|tinyurl\.com|t\.co|goo\.gl|rb\.gy|cutt\.ly)\b/gi,
    /\b[\w-]+\.(exe|scr|apk|dmg|zip)\b/gi
  ];

  var TELLS_EN = [
    {
      key: "urgency", label: "Urgency pressure",
      why: "The message pushes you to act before you can stop and think. Panic is the product — a real problem can wait ten minutes for you to verify it.",
      patterns: [
        /\burgent(ly)?\b/gi, /\bact now\b/gi, /\bimmediately\b/gi,
        /\bright now\b/gi, /\bwithin (24|48|72) hours?\b/gi,
        /\bfinal (notice|warning)\b/gi, /\blast chance\b/gi,
        /\bdo not delay\b/gi, /\bas soon as possible\b/gi,
        /\bexpires? (today|tonight|soon)\b/gi,
        /\byour account will be (closed|suspended|deleted|locked)\b/gi
      ]
    },
    {
      key: "payment", label: "Gift-card, crypto, or wire payment ask",
      why: "No real bank, agency, or company takes payment in gift cards, cryptocurrency, or wire transfers from strangers. This ask on its own is close to proof of a scam.",
      patterns: [
        /\bgift cards?\b/gi, /\bcryptocurrency\b/gi, /\bbitcoin\b/gi,
        /\bcrypto\b/gi, /\bwire (transfer|the money|funds)\b/gi,
        /\bprepaid (card|debit)\b/gi, /\bvenmo\b/gi, /\bcash ?app\b/gi,
        /\bzelle\b/gi, /\bmail (the )?(cash|money|card)\b/gi,
        /\bsend (the )?(codes|numbers) (on|from) the (back|card)\b/gi
      ]
    },
    {
      key: "lookalike", label: "Look-alike sender or link address",
      why: "An address that is almost the real one — a swapped letter, or a brand name padded with words like “security” or “verify”. Real companies write from their real domain, exactly.",
      patterns: LOOKALIKE_PATTERNS
    },
    {
      key: "toogood", label: "Too good to be true",
      why: "A prize, refund, or windfall you were not expecting is bait, not luck. Real winnings do not arrive by surprise message asking you to act.",
      patterns: [
        /\byou('ve| have) won\b/gi, /\bwinner\b/gi, /\blottery\b/gi,
        /\bprize\b/gi, /\bunclaimed (funds|money|prize)\b/gi,
        /\binheritance\b/gi, /\byou (were|have been) (selected|chosen)\b/gi,
        /\bclaim your (prize|reward|refund|money)\b/gi,
        /\bfree (iphone|gift card|vacation|money|cash)\b/gi,
        /\bcongratulations\b/gi
      ]
    },
    {
      key: "authority", label: "Authority used as pressure",
      why: "An agency, a bank, or a big brand is named to make you comply before you check. Real authorities do not threaten arrest by text, and real banks do not run their fraud warnings like this.",
      patterns: [
        /\bIRS\b/g, /\bFBI\b/g, /\bSocial Security\b/gi,
        /\bsheriff('s)? (office|department)\b/gi,
        /\barrest warrant\b/gi, /\bwarrant for your arrest\b/gi,
        /\bpolice department\b/gi, /\bfraud department\b/gi,
        /\b(Apple|Microsoft|Amazon|PayPal|Google) (support|security team|support team)\b/gi,
        /\btech support\b/gi, /\bMedicare\b/gi, /\bcustoms\b/gi,
        /\byour (account|card) has been (frozen|locked|suspended|compromised)\b/gi
      ]
    },
    {
      key: "links", label: "Unexpected links or attachments",
      why: "A link or file you did not ask for is where the trap actually is — the message is just the paint on it. Shortened links hide even the address you could have read.",
      patterns: LINK_PATTERNS.concat([
        /\bclick (here|the link|this link|below)\b/gi,
        /\bopen the attached\b/gi, /\bsee (the )?attached\b/gi,
        /\battached (invoice|document|file|receipt)\b/gi,
        /\bdownload (the|this) (file|attachment|invoice|document)\b/gi
      ])
    },
    {
      key: "secrecy", label: "Secrecy demands",
      why: "“Don't tell anyone” is the tell that protects all the others. A legitimate matter survives a second pair of eyes — a scam requires that it never gets them.",
      patterns: [
        /\bdon'?t tell (anyone|anybody|the bank|your)\b/gi,
        /\bdo not tell (anyone|anybody)\b/gi,
        /\bkeep (this|it) (a )?secret\b/gi,
        /\bkeep this between us\b/gi,
        /\bstay on the (phone|line)\b/gi,
        /\bdo not hang up\b/gi, /\bdon'?t hang up\b/gi
      ]
    },
    {
      key: "remote", label: "Remote-access ask",
      why: "Tech-support scams end at the same place: a stranger connected to your computer. Real support teams do not arrive uninvited asking to connect — a message that pushes you to install a remote tool and let someone in is asking for the whole payload of the scam.",
      patterns: [
        /\banydesk\b/gi, /\bteamviewer\b/gi,
        /\bremote (access|desktop) (tool|software|program)?\b/gi,
        /\bconnect to your computer\b/gi,
        /\bgive (me|us) access to your computer\b/gi,
        /\blet (me|us) connect\b/gi,
        /\bdownload (anydesk|teamviewer)\b/gi
      ]
    }
  ];

  var TELLS_ES = [
    {
      key: "urgency", label: "Presión de urgencia",
      why: "El mensaje te empuja a actuar antes de que puedas detenerte a pensar. El pánico es el producto — un problema real puede esperar diez minutos a que lo verifiques.",
      patterns: [
        /\burgente\b/gi, /\bactúe ahora\b/gi, /\bactua ahora\b/gi,
        /\binmediatamente\b/gi, /\bahora mismo\b/gi,
        /\bdentro de (24|48|72) horas\b/gi,
        /\baviso final\b/gi, /\búltima oportunidad\b/gi,
        /\bno se demore\b/gi, /\blo antes posible\b/gi,
        /\bvence (hoy|esta noche|pronto)\b/gi,
        /\bsu cuenta será (cerrada|suspendida|eliminada|bloqueada)\b/gi
      ]
    },
    {
      key: "payment", label: "Petición de pago con tarjeta de regalo, cripto o transferencia",
      why: "Ningún banco, agencia o empresa real cobra en tarjetas de regalo, criptomonedas ni transferencias de desconocidos. Esta petición, por sí sola, es casi una prueba de estafa.",
      patterns: [
        /\btarjetas? de regalo\b/gi, /\bcriptomonedas?\b/gi,
        /\bbitcoin\b/gi, /\bcripto\b/gi,
        /\btransferencia (bancaria|electrónica)\b/gi,
        /\btarjeta prepago\b/gi, /\bvenmo\b/gi, /\bcash ?app\b/gi,
        /\bzelle\b/gi,
        /\benv[ií]e (los )?(códigos|números)\b/gi
      ]
    },
    {
      key: "lookalike", label: "Dirección de remitente o enlace imitadora",
      why: "Una dirección casi igual a la real — una letra cambiada, o un nombre de marca con palabras extra como “security” o “verify”. Las empresas reales escriben desde su dominio real, exactamente.",
      patterns: LOOKALIKE_PATTERNS
    },
    {
      key: "toogood", label: "Demasiado bueno para ser verdad",
      why: "Un premio, reembolso o golpe de suerte que no esperabas es un anzuelo, no suerte. Las ganancias reales no llegan por mensaje sorpresa pidiéndote actuar.",
      patterns: [
        /\bha ganado\b/gi, /\bganador(a)?\b/gi, /\blotería\b/gi,
        /\bpremio\b/gi, /\bherencia\b/gi,
        /\bfelicidades\b/gi, /\bfelicitaciones\b/gi,
        /\breclama tu (premio|reembolso|dinero)\b/gi,
        /\bha sido (seleccionado|elegido)\b/gi
      ]
    },
    {
      key: "authority", label: "La autoridad como presión",
      why: "Se nombra una agencia, un banco o una marca grande para que obedezcas antes de comprobar. Las autoridades reales no amenazan con arrestarte por mensaje de texto, y los bancos reales no hacen así sus avisos de fraude.",
      patterns: [
        /\bIRS\b/g, /\bFBI\b/g, /\bSeguro Social\b/gi,
        /\borden de arresto\b/gi, /\bdepartamento de fraude\b/gi,
        /\bsoporte técnico\b/gi, /\bMedicare\b/gi,
        /\b(Apple|Microsoft|Amazon|PayPal|Google) (soporte|support)\b/gi,
        /\bsu (cuenta|tarjeta) (ha sido|fue) (congelada|bloqueada|suspendida|comprometida)\b/gi
      ]
    },
    {
      key: "links", label: "Enlaces o adjuntos inesperados",
      why: "Un enlace o archivo que no pediste es donde está la trampa en realidad — el mensaje es solo la pintura. Los enlaces acortados esconden hasta la dirección que podrías haber leído.",
      patterns: LINK_PATTERNS.concat([
        /\bhaga clic\b/gi, /\bhaz clic\b/gi,
        /\babra el adjunto\b/gi, /\bver el adjunto\b/gi,
        /\b(factura|documento|archivo|recibo) adjunto\b/gi,
        /\bdescargue? (el|este) (archivo|adjunto|documento)\b/gi
      ])
    },
    {
      key: "secrecy", label: "Exigencias de secreto",
      why: "“No le diga a nadie” es la señal que protege a todas las demás. Un asunto legítimo sobrevive a un segundo par de ojos — una estafa necesita que nunca los tenga.",
      patterns: [
        /\bno le diga a nadie\b/gi, /\bno se lo diga\b/gi,
        /\bmantenga (esto|lo) en secreto\b/gi,
        /\bque quede entre nosotros\b/gi,
        /\bno cuelgue\b/gi, /\bpermanezca en la línea\b/gi
      ]
    },
    {
      key: "remote", label: "Petición de acceso remoto",
      why: "Las estafas de soporte técnico terminan en el mismo lugar: un desconocido conectado a su computadora. Los equipos de soporte reales no llegan sin invitación pidiendo conectarse — un mensaje que te empuja a instalar una herramienta remota y dejar entrar a alguien está pidiendo la carga completa de la estafa.",
      patterns: [
        /\banydesk\b/gi, /\bteamviewer\b/gi,
        /\bacceso remoto\b/gi,
        /\bconectarse a su computadora\b/gi,
        /\bdéjenos conectarnos\b/gi,
        /\bdescargue (anydesk|teamviewer)\b/gi
      ]
    }
  ];

  var ES = (document.documentElement.lang || "en")
    .toLowerCase().indexOf("es") === 0;
  var TELLS = ES ? TELLS_ES : TELLS_EN;
  var STR = ES ? {
    empty: "Pega primero el mensaje — el cuadro de arriba está vacío.",
    strong: "Este mensaje muestra señales de una estafa — trátalo como una estafa.",
    some: "Este mensaje muestra algunas señales de estafa — detente y verifica antes de hacer nada.",
    none: "No se encontraron señales de estafa en lo que pegaste — lo cual no es lo mismo que seguro.",
    countNone: "El verificador no encontró ninguna de las señales que conoce en lo que pegaste. Lee la advertencia de abajo antes de relajarte.",
    countSome: function (n) {
      return "El verificador encontró " + n + (n === 1
        ? " tipo de señal de alerta en este mensaje, indicado abajo en el orden en que importa."
        : " tipos de señales de alerta en este mensaje, indicados abajo en el orden en que importan.");
    },
    flagged: "Marcado aquí:"
  } : {
    empty: "Paste the message first — the box above is empty.",
    strong: "This message shows signs of a scam — treat it as one.",
    some: "This message shows some signs of a scam — slow down and verify before you do anything.",
    none: "No scam signs found in what you pasted — which is not the same as safe.",
    countNone: "The checker found none of the warning signs it knows in what you pasted. Read the caveat below before you relax.",
    countSome: function (n) {
      return "The checker found " + n + (n === 1 ? " kind" : " kinds") +
        " of warning sign in this message, listed below in the order they matter.";
    },
    flagged: "Flagged here:"
  };

  function brandDomainHits(text) {
    /* A domain in the text that names a brand but is not the
       brand's real domain (or a subdomain of it). */
    var hits = [];
    var re = /\b(?:https?:\/\/)?((?:[a-z0-9-]+\.)+[a-z]{2,})\b/gi;
    var m;
    while ((m = re.exec(text)) !== null) {
      var domain = m[1].toLowerCase();
      for (var brand in BRAND_DOMAINS) {
        if (domain.indexOf(brand) === -1) continue;
        var real = BRAND_DOMAINS[brand];
        if (domain === real || domain.slice(-(real.length + 1)) === "." + real) continue;
        hits.push({ start: m.index, end: m.index + m[0].length, text: m[0], brand: brand });
      }
    }
    return hits;
  }

  function analyse(text) {
    var found = [];   // {tell, spans:[{start,end,text}]}
    TELLS.forEach(function (tell) {
      var spans = [];
      tell.patterns.forEach(function (re) {
        re.lastIndex = 0;
        var m;
        while ((m = re.exec(text)) !== null) {
          spans.push({ start: m.index, end: m.index + m[0].length, text: m[0] });
          if (m[0].length === 0) re.lastIndex++;
        }
      });
      if (tell.key === "lookalike") {
        brandDomainHits(text).forEach(function (h) { spans.push(h); });
      }
      if (spans.length) found.push({ tell: tell, spans: spans });
    });
    return found;
  }

  /* Battery hook (FEATURE-WAVE-2026-11-09): the deterministic
     engine, exposed for the node rehearsal in tests/. Harmless
     in the browser — a pure function of the pasted text. */
  if (typeof window !== "undefined") {
    window.__scamCheck = { analyse: analyse };
  }

  var textEl = document.getElementById("sk-text");
  var btn = document.getElementById("sk-check");
  var status = document.getElementById("sk-status");
  var results = document.getElementById("sk-results");
  if (!textEl || !btn || !results) return;

  function renderCopy(text, found) {
    var copy = document.getElementById("sk-copy");
    copy.textContent = "";
    var spans = [];
    found.forEach(function (f) {
      f.spans.forEach(function (s) { spans.push(s); });
    });
    spans.sort(function (a, b) { return a.start - b.start || a.end - b.end; });
    var pos = 0;
    spans.forEach(function (s) {
      if (s.start < pos) return; // overlapping flag: first one wins
      if (s.start > pos) copy.appendChild(document.createTextNode(text.slice(pos, s.start)));
      var mark = document.createElement("mark");
      mark.textContent = text.slice(s.start, s.end);
      copy.appendChild(mark);
      pos = s.end;
    });
    if (pos < text.length) copy.appendChild(document.createTextNode(text.slice(pos)));
  }

  btn.addEventListener("click", function () {
    var text = textEl.value;
    if (!text.trim()) {
      status.textContent = STR.empty;
      results.hidden = true;
      textEl.focus();
      return;
    }
    status.textContent = "";
    var found = analyse(text);
    var keys = {};
    found.forEach(function (f) { keys[f.tell.key] = true; });
    var n = found.length;
    var band = document.getElementById("sk-band");
    if (n >= 3 || keys.payment || keys.secrecy || keys.remote) {
      band.textContent = STR.strong;
    } else if (n >= 1) {
      band.textContent = STR.some;
    } else {
      band.textContent = STR.none;
    }
    document.getElementById("sk-count").textContent =
      n === 0 ? STR.countNone : STR.countSome(n);
    var list = document.getElementById("sk-tells");
    list.textContent = "";
    found.forEach(function (f) {
      var li = document.createElement("li");
      var strong = document.createElement("strong");
      strong.textContent = f.tell.label + ":";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(" " + f.tell.why +
        " " + STR.flagged + " “" + f.spans[0].text + "”."));
      list.appendChild(li);
    });
    document.getElementById("sk-tells-wrap").hidden = n === 0;
    renderCopy(text, found);
    results.hidden = false;
    results.scrollIntoView({ behavior: "smooth", block: "start" });
    band.focus({ preventScroll: true });
  });
})();
