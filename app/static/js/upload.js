/* ZIP upload with duplicate pre-check (architecture §10, checkpoint 1) and progress. */
(function () {
  "use strict";
  const zone = document.getElementById("upload-zone");
  if (!zone) return;
  const input = document.getElementById("upload-input");
  const button = document.getElementById("upload-button");
  const progress = document.getElementById("upload-progress");
  const bar = progress.querySelector(".progress-bar");
  const result = document.getElementById("upload-result");
  const maxBytes = parseInt(zone.dataset.maxMb, 10) * 1024 * 1024;

  const show = (node) => { result.replaceChildren(node); };
  const setBusy = (busy) => { button.disabled = busy; input.disabled = busy; };

  async function sha256Hex(file) {
    // Web Crypto is only available on https or localhost; the server always re-checks anyway.
    if (!(window.crypto && crypto.subtle)) return null;
    const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  function duplicateAlert(data) {
    const details = (data.error && data.error.details) || {};
    const link = details.application_url ? DE.el("a", { href: details.application_url, class: "alert-link" }, "Open that application") : null;
    return DE.alertBox("danger", "⛔ Duplicate project blocked: " + DE.errorMessage(data), link);
  }

  function reportView(data, kind) {
    const wrap = DE.el("div");
    const msg = { Passed: "Package accepted — validation passed.", Warning: "Package accepted with warnings.",
                  Failed: "Validation failed — fix the issues below and upload again." }[data.validation_status];
    wrap.append(DE.alertBox(kind, msg + (data.file_count ? ` (${data.file_count} files)` : "")));
    if (data.report) wrap.append(DE.checkList(data.report.checks));
    return wrap;
  }

  function upload(file) {
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      const form = new FormData();
      form.append("file", file);
      xhr.open("POST", zone.dataset.uploadUrl);
      xhr.setRequestHeader("X-CSRFToken", DE.csrf());
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      xhr.setRequestHeader("Accept", "application/json");
      xhr.upload.addEventListener("progress", (e) => {
        if (e.lengthComputable) {
          const pct = Math.round((e.loaded / e.total) * 100);
          bar.style.width = pct + "%";
          bar.textContent = pct < 100 ? pct + "%" : "Validating…";
        }
      });
      xhr.addEventListener("load", () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
        resolve({ status: xhr.status, data });
      });
      xhr.addEventListener("error", () => resolve({ status: 0, data: { error: { message: "Network error during upload." } } }));
      xhr.send(form);
    });
  }

  async function start(file) {
    if (!file) { show(DE.alertBox("warning", "Choose a .zip file first.")); return; }
    if (!file.name.toLowerCase().endsWith(".zip")) { show(DE.alertBox("warning", "Only .zip files are supported.")); return; }
    if (file.size > maxBytes) { show(DE.alertBox("warning", `The file is larger than ${zone.dataset.maxMb} MB.`)); return; }
    setBusy(true);
    try {
      show(DE.alertBox("info", "Checking whether this project was uploaded before…"));
      let hash = null;
      try { hash = await sha256Hex(file); } catch (e) { hash = null; }
      if (hash) {
        const pre = await DE.api(zone.dataset.precheckUrl,
          { body: { archive_sha256: hash, size: file.size, application_id: parseInt(zone.dataset.appId, 10) } });
        if (pre.status === 409) { show(duplicateAlert(pre.data)); return; }
        if (!pre.ok) { show(DE.alertBox("danger", DE.errorMessage(pre.data))); return; }
      }
      show(DE.alertBox("info", "Uploading…"));
      progress.classList.remove("d-none");
      bar.style.width = "0%";
      const res = await upload(file);
      progress.classList.add("d-none");
      if (res.status === 201) {
        show(reportView(res.data, res.data.validation_status === "Passed" ? "success" : "warning"));
        setTimeout(() => window.location.reload(), 1800);
      } else if (res.status === 409) {
        show(duplicateAlert(res.data));
      } else if (res.status === 422) {
        show(reportView(res.data, "danger"));
      } else {
        show(DE.alertBox("danger", DE.errorMessage(res.data, `Upload failed (HTTP ${res.status}).`)));
      }
    } finally {
      setBusy(false);
    }
  }

  button.addEventListener("click", () => start(input.files[0]));
  ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("dragover"); }));
  ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("dragover"); }));
  zone.addEventListener("drop", (e) => {
    const file = e.dataTransfer.files[0];
    if (file) {
      const dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      start(file);
    }
  });
})();
