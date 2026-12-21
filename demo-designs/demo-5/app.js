(function () {
  "use strict";
  const s = {
    view: "deployment-detail",
    env: "prod",
    appId: 1,
    depId: 42,
    unread: 2,
    revealSecrets: false,
    apps: [
      { id: 1, name: "flask-billing-api", stack: "Python Flask", status: "Running", ip: "13.233.118.42", region: "ap-south-1", inst: "i-09fa31bc2e", port: 8000, health: "/health" },
      { id: 2, name: "laravel-storefront", stack: "Laravel", status: "Running", ip: "54.179.44.19", region: "ap-southeast-1", inst: "i-01bb77de10", port: 80, health: "/up" },
      { id: 3, name: "node-realtime-ws", stack: "Node.js", status: "Deploying", ip: "3.110.88.204", region: "ap-south-1", inst: "i-04cd18aa9f", port: 3000, health: "/healthz" }
    ],
    deps: [
      { id: 42, appId: 1, app: "flask-billing-api", status: "Running", pkg: "#18 · a8f9c21d", dur: "1m 48s", when: "10:14 UTC" },
      { id: 41, appId: 3, app: "node-realtime-ws", status: "Deploying", pkg: "#17 · 4e91b0cc", dur: "…", when: "10:08 UTC" },
      { id: 40, appId: 2, app: "laravel-storefront", status: "Running", pkg: "#16 · 9d21f844", dur: "2m 19s", when: "Yesterday" }
    ],
    secrets: [
      { key: "DATABASE_URL", val: "mysql://de_user:x92Kf@127.0.0.1/billing" },
      { key: "STRIPE_WEBHOOK_SECRET", val: "whsec_9a8f12c04e71b30d" },
      { key: "FLASK_ENV", val: "production" }
    ],
    commands: [
      { label: "Live Deployment Runner (#42)", tag: "Runner", nav: "deployment-detail" },
      { label: "Dashboard Overview", tag: "View", nav: "dashboard" },
      { label: "Applications List", tag: "View", nav: "applications" },
      { label: "App Workbench (ZIP & EC2 Config)", tag: "Config", nav: "app-detail" },
      { label: "Register New Application", tag: "Action", nav: "app-new" },
      { label: "AWS Connections & Verification", tag: "Infra", nav: "aws" },
      { label: "Activity Audit Log", tag: "Logs", nav: "activity" },
      { label: "Admin · Users & Templates", tag: "Admin", nav: "admin-templates" }
    ]
  };

  const b = t => {
    const k = t.toLowerCase();
    return `<span class="badge ${["running","verified","passed","enabled"].includes(k)?"b-ok":k==="deploying"?"b-warn":"b-err"}">${t}</span>`;
  };
  const toast = m => { const d = document.createElement("div"); d.className = "toast"; d.textContent = m; document.getElementById("toasts").appendChild(d); setTimeout(()=>d.remove(),2400); };
  const go = (v, x={}) => { s.view = v; Object.assign(s, x); closePalette(); render(); window.scrollTo({top:0,behavior:"smooth"}); };

  function render() {
    document.getElementById("shell").classList.toggle("auth-mode", s.view === "auth");
    document.getElementById("n-count").textContent = s.unread;
    document.getElementById("n-count").classList.toggle("hidden", s.unread === 0);
    document.querySelectorAll(".sb-item[data-nav]").forEach(el => el.classList.toggle("active", el.dataset.nav === s.view));
    const map = {
      "deployment-detail": vRunner, dashboard: vDash, applications: vApps, "app-detail": vAppDetail, "app-new": vAppNew,
      deployments: vDeps, aws: vAws, "aws-detail": vAws, "aws-new": vAwsNew, activity: vAct, notifications: vNotes,
      "admin-users": vUsers, "admin-templates": vTemplates, auth: vAuth
    };
    document.getElementById("workspace").innerHTML = (map[s.view] || vRunner)();
    bind();
  }

  function vRunner() {
    const stages = ["Pending","Validating","Provisioning","Installing","Deploying","Health Check","Running"];
    return `
      <div class="head">
        <div><h1>Live Runner · Deployment #${s.depId} ${b("Running")}</h1><p>flask-billing-api · package #18 (a8f9c21d) · env: ${s.env}</p></div>
        <div style="display:flex;gap:8px;">
          <button class="btn" data-nav="app-detail">App Workbench</button>
          <button class="btn" data-toast="Downloaded deployment-${s.depId}.log">Download Log</button>
        </div>
      </div>

      <div class="stages">
        ${stages.map((stName, i) => `<div class="stage ${i < 6 ? "ok" : "ok"}">${stName}</div>`).join("")}
      </div>

      <div class="meta-strip">
        <div class="meta-box"><span>Instance ID</span><strong>i-09fa31bc2e</strong></div>
        <div class="meta-box"><span>Public IP</span><strong style="color:var(--mint);">13.233.118.42</strong></div>
        <div class="meta-box"><span>Region / Type</span><strong>ap-south-1 · t3.micro</strong></div>
        <div class="meta-box"><span>Duration</span><strong>01m 48s</strong></div>
      </div>

      <div class="split-2">
        <div class="col-stack">
          <div class="panel">
            <div class="panel-h"><h2>Live SSH / Gunicorn Output</h2><span class="mono" style="color:var(--mint);">● Follow ON</span></div>
            <div class="panel-b">
              <div class="terminal">
                <div style="color:var(--ice);">[10:14:01] === Validating === IAM caller arn:aws:iam::482910443190:user/deployease-bot</div>
                <div>[10:14:04] === Provisioning === Instance i-09fa31bc2e running at 13.233.118.42</div>
                <div>[10:14:08] === Installing === SSH connected (TOFU fingerprint verified)</div>
                <div>[10:14:15] ▸ Installing Python dependencies in /opt/deployease/apps/flask-billing-api/venv</div>
                <div>[10:14:46] ▸ Activating atomic release symlink &amp; reloading gunicorn + nginx</div>
                <div style="color:var(--mint);">[10:14:52] === Running === Health check HTTP 200 in 28 ms -> http://13.233.118.42/</div>
              </div>
            </div>
          </div>

          <div class="panel">
            <div class="panel-h"><h2>Deployments History</h2><button class="link" data-nav="deployments">All →</button></div>
            <table><thead><tr><th>#</th><th>App</th><th>Status</th><th>Package</th><th>Duration</th></tr></thead>
            <tbody>${s.deps.map(d => `<tr>
              <td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td>
              <td><button class="link" data-app="${d.appId}">${d.app}</button></td>
              <td>${b(d.status)}</td><td class="mono">${d.pkg}</td><td class="mono">${d.dur}</td>
            </tr>`).join("")}</tbody></table>
          </div>
        </div>

        <div class="col-stack">
          <div class="panel">
            <div class="panel-h"><h2>Server Power Controls</h2>${b("Running")}</div>
            <div class="panel-b">
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px;">
                <button class="btn" data-toast="EC2 Start requested">▶ Start</button>
                <button class="btn" data-toast="EC2 Stop requested">■ Stop</button>
                <button class="btn" data-toast="EC2 Reboot requested">↻ Reboot</button>
                <button class="btn btn-danger" data-toast="Destroy environment confirmation">✕ Destroy</button>
              </div>
            </div>
          </div>

          <div class="panel">
            <div class="panel-h"><h2>Secrets Vault (Fernet AES)</h2><button class="btn btn-sm" id="toggle-secrets">${s.revealSecrets?"Hide":"Reveal"}</button></div>
            <div class="panel-b">
              <ul class="list" style="margin-bottom:12px;">
                ${s.secrets.map(sec => `<li><span class="mono">${sec.key}</span><span class="mono" style="color:var(--muted);">${s.revealSecrets?sec.val:"••••••••••••"}</span></li>`).join("")}
              </ul>
              <div class="form-2"><input class="ctrl mono" placeholder="SECRET_KEY"><input class="ctrl mono" placeholder="value"></div>
              <button class="btn btn-amber btn-sm" style="margin-top:8px;" data-toast="Encrypted & saved to vault">+ Add Secret</button>
            </div>
          </div>
        </div>
      </div>`;
  }

  function vDash() {
    return `<div class="head"><div><h1>Command Overview</h1><p>Fast telemetry across all AWS EC2 environments.</p></div><button class="btn btn-amber" data-nav="app-new">+ New App</button></div>
      <div class="meta-strip">
        <div class="meta-box" style="cursor:pointer;" data-nav="applications"><span>Applications</span><strong>${s.apps.length}</strong></div>
        <div class="meta-box" style="cursor:pointer;" data-nav="deployments"><span>Deployments</span><strong>24</strong></div>
        <div class="meta-box"><span>Success Rate</span><strong style="color:var(--mint);">91.7%</strong></div>
        <div class="meta-box" style="cursor:pointer;" data-nav="aws"><span>Verified AWS</span><strong>2</strong></div>
      </div>
      <div class="panel"><div class="panel-h"><h2>Applications</h2></div>
      <table><thead><tr><th>Name</th><th>Stack</th><th>Status</th><th>IP</th><th></th></tr></thead>
      <tbody>${s.apps.map(a => `<tr><td><button class="link" data-app="${a.id}">${a.name}</button></td><td>${a.stack}</td><td>${b(a.status)}</td><td class="mono">${a.ip}</td>
      <td style="text-align:right;"><button class="btn btn-sm" data-app="${a.id}">Workbench →</button></td></tr>`).join("")}</tbody></table></div>`;
  }

  function vApps() { return vDash(); }

  function vAppDetail() {
    const a = s.apps.find(x => x.id === s.appId) || s.apps[0];
    return `<div class="head"><div><h1>${a.name} ${b(a.status)}</h1><p>${a.stack} · ${a.region} · ${a.inst}</p></div>
      <button class="btn btn-amber" data-nav="deployment-detail">⚡ Deploy to AWS</button></div>
      <div class="split-2">
        <div class="panel"><div class="panel-h"><h2>ZIP Package &amp; EC2 Configuration</h2></div><div class="panel-b">
          <div class="form-2">
            <div class="field"><label>Region</label><select class="ctrl"><option>ap-south-1</option></select></div>
            <div class="field"><label>Instance Type</label><select class="ctrl"><option>t3.micro</option></select></div>
            <div class="field"><label>App Port</label><input class="ctrl mono" value="${a.port}"></div>
            <div class="field"><label>Health Path</label><input class="ctrl mono" value="${a.health}"></div>
          </div>
          <div style="display:flex;gap:8px;"><button class="btn btn-amber" data-toast="Saved & DryRun validated">Save &amp; Validate</button><button class="btn" data-toast="ZIP SHA-256 verified">Upload ZIP</button></div>
        </div></div>
        <div class="panel"><div class="panel-h"><h2>Readiness Checklist</h2></div><div class="panel-b"><ul class="list">
          <li><span>AWS connection verified</span>${b("Passed")}</li>
          <li><span>ZIP uploaded &amp; fingerprinted</span>${b("Passed")}</li>
          <li><span>EC2 DryRun accepted</span>${b("Passed")}</li>
        </ul></div></div>
      </div>`;
  }

  function vAppNew() {
    return `<div class="head"><div><h1>Register New Application</h1></div><button class="btn" data-nav="applications">← Back</button></div>
      <div class="panel" style="max-width:680px;"><div class="panel-b">
        <div class="field"><label>Application Name</label><input class="ctrl" value="cmd-service"></div>
        <div class="form-2"><div class="field"><label>Stack</label><select class="ctrl"><option>Python Flask</option><option>Node.js</option><option>Laravel</option><option>PHP</option><option>WordPress</option></select></div>
        <div class="field"><label>Port</label><input class="ctrl mono" value="8000"></div></div>
        <button class="btn btn-amber" data-nav="app-detail">Create Application →</button>
      </div></div>`;
  }

  function vDeps() {
    return `<div class="head"><div><h1>Deployments</h1></div></div><div class="panel"><table>
      <thead><tr><th>#</th><th>App</th><th>Status</th><th>Package</th><th>Duration</th><th>Started</th></tr></thead>
      <tbody>${s.deps.map(d => `<tr><td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td><td><button class="link" data-app="${d.appId}">${d.app}</button></td><td>${b(d.status)}</td><td class="mono">${d.pkg}</td><td class="mono">${d.dur}</td><td class="mono">${d.when}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function vAws() {
    return `<div class="head"><div><h1>AWS Connections</h1></div><button class="btn btn-amber" data-nav="aws-new">+ Connect AWS</button></div>
      <div class="grid-3"><div class="panel"><div class="panel-h"><h2>AWS Production (Mumbai)</h2>${b("Verified")}</div>
        <div class="panel-b"><div class="mono" style="margin-bottom:10px;">AKIA••••7F2Q · ap-south-1</div><button class="btn btn-sm" data-toast="All DryRun checks passed">Verify Connection</button></div></div></div>`;
  }

  function vAwsNew() {
    return `<div class="head"><div><h1>Connect AWS Account</h1></div><button class="btn" data-nav="aws">← Back</button></div>
      <div class="panel" style="max-width:640px;"><div class="panel-b">
        <div class="field"><label>Name</label><input class="ctrl" value="AWS Production (Mumbai)"></div>
        <div class="form-2"><div class="field"><label>Access Key</label><input class="ctrl mono" placeholder="AKIA..."></div><div class="field"><label>Region</label><input class="ctrl mono" value="ap-south-1"></div></div>
        <button class="btn btn-amber" data-nav="aws">Save Connection →</button>
      </div></div>`;
  }

  function vAct() {
    return `<div class="head"><div><h1>Activity Logs</h1></div></div><div class="panel"><div class="panel-b"><ul class="list">
      <li><span>Deployed flask-billing-api (#42)</span><span class="mono">10:15:42</span></li>
      <li><span>Blocked duplicate upload (#18)</span><span class="mono">09:44:05</span></li>
      <li><span>Verified AWS connection</span><span class="mono">09:30:19</span></li>
    </ul></div></div>`;
  }

  function vNotes() {
    return `<div class="head"><div><h1>Notifications</h1></div><button class="btn" id="d5-read">Mark all read</button></div>
      <div class="panel"><div class="panel-b"><ul class="list">
        <li style="cursor:pointer;" data-nav="deployment-detail"><span>flask-billing-api deployed at http://13.233.118.42/</span><span class="mono">10:15</span></li>
        <li style="cursor:pointer;" data-nav="app-detail"><span>Duplicate project blocked (#18)</span><span class="mono">09:44</span></li>
      </ul></div></div>`;
  }

  function vUsers() {
    return `<div class="head"><div><h1>Admin · Users</h1></div></div><div class="panel"><div class="panel-b"><ul class="list">
      <li><span>Anish Rao (anish@deployease.io)</span>${b("admin")}</li>
      <li><span>Priya Nair (priya@deployease.io)</span>${b("developer")}</li>
    </ul></div></div>`;
  }

  function vTemplates() {
    return `<div class="head"><div><h1>Admin · Deployment Templates</h1></div></div><div class="grid-3">
      ${["Python Flask v1.2","Laravel v1.1","Node.js v1.0","PHP v1.0","WordPress v1.0"].map(t => `<div class="panel"><div class="panel-h"><h2>${t}</h2>${b("Enabled")}</div><div class="panel-b"><button class="btn btn-sm" data-toast="Toggled ${t}">Toggle</button></div></div>`).join("")}
    </div>`;
  }

  function vAuth() {
    return `<div class="auth-wrap"><div class="auth-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;">
        <div class="brand-lock"><span class="amber-sq">⚡</span><strong>DeployEase</strong></div>
        <a href="../index.html" class="back-pill">← Demos</a>
      </div>
      <h1 style="margin:0 0 16px;font-size:19px;">Sign in to Command Console</h1>
      <div class="field"><label>Email</label><input class="ctrl" value="anish@deployease.io"></div>
      <div class="field"><label>Password</label><input class="ctrl" type="password" value="••••••••••"></div>
      <button class="btn btn-amber" style="width:100%;" data-nav="deployment-detail">Sign in →</button>
    </div></div>`;
  }

  function openPalette() {
    document.getElementById("palette-backdrop").classList.remove("hidden");
    const inp = document.getElementById("palette-input");
    inp.value = "";
    renderPalette("");
    setTimeout(() => inp.focus(), 20);
  }
  function closePalette() { document.getElementById("palette-backdrop").classList.add("hidden"); }
  function renderPalette(q) {
    const list = document.getElementById("palette-list");
    const items = s.commands.filter(c => c.label.toLowerCase().includes(q.toLowerCase()));
    list.innerHTML = items.map(c => `<button class="pal-item" data-pal-nav="${c.nav}"><span>${c.label}</span><span class="mono" style="color:var(--amber-text);">${c.tag}</span></button>`).join("");
    list.querySelectorAll("[data-pal-nav]").forEach(el => el.addEventListener("click", () => go(el.dataset.palNav)));
  }

  function bind() {
    document.querySelectorAll("[data-nav]").forEach(e => e.addEventListener("click", () => go(e.dataset.nav)));
    document.querySelectorAll("[data-app]").forEach(e => e.addEventListener("click", () => go("app-detail", { appId: Number(e.dataset.app) })));
    document.querySelectorAll("[data-dep]").forEach(e => e.addEventListener("click", () => go("deployment-detail", { depId: Number(e.dataset.dep) })));
    document.querySelectorAll("[data-toast]").forEach(e => e.addEventListener("click", () => toast(e.dataset.toast)));
    document.querySelectorAll("#env-pills button").forEach(b => b.addEventListener("click", () => {
      s.env = b.dataset.env;
      document.querySelectorAll("#env-pills button").forEach(x => x.classList.toggle("active", x === b));
      render();
    }));
    const ts = document.getElementById("toggle-secrets");
    if (ts) ts.addEventListener("click", () => { s.revealSecrets = !s.revealSecrets; render(); });
    const dr = document.getElementById("d5-read");
    if (dr) dr.addEventListener("click", () => { s.unread = 0; toast("All notifications read"); render(); });
  }

  document.getElementById("open-palette").addEventListener("click", openPalette);
  document.getElementById("palette-backdrop").addEventListener("click", e => { if (e.target.id === "palette-backdrop") closePalette(); });
  document.getElementById("palette-input").addEventListener("input", e => renderPalette(e.target.value));
  document.addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
    if (e.key === "Escape") closePalette();
  });

  render();
})();
