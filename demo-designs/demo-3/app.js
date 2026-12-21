(function () {
  "use strict";
  const s = {
    view: "dashboard",
    selectedNode: "ec2",
    appId: 1,
    depId: 42,
    connId: 1,
    unread: 2,
    apps: [
      { id: 1, name: "flask-billing-api", stack: "Python Flask", status: "Running", ip: "13.233.118.42", region: "ap-south-1", inst: "t3.micro", port: 8000, health: "/health" },
      { id: 2, name: "laravel-storefront", stack: "Laravel", status: "Running", ip: "54.179.44.19", region: "ap-southeast-1", inst: "t3.small", port: 80, health: "/up" },
      { id: 3, name: "node-realtime-ws", stack: "Node.js", status: "Deploying", ip: "3.110.88.204", region: "ap-south-1", inst: "t3.micro", port: 3000, health: "/healthz" },
      { id: 4, name: "wp-docs-portal", stack: "WordPress", status: "Stopped", ip: "—", region: "us-east-1", inst: "t3.micro", port: 80, health: "/" }
    ],
    deps: [
      { id: 42, appId: 1, app: "flask-billing-api", status: "Running", pkg: "#18 · a8f9c21d", ip: "13.233.118.42", region: "ap-south-1", dur: "1m 48s" },
      { id: 41, appId: 3, app: "node-realtime-ws", status: "Deploying", pkg: "#17 · 4e91b0cc", ip: "3.110.88.204", region: "ap-south-1", dur: "…" },
      { id: 40, appId: 2, app: "laravel-storefront", status: "Running", pkg: "#16 · 9d21f844", ip: "54.179.44.19", region: "ap-southeast-1", dur: "2m 19s" }
    ],
    conns: [
      { id: 1, name: "AWS Production (Mumbai)", status: "verified", key: "AKIA••••7F2Q", region: "ap-south-1", kp: "deployease-mumbai", pem: "C:/Users/anish/.ssh/deployease-mumbai.pem" },
      { id: 2, name: "AWS Staging (Singapore)", status: "verified", key: "AKIA••••9K1M", region: "ap-southeast-1", kp: "deployease-sg", pem: "C:/Users/anish/.ssh/deployease-sg.pem" }
    ]
  };

  const b = t => {
    const k = t.toLowerCase();
    return `<span class="badge ${["running","verified","passed","enabled"].includes(k)?"b-ok":k==="deploying"?"b-cyan":"b-warn"}">${t}</span>`;
  };
  const toast = m => { const d = document.createElement("div"); d.className = "toast"; d.textContent = m; document.getElementById("toast-box").appendChild(d); setTimeout(()=>d.remove(),2400); };
  const go = (v, x={}) => { s.view = v; Object.assign(s, x); render(); window.scrollTo({top:0,behavior:"smooth"}); };

  function render() {
    document.getElementById("shell").classList.toggle("auth-mode", s.view === "auth");
    document.getElementById("notif-badge").textContent = s.unread;
    document.getElementById("notif-badge").classList.toggle("hidden", s.unread === 0);
    document.querySelectorAll(".nav-tab").forEach(t => {
      const n = t.dataset.nav;
      t.classList.toggle("active", n === s.view || (n==="applications"&&s.view.startsWith("app-")) || (n==="deployments"&&s.view.startsWith("deployment")) || (n==="aws"&&s.view.startsWith("aws")) || (n==="admin-templates"&&s.view.startsWith("admin-")));
    });
    const map = {
      dashboard: vTopo, applications: vApps, "app-detail": vAppDetail, "app-new": vAppNew, "app-edit": vAppDetail,
      deployments: vDeps, "deployment-detail": vDepDetail, aws: vAws, "aws-detail": vAwsDetail, "aws-new": vAwsNew,
      activity: vAct, notifications: vNotes, "admin-users": vAdmin, "admin-templates": vAdmin, auth: vAuth
    };
    document.getElementById("canvas").innerHTML = (map[s.view] || vTopo)();
    bind();
  }

  function vTopo() {
    const app = s.apps.find(a => a.id === s.appId) || s.apps[0];
    const nodes = [
      { id: "zip", kind: "01 · Source Artifact", title: "billing-api-v4.zip", meta: "34 files · 2.4 MB\nsha256: a8f9c21d", foot: "Validated · Dedupe OK", nav: "app-detail" },
      { id: "sg", kind: "02 · Security Group", title: "deployease-prod-sg", meta: "22: Platform IP/32\n80, 443: 0.0.0.0/0", foot: "sg-04a8c219fe", nav: "aws-detail" },
      { id: "ec2", kind: "03 · Compute Node", title: `${app.inst} · Ubuntu 24.04`, meta: `i-09fa31bc2e\n${app.region} · 16 GiB gp3`, foot: `IP: ${app.ip}`, nav: "app-detail" },
      { id: "stack", kind: "04 · Stack Runtime", title: `${app.stack}`, meta: `Gunicorn :${app.port}\nNginx reverse proxy`, foot: "Release #42", nav: "deployment-detail" },
      { id: "health", kind: "05 · Health Endpoint", title: `http://${app.ip}${app.health}`, meta: "HTTP 200 · 28 ms\nAuto-rollback: ON", foot: "Live & Healthy", nav: "deployment-detail" }
    ];
    return `
      <div class="head">
        <div>
          <h1>Spatial AWS Topology <span class="badge b-cyan">Interactive Canvas</span></h1>
          <p>Click any node in the pipeline to jump directly to its configuration, credentials, or live deployment log.</p>
        </div>
        <div class="flex-gap">
          <select class="ctrl" id="topo-app-select" style="width:220px;">
            ${s.apps.map(a => `<option value="${a.id}" ${a.id===app.id?"selected":""}>${a.name} (${a.stack})</option>`).join("")}
          </select>
          <button class="btn-violet" data-nav="app-detail">Open App Workbench</button>
          <button class="btn-cyan" data-nav="deployment-detail">Redeploy to AWS →</button>
        </div>
      </div>

      <div class="topo-panel">
        <div class="topo-head">
          <span class="mono" style="color:var(--cyan);">TOPOLOGY // ${app.name} → AWS ${app.region}</span>
          <div class="flex-gap">
            <button class="btn-ghost" data-toast="Start EC2 queued">▶ Start</button>
            <button class="btn-ghost" data-toast="Reboot EC2 queued">↻ Reboot</button>
            <button class="btn-danger" data-toast="Destroy environment requires app name confirmation">Destroy</button>
          </div>
        </div>
        <div class="topo-flow">
          ${nodes.map(n => `
            <div class="topo-node ${s.selectedNode===n.id?"active":""}" data-node="${n.id}" data-nav="${n.nav}">
              <div class="node-kind">${n.kind}</div>
              <div class="node-title">${n.title}</div>
              <div class="node-meta">${n.meta.replace(/\n/g,"<br>")}</div>
              <div class="node-foot"><span style="color:var(--emerald);">${n.foot}</span><span style="color:var(--cyan);">Open →</span></div>
            </div>`).join("")}
        </div>
      </div>

      <div class="split-drawer">
        <div class="panel">
          <div class="panel-head"><h2>Live Deployment Pipeline · #42</h2><button class="link" data-nav="deployment-detail">Full Runner →</button></div>
          <div class="panel-body">
            <div class="stages-7">${["Pending","Validating","Provisioning","Installing","Deploying","Health","Running"].map(x => `<div class="st-box ok">${x}</div>`).join("")}</div>
            <div class="term">
              <div style="color:var(--cyan);">[10:14:01] === Validating === STS identity verified in ${app.region}</div>
              <div>[10:14:04] === Provisioning === Reusing EC2 i-09fa31bc2e (${app.ip})</div>
              <div>[10:14:09] === Installing === SSH host key verified (TOFU)</div>
              <div>[10:14:46] === Deploying === Symlink switched -> /opt/deployease/apps/${app.name}/current</div>
              <div style="color:var(--emerald);">[10:14:52] === Running === Health check HTTP 200 OK (28 ms)</div>
            </div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h2>Recent Deployments</h2><button class="link" data-nav="deployments">All History →</button></div>
          <table>
            <thead><tr><th>#</th><th>App</th><th>Status</th><th>Duration</th></tr></thead>
            <tbody>${s.deps.map(d => `<tr>
              <td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td>
              <td><button class="link" data-app="${d.appId}">${d.app}</button></td>
              <td>${b(d.status)}</td><td class="mono">${d.dur}</td>
            </tr>`).join("")}</tbody>
          </table>
        </div>
      </div>`;
  }

  function vApps() {
    return `
      <div class="head"><div><h1>Applications</h1><p>All registered stacks ready for AWS deployment.</p></div><button class="btn-cyan" data-nav="app-new">+ New App</button></div>
      <div class="grid-3">${s.apps.map(a => `
        <div class="panel" style="cursor:pointer;" data-app="${a.id}">
          <div class="panel-head"><h2>${a.name}</h2>${b(a.status)}</div>
          <div class="panel-body">
            <div class="mono" style="color:var(--muted);margin-bottom:12px;">${a.stack} · ${a.inst} · ${a.region}</div>
            <div class="mono" style="color:var(--cyan);margin-bottom:14px;">${a.ip!=="—"?"http://"+a.ip+"/":"Not deployed"}</div>
            <button class="btn-violet" data-app="${a.id}">Open Workbench →</button>
          </div>
        </div>`).join("")}</div>`;
  }

  function vAppDetail() {
    const a = s.apps.find(x => x.id === s.appId) || s.apps[0];
    return `
      <div class="head">
        <div><h1>${a.name} ${b(a.status)}</h1><p>${a.stack} · ${a.region} · ${a.inst}</p></div>
        <div class="flex-gap">
          <button class="btn-ghost" data-nav="dashboard">← Topology</button>
          <button class="btn-ghost" data-nav="deployments">History</button>
          <button class="btn-cyan" data-nav="deployment-detail">Deploy to AWS →</button>
        </div>
      </div>
      <div class="split-drawer">
        <div class="panel"><div class="panel-head"><h2>Package &amp; EC2 Spec</h2>${b("Passed")}</div><div class="panel-body">
          <p class="mono" style="color:var(--muted);">Package #18 · billing-api-v4.zip · sha256: a8f9c21d</p>
          <div class="form-2">
            <div class="field"><label>AWS Connection</label><select class="ctrl"><option>AWS Production (Mumbai)</option></select></div>
            <div class="field"><label>Environment</label><select class="ctrl"><option>dev</option><option>staging</option><option selected>prod</option></select></div>
            <div class="field"><label>Region</label><select class="ctrl"><option>ap-south-1</option></select></div>
            <div class="field"><label>Instance Type</label><select class="ctrl"><option>t3.micro</option><option>t3.small</option></select></div>
          </div>
          <div class="flex-gap">
            <button class="btn-violet" data-toast="Saved & DryRun validated against AWS">Save &amp; validate against AWS</button>
            <button class="btn-ghost" data-toast="SHA-256 precheck ready">Upload new ZIP</button>
          </div>
        </div></div>
        <div class="panel"><div class="panel-head"><h2>Environment &amp; Variables</h2></div><div class="panel-body">
          <ul class="list" style="margin-bottom:14px;">
            <li><span class="mono">Instance</span><span class="mono">i-09fa31bc2e</span></li>
            <li><span class="mono">Public IP</span><span class="mono">${a.ip}</span></li>
            <li><span class="mono">DATABASE_URL</span><span class="mono">••••••••</span></li>
          </ul>
          <div class="flex-gap">
            <button class="btn-ghost" data-toast="Start EC2 sent">Start</button>
            <button class="btn-ghost" data-toast="Stop EC2 sent">Stop</button>
            <button class="btn-ghost" data-toast="Reboot EC2 sent">Reboot</button>
            <button class="btn-danger" data-toast="Destroy environment prompt">Destroy</button>
          </div>
        </div></div>
      </div>`;
  }

  function vAppNew() {
    return `<div class="head"><div><h1>Register Application</h1></div><button class="btn-ghost" data-nav="applications">← Back</button></div>
      <div class="panel" style="max-width:720px;"><div class="panel-body">
        <div class="field"><label>Application Name</label><input class="ctrl" value="stream-worker"></div>
        <div class="form-2"><div class="field"><label>Type</label><select class="ctrl"><option>Python Flask</option><option>Node.js</option><option>Laravel</option><option>PHP</option><option>WordPress</option></select></div>
        <div class="field"><label>Port</label><input class="ctrl mono" value="8000"></div></div>
        <button class="btn-cyan" data-nav="app-detail">Create Application →</button>
      </div></div>`;
  }

  function vDeps() {
    return `<div class="head"><div><h1>Deployments</h1></div></div>
      <div class="panel"><table><thead><tr><th>#</th><th>App</th><th>Status</th><th>Package</th><th>Region</th><th>Duration</th></tr></thead>
      <tbody>${s.deps.map(d => `<tr><td><button class="link mono" data-dep="${d.id}">#${d.id}</button></td><td><button class="link" data-app="${d.appId}">${d.app}</button></td><td>${b(d.status)}</td><td class="mono">${d.pkg}</td><td class="mono">${d.region}</td><td class="mono">${d.dur}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function vDepDetail() {
    return `<div class="head"><div><h1>Deployment #${s.depId} ${b("Running")}</h1></div><button class="btn-ghost" data-nav="dashboard">← Topology Canvas</button></div>
      <div class="stages-7">${["Pending","Validating","Provisioning","Installing","Deploying","Health","Running"].map(x => `<div class="st-box ok">${x}</div>`).join("")}</div>
      <div class="term" style="height:420px;">
        <div style="color:var(--cyan);">[10:14:01] === Validating === AWS account verified</div>
        <div>[10:14:05] === Provisioning === EC2 i-09fa31bc2e running</div>
        <div>[10:14:11] === Installing === Template flask v1.2 bootstrapped</div>
        <div>[10:14:46] === Deploying === Artifact uploaded, Gunicorn restarted</div>
        <div style="color:var(--emerald);">[10:14:52] === Running === Health check HTTP 200 OK</div>
      </div>`;
  }

  function vAws() {
    return `<div class="head"><div><h1>AWS Connections</h1></div><button class="btn-cyan" data-nav="aws-new">+ Connect AWS</button></div>
      <div class="grid-2">${s.conns.map(c => `<div class="panel" style="cursor:pointer;" data-conn="${c.id}"><div class="panel-head"><h2>${c.name}</h2>${b(c.status)}</div>
        <div class="panel-body"><div class="mono">${c.key} · ${c.region} · ${c.kp}</div></div></div>`).join("")}</div>`;
  }

  function vAwsDetail() {
    const c = s.conns.find(x => x.id === s.connId) || s.conns[0];
    return `<div class="head"><div><h1>${c.name} ${b(c.status)}</h1></div><div class="flex-gap"><button class="btn-ghost" data-nav="aws">← Connections</button><button class="btn-cyan" data-toast="AWS verification passed">Verify Connection</button></div></div>
      <div class="panel"><div class="panel-body"><ul class="list">
        <li><span>STS Caller Identity</span>${b("Passed")}</li>
        <li><span>Key Pair ${c.kp} &amp; PEM Fingerprint</span>${b("Passed")}</li>
        <li><span>EC2 RunInstances DryRun</span>${b("Passed")}</li>
      </ul></div></div>`;
  }

  function vAwsNew() {
    return `<div class="head"><div><h1>Connect AWS Account</h1></div><button class="btn-ghost" data-nav="aws">← Back</button></div>
      <div class="panel" style="max-width:680px;"><div class="panel-body">
        <div class="field"><label>Name</label><input class="ctrl" value="AWS Production (Mumbai)"></div>
        <div class="form-2"><div class="field"><label>Access Key</label><input class="ctrl mono" placeholder="AKIA..."></div><div class="field"><label>Region</label><input class="ctrl mono" value="ap-south-1"></div></div>
        <button class="btn-cyan" data-nav="aws-detail">Save &amp; Inspect →</button>
      </div></div>`;
  }

  function vAct() {
    return `<div class="head"><div><h1>Activity Log</h1></div></div><div class="panel"><div class="panel-body"><ul class="list">
      <li><span>Deployed flask-billing-api (#42)</span><span class="mono">10:15:42</span></li>
      <li><span>Blocked duplicate upload before transfer (#18)</span><span class="mono">09:44:05</span></li>
      <li><span>Verified AWS connection 'AWS Production (Mumbai)'</span><span class="mono">09:30:19</span></li>
    </ul></div></div>`;
  }

  function vNotes() {
    return `<div class="head"><div><h1>Notifications</h1></div><button class="btn-ghost" id="d3-read">Mark all read</button></div>
      <div class="panel"><div class="panel-body"><ul class="list">
        <li style="cursor:pointer;" data-nav="deployment-detail"><span>flask-billing-api deployed at http://13.233.118.42/</span><span class="mono">10:15</span></li>
        <li style="cursor:pointer;" data-nav="app-detail"><span>Duplicate project blocked (#18)</span><span class="mono">09:44</span></li>
      </ul></div></div>`;
  }

  function vAdmin() {
    return `<div class="head"><div><h1>Admin · Templates &amp; Users</h1></div><div class="flex-gap"><button class="btn-violet" data-nav="admin-templates">Templates</button><button class="btn-ghost" data-nav="admin-users">Users</button></div></div>
      <div class="grid-3">
        ${["Python Flask v1.2","Laravel v1.1","Node.js v1.0","PHP v1.0","WordPress v1.0"].map(t => `<div class="panel"><div class="panel-head"><h2>${t}</h2>${b("Enabled")}</div><div class="panel-body"><button class="btn-ghost" data-toast="Toggled ${t}">Toggle Status</button></div></div>`).join("")}
      </div>`;
  }

  function vAuth() {
    return `<div class="auth-center"><div class="auth-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;">
        <div class="brand"><span class="orb"></span><span>DeployEase</span></div>
        <a href="../index.html" class="pill-back">← Demos</a>
      </div>
      <h1 style="margin:0 0 16px;font-size:20px;">Sign in to Topology Studio</h1>
      <div class="field"><label>Email</label><input class="ctrl" value="anish@deployease.io"></div>
      <div class="field"><label>Password</label><input class="ctrl" type="password" value="••••••••••"></div>
      <button class="btn-cyan" style="width:100%;" data-nav="dashboard">Enter Workspace →</button>
    </div></div>`;
  }

  function bind() {
    document.querySelectorAll("[data-nav]").forEach(e => e.addEventListener("click", () => go(e.dataset.nav)));
    document.querySelectorAll("[data-app]").forEach(e => e.addEventListener("click", () => go("app-detail", { appId: Number(e.dataset.app) })));
    document.querySelectorAll("[data-dep]").forEach(e => e.addEventListener("click", () => go("deployment-detail", { depId: Number(e.dataset.dep) })));
    document.querySelectorAll("[data-conn]").forEach(e => e.addEventListener("click", () => go("aws-detail", { connId: Number(e.dataset.conn) })));
    document.querySelectorAll("[data-toast]").forEach(e => e.addEventListener("click", () => toast(e.dataset.toast)));
    const sel = document.getElementById("topo-app-select");
    if (sel) sel.addEventListener("change", () => { s.appId = Number(sel.value); render(); });
    const rd = document.getElementById("d3-read");
    if (rd) rd.addEventListener("click", () => { s.unread = 0; toast("Notifications cleared"); render(); });
  }

  render();
})();
