/* The one-click Deploy button (and "Deploy this version" for an older package). */
(function () {
  "use strict";
  const main = document.getElementById("deploy-button");
  const result = document.getElementById("deploy-result");
  if (!main) return;

  async function deploy(packageId, button) {
    button.disabled = true;
    const original = button.innerHTML;
    button.textContent = "Starting deployment…";
    const res = await DE.api(main.dataset.deployUrl, { body: packageId ? { package_id: packageId } : {} });
    if (res.status === 202) {
      window.location.href = res.data.url;
      return;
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
