/* Live deployment page: stage tracker + log tail, polling while the deployment is active. */
(function () {
  "use strict";
  const view = document.getElementById("log-view");
  if (!view) return;
  const tracker = document.getElementById("stage-tracker");
  const follow = document.getElementById("log-follow");
  const spinner = document.getElementById("log-spinner");
  const PIPELINE = Array.from(tracker.querySelectorAll("li")).map((li) => li.dataset.stage);
  const BADGE_MAP = {
    Running: "emerald", Failed: "crimson", "Rolled Back": "amber", "Rolling Back": "amber",
    Pending: "amber", Validating: "sky", Provisioning: "sky", Installing: "sky", Deploying: "amber", "Health Checking": "amber",
  };
  let lastId = 0;
  let reachedIndex = 0;

  function renderTracker(status) {
    const idx = PIPELINE.indexOf(status);
    if (idx >= 0) reachedIndex = Math.max(reachedIndex, idx);
    tracker.querySelectorAll("li").forEach((li, i) => {
      li.classList.remove("done", "current", "failed");
      if (status === "Running") li.classList.add("done");
      else if (i < reachedIndex) li.classList.add("done");
      else if (i === reachedIndex) li.classList.add(["Failed", "Rolled Back", "Rolling Back"].includes(status) ? "failed" : "current");
    });
  }

  function renderStatus(s) {
    const tone = BADGE_MAP[s.status] || "muted";
    const dot = DE.el("span", { class: "de-dot de-dot-" + tone });
    const badge = DE.el("span", { class: "de-badge" + (tone === "muted" ? "" : " de-badge-" + tone) }, dot, " " + s.status);
    document.getElementById("dep-status").replaceChildren(badge);
    renderTracker(s.status);
    const err = document.getElementById("dep-error");
    err.textContent = s.error || "";
    err.classList.toggle("d-none", !s.error);
    const urlBox = document.getElementById("dep-url");
    if (s.app_url && s.status === "Running") {
      const link = document.getElementById("dep-url-link");
      link.href = s.app_url;
      link.textContent = s.app_url;
      urlBox.classList.remove("d-none");
    }
    if (s.instance_id) document.getElementById("dep-instance").textContent = s.instance_id;
    if (s.public_ip) document.getElementById("dep-ip").textContent = s.public_ip;
    if (s.duration !== null && s.duration !== undefined) document.getElementById("dep-duration").textContent = s.duration + "s";
    spinner.classList.toggle("d-none", !s.active);
  }

  function appendLogs(rows) {
    const frag = document.createDocumentFragment();
    for (const r of rows) {
      const stageIdx = PIPELINE.indexOf(r.stage);
      if (stageIdx > reachedIndex) reachedIndex = stageIdx;
      const head = r.message.startsWith("=== ") || r.message.startsWith("▸ ");
      frag.append(DE.el("span", { class: `log-line ${r.level}${head ? " stage-head" : ""}` },
        DE.el("span", { class: "t" }, r.time), r.message));
      lastId = r.id;
    }
    view.append(frag);
    if (follow.checked) view.scrollTop = view.scrollHeight;
  }

  async function poll() {
    const res = await DE.api(view.dataset.logsUrl + "?after=" + lastId, { method: "GET" });
    if (res.ok) {
      appendLogs(res.data.logs);
      renderStatus(res.data.status);
      if (res.data.logs.length === 500) return setTimeout(poll, 50); // more to fetch
      if (res.data.status.active) return setTimeout(poll, 3000);
    } else {
      setTimeout(poll, 6000);
    }
  }

  renderTracker(tracker.dataset.status);
  poll();
})();
