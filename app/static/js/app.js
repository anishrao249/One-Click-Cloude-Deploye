/* Shared helpers. No inline scripts are allowed by the Content-Security-Policy, so behaviour lives here. */
(function () {
  "use strict";

  const csrf = () => document.querySelector('meta[name="csrf-token"]').content;

  const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

  async function api(url, { method = "POST", body } = {}) {
    const upper = method.toUpperCase();
    const headers = { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" };
    if (!SAFE_METHODS.has(upper)) {
      headers["X-CSRFToken"] = csrf();
    }
    const opts = { method: upper, credentials: "same-origin", headers };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(url, opts);
    } catch (e) {
      return { ok: false, status: 0, data: { error: { message: "Network error: " + e.message } } };
    }
    let data = {};
    try { data = await resp.json(); } catch (e) { /* non-JSON response */ }
    if (resp.status === 401) {
      window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname);
    }
    return { ok: resp.ok, status: resp.status, data };
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v; else if (v !== null && v !== undefined) node.setAttribute(k, v);
    }
    for (const c of children) node.append(c instanceof Node ? c : document.createTextNode(String(c ?? "")));
    return node;
  }

  function alertBox(kind, message, extra) {
    const box = el("div", { class: `alert alert-${kind} small mb-0` }, message);
    if (extra) box.append(" ", extra);
    return box;
  }

  function checkList(checks) {
    const icons = { pass: "bi-check-circle-fill text-success", warn: "bi-exclamation-triangle-fill text-warning",
                    fail: "bi-x-circle-fill text-danger" };
    const ul = el("ul", { class: "list-group list-group-flush check-list" });
    for (const c of checks || []) {
      ul.append(el("li", { class: "list-group-item d-flex gap-2 align-items-start" },
        el("i", { class: "bi " + (icons[c.status] || icons.fail) }),
        el("div", {}, el("strong", {}, c.name), el("div", { class: "small text-body-secondary" }, c.message))));
    }
    return ul;
  }

  function errorMessage(data, fallback) {
    return (data && data.error && data.error.message) || fallback || "Something went wrong.";
  }

  window.DE = { api, el, alertBox, checkList, errorMessage, csrf };

  // Confirmations and busy states for plain forms.
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
      e.preventDefault();
      return;
    }
    if (form.dataset.busy) {
      const btn = form.querySelector("button");
      if (btn) { btn.disabled = true; btn.textContent = form.dataset.busy; }
    }
  });

  document.querySelectorAll("[data-autosubmit]").forEach((s) => s.addEventListener("change", () => s.form.submit()));

  // Show/hide fields by application type on the "new application" form.
  const typeSelect = document.querySelector("#app-form select[name='deployment_type']");
  if (typeSelect) {
    const sync = () => document.querySelectorAll("[data-show-for]").forEach((node) => {
      node.classList.toggle("d-none", !node.dataset.showFor.split(" ").includes(typeSelect.value));
    });
    typeSelect.addEventListener("change", sync);
    sync();
  }
})();
