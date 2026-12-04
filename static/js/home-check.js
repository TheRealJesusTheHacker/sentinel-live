/* FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 18): the guided
   home check's summary builder. STATELESS BY CONSTRUCTION: this
   script reads the radio answers in this page, sorts the fixes
   of the "no"/"unsure" answers by their server-rendered
   data-priority, and writes the list into this page. It makes
   NO network request and writes NO browser storage of any kind,
   and there is no form and no endpoint to send answers to —
   closing the page forgets everything, exactly as the page
   states. */
(function () {
  var root = document.getElementById('home-check');
  if (!root) return;
  var list = document.getElementById('hc-fix-list');
  var progress = document.getElementById('hc-progress');
  var clear = document.getElementById('hc-all-clear');
  if (!list || !progress) return;
  var es = (root.getAttribute('data-lang') || 'en') === 'es';
  var STR = es ? {
    answered: function (a, t) {
      return 'Has respondido ' + a + ' de ' + t + ' preguntas. Tu lista de prioridades está abajo, lo más importante primero.';
    },
    noneYet: 'Responde las preguntas de arriba y esta lista se construye sola: cada «No» y cada «No estoy seguro» llega aquí, lo más importante primero.'
  } : {
    answered: function (a, t) {
      return 'You have answered ' + a + ' of ' + t + ' questions. Your fix-first list is below, most important first.';
    },
    noneYet: 'Answer the questions above and this list builds itself — every “No” and “Not sure” lands here, most important first.'
  };
  var boxes = Array.prototype.slice.call(
    root.querySelectorAll('fieldset.hc-check'));
  function rebuild() {
    var answered = 0;
    var fixes = [];
    boxes.forEach(function (box) {
      var picked = box.querySelector('input[type="radio"]:checked');
      if (!picked) return;
      answered += 1;
      if (picked.value === 'no' || picked.value === 'unsure') {
        fixes.push({
          priority: parseInt(box.getAttribute('data-priority') || '99', 10),
          text: box.getAttribute('data-fix') || ''
        });
      }
    });
    fixes.sort(function (a, b) { return a.priority - b.priority; });
    list.innerHTML = '';
    fixes.forEach(function (f) {
      var li = document.createElement('li');
      li.textContent = f.text;
      list.appendChild(li);
    });
    if (clear) clear.hidden = !(answered === boxes.length && fixes.length === 0);
    progress.textContent = answered === 0
      ? STR.noneYet
      : STR.answered(answered, boxes.length);
  }
  root.addEventListener('change', rebuild);
  rebuild();
})();
