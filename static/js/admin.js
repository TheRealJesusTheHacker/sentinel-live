async function load() {
  const t = document.getElementById('ds').value;
  const rowsEl = document.getElementById('rows');
  const r = await fetch('/api/admin/submissions?type=' + encodeURIComponent(t) + '&limit=200');
  if (!r.ok) { note(rowsEl, 'warn', 'Access denied.'); return; }
  const d = await r.json();
  document.getElementById('total').textContent = d.total + ' records';
  document.getElementById('csv').href = '/api/admin/export?type=' + encodeURIComponent(t) + '&format=csv';
  if (!d.rows.length) { note(rowsEl, 'dim', 'No records yet.'); return; }
  // AUDIT-2026-10-31 (CodeQL alert #6, js/xss-through-dom): the table is
  // built with DOM APIs and textContent only — stored submission values
  // (attacker-controlled via the public forms) are never reinterpreted
  // as HTML. The previous build escaped every value by hand before
  // assigning an HTML string; this removes the HTML sink entirely.
  const cols = Object.keys(d.rows[0]);
  const table = document.createElement('table');
  const head = document.createElement('tr');
  cols.forEach(c => { const th = document.createElement('th'); th.textContent = c; head.appendChild(th); });
  table.appendChild(head);
  d.rows.forEach(row => {
    const tr = document.createElement('tr');
    cols.forEach(c => { const td = document.createElement('td'); td.textContent = row[c] == null ? '' : String(row[c]); tr.appendChild(td); });
    table.appendChild(tr);
  });
  rowsEl.replaceChildren(table);
}
function note(el, cls, text) {
  const p = document.createElement('p');
  p.className = cls;
  p.textContent = text;
  el.replaceChildren(p);
}
document.getElementById('load').onclick = load;
