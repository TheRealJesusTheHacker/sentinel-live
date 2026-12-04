/* R4-S2-2026-10-31: the Domain Check page's tool.
   POSTs the domain to our own /api/domain-check and renders the
   JSON report with textContent only — SPF/DMARC/TLS/breach values
   come from public records for a domain the visitor chose, so
   they are never inserted as markup. The domain lives only in
   this page's input and the one request; the server stores
   nothing about it (see the page's Privacy section). */
(function () {
  function tsToken(form) {
    var i = form.querySelector('input[name="cf-turnstile-response"]');
    return i ? i.value : '';
  }
  function tsReset() {
    if (window.turnstile) { try { window.turnstile.reset(); } catch (e) {} }
  }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  var form = document.getElementById('dc-form');
  if (!form) return;
  var status = document.getElementById('dc-status');
  var button = document.getElementById('dc-submit');
  var results = document.getElementById('dc-results');
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var domain = document.getElementById('dc-domain').value.trim();
    status.textContent = 'Checking public records…';
    button.disabled = true;
    while (results.firstChild) results.removeChild(results.firstChild);
    fetch('/api/domain-check', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        domain: domain,
        'cf-turnstile-response': tsToken(form)
      })
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return {ok: res.ok, data: data};
      });
    }).then(function (r) {
      button.disabled = false;
      tsReset();
      if (!r.ok) {
        status.textContent = (r.data && r.data.detail) ||
          'The check did not go through — please try again.';
        return;
      }
      status.textContent = '';
      var d = r.data;
      results.appendChild(el('p', 'svc-note', d.limits));
      if (!d.dns_available) {
        results.appendChild(el('p', 'dim',
          'DNS records could not be read just now, so the SPF and ' +
          'DMARC answers below may be incomplete — try again in a ' +
          'few minutes.'));
      }
      var spfCard = el('article', 'breach-card');
      spfCard.appendChild(el('h3', null, 'SPF — who may send email for this domain'));
      if (d.spf.present) {
        spfCard.appendChild(el('p', null,
          'An SPF record is published' +
          (d.spf.record_count > 1
            ? ' — in fact ' + d.spf.record_count + ' of them, which is ' +
              'a problem: mail servers expect exactly one, and extras ' +
              'can make the record be ignored.'
            : '.') +
          (d.spf.all
            ? ' Its closing rule for other senders is: ' + d.spf.all + '.'
            : '')));
      } else {
        spfCard.appendChild(el('p', 'breach-found',
          'No SPF record found. Nothing published says which mail ' +
          'servers may send for this domain, so forged mail using ' +
          'this domain is easier to pass off.'));
      }
      results.appendChild(spfCard);

      var dmarcCard = el('article', 'breach-card');
      dmarcCard.appendChild(el('h3', null, 'DMARC — what happens to forged email'));
      if (d.dmarc.present) {
        var pol = d.dmarc.policy || 'not stated';
        dmarcCard.appendChild(el('p', null,
          'A DMARC record is published, with policy: ' + pol + '.' +
          (pol === 'none'
            ? ' That policy only watches and reports — forged mail ' +
              'is still delivered. Quarantine or reject is the ' +
              'setting that actually stops it.'
            : '')));
      } else {
        dmarcCard.appendChild(el('p', 'breach-found',
          'No DMARC record found. Receiving mail servers get no ' +
          'instructions for forged mail using this domain — the ' +
          'single most fixable gap on this page.'));
      }
      results.appendChild(dmarcCard);

      var tlsCard = el('article', 'breach-card');
      tlsCard.appendChild(el('h3', null, 'TLS grade: ' + d.tls.grade));
      if (d.tls.blocked) {
        tlsCard.appendChild(el('p', null,
          'This domain points at a non-public address, so the ' +
          'encryption check was not run — this tool only ever ' +
          'talks to public websites.'));
      } else if (!d.tls.reachable && d.tls.grade !== 'F') {
        tlsCard.appendChild(el('p', null,
          'The public website could not be reached from here, so ' +
          'there is nothing to grade. A domain can have email ' +
          'without a website — that alone is not a finding.'));
      } else {
        var bits = [];
        if (d.tls.protocol) bits.push('Protocol: ' + d.tls.protocol);
        bits.push('Certificate valid: ' + (d.tls.cert_valid ? 'yes' : 'no'));
        bits.push('Name on the certificate matches this domain: ' +
          (d.tls.hostname_match ? 'yes' : 'no'));
        if (d.tls.days_to_expiry != null) {
          bits.push('Days until the certificate expires: ' +
            d.tls.days_to_expiry +
            (d.tls.expiry ? ' (' + d.tls.expiry + ')' : ''));
        }
        tlsCard.appendChild(el('p', null, bits.join(' · ')));
        if (d.tls.grade === 'F') {
          tlsCard.appendChild(el('p', 'breach-found',
            'Browsers will warn visitors about this site until the ' +
            'certificate problem is fixed.'));
        }
      }
      results.appendChild(tlsCard);

      var breachCard = el('article', 'breach-card');
      breachCard.appendChild(el('h3', null, 'Known public breaches'));
      if (!d.breach.available) {
        breachCard.appendChild(el('p', 'dim',
          'The breach data could not be read just now, so this ' +
          'part of the check has no answer — that is not the same ' +
          'as a clean result.'));
      } else if (!d.breach.found) {
        breachCard.appendChild(el('p', 'breach-clean',
          'This domain does not appear as the site involved in the ' +
          'public breach records checked. That covers the records ' +
          'in that data only — not every breach anywhere.'));
      } else {
        breachCard.appendChild(el('p', 'breach-found',
          'This domain appears as the site involved in ' +
          d.breach.breaches.length +
          (d.breach.breaches.length === 1
            ? ' known public breach:' : ' known public breaches:')));
        d.breach.breaches.forEach(function (b) {
          var line = b.name || 'Unnamed breach';
          if (b.date) line += ' — breached ' + b.date;
          if (b.exposed_data && b.exposed_data.length) {
            line += '. Exposed data: ' + b.exposed_data.join(', ');
          }
          breachCard.appendChild(el('p', null, line));
        });
        breachCard.appendChild(el('p', 'breach-source',
          'Source: XposedOrNot breach metadata, via this site\u2019s Breach Check data'));
      }
      results.appendChild(breachCard);

      var cta = el('p', null, '');
      var a = el('a', 'btn-link', 'Book an appointment →');
      a.setAttribute('href', '/book');
      cta.appendChild(a);
      results.appendChild(cta);
    }).catch(function () {
      button.disabled = false;
      tsReset();
      status.textContent = 'That did not go through — please try again.';
    });
  });
})();
