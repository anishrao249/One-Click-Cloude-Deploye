(function () {
  "use strict";
  const st = {
    view: "aws",
    appId: 1,
    depId: 42,
    connId: 1,
    unread: 2,
    apps: [
      { id: 1, name: "flask-billing-api", stack: "Python Flask", status: "Running", ip: "13.233.118.42", region: "ap-south-1", size: "t3.micro", port: 8000, health: "/health" },
      { id: 2, name: "laravel-storefront", stack: "Laravel", status: "Running", ip: "54.179.44.19", region: "ap-southeast-1", size: "t3.small", port: 80, health: "/up" },
      { id: 3, name: "node-realtime-ws", stack: "Node.js", status: "Deploying", ip: "3.110.88.204", region: "ap-south-1", size: "t3.micro", port: 3000, health: "/healthz" }
    ],
    conns: [
      { id: 1, name: "AWS Production (Mumbai)", status: "verified", key: "AKIA••••7F2Q", region: "ap-south-1", kp: "deployease-mumbai", pem: "C:/Users/anish/.ssh/deployease-mumbai.pem", acct: "482910443190", arn: "arn:aws:iam::482910443190:user/deployease-bot" },
      { id: 2, name: "AWS Staging (Singapore)", status: "verified", key: "AKIA••••9K1M", region: "ap-southeast-1", kp: "deployease-sg", pem: "C:/Users/anish/.ssh/deployease-sg.pem", acct: "482910443190", arn: "arn:aws:iam::482910443190:user/deployease-bot" },
      { id: 3, name: "Sandbox US-East", status: "unverified", key: "AKIA••••3P8X", region: "us-east-1", kp: "sandbox-key", pem: "C:/Users/anish/.ssh/sandbox.pem", acct: "—", arn: "—" }
    ],
    deps: [
      { id: 42, appId: 1, app: "flask-billing-api", status: "Running", pkg: "#18 · a8f9c21d", region: "ap-south-1", ip: "13.233.118.42", dur: "1m 48s" },
      { id: 41, appId: 3, app: "node-realtime-ws", status: "Deploying", pkg: "#17 · 4e91b0cc", region: "ap-south-1", ip: "3.110.88.204", dur: "…" }
    ]
  };

  const b = t => {
    const k = t.toLowerCase();
    return `<span class="badge ${["running","verified","passed","enabled"].includes(k)?"b-ok":k==="deploying"?"b-warn":k==="failed"||k==="unverified"?"b-err":""}">${t}</span>`;
  };
  const toast = m => { const d = document.createElement("div"); d.className = "toast"; d.textContent = m; document.getElementById("toasts").appendChild(d); setTimeout(()=>d.remove(),2400); };
  const nav = (v, x={}) => { st.view = v; Object.assign(st, x); render(); window.scrollTo({top:0,behavior:"smooth"}); };

  function render() {
    document.getElementById("shell").classList.toggle("auth-mode", st.view === "auth");
    document.getElementById("sb-notif").textContent = st.unread;
    document.getElementById("sb-notif").classList.toggle("hidden", st.unread === 0);
    document.querySelectorAll(".sb-link[data-nav]").forEach(btn => {
      const n = btn.dataset.nav;
      btn.classList.toggle("active", n === st.view || (n==="applications"&&["app-detail","app-edit"].includes(st.view)) || (n==="deployments"&&st.view==="deployment-detail") || (n==="aws"&&st.view==="aws-detail"));
    });
    const map = {
      dashboard: vDash, applications: vApps, "app-detail": vAppDetail, "app-new": vAppNew, "app-edit": vAppDetail,
      deployments: vDeps, "deployment-detail": vDepDetail, aws: vAws, "aws-detail": vAwsDetail, "aws-new": vAwsNew,
      activity: vAct, notifications: vNotes, "admin-users": vUsers, "admin-templates": vTemplates, auth: vAuth
    };
    document.getElementById("main").innerHTML = (map[st.view] || vAws)();
    bind();
  }

  function vAws() {
    const c = st.conns.find(x => x.id === st.connId) || st.conns[0];
    return `
      <div class="page-top">
        <div><h1>AWS Connections &amp; Pre-flight Verification</h1><p>High-contrast IAM credential verification and dry-run permission checklist.</p></div>
        <div class="btn-row">
          <button class="btn" data-nav="applications">View Applications</button>
          <button class="btn btn-em" data-nav="aws-new">+ Connect AWS account</button>
        </div>
      </div>
      <div class="grid-3" style="margin-bottom:22px;">
        ${st.conns.map(x => `
          <div class="card" style="cursor:pointer;${x.id===c.id?"border-color:var(--emerald);":""}" data-conn="${x.id}">
            <div class="card-h"><h2>${x.name}</h2>${b(x.status)}</div>
            <div class="card-b"><dl class="kv">
              <dt>Access key</dt><dd class="mono">${x.key}</dd>
              <dt>Region</dt><dd class="mono">${x.region}</dd>
              <dt>Key pair</dt><dd class="mono">${x.kp}</dd>
              <dt>Account</dt><dd class="mono">${x.acct}</dd>
            </dl></div>
          </div>`).join("")}
      </div>
      <div class="grid-2">
        <div class="card">
          <div class="card-h"><h2>Pre-flight Dry-Run Checklist · ${c.name}</h2><button class="btn btn-em btn-sm" id="d4-verify">Verify Connection</button></div>
          <div class="card-b"><ul class="checklist">
            <li><span>STS GetCallerIdentity (${c.acct})</span>${b("Passed")}</li>
            <li><span>Region ${c.region} enabled</span>${b("Passed")}</li>
            <li><span>EC2 instance type offerings (t3.micro)</span>${b("Passed")}</li>
            <li><span>Key pair '${c.kp}' matches local .pem fingerprint</span>${b(c.status==="verified"?"Passed":"Unverified")}</li>
            <li><span>Default VPC &amp; public subnet resolution</span>${b("Passed")}</li>
            <li><span>EC2 RunInstances DryRun launch permission</span>${b(c.status==="verified"?"Passed":"Unverified")}</li>
          </ul></div>
        </div>
        <div class="card">
          <div class="card-h"><h2>Linked Applications</h2><button class="link" data-nav="applications">All Apps →</button></div>
          <table><thead><tr><th>App</th><th>Status</th><th>Region</th><th></th></tr></thead>
          <tbody>${st.apps.map(a => `<tr>
            <td><button class="link" data-app="${a.id}">${a.name}</button></td>
            <td>${b(a.status)}</td><td class="mono">${a.region}</td>
            <td style="text-align:right;"><button class="btn btn-sm" data-app="${a.id}">Open</button></td>
          </tr>`).join("")}</tbody></table>
        </div>
      </div>`;
  }

  function vAwsDetail() { return vAws(); }

  function vAwsNew() {
    return `<div class="page-top"><div><h1>Connect AWS Account</h1></div><button class="btn" data-nav="aws">← Back</button></div>
      <div class="card" style="max-width:740px;"><div class="card-b">
        <div class="field"><label>Connection Name</label><input class="ctrl" value="AWS Production (Mumbai)"></div>
        <div class="form-2"><div class="field"><label>Access Key ID</label><input class="ctrl mono" placeholder="AKIA..."></div><div class="field"><label>Secret Key</label><input class="ctrl" type="password"></div></div>
        <div class="form-2"><div class="field"><label>Region</label><input class="ctrl mono" value="ap-south-1"></div><div class="field"><label>Key Pair Name</label><input class="ctrl mono" value="deployease-mumbai"></div></div>
        <div class="field"><label>PEM File Path</label><input class="ctrl mono" value="C:/Users/anish/.ssh/deployease-mumbai.pem"></div>
        <button class="btn btn-em" data-nav="aws">Save &amp; Verify →</button>
      </div></div>`;
  }

  function vDash() {
    return `<div class="page-top"><div><h1>Dashboard</h1><p>Infrastructure overview across all regions.</p></div><button class="btn btn-em" data-nav="app-new">+ New Application</button></div>
      <div class="kpi-grid">
        <div class="kpi" data-nav="applications"><span>Applications</span><strong>${st.apps.length}</strong></div>
        <div class="kpi" data-nav="deployments"><span>Deployments</span><strong>24</strong></div>
        <div class="kpi" data-nav="aws"><span>Verified Accounts</span><strong>2</strong></div>
        <div class="kpi" data-nav="deployments"><span>Success Rate</span><strong style="color:var(--emerald);">91.7%</strong></div>
      </div>
      <div class="card"><div class="card-h"><h2>Recent Deployments</h2><button class="link" data-nav="deployments">All →</button></div>
        <table><thead><tr><th>#</th><th>Application</th><th>Status</th><th>Region</th><th>Duration</th></tr></thead>
        <tbody>${st.deps.map(d => `<tr><td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td><td><button class="link" data-app="${d.appId}">${d.app}</button></td><td>${b(d.status)}</td><td class="mono">${d.region}</td><td class="mono">${d.dur}</td></tr>`).join("")}</tbody></table>
      </div>`;
  }

  function vApps() {
    return `<div class="page-top"><div><h1>Applications</h1></div><button class="btn btn-em" data-nav="app-new">+ Register App</button></div>
      <div class="card"><table><thead><tr><th>Name</th><th>Stack</th><th>Status</th><th>Live URL</th><th></th></tr></thead>
      <tbody>${st.apps.map(a => `<tr><td><button class="link" data-app="${a.id}">${a.name}</button></td><td>${a.stack}</td><td>${b(a.status)}</td><td class="mono">${a.ip!=="—"?"http://"+a.ip+"/":"—"}</td><td style="text-align:right;"><button class="btn btn-sm" data-app="${a.id}">Workspace →</button></td></tr>`).join("")}</tbody></table></div>`;
  }

  function vAppDetail() {
    const a = st.apps.find(x => x.id === st.appId) || st.apps[0];
    return `<div class="page-top"><div><h1>${a.name} ${b(a.status)}</h1><p>${a.stack} · ${a.size} · ${a.region}</p></div>
      <div class="btn-row"><button class="btn" data-nav="deployments">History</button><button class="btn btn-em" data-nav="deployment-detail">Deploy to AWS →</button></div></div>
      <div class="steps"><div class="step ok">1. AWS Connected</div><div class="step ok">2. ZIP Validated</div><div class="step ok">3. EC2 DryRun OK</div><div class="step ok">4. Running</div></div>
      <div class="grid-2">
        <div class="card"><div class="card-h"><h2>EC2 Configuration</h2>${b("Passed")}</div><div class="card-b">
          <div class="form-2">
            <div class="field"><label>Region</label><select class="ctrl"><option>ap-south-1</option></select></div>
            <div class="field"><label>Instance Type</label><select class="ctrl"><option>t3.micro</option></select></div>
            <div class="field"><label>App Port</label><input class="ctrl mono" value="${a.port}"></div>
            <div class="field"><label>Health Path</label><input class="ctrl mono" value="${a.health}"></div>
          </div>
          <button class="btn btn-em" data-toast="Saved & validated against AWS">Save &amp; validate against AWS</button>
        </div></div>
        <div class="card"><div class="card-h"><h2>Server Controls</h2>${b(a.status)}</div><div class="card-b">
          <dl class="kv" style="margin-bottom:14px;"><dt>Instance</dt><dd class="mono">i-09fa31bc2e</dd><dt>Public IP</dt><dd class="mono">${a.ip}</dd></dl>
          <div class="btn-row"><button class="btn btn-sm" data-toast="Start sent">Start</button><button class="btn btn-sm" data-toast="Stop sent">Stop</button><button class="btn btn-sm" data-toast="Reboot sent">Reboot</button><button class="btn btn-sm btn-danger" data-toast="Destroy prompt">Destroy</button></div>
        </div></div>
      </div>`;
  }

  function vAppNew() {
    return `<div class="page-top"><div><h1>Register Application</h1></div><button class="btn" data-nav="applications">← Back</button></div>
      <div class="card" style="max-width:720px;"><div class="card-b">
        <div class="field"><label>Application Name</label><input class="ctrl" value="nordic-api"></div>
        <div class="form-2"><div class="field"><label>Stack</label><select class="ctrl"><option>Python Flask</option><option>Laravel</option><option>Node.js</option><option>PHP</option><option>WordPress</option></select></div>
        <div class="field"><label>Port</label><input class="ctrl mono" value="8000"></div></div>
        <button class="btn btn-em" data-nav="app-detail">Register Application →</button>
      </div></div>`;
  }

  function vDeps() {
    return `<div class="page-top"><div><h1>Deployments</h1></div></div>
      <div class="card"><table><thead><tr><th>#</th><th>Application</th><th>Status</th><th>Package</th><th>Region</th><th>Duration</th></tr></thead>
      <tbody>${st.deps.map(d => `<tr><td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td><td><button class="link" data-app="${d.appId}">${d.app}</button></td><td>${b(d.status)}</td><td class="mono">${d.pkg}</td><td class="mono">${d.region}</td><td class="mono">${d.dur}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function vDepDetail() {
    return `<div class="page-top"><div><h1>Deployment #${st.depId} ${b("Running")}</h1></div><button class="btn" data-nav="app-detail">← App Workspace</button></div>
      <div class="term"><div>[10:14:01] === Validating === IAM credentials verified</div><div>[10:14:05] === Provisioning === EC2 i-09fa31bc2e ready</div><div>[10:14:46] === Deploying === Symlink switched, Gunicorn restarted</div><div style="color:#34d399;">[10:14:52] === Running === HTTP 200 OK</div></div>`;
  }

  function vAct() {
    return `<div class="page-top"><div><h1>Activity Audit</h1></div></div><div class="card"><div class="card-b"><ul class="checklist">
      <li><span>Deployed flask-billing-api (#42)</span><span class="mono">10:15:42</span></li>
      <li><span>Blocked duplicate upload (#18)</span><span class="mono">09:44:05</span></li>
      <li><span>Verified AWS connection</span><span class="mono">09:30:19</span></li>
    </ul></div></div>`;
  }

  function vNotes() {
    return `<div class="page-top"><div><h1>Notifications</h1></div><button class="btn" id="d4-read">Mark all read</button></div>
      <div class="card"><div class="card-b"><ul class="checklist">
        <li style="cursor:pointer;" data-nav="deployment-detail"><span>flask-billing-api deployed at http://13.233.118.42/</span><span class="mono">10:15</span></li>
        <li style="cursor:pointer;" data-nav="app-detail"><span>Duplicate project blocked (#18)</span><span class="mono">09:44</span></li>
      </ul></div></div>`;
  }

  function vUsers() {
    return `<div class="page-top"><div><h1>Users &amp; Roles</h1></div></div><div class="card"><div class="card-b"><ul class="checklist">
      <li><span>Anish Rao (anish@deployease.io)</span>${b("admin")}</li>
      <li><span>Priya Nair (priya@deployease.io)</span>${b("developer")}</li>
    </ul></div></div>`;
  }

  function vTemplates() {
    return `<div class="page-top"><div><h1>Stack Templates</h1></div></div><div class="grid-3">
      ${["Python Flask v1.2","Laravel v1.1","Node.js v1.0","PHP v1.0","WordPress v1.0"].map(t => `<div class="card"><div class="card-h"><h2>${t}</h2>${b("Enabled")}</div><div class="card-b"><button class="btn btn-sm" data-toast="Toggled ${t}">Toggle</button></div></div>`).join("")}
    </div>`;
  }

  function vAuth() {
    return `<div class="auth-page"><div class="auth-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;">
        <strong>DeployEase</strong><a href="../index.html" class="back-chip">← Demos</a>
      </div>
      <h1 style="margin:0 0 16px;font-size:20px;">Sign in to Nordic Air</h1>
      <div class="field"><label>Email</label><input class="ctrl" value="anish@deployease.io"></div>
      <div class="field"><label>Password</label><input class="ctrl" type="password" value="••••••••••"></div>
      <button class="btn btn-em" style="width:100%;" data-nav="aws">Sign in →</button>
    </div></div>`;
  }

  function bind() {
    document.querySelectorAll("[data-nav]").forEach(e => e.addEventListener("click", () => nav(e.dataset.nav)));
    document.querySelectorAll("[data-app]").forEach(e => e.addEventListener("click", () => nav("app-detail", { appId: Number(e.dataset.app) })));
    document.querySelectorAll("[data-dep]").forEach(e => e.addEventListener("click", () => nav("deployment-detail", { depId: Number(e.dataset.dep) })));
    document.querySelectorAll("[data-conn]").forEach(e => e.addEventListener("click", () => { st.connId = Number(e.dataset.conn); render(); }));
    document.querySelectorAll("[data-toast]").forEach(e => e.addEventListener("click", () => toast(e.dataset.toast)));
    const vbtn = document.getElementById("d4-verify");
    if (vbtn) vbtn.addEventListener("click", () => {
      const c = st.conns.find(x => x.id === st.connId); if (c) c.status = "verified";
      toast("All AWS pre-flight checks passed"); render();
    });
    const rbtn = document.getElementById("d4-read");
    if (rbtn) rbtn.addEventListener("click", () => { st.unread = 0; toast("Notifications read"); render(); });
  }

  render();
})();
