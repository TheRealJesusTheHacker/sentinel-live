// PRODUCTS-2026-10-30: the copy-the-BTC-address button on /products.
// Same clipboard pattern as tools.js: the Clipboard API when the
// browser allows it, an honest fallback message when it does not.
// Nothing is sent, stored, or logged — the address is already
// printed on the page; this only saves typing it.
(function () {
  var btn = document.getElementById('btc-copy');
  var addr = document.getElementById('btc-addr');
  var status = document.getElementById('btc-status');
  if (!btn || !addr || !status) { return; }
  btn.addEventListener('click', function () {
    var s = addr.textContent.trim();
    function done() {
      status.textContent = "Copied — check the address in your wallet matches before you send.";
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(s).then(done, function () {
        status.textContent = "Copy was blocked by the browser — select the address and copy it by hand.";
      });
    } else {
      status.textContent = "Select the address and copy it by hand.";
    }
  });
})();
