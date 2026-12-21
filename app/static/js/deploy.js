/* The one-click Deploy button (and "Deploy this version" for an older package). */
(function () {
  "use strict";
  const main = document.getElementById("deploy-button");
  const result = document.getElementById("deploy-result");
  if (!main) return;

  async function deploy(packageId, button, confirmName) {
    button.disabled = true;
    const original = button.innerHTML;
    button.textContent = "Starting deployment…";
    const payload = {};
    if (packageId) payload.package_id = packageId;
    if (confirmName) payload.confirm = confirmName;
    const res = await DE.api(main.dataset.deployUrl, { body: payload });
    if (res.status === 202) {
      window.location.href = res.data.url;
      return;
    }
    if (res.status === 400 && res.data && res.data.error && res.data.error.code === "CONFIRM_REQUIRED") {
      const typed = window.prompt("This is a production environment. Type the application name to confirm deployment:");
      if (typed) return deploy(packageId, button, typed);
    }
    button.disabled = false;
    button.innerHTML = original;
    result.replaceChildren(DE.alertBox("danger", DE.errorMessage(res.data, `Deployment could not start (HTTP ${res.status}).`)));
  }

  main.addEventListener("click", () => deploy(null, main));
  document.querySelectorAll("[data-deploy-package]").forEach((btn) =>
    btn.addEventListener("click", () => {
      if (window.confirm(`Deploy package #${btn.dataset.deployPackage}?`)) deploy(btn.dataset.deployPackage, btn);
    }));
})();
