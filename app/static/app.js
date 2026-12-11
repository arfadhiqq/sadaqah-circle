// Small progressive enhancements. Every page still works without JavaScript.
(function () {
  "use strict";
  var csrf = function () { var i = document.querySelector('input[name="csrf"]'); return i ? i.value : ""; };

  // Auto-submit filters (month, area, role pickers)
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form && el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit(); });
  });

  // Confirm before important actions
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!window.confirm(f.dataset.confirm)) e.preventDefault(); });
  });

  // Stop double-saving: disable the submit button once a form is sent
  document.querySelectorAll("form[data-once]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return;
      if (f.dataset.sent) { e.preventDefault(); return; }
      f.dataset.sent = "1";
      setTimeout(function () {
        f.querySelectorAll("button:not([type=button])").forEach(function (b) { b.disabled = true; b.setAttribute("aria-busy", "true"); });
      }, 0);
    });
  });

  // Dialogs (add income / expense / void)
  function openDialog(id, src) {
    var d = document.getElementById(id);
    if (!d || !d.showModal) return;
    if (src) Object.keys(src.dataset).forEach(function (k) {
      if (k.indexOf("f") !== 0 || k === "f") return;
      var name = k.charAt(1).toLowerCase() + k.slice(2), val = src.dataset[k];
      var input = d.querySelector('[name="' + name + '"]'); if (input) input.value = val;
      var show = d.querySelector('[data-show="' + name + '"]'); if (show) show.textContent = val;
    });
    d.showModal();
    var first = d.querySelector("input:not([type=hidden]):not([type=radio]), select, textarea");
    if (first) first.focus();
  }
  document.querySelectorAll("[data-open]").forEach(function (b) {
    b.addEventListener("click", function () { openDialog(b.dataset.open, b); });
  });
  document.querySelectorAll("[data-close]").forEach(function (b) {
    b.addEventListener("click", function () { var d = b.closest("dialog"); if (d) d.close(); });
  });
  document.querySelectorAll("dialog").forEach(function (d) {
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); });
  });
  if (location.hash.length > 1) openDialog(location.hash.slice(1));

  // Income form: show "pledge month" only for monthly pledges
  document.querySelectorAll("[data-toggle-month]").forEach(function (r) {
    r.addEventListener("change", function () {
      var f = r.closest("form"), field = f && f.querySelector("[data-month-field]");
      if (field) field.hidden = r.dataset.toggleMonth !== "on";
    });
  });

  // Log WhatsApp reminders when the button is tapped (the link itself opens WhatsApp)
  document.querySelectorAll("a[data-log]").forEach(function (a) {
    a.addEventListener("click", function () {
      try { fetch(a.dataset.log, { method: "POST", headers: { "X-CSRF-Token": csrf() }, keepalive: true, credentials: "same-origin" }); } catch (e) {}
      a.classList.add("sent");
      var row = a.closest("tr"); var pill = row && row.querySelector("td[data-label=Reminded]");
      if (pill) pill.innerHTML = '<span class="pill ok">Opened just now</span>';
    });
  });

  // Copy text, print, reveal password, dismiss messages
  document.querySelectorAll("[data-copy]").forEach(function (b) {
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(b.dataset.copy).then(function () { b.lastChild.textContent = " Copied"; });
    });
  });
  document.querySelectorAll("[data-print]").forEach(function (b) { b.addEventListener("click", function () { window.print(); }); });
  document.querySelectorAll("[data-reveal]").forEach(function (b) {
    b.addEventListener("click", function () {
      var i = document.getElementById(b.dataset.reveal); var show = i.type === "password";
      i.type = show ? "text" : "password"; b.textContent = show ? "Hide" : "Show";
    });
  });
  document.querySelectorAll("[data-dismiss]").forEach(function (b) {
    b.addEventListener("click", function () { b.closest(".flash").remove(); });
  });

  // Mobile menu
  var toggle = document.querySelector("[data-nav-toggle]"), scrim = document.querySelector("[data-nav-close]");
  function setNav(open) {
    document.body.classList.toggle("nav-open", open);
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (scrim) scrim.hidden = !open;
  }
  if (toggle) toggle.addEventListener("click", function () { setNav(!document.body.classList.contains("nav-open")); });
  if (scrim) scrim.addEventListener("click", function () { setNav(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") setNav(false); });
})();
