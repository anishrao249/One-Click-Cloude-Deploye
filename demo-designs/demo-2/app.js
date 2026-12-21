(function () {
  "use strict";

  const st = {
    view: "app-detail",
    range: "30d",
    appId: 1,
    depId: 42,
    connId: 1,
    unread: 2,
    authMode: "login",
    apps: [
      { id: 1, name: "flask-billing-api", stack: "Python Flask", type: "flask", status: "Running", ip: "13.233.118.42", region: "ap-south-1", size: "t3.micro", port: 8000, entry: "app:create_app()", health: "/health" },
      { id: 2, name: "laravel-storefront", stack: "Laravel", type: "laravel", status: "Running", ip: "54.179.44.19", region: "ap-southeast-1", size: "t3.small", port: null, entry: null, health: "/up" },
      { id: 3, name: "node-realtime-ws", stack: "Node.js", type: "nodejs", status: "Deploying", ip: "3.110.88.204", region: "ap-south-1", size: "t3.micro", port: 3000, entry: null, health: "/healthz" },
      { id: 4, name: "wp-docs-portal", stack: "WordPress", type: "wordpress", status: "Stopped", ip: "—", region: "us-east-1", size: "t3.micro", port: null, entry: null, health: "/" }
    ],
    deps: [
      { id: 42, appId: 1, app: "flask-billing-api", status: "Running", trigger: "redeploy", pkg: "#18 · a8f9c21d", inst: "t3.micro · i-09fa31bc2e", ip: "13.233.118.42", region: "ap-south-1", dur: "1m 48s", when: "2026-12-21 10:14", by: "Anish Rao" },
      { id: 41, appId: 3, app: "node-realtime-ws", status: "Deploying", trigger: "deploy", pkg: "#17 · 4e91b0cc", inst: "t3.micro · i-04cd18aa9f", ip: "3.110.88.204", region: "ap-south-1", dur: "…", when: "2026-12-21 10:08", by: "Anish Rao" },
      { id: 40, appId: 2, app: "laravel-storefront", status: "Running", trigger: "redeploy", pkg: "#16 · 9d21f844", inst: "t3.small · i-01bb77de10", ip: "54.179.44.19", region: "ap-southeast-1", dur: "2m 19s", when: "2026-12-20 19:22", by: "Priya Nair" },
      { id: 39, appId: 1, app: "flask-billing-api", status: "Failed", trigger: "deploy", pkg: "#15 · 77c0aa12", inst: "t3.micro · i-09fa31bc2e", ip: "13.233.118.42", region: "ap-south-1", dur: "0m 54s", when: "2026-12-20 15:02", by: "Anish Rao" }
    ],
    conns: [
      { id: 1, name: "AWS Production (Mumbai)", status: "verified", last4: "7F2Q", region: "ap-south-1", keyPair: "deployease-mumbai", pem: "C:/Users/anish/.ssh/deployease-mumbai.pem", acct: "482910443190" },
      { id: 2, name: "AWS Staging (Singapore)", status: "verified", last4: "9K1M", region: "ap-southeast-1", keyPair: "deployease-sg", pem: "C:/Users/anish/.ssh/deployease-sg.pem", acct: "482910443190" }
    ],
    acts: [
      { time: "10:15:42", user: "anish@deployease.io", type: "deployment_success", msg: "Deployed flask-billing-api (#42)", ok: true },
      { time: "09:44:05", user: "anish@deployease.io", type: "duplicate_blocked", msg: "Blocked duplicate upload before transfer (#18)", ok: false },
      { time: "09:30:19", user: "anish@deployease.io", type: "aws_connection", msg: "Verified AWS connection 'AWS Production (Mumbai)'", ok: true }
    ],
    notes: [
      { id: 1, title: "flask-billing-api deployed", msg: "Live at http://13.233.118.42/", time: "10:15", read: false, nav: "deployment-detail" },
      { id: 2, title: "Duplicate project blocked", msg: "Identical archive already exists as #18.", time: "09:44", read: false, nav: "app-detail" }
    ],
    users: [
      { id: 1, name: "Anish Rao", email: "anish@deployease.io", role: "admin", active: true, self: true },
      { id: 2, name: "Priya Nair", email: "priya@deployease.io", role: "developer", active: true, self: false }
    ],
    templates: [
      { id: 1, name: "Python Flask", ver: "1.2", path: "deploy_templates/flask", port: 8000, enabled: true },
      { id: 2, name: "Laravel", ver: "1.1", path: "deploy_templates/laravel", port: "—", enabled: true },
      { id: 3, name: "Node.js", ver: "1.0", path: "deploy_templates/nodejs", port: 3000, enabled: true },
      { id: 4, name: "PHP", ver: "1.0", path: "deploy_templates/php", port: "—", enabled: true },
      { id: 5, name: "WordPress", ver: "1.0", path: "deploy_templates/wordpress", port: "—", enabled: true }
    ]
  };

  const pill = s => {
    const k = s.toLowerCase();
    const cls = ["running", "verified", "passed", "enabled"].includes(k) ? "b-ok" :
      ["deploying", "pending"].includes(k) ? "b-warn" : ["failed", "disabled"].includes(k) ? "b-err" : "";
    return `<span class="badge ${cls}">${s}</span>`;
  };
  const toast = msg => {
    const d = document.createElement("div"); d.className = "toast"; d.textContent = msg;
    document.getElementById("toasts").appendChild(d); setTimeout(() => d.remove(), 2500);
  };
  const nav = (v, extra = {}) => { st.view = v; Object.assign(st, extra); render(); window.scrollTo({ top: 0, behavior: "smooth" }); };

  function render() {
    document.getElementById("shell").classList.toggle("auth-mode", st.view === "auth");
    document.getElementById("notif-dot").textContent = st.unread;
    document.getElementById("notif-dot").classList.toggle("hidden", st.unread === 0);
    document.querySelectorAll(".nav-link[data-nav]").forEach(b => {
      const n = b.dataset.nav;
      const act = n === st.view || (n === "applications" && st.view.startsWith("app-")) ||
        (n === "deployments" && st.view.startsWith("deployment")) || (n === "aws" && st.view.startsWith("aws"));
      b.classList.toggle("active", act);
    });
    const map = {
      dashboard: vDash, applications: vApps, "app-detail": vAppDetail, "app-new": vAppNew, "app-edit": vAppEdit,
      deployments: vDeps, "deployment-detail": vDepDetail, aws: vAws, "aws-detail": vAwsDetail, "aws-new": vAwsNew,
      activity: vAct, notifications: vNotes, "admin-users": vUsers, "admin-templates": vTemplates, auth: vAuth
    };
    document.getElementById("root").innerHTML = (map[st.view] || vDash)();
    bind();
  }

  function vDash() {
    return `
      <div class="header-row">
        <div><h1 class="title">Dashboard</h1><p class="subtitle">Clean daylight overview of your AWS workloads and deployment telemetry.</p></div>
        <div class="actions">
          <div class="tabs">${[["today","Today"],["7d","Last 7 days"],["30d","Last 30 days"],["all","All time"]].map(([k,l]) =>
            `<button data-range="${k}" class="${st.range===k?"active":""}">${l}</button>`).join("")}</div>
          <button class="btn btn-primary" data-nav="app-new">+ New application</button>
        </div>
      </div>
      <div class="kpi-strip">
        <div class="kpi" data-nav="applications"><div class="kpi-lbl">Applications</div><div class="kpi-num">${st.apps.length}</div></div>
        <div class="kpi" data-nav="deployments"><div class="kpi-lbl">Deployments</div><div class="kpi-num">24</div></div>
        <div class="kpi" data-nav="deployments"><div class="kpi-lbl">Success Rate</div><div class="kpi-num" style="color:var(--emerald)">91.7%</div></div>
        <div class="kpi" data-nav="aws"><div class="kpi-lbl">Running Instances</div><div class="kpi-num">2</div></div>
      </div>
      <div class="grid-2">
        <div class="card"><div class="card-head"><h2>Recent Deployments</h2><button class="link" data-nav="deployments">View all →</button></div>
          <table><thead><tr><th>#</th><th>Application</th><th>Status</th><th>Started</th></tr></thead>
          <tbody>${st.deps.map(d => `<tr>
            <td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td>
            <td><button class="link" data-app="${d.appId}">${d.app}</button></td>
            <td>${pill(d.status)}</td><td class="mono">${d.when}</td>
          </tr>`).join("")}</tbody></table>
        </div>
        <div class="card"><div class="card-head"><h2>Recent Activity</h2><button class="link" data-nav="activity">All →</button></div>
          <div class="card-body"><ul class="list-clean">${st.acts.map(a => `<li><span>${a.msg}</span><span class="mono">${a.time}</span></li>`).join("")}</ul></div>
        </div>
      </div>`;
  }

  function vApps() {
    return `
      <div class="header-row">
        <div><h1 class="title">Applications</h1><p class="subtitle">Select any application to configure its ZIP package, EC2 spec, and deploy.</p></div>
        <button class="btn btn-primary" data-nav="app-new">+ New application</button>
      </div>
      <div class="card"><table>
        <thead><tr><th>Application</th><th>Stack</th><th>Status</th><th>Live URL</th><th>Region</th><th></th></tr></thead>
        <tbody>${st.apps.map(a => `<tr>
          <td><button class="link" data-app="${a.id}">${a.name}</button></td>
          <td>${a.stack}</td><td>${pill(a.status)}</td>
          <td class="mono">${a.ip !== "—" ? `http://${a.ip}/` : "—"}</td>
          <td class="mono">${a.region} · ${a.size}</td>
          <td style="text-align:right;"><button class="btn btn-sm" data-app="${a.id}">Workspace →</button></td>
        </tr>`).join("")}</tbody>
      </table></div>`;
  }

  function vAppDetail() {
    const a = st.apps.find(x => x.id === st.appId) || st.apps[0];
    return `
      <div class="header-row">
        <div><h1 class="title">${a.name} ${pill(a.status)}</h1><p class="subtitle">${a.stack} · Health check <code class="mono">${a.health}</code></p></div>
        <div class="actions">
          <button class="btn" data-nav="app-edit">Edit</button>
          <button class="btn" data-nav="deployments">History</button>
          <button class="btn btn-primary" data-nav="deployment-detail">Redeploy to AWS →</button>
        </div>
      </div>
      ${a.status === "Running" ? `<div class="notice"><span><strong>Live at http://${a.ip}/</strong> (deployment #42 · package #18)</span><button class="btn btn-sm" data-nav="deployment-detail">Inspect Live Log</button></div>` : ""}
      <div class="stepper">
        <div class="step done"><span>1</span> AWS Connected</div>
        <div class="step done"><span>2</span> Project ZIP</div>
        <div class="step done"><span>3</span> EC2 Configuration</div>
        <div class="step done"><span>4</span> Deployed</div>
      </div>
      <div class="grid-work">
        <div class="col-stack">
          <div class="card">
            <div class="card-head"><h2>Project Package (ZIP)</h2>${pill("Passed")}</div>
            <div class="card-body">
              <p style="margin-top:0;">Current: <strong>#18 billing-api-v4.zip</strong> · 34 files · 2.4 MB · <code class="mono">a8f9c21d</code></p>
              <div class="upload-box">
                <p style="margin:0 0 10px;font-weight:600;">Drop project .zip here or choose archive (max 200 MB)</p>
                <button class="btn btn-primary btn-sm" data-toast="SHA-256 pre-check verified · No duplicate">Upload new version</button>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><h2>EC2 Configuration</h2>${pill("Passed")}</div>
            <div class="card-body">
              <div class="form-2">
                <div class="field"><label>AWS Connection</label><select class="ctrl"><option>AWS Production (Mumbai) (verified)</option></select></div>
                <div class="field"><label>Environment</label><select class="ctrl"><option>dev</option><option>staging</option><option selected>prod</option></select></div>
                <div class="field"><label>Region</label><select class="ctrl"><option>ap-south-1</option><option>us-east-1</option></select></div>
                <div class="field"><label>Instance Type</label><select class="ctrl"><option>t3.micro</option><option>t3.small</option></select></div>
                <div class="field"><label>Storage (GiB · gp3)</label><input class="ctrl mono" value="16"></div>
                <div class="field"><label>Key Pair</label><input class="ctrl mono" value="deployease-mumbai" readonly></div>
                <div class="field"><label>App Port</label><input class="ctrl mono" value="${a.port || 8000}"></div>
                <div class="field"><label>Health Check Path</label><input class="ctrl mono" value="${a.health}"></div>
              </div>
              <div class="actions" style="margin-top:8px;">
                <button class="btn btn-primary" data-toast="DryRun validation passed on AWS">Save &amp; validate against AWS</button>
                <button class="btn" id="d2-json-btn">Toggle JSON Spec</button>
              </div>
              <pre id="d2-json" class="log-screen hidden" style="height:150px;margin-top:12px;">{"spec_version":"1.0","environment":"prod","aws":{"region":"ap-south-1","instance_type":"t3.micro"}}</pre>
            </div>
          </div>
        </div>
        <div class="sticky-col">
          <div class="card" style="border-color:#c7d2fe;">
            <div class="card-head" style="background:var(--indigo-soft);"><h2 style="color:var(--indigo);">One-Click Deploy</h2></div>
            <div class="card-body">
              <ul class="list-clean" style="margin-bottom:14px;">
                <li><span>AWS connection verified</span>${pill("Ready")}</li>
                <li><span>Valid project ZIP uploaded</span>${pill("Ready")}</li>
                <li><span>EC2 dry-run passed</span>${pill("Ready")}</li>
              </ul>
              <button class="btn btn-primary btn-lg" style="width:100%;" data-nav="deployment-detail">Deploy to AWS →</button>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><h2>Environment Controls</h2>${pill(a.status)}</div>
            <div class="card-body">
              <dl class="kv" style="margin-bottom:14px;">
                <dt>Instance</dt><dd class="mono">i-09fa31bc2e</dd>
                <dt>Public IP</dt><dd class="mono">${a.ip}</dd>
                <dt>Security Group</dt><dd class="mono">sg-04a8c219fe</dd>
              </dl>
              <div class="actions">
                <button class="btn btn-sm" data-toast="Start EC2 requested">Start</button>
                <button class="btn btn-sm" data-toast="Stop EC2 requested">Stop</button>
                <button class="btn btn-sm" data-toast="Reboot EC2 requested">Reboot</button>
                <button class="btn btn-sm btn-danger" data-toast="Destroy confirmation prompted">Destroy</button>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><h2>Environment Variables</h2><span class="mono">Fernet</span></div>
            <div class="card-body">
              <ul class="list-clean" style="margin-bottom:12px;">
                <li><span class="mono">DATABASE_URL</span><span class="mono">••••••••</span></li>
                <li><span class="mono">PORT</span><span class="mono">8000</span></li>
              </ul>
              <div class="form-2"><input class="ctrl mono" placeholder="KEY"><input class="ctrl mono" placeholder="value"></div>
              <button class="btn btn-sm" style="margin-top:8px;" data-toast="Variable saved">Save variable</button>
            </div>
          </div>
        </div>
      </div>`;
  }

  function vAppNew() {
    return `
      <div class="header-row"><div><h1 class="title">Register an Application</h1></div><button class="btn" data-nav="applications">← Back</button></div>
      <div class="grid-2">
        <div class="card"><div class="card-body">
          <div class="field"><label>Application Name</label><input class="ctrl" value="customer-portal"></div>
          <div class="field"><label>Application Type</label><select class="ctrl"><option>Python Flask</option><option>Laravel</option><option>Node.js</option><option>PHP</option><option>WordPress</option></select></div>
          <div class="form-2"><div class="field"><label>Port</label><input class="ctrl mono" value="8000"></div><div class="field"><label>Health Check</label><input class="ctrl mono" value="/health"></div></div>
          <div class="actions"><button class="btn btn-primary" data-nav="app-detail">Register application →</button><button class="btn" data-nav="applications">Cancel</button></div>
        </div></div>
        <div class="card"><div class="card-head"><h2>ZIP Structure Guide</h2></div><div class="card-body"><ul class="list-clean">
          <li><strong>Flask</strong><span class="mono">requirements.txt + app.py</span></li>
          <li><strong>Laravel</strong><span class="mono">artisan + composer.json</span></li>
          <li><strong>Node.js</strong><span class="mono">package.json (start)</span></li>
          <li><strong>PHP / WP</strong><span class="mono">index.php / wp-content</span></li>
        </ul></div></div>
      </div>`;
  }

  function vAppEdit() {
    const a = st.apps.find(x => x.id === st.appId) || st.apps[0];
    return `
      <div class="header-row"><div><h1 class="title">Edit ${a.name}</h1></div><button class="btn" data-nav="app-detail">← Back</button></div>
      <div class="card" style="max-width:720px;"><div class="card-body">
        <div class="field"><label>Name</label><input class="ctrl" value="${a.name}"></div>
        <div class="field"><label>Health Check Path</label><input class="ctrl mono" value="${a.health}"></div>
        <div class="actions"><button class="btn btn-primary" data-nav="app-detail">Save changes</button><button class="btn" data-nav="app-detail">Cancel</button></div>
      </div></div>`;
  }

  function vDeps() {
    return `
      <div class="header-row"><div><h1 class="title">Deployment History</h1></div></div>
      <div class="card"><table>
        <thead><tr><th>#</th><th>Application</th><th>Status</th><th>Trigger</th><th>Package</th><th>Instance</th><th>Duration</th><th>By</th></tr></thead>
        <tbody>${st.deps.map(d => `<tr>
          <td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td>
          <td><button class="link" data-app="${d.appId}">${d.app}</button></td>
          <td>${pill(d.status)}</td><td>${d.trigger}</td><td class="mono">${d.pkg}</td>
          <td class="mono">${d.inst}</td><td class="mono">${d.dur}</td><td>${d.by}</td>
        </tr>`).join("")}</tbody>
      </table></div>`;
  }

  function vDepDetail() {
    const d = st.deps.find(x => x.id === st.depId) || st.deps[0];
    const stages = ["Pending", "Validating", "Provisioning", "Installing", "Deploying", "Health Checking", "Running"];
    return `
      <div class="header-row">
        <div><h1 class="title">Deployment #${d.id} ${pill(d.status)}</h1><p class="subtitle">${d.app} · ${d.pkg} · ${d.by}</p></div>
        <div class="actions"><button class="btn" data-nav="app-detail">← App Workspace</button><button class="btn" data-toast="Downloaded deployment-${d.id}.log">Download log</button></div>
      </div>
      <div class="stages">${stages.map(s => `<div class="stage done">${s}</div>`).join("")}</div>
      <div class="log-screen">
        <div>[10:14:01] === Validating === AWS account 482910443190 verified in ${d.region}</div>
        <div>[10:14:04] === Provisioning === Reusing EC2 instance ${d.inst}</div>
        <div>[10:14:09] === Installing === SSH host key verified (TOFU)</div>
        <div>[10:14:46] === Deploying === Atomic release symlink updated, Gunicorn + Nginx reloaded</div>
        <div style="color:#34d399;">[10:14:52] === Running === Health check OK (HTTP 200 in 28 ms) -> http://${d.ip}/</div>
      </div>`;
  }

  function vAws() {
    return `
      <div class="header-row"><div><h1 class="title">AWS Connections</h1></div><button class="btn btn-primary" data-nav="aws-new">+ Connect AWS account</button></div>
      <div class="grid-3">${st.conns.map(c => `
        <div class="card" style="cursor:pointer;" data-conn="${c.id}">
          <div class="card-head"><h2>${c.name}</h2>${pill(c.status)}</div>
          <div class="card-body"><dl class="kv">
            <dt>Key</dt><dd class="mono">AKIA••••${c.last4}</dd>
            <dt>Region</dt><dd class="mono">${c.region}</dd>
            <dt>Key Pair</dt><dd class="mono">${c.keyPair}</dd>
          </dl></div>
        </div>`).join("")}</div>`;
  }

  function vAwsDetail() {
    const c = st.conns.find(x => x.id === st.connId) || st.conns[0];
    return `
      <div class="header-row">
        <div><h1 class="title">${c.name} ${pill(c.status)}</h1></div>
        <div class="actions"><button class="btn" data-nav="aws">← Connections</button><button class="btn btn-primary" data-toast="All AWS dry-run checks passed">Verify connection</button></div>
      </div>
      <div class="grid-2">
        <div class="card"><div class="card-head"><h2>Credentials &amp; Key Pair</h2></div><div class="card-body"><dl class="kv">
          <dt>Access Key</dt><dd class="mono">AKIA••••${c.last4}</dd><dt>Region</dt><dd class="mono">${c.region}</dd>
          <dt>Key Pair</dt><dd class="mono">${c.keyPair}</dd><dt>PEM Path</dt><dd class="mono">${c.pem}</dd>
        </dl></div></div>
        <div class="card"><div class="card-head"><h2>Verification Checklist</h2></div><div class="card-body"><ul class="list-clean">
          <li><span>STS GetCallerIdentity</span>${pill("Passed")}</li>
          <li><span>Key pair matches local .pem</span>${pill("Passed")}</li>
          <li><span>EC2 RunInstances DryRun</span>${pill("Passed")}</li>
        </ul></div></div>
      </div>`;
  }

  function vAwsNew() {
    return `
      <div class="header-row"><div><h1 class="title">Connect AWS Account</h1></div><button class="btn" data-nav="aws">← Back</button></div>
      <div class="card" style="max-width:740px;"><div class="card-body">
        <div class="field"><label>Name</label><input class="ctrl" value="AWS Production (Mumbai)"></div>
        <div class="form-2"><div class="field"><label>Access Key ID</label><input class="ctrl mono" placeholder="AKIA..."></div><div class="field"><label>Secret Access Key</label><input class="ctrl" type="password"></div></div>
        <div class="form-2"><div class="field"><label>Region</label><input class="ctrl mono" value="ap-south-1"></div><div class="field"><label>Key Pair Name</label><input class="ctrl mono" value="deployease-mumbai"></div></div>
        <div class="field"><label>.pem Path</label><input class="ctrl mono" value="C:/Users/anish/.ssh/deployease-mumbai.pem"></div>
        <button class="btn btn-primary" data-nav="aws-detail">Save connection →</button>
      </div></div>`;
  }

  function vAct() {
    return `<div class="header-row"><div><h1 class="title">Activity Log</h1></div></div>
      <div class="card"><table><thead><tr><th>Time</th><th>User</th><th>Type</th><th>Activity</th></tr></thead>
      <tbody>${st.acts.map(a => `<tr><td class="mono">${a.time}</td><td>${a.user}</td><td class="mono">${a.type}</td><td>${a.msg}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function vNotes() {
    return `<div class="header-row"><div><h1 class="title">Notifications</h1></div><button class="btn" id="d2-read-all">Mark all as read</button></div>
      <div class="card"><div class="card-body"><ul class="list-clean">${st.notes.map(n => `<li style="cursor:pointer;" data-nav="${n.nav}">
        <div><strong>${n.title}</strong><div style="color:var(--muted);">${n.msg}</div></div><span class="mono">${n.time}</span></li>`).join("")}</ul></div></div>`;
  }

  function vUsers() {
    return `<div class="header-row"><div><h1 class="title">Users &amp; Roles</h1></div></div>
      <div class="card"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead>
      <tbody>${st.users.map(u => `<tr><td>${u.name}</td><td>${u.email}</td><td>${pill(u.role)}</td><td>${pill(u.active ? "Enabled" : "Disabled")}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function vTemplates() {
    return `<div class="header-row"><div><h1 class="title">Deployment Templates</h1></div></div>
      <div class="grid-3">${st.templates.map(t => `<div class="card"><div class="card-head"><h2>${t.name}</h2>${pill("Enabled")}</div>
        <div class="card-body"><div class="mono">v${t.ver} · ${t.path} · port ${t.port}</div></div></div>`).join("")}</div>`;
  }

  function vAuth() {
    return `<div class="auth-bg"><div class="auth-box">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;">
        <button class="brand-btn" data-nav="dashboard"><span class="brand-mark">DE</span><span>DeployEase</span></button>
        <a href="../index.html" class="back-pill">← Demos</a>
      </div>
      <h1 style="margin:0 0 6px;font-size:22px;">Sign in to DeployEase</h1>
      <p style="margin:0 0 20px;color:var(--muted);">One-click AWS EC2 deployment workbench.</p>
      <div class="field"><label>Email</label><input class="ctrl" value="anish@deployease.io"></div>
      <div class="field"><label>Password</label><input class="ctrl" type="password" value="••••••••••"></div>
      <button class="btn btn-primary" style="width:100%;" data-nav="dashboard">Sign in →</button>
    </div></div>`;
  }

  function bind() {
    const admBtn = document.getElementById("admin-menu-btn");
    const admMenu = document.getElementById("admin-menu");
    if (admBtn && admMenu) admBtn.onclick = e => { e.stopPropagation(); admMenu.classList.toggle("hidden"); };
    document.onclick = () => admMenu && admMenu.classList.add("hidden");
    document.querySelectorAll("[data-nav]").forEach(el => el.addEventListener("click", () => nav(el.dataset.nav)));
    document.querySelectorAll("[data-app]").forEach(el => el.addEventListener("click", () => nav("app-detail", { appId: Number(el.dataset.app) })));
    document.querySelectorAll("[data-dep]").forEach(el => el.addEventListener("click", () => nav("deployment-detail", { depId: Number(el.dataset.dep) })));
    document.querySelectorAll("[data-conn]").forEach(el => el.addEventListener("click", () => nav("aws-detail", { connId: Number(el.dataset.conn) })));
    document.querySelectorAll("[data-range]").forEach(el => el.addEventListener("click", () => { st.range = el.dataset.range; render(); }));
    document.querySelectorAll("[data-toast]").forEach(el => el.addEventListener("click", () => toast(el.dataset.toast)));
    const jb = document.getElementById("d2-json-btn");
    if (jb) jb.addEventListener("click", () => document.getElementById("d2-json").classList.toggle("hidden"));
    const ra = document.getElementById("d2-read-all");
    if (ra) ra.addEventListener("click", () => { st.unread = 0; toast("All notifications read"); render(); });
  }

  render();
})();
