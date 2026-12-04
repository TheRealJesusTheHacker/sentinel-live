/* MOTION-2026-11-04 — Motion & Quality Design Program, SITE lane.
   Shared motion + ten-state helpers for the public website.
   Patterns: M-03 rolling digits (genuine change only), M-06 drawn
   tick factory, M-08 submit morph helpers, M-09 capped stagger,
   inline field validation, and draft preservation for the intake
   and booking forms (session loss never loses typed work).
   Reduced motion: everything collapses to instant state changes. */
window.SSG = window.SSG || {};
(function () {
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  SSG.reducedMotion = reduced;

  /* ---------- M-06: drawn tick ---------- */
  SSG.tickSVG = function (size) {
    size = size || 22;
    return '<svg class="m-tick" width="' + size + '" height="' + size +
      '" viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="24"></circle>' +
      '<path d="M15 27l7 7 15-16"></path></svg>';
  };

  /* ---------- M-08: submit morph helpers ---------- */
  SSG.morphStart = function (btn) {
    if (!btn) return;
    btn.classList.remove('is-done');
    btn.classList.add('is-working');
    btn.setAttribute('aria-busy', 'true');
  };
  SSG.morphDone = function (btn, statusEl, nextLine) {
    if (btn) {
      btn.classList.remove('is-working');
      btn.classList.add('is-done');
      btn.removeAttribute('aria-busy');
    }
    if (statusEl && !reduced) {
      var tick = document.createElement('span');
      tick.innerHTML = SSG.tickSVG(20);
      tick.style.marginRight = '8px';
      statusEl.insertBefore(tick, statusEl.firstChild);
    }
    if (statusEl && nextLine) {
      var next = document.createElement('span');
      next.textContent = ' ' + nextLine;
      statusEl.appendChild(next);
    }
  };
  SSG.morphFail = function (btn) {
    if (!btn) return;
    btn.classList.remove('is-working', 'is-done');
    btn.removeAttribute('aria-busy');
  };

  /* ---------- M-09: capped list stagger (70 ms, first 10) ---------- */
  function stagger() {
    if (reduced) return;
    var lists = document.querySelectorAll('.stagger-list');
    Array.prototype.forEach.call(lists, function (list) {
      var kids = list.children;
      for (var i = 0; i < kids.length && i < 10; i++) {
        kids[i].style.setProperty('--stagger-i', i);
        kids[i].classList.add('stagger-in');
      }
    });
  }

  /* ---------- M-03: rolling digits — roll ONLY on genuine change.
     First paint sets the value instantly (never rolls a long page).
     A later text change (live DEFCON/status refresh) rebuilds the
     digit columns and rolls each digit with a 100 ms stagger. ---- */
  function buildDigits(el, value) {
    el.textContent = '';
    el.classList.add('roll-num');
    var idx = 0;
    String(value).split('').forEach(function (ch) {
      if (/\d/.test(ch)) {
        var col = document.createElement('span');
        col.className = 'roll-digit';
        col.style.setProperty('--roll-i', idx++);
        var stack = document.createElement('span');
        for (var d = 0; d <= 9; d++) {
          var cell = document.createElement('span');
          cell.textContent = d;
          cell.style.display = 'block';
          cell.style.height = '1em';
          cell.style.lineHeight = '1';
          stack.appendChild(cell);
        }
        col.appendChild(stack);
        el.appendChild(col);
        requestAnimationFrame(function () {
          stack.style.transform = 'translateY(-' + ch + 'em)';
        });
      } else {
        var plain = document.createElement('span');
        plain.textContent = ch;
        el.appendChild(plain);
      }
    });
  }
  function initRoll() {
    var els = document.querySelectorAll('[data-roll]');
    Array.prototype.forEach.call(els, function (el) {
      var initial = (el.getAttribute('data-roll') || el.textContent || '').trim();
      el.setAttribute('data-roll-current', initial);
      if (reduced) return; // plain text stays; no columns needed
      var mo = new MutationObserver(function () {
        var now = (el.textContent || '').trim();
        var cur = el.getAttribute('data-roll-current');
        if (now && now !== cur && /^[\d.,%]+$/.test(now)) {
          el.setAttribute('data-roll-current', now);
          buildDigits(el, now);
        }
      });
      mo.observe(el, { childList: true, characterData: true, subtree: true });
    });
  }
  SSG.rollTo = function (el, value) {
    if (!el) return;
    var v = String(value).trim();
    el.setAttribute('data-roll-current', v);
    if (reduced) { el.textContent = v; return; }
    buildDigits(el, v);
  };

  /* ---------- Ten-state: inline field validation ---------- */
  function fieldError(field, msg) {
    var wrap = field.closest('.field') || field.parentNode;
    var old = wrap.querySelector('.field-error');
    if (old) old.remove();
    field.classList.remove('field-invalid');
    field.removeAttribute('aria-invalid');
    if (!msg) return;
    field.classList.add('field-invalid');
    field.setAttribute('aria-invalid', 'true');
    var note = document.createElement('span');
    note.className = 'field-error';
    note.setAttribute('role', 'alert');
    note.textContent = msg;
    wrap.appendChild(note);
  }
  function validateField(field) {
    var v = (field.value || '').trim();
    if (field.hasAttribute('required') && !v) {
      fieldError(field, 'This field is needed — please fill it in.');
      return false;
    }
    if (field.type === 'email' && v && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) {
      fieldError(field, 'That email address does not look complete — check for a missing @ or ending.');
      return false;
    }
    if (field.type === 'tel' && v && field.value.replace(/[^\d]/g, '').length < 7) {
      fieldError(field, 'That phone number looks too short — include the area code.');
      return false;
    }
    fieldError(field, '');
    return true;
  }
  function initValidation() {
    var forms = document.querySelectorAll('form.contact-form, form#newsletter-form');
    Array.prototype.forEach.call(forms, function (form) {
      Array.prototype.forEach.call(
        form.querySelectorAll('input, select, textarea'), function (field) {
          field.addEventListener('blur', function () { validateField(field); });
          field.addEventListener('input', function () {
            if (field.classList.contains('field-invalid')) validateField(field);
          });
        });
    });
  }
  SSG.validateField = validateField;
  SSG.fieldError = fieldError;

  /* ---------- Ten-state: draft preservation (intake + booking).
     Typed input is saved locally as it changes and restored on
     return, so a lost session or an accidental navigation never
     loses the work. Cleared when the form is reset after a
     successful send. Drafts hold only what the visitor typed into
     these two public forms — nothing is sent anywhere. ---------- */
  function initDrafts() {
    ['intake-form', 'book-form'].forEach(function (id) {
      var form = document.getElementById(id);
      if (!form) return;
      var key = 'ssg-draft-' + id;
      try {
        var saved = JSON.parse(localStorage.getItem(key) || 'null');
        if (saved) {
          Object.keys(saved).forEach(function (name) {
            var f = form.querySelector('[name="' + name + '"]');
            if (f && !f.value) f.value = saved[name];
          });
        }
      } catch (e) { /* storage unavailable — form works as before */ }
      form.addEventListener('input', function () {
        try {
          var data = {};
          Array.prototype.forEach.call(
            form.querySelectorAll('input, select, textarea'), function (f) {
              if (f.name && f.type !== 'hidden' && f.name !== 'website' &&
                  f.name.indexOf('cf-turnstile') !== 0) data[f.name] = f.value;
            });
          localStorage.setItem(key, JSON.stringify(data));
        } catch (e) { /* ignore */ }
      });
      form.addEventListener('reset', function () {
        try { localStorage.removeItem(key); } catch (e) { /* ignore */ }
      });
    });
  }

  function init() { stagger(); initRoll(); initValidation(); initDrafts(); }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else { init(); }
})();
