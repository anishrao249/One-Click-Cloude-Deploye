/* Runs in <head> (external file, CSP 'self' safe) to prevent flash of wrong theme. */
(function () {
  "use strict";
  var KEY = "deployease-theme";

  function preferred() {
    try {
      var saved = window.localStorage.getItem(KEY);
      if (saved === "light" || saved === "dark") return saved;
    } catch (e) { /* storage disabled */ }
    return "light";
  }

  function apply(theme) {
    var t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    document.documentElement.setAttribute("data-bs-theme", t);
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      var next = t === "dark" ? "white" : "dark";
      btn.setAttribute("aria-label", "Switch to " + next + " theme");
      btn.setAttribute("title", "Switch to " + next + " theme");
      var sun = btn.querySelector("[data-icon-sun]");
      var moon = btn.querySelector("[data-icon-moon]");
      if (sun) sun.classList.toggle("d-none", t !== "dark");
      if (moon) moon.classList.toggle("d-none", t === "dark");
    });
  }

  function toggle() {
    var current = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
    var next = current === "dark" ? "light" : "dark";
    try { window.localStorage.setItem(KEY, next); } catch (e) { /* ignore */ }
    apply(next);
  }

  apply(preferred());

  document.addEventListener("DOMContentLoaded", function () {
    apply(document.documentElement.getAttribute("data-theme") || preferred());
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", toggle);
    });
  });

  window.DETheme = {
    apply: apply,
    toggle: toggle,
    current: function () { return document.documentElement.getAttribute("data-theme") || "dark"; }
  };
})();
