(function () {
  "use strict";

  const state = {
    view: "dashboard",
    range: "30d",
    selectedAppId: 1,
    selectedDepId: 42,
    selectedConnId: 1,
    depStatusFilter: "",
    actFilter: "",
    unreadCount: 2,
    configValidated: true,
    followLogs: true,
    authMode: "login",
    apps: [
      { id: 1, name: "flask-billing-api", type: "flask", typeLabel: "Python Flask", status: "Running", ip: "13.233.118.42", region: "ap-south-1", instanceType: "t3.micro", port: 8000, entry: "app:create_app()", health: "/health", template: "Python Flask (Gunicorn + Nginx) v1.2", created: "2026-12-12" },
      { id: 2, name: "laravel-storefront", type: "laravel", typeLabel: "Laravel", status: "Running", ip: "54.179.44.19", region: "ap-southeast-1", instanceType: "t3.small", port: null, entry: null, health: "/up", template: "Laravel (Apache + PHP 8.3) v1.1", created: "2026-12-14" },
      { id: 3, name: "node-realtime-ws", type: "nodejs", typeLabel: "Node.js", status: "Deploying", ip: "3.110.88.204", region: "ap-south-1", instanceType: "t3.micro", port: 3000, entry: null, health: "/healthz", template: "Node.js (PM2 + Nginx) v1.0", created: "2026-12-18" },
      { id: 4, name: "wp-docs-portal", type: "wordpress", typeLabel: "WordPress", status: "Stopped", ip: "—", region: "us-east-1", instanceType: "t3.micro", port: null, entry: null, health: "/", template: "WordPress (Apache + MySQL) v1.0", created: "2026-12-19" },
      { id: 5, name: "php-legacy-crm", type: "php", typeLabel: "PHP", status: "Failed", ip: "—", region: "ap-south-1", instanceType: "t2.micro", port: null, entry: null, health: "/index.php", template: "PHP 8.3 (Apache) v1.0", created: "2026-12-20" }
    ],
    deployments: [
      { id: 42, appId: 1, appName: "flask-billing-api", status: "Running", trigger: "redeploy", pkg: "#18 · a8f9c21d", instance: "t3.micro · i-09fa31bc2e", ip: "13.233.118.42", region: "ap-south-1", time: "2026-12-21 10:14", duration: "1m 48s", by: "Anish Rao" },
      { id: 41, appId: 3, appName: "node-realtime-ws", status: "Deploying", trigger: "deploy", pkg: "#17 · 4e91b0cc", instance: "t3.micro · i-04cd18aa9f", ip: "3.110.88.204", region: "ap-south-1", time: "2026-12-21 10:08", duration: "…", by: "Anish Rao" },
      { id: 40, appId: 2, appName: "laravel-storefront", status: "Running", trigger: "redeploy", pkg: "#16 · 9d21f844", instance: "t3.small · i-01bb77de10", ip: "54.179.44.19", region: "ap-southeast-1", time: "2026-12-20 19:22", duration: "2m 19s", by: "Priya Nair" },
      { id: 39, appId: 5, appName: "php-legacy-crm", status: "Failed", trigger: "deploy", pkg: "#15 · 77c0aa12", instance: "t2.micro · i-08ee12cd44", ip: "—", region: "ap-south-1", time: "2026-12-20 15:02", duration: "1m 05s", by: "Anish Rao" },
      { id: 38, appId: 1, appName: "flask-billing-api", status: "Rolled Back", trigger: "redeploy", pkg: "#14 · 31fe00ab", instance: "t3.micro · i-09fa31bc2e", ip: "13.233.118.42", region: "ap-south-1", time: "2026-12-19 11:40", duration: "1m 52s", by: "Anish Rao" }
    ],
    connections: [
      { id: 1, name: "AWS Production (Mumbai)", status: "verified", keyLast4: "7F2Q", region: "ap-south-1", keyPair: "deployease-mumbai", pemPath: "C:/Users/anish/.ssh/deployease-mumbai.pem", accountId: "482910443190", iamArn: "arn:aws:iam::482910443190:user/deployease-bot", verifiedAt: "2026-12-21 09:30 UTC" },
      { id: 2, name: "AWS Staging (Singapore)", status: "verified", keyLast4: "9K1M", region: "ap-southeast-1", keyPair: "deployease-sg", pemPath: "C:/Users/anish/.ssh/deployease-sg.pem", accountId: "482910443190", iamArn: "arn:aws:iam::482910443190:user/deployease-bot", verifiedAt: "2026-12-20 14:15 UTC" },
      { id: 3, name: "Sandbox US-East", status: "unverified", keyLast4: "3P8X", region: "us-east-1", keyPair: "sandbox-key", pemPath: "C:/Users/anish/.ssh/sandbox.pem", accountId: "—", iamArn: "—", verifiedAt: "never" }
    ],
    activities: [
      { time: "2026-12-21 10:15:42", user: "anish@deployease.io", type: "deployment_success", text: "Deployed flask-billing-api (#42)", status: "success" },
      { time: "2026-12-21 10:08:11", user: "anish@deployease.io", type: "deployment_requested", text: "Deploy requested for node-realtime-ws (#41)", status: "success" },
      { time: "2026-12-21 09:44:05", user: "anish@deployease.io", type: "duplicate_blocked", text: "Blocked duplicate upload before transfer (sha256 match #18)", status: "failed" },
      { time: "2026-12-21 09:30:19", user: "anish@deployease.io", type: "aws_connection", text: "Verified AWS connection 'AWS Production (Mumbai)': verified", status: "success" },
      { time: "2026-12-20 19:20:03", user: "priya@deployease.io", type: "ec2_operation", text: "EC2 reboot on i-01bb77de10 (laravel-storefront)", status: "success" }
    ],
    notifications: [
      { id: 1, type: "success", title: "flask-billing-api deployed", msg: "Running at http://13.233.118.42/", time: "2026-12-21 10:15", read: false, target: "deployment-detail", depId: 42 },
      { id: 2, type: "warning", title: "Duplicate project blocked", msg: "Identical archive already registered as package #18.", time: "2026-12-21 09:44", read: false, target: "app-detail", appId: 1 },
      { id: 3, type: "error", title: "Deployment of php-legacy-crm failed", msg: "Apache syntax error on line 14 of index.php.", time: "2026-12-20 15:03", read: true, target: "deployment-detail", depId: 39 }
    ],
    users: [
      { id: 1, name: "Anish Rao", email: "anish@deployease.io", role: "admin", active: true, lastLogin: "2026-12-21 09:12", self: true },
      { id: 2, name: "Priya Nair", email: "priya@deployease.io", role: "developer", active: true, lastLogin: "2026-12-20 19:01", self: false },
      { id: 3, name: "Karan Mehta", email: "karan@deployease.io", role: "developer", active: false, lastLogin: "2026-12-11 16:40", self: false }
    ],
    templates: [
      { id: 1, slug: "flask", name: "Python Flask", version: "1.2", path: "deploy_templates/flask", port: 8000, status: "enabled", desc: "Python 3.12 virtualenv + Gunicorn systemd + Nginx reverse proxy." },
      { id: 2, slug: "laravel", name: "Laravel", version: "1.1", path: "deploy_templates/laravel", port: null, status: "enabled", desc: "Apache + PHP 8.3 + Composer + artisan migrate & optimize." },
      { id: 3, slug: "nodejs", name: "Node.js", version: "1.0", path: "deploy_templates/nodejs", port: 3000, status: "enabled", desc: "Node 20 LTS + PM2 cluster + Nginx proxy." },
      { id: 4, slug: "php", name: "PHP", version: "1.0", path: "deploy_templates/php", port: null, status: "enabled", desc: "Apache + PHP 8.3 + Composer." },
      { id: 5, slug: "wordpress", name: "WordPress", version: "1.0", path: "deploy_templates/wordpress", port: null, status: "enabled", desc: "Apache + PHP 8.3 + optional local MySQL auto-provisioning." }
    ]
  };

  function toast(msg) {
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = msg;
    document.getElementById("toast-root").appendChild(el);
    setTimeout(() => el.remove(), 2600);
  }

  function badge(status) {
    const s = String(status).toLowerCase();
    let cls = "";
    let dot = "dot-muted";
    if (["running", "verified", "passed", "enabled", "success"].includes(s)) { cls = "badge-running"; dot = "dot-emerald"; }
    else if (["deploying", "pending", "rolling back"].includes(s)) { cls = "badge-deploying"; dot = "dot-amber"; }
    else if (["failed", "disabled", "unverified", "rejected"].includes(s)) { cls = "badge-failed"; dot = "dot-crimson"; }
    return `<span class="badge ${cls}"><span class="dot ${dot}"></span>${status}</span>`;
  }

  function go(view, params = {}) {
    state.view = view;
    if (params.appId) state.selectedAppId = params.appId;
    if (params.depId) state.selectedDepId = params.depId;
    if (params.connId) state.selectedConnId = params.connId;
    render();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function render() {
    const shell = document.getElementById("app-shell");
    shell.classList.toggle("auth-mode", state.view === "auth");
    document.getElementById("notif-badge").textContent = state.unreadCount;
    document.getElementById("notif-badge").classList.toggle("hidden", state.unreadCount === 0);

    document.querySelectorAll(".rail-btn").forEach((btn) => {
      const target = btn.dataset.nav;
      const active = target === state.view ||
        (target === "applications" && ["app-detail", "app-new", "app-edit"].includes(state.view)) ||
        (target === "deployments" && state.view === "deployment-detail") ||
        (target === "aws" && ["aws-detail", "aws-new"].includes(state.view));
      btn.classList.toggle("active", active);
    });

    const titles = {
      dashboard: "Dashboard", applications: "Applications", "app-detail": "Application Workspace",
      "app-new": "Applications / New", "app-edit": "Applications / Edit",
      deployments: "Deployments", "deployment-detail": `Deployments / #${state.selectedDepId}`,
      aws: "AWS Connections", "aws-detail": "AWS Connections / Detail", "aws-new": "AWS Connections / Connect",
      activity: "Activity Log", notifications: "Notifications",
      "admin-users": "Admin / Users", "admin-templates": "Admin / Templates", auth: "Sign In"
    };
    document.getElementById("breadcrumb").textContent = titles[state.view] || "Dashboard";

    const root = document.getElementById("view-root");
    const views = {
      dashboard: viewDashboard, applications: viewApplications, "app-detail": viewAppDetail,
      "app-new": viewAppNew, "app-edit": viewAppEdit, deployments: viewDeployments,
      "deployment-detail": viewDeploymentDetail, aws: viewAws, "aws-detail": viewAwsDetail,
      "aws-new": viewAwsNew, activity: viewActivity, notifications: viewNotifications,
      "admin-users": viewAdminUsers, "admin-templates": viewAdminTemplates, auth: viewAuth
    };
    root.innerHTML = (views[state.view] || viewDashboard)();
    bindViewEvents();
  }

  function viewDashboard() {
    const mult = { today: 0.25, "7d": 0.6, "30d": 1, all: 1.8 }[state.range] || 1;
    const totalDeps = Math.max(1, Math.round(24 * mult));
    const okDeps = Math.max(1, Math.round(21 * mult));
    const failDeps = Math.max(0, totalDeps - okDeps - 1);
    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Production Overview</h1>
          <p class="page-sub">Real-time AWS EC2 deployments, worker status, and recent audit activity.</p>
        </div>
        <div class="head-actions">
          <div class="segmented" role="group">
            ${[["today", "Today"], ["7d", "Last 7 days"], ["30d", "Last 30 days"], ["all", "All time"]].map(([k, l]) =>
              `<button data-range="${k}" class="${state.range === k ? "active" : ""}">${l}</button>`).join("")}
          </div>
          <button class="btn btn-primary" data-nav="app-new">+ New application</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card" data-nav="applications"><div class="kpi-label"><span>Applications</span><span>↗</span></div><div class="kpi-val">${state.apps.length}</div></div>
        <div class="kpi-card" data-nav="deployments"><div class="kpi-label"><span>Deployments</span><span>↗</span></div><div class="kpi-val">${totalDeps}</div></div>
        <div class="kpi-card" data-nav="deployments" data-filter="Running"><div class="kpi-label"><span>Successful</span><span class="dot dot-emerald"></span></div><div class="kpi-val">${okDeps}</div></div>
        <div class="kpi-card" data-nav="deployments" data-filter="Failed"><div class="kpi-label"><span>Failed</span><span class="dot dot-crimson"></span></div><div class="kpi-val">${failDeps}</div></div>
        <div class="kpi-card" data-nav="deployments" data-filter="Deploying"><div class="kpi-label"><span>In progress</span><span class="dot dot-amber"></span></div><div class="kpi-val">1</div></div>
        <div class="kpi-card"><div class="kpi-label"><span>Success rate</span></div><div class="kpi-val">${Math.round((okDeps / totalDeps) * 100)}%</div></div>
        <div class="kpi-card" data-nav="applications"><div class="kpi-label"><span>Running instances</span></div><div class="kpi-val">2</div></div>
        <div class="kpi-card" data-nav="aws"><div class="kpi-label"><span>Managed AWS resources</span><span>↗</span></div><div class="kpi-val">6</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head">
            <h2 class="card-title">Recent Deployments</h2>
            <button class="btn btn-sm" data-nav="deployments">All deployments →</button>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>#</th><th>Application</th><th>Status</th><th>Region</th><th>Started (UTC)</th></tr></thead>
              <tbody>
                ${state.deployments.map(d => `
                  <tr>
                    <td><button class="link-btn mono" data-dep="${d.id}">#${d.id}</button></td>
                    <td><button class="link-btn" data-app="${d.appId}">${d.appName}</button></td>
                    <td>${badge(d.status)}</td>
                    <td class="mono muted">${d.region}</td>
                    <td class="mono muted">${d.time}</td>
                  </tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2 class="card-title">Recent Activity</h2>
            <button class="btn btn-sm" data-nav="activity">All activity →</button>
          </div>
          <div class="card-body">
            <ul class="checklist">
              ${state.activities.map(a => `
                <li>
                  <span><span class="dot ${a.status === "success" ? "dot-emerald" : "dot-crimson"}" style="margin-right:8px;"></span>${a.text}</span>
                  <span class="mono muted">${a.time.slice(11, 16)}</span>
                </li>`).join("")}
            </ul>
          </div>
        </div>
      </div>`;
  }

  function viewApplications() {
    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Applications</h1>
          <p class="page-sub">Registered Flask, Laravel, Node.js, PHP, and WordPress workloads.</p>
        </div>
        <div class="head-actions">
          <button class="btn btn-primary" data-nav="app-new">+ New application</button>
        </div>
      </div>
      <div class="card">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Stack</th><th>Status</th><th>Region / Instance</th><th>Live URL</th><th>Created</th><th></th></tr></thead>
            <tbody>
              ${state.apps.map(a => `
                <tr>
                  <td><button class="link-btn" data-app="${a.id}">${a.name}</button></td>
                  <td class="muted">${a.typeLabel}</td>
                  <td>${badge(a.status)}</td>
                  <td class="mono muted">${a.region} · ${a.instanceType}</td>
                  <td class="mono">${a.ip !== "—" ? `<a href="#deployment-detail" data-app="${a.id}">http://${a.ip}/</a>` : "<span class='muted'>—</span>"}</td>
                  <td class="mono muted">${a.created}</td>
                  <td style="text-align:right;"><button class="btn btn-sm" data-app="${a.id}">Open Workspace →</button></td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>`;
  }

  function viewAppDetail() {
    const app = state.apps.find(a => a.id === state.selectedAppId) || state.apps[0];
    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">${app.name} ${badge(app.status)}</h1>
          <p class="page-sub">${app.typeLabel} · ${app.template} · Health path <code class="mono">${app.health}</code></p>
        </div>
        <div class="head-actions">
          <button class="btn" data-nav="app-edit">Edit</button>
          <button class="btn" data-nav="deployments">History</button>
          <button class="btn btn-primary" data-nav="deployment-detail" data-dep="42">Deploy to AWS</button>
        </div>
      </div>

      ${app.status === "Running" ? `
        <div class="banner banner-ok">
          <span>Live at <strong class="mono">http://${app.ip}/</strong> (deployment #42 · package #18)</span>
          <button class="btn btn-sm" data-nav="deployment-detail" data-dep="42">View Live Log →</button>
        </div>` : ""}

      <ol class="stepper">
        <li class="step-item done"><span class="step-num">1</span> AWS connected</li>
        <li class="step-item done"><span class="step-num">2</span> Project ZIP</li>
        <li class="step-item done"><span class="step-num">3</span> EC2 configuration</li>
        <li class="step-item ${app.status === "Running" ? "done" : ""}"><span class="step-num">4</span> Deployed</li>
      </ol>

      <div class="grid-workbench">
        <div class="stack-col">
          <div class="card">
            <div class="card-head">
              <h2 class="card-title">1 · Project Package (ZIP)</h2>
              ${badge("Passed")}
            </div>
            <div class="card-body">
              <div class="muted" style="font-size:13px;margin-bottom:12px;">
                Current: <strong style="color:var(--text)">#18 billing-api-v4.zip</strong> · 34 files · 2.4 MB · fingerprint <code class="mono">a8f9c21d8b04</code>
              </div>
              <div class="dropzone">
                <div style="font-weight:600;margin-bottom:6px;">Drag project .zip here or choose archive (max 200 MB)</div>
                <div class="muted" style="font-size:12px;margin-bottom:12px;">SHA-256 pre-check blocks duplicate projects before bytes upload.</div>
                <button class="btn btn-sm" id="demo-upload-btn">Upload new version</button>
              </div>
            </div>
            <div class="table-wrap" style="border-top:1px solid var(--border);">
              <table>
                <thead><tr><th>#</th><th>Archive</th><th>Validation</th><th>Status</th><th></th></tr></thead>
                <tbody>
                  <tr><td class="mono">#18</td><td>billing-api-v4.zip</td><td>${badge("Passed")}</td><td>${badge("Deployed")}</td><td style="text-align:right;"><button class="btn btn-sm" data-nav="deployment-detail" data-dep="42">Deploy this version</button></td></tr>
                  <tr><td class="mono">#14</td><td>billing-api-v3.zip</td><td>${badge("Passed")}</td><td>${badge("Accepted")}</td><td style="text-align:right;"><button class="btn btn-sm" data-nav="deployment-detail" data-dep="38">Deploy this version</button></td></tr>
                </tbody>
              </table>
            </div>
          </div>

          <div class="card">
            <div class="card-head">
              <h2 class="card-title">2 · EC2 Configuration</h2>
              <span>v4 ${badge("Passed")}</span>
            </div>
            <div class="card-body">
              <div class="form-grid">
                <div class="field"><label>AWS Connection</label><select class="select"><option>AWS Production (Mumbai) (verified)</option><option>AWS Staging (Singapore) (verified)</option></select></div>
                <div class="field"><label>Environment</label><select class="select"><option>dev</option><option>staging</option><option selected>prod (protected)</option></select></div>
                <div class="field"><label>Region</label><select class="select"><option selected>ap-south-1 (Mumbai)</option><option>ap-southeast-1 (Singapore)</option><option>us-east-1 (N. Virginia)</option></select></div>
                <div class="field"><label>Instance Type</label><select class="select"><option selected>t3.micro (2 vCPU · 1 GiB)</option><option>t3.small (2 vCPU · 2 GiB)</option><option>t3.medium (2 vCPU · 4 GiB)</option></select></div>
                <div class="field"><label>Operating System</label><select class="select"><option>Ubuntu Server 24.04 LTS (x86_64)</option></select></div>
                <div class="field"><label>Storage (GiB · gp3)</label><input class="input mono" value="16"></div>
                <div class="field"><label>Key Pair (readonly)</label><input class="input mono" value="deployease-mumbai" readonly></div>
                <div class="field"><label>Network / Subnet</label><select class="select"><option>Default VPC (automatic public subnet)</option></select></div>
                <div class="field"><label>App Port</label><input class="input mono" value="${app.port || 8000}"></div>
                <div class="field"><label>Health Check Path</label><input class="input mono" value="${app.health}"></div>
              </div>
              <div style="margin:6px 0 16px;padding:12px;border-radius:8px;background:var(--bg-lowest);border:1px solid var(--border);font-size:12px;" class="muted">
                Inbound Rules: <strong style="color:var(--text)">22 (SSH)</strong> auto-locked to platform IP · <strong style="color:var(--text)">80 (HTTP)</strong> · <strong style="color:var(--text)">443 (HTTPS)</strong> optional
              </div>
              <div class="head-actions">
                <button class="btn btn-primary" id="demo-validate-btn">Save &amp; validate against AWS</button>
                <button class="btn" id="toggle-json-btn">View JSON Spec</button>
              </div>
              <pre id="json-preview" class="terminal hidden" style="height:180px;margin-top:14px;">{
  "spec_version": "1.0",
  "environment": "prod",
  "aws": { "region": "ap-south-1", "instance_type": "t3.micro", "os": "ubuntu-24.04" },
  "application": { "type": "${app.type}", "app_port": ${app.port || 80}, "health_check_path": "${app.health}" }
}</pre>
            </div>
          </div>
        </div>

        <div class="stack-col">
          <div class="card">
            <div class="card-head"><h2 class="card-title">3 · One-Click Deploy</h2></div>
            <div class="card-body">
              <ul class="checklist" style="margin-bottom:16px;">
                <li><span>AWS connection verified</span><span class="dot dot-emerald"></span></li>
                <li><span>Valid project ZIP uploaded</span><span class="dot dot-emerald"></span></li>
                <li><span>EC2 configuration dry-run passed</span><span class="dot dot-emerald"></span></li>
                <li><span>No deployment in progress</span><span class="dot dot-emerald"></span></li>
              </ul>
              <button class="btn btn-primary btn-lg" style="width:100%;" data-nav="deployment-detail" data-dep="42">
                ${app.status === "Running" ? "Redeploy to AWS →" : "Deploy to AWS →"}
              </button>
            </div>
          </div>

          <div class="card">
            <div class="card-head"><h2 class="card-title">Environment (prod)</h2>${badge(app.status)}</div>
            <div class="card-body">
              <dl class="kv-list" style="margin-bottom:16px;">
                <dt>Instance</dt><dd class="mono">i-09fa31bc2e</dd>
                <dt>Public IP</dt><dd class="mono">${app.ip}</dd>
                <dt>Type / Region</dt><dd class="mono">${app.instanceType} · ${app.region}</dd>
                <dt>Security Group</dt><dd class="mono">sg-04a8c219fe</dd>
                <dt>Live Release</dt><dd class="mono">#42</dd>
              </dl>
              <div class="head-actions" style="margin-bottom:14px;">
                <button class="btn btn-sm" data-action="Start EC2 requested">Start</button>
                <button class="btn btn-sm" data-action="Stop EC2 requested">Stop</button>
                <button class="btn btn-sm" data-action="Reboot EC2 requested">Reboot</button>
                <button class="btn btn-sm btn-danger" data-action="Destroy environment confirmation ready">Destroy</button>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card-head"><h2 class="card-title">Environment Variables</h2><span class="mono muted">Fernet Encrypted</span></div>
            <div class="card-body">
              <ul class="checklist" style="margin-bottom:14px;">
                <li><span class="mono">DATABASE_URL</span><span class="mono muted">••••••••••••</span></li>
                <li><span class="mono">FLASK_ENV</span><span class="mono muted">production</span></li>
                <li><span class="mono">PORT</span><span class="mono muted">8000</span></li>
              </ul>
              <div class="form-grid">
                <input class="input mono" placeholder="NAME">
                <input class="input mono" placeholder="value">
              </div>
              <button class="btn btn-sm" style="margin-top:10px;" data-action="Variable saved for next deploy">Save variable</button>
            </div>
          </div>
        </div>
      </div>`;
  }

  function viewAppNew() {
    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Register an Application</h1>
          <p class="page-sub">Choose your runtime stack and health check endpoint before uploading a ZIP.</p>
        </div>
        <button class="btn" data-nav="applications">← Back to Applications</button>
      </div>
      <div class="grid-form">
        <div class="card"><div class="card-body">
          <div class="field"><label>Application Name</label><input class="input" value="analytics-api"></div>
          <div class="field"><label>Description</label><textarea class="textarea" rows="2" placeholder="Internal analytics service"></textarea></div>
          <div class="field"><label>Application Type</label>
            <select class="select" id="new-app-type">
              <option value="flask">Python Flask</option><option value="laravel">Laravel</option>
              <option value="nodejs">Node.js</option><option value="php">PHP</option><option value="wordpress">WordPress</option>
            </select>
          </div>
          <div class="form-grid">
            <div class="field" id="new-port-wrap"><label>Application Port</label><input class="input mono" value="8000"></div>
            <div class="field" id="new-entry-wrap"><label>Flask Entry Point</label><input class="input mono" value="app:app"></div>
          </div>
          <div class="field"><label>Health Check Path</label><input class="input mono" value="/health"></div>
          <div class="head-actions">
            <button class="btn btn-primary" data-nav="app-detail">Register application →</button>
            <button class="btn" data-nav="applications">Cancel</button>
          </div>
        </div></div>

        <div class="card"><div class="card-head"><h2 class="card-title">ZIP Archive Requirements</h2></div>
          <div class="card-body">
            <ul class="checklist">
              <li><strong>PHP</strong><span class="mono muted">index.php in root</span></li>
              <li><strong>Laravel</strong><span class="mono muted">artisan + composer.json + public/index.php</span></li>
              <li><strong>Flask</strong><span class="mono muted">requirements.txt + entry module</span></li>
              <li><strong>Node.js</strong><span class="mono muted">package.json with start script</span></li>
              <li><strong>WordPress</strong><span class="mono muted">wp-admin, wp-includes, wp-content</span></li>
            </ul>
          </div>
        </div>
      </div>`;
  }

  function viewAppEdit() {
    const app = state.apps.find(a => a.id === state.selectedAppId) || state.apps[0];
    return `
      <div class="page-head">
        <div><h1 class="page-title">Edit ${app.name}</h1><p class="page-sub">Update application metadata, port, or Gunicorn entry point.</p></div>
        <button class="btn" data-nav="app-detail">← Back to Workspace</button>
      </div>
      <div class="card" style="max-width:720px;"><div class="card-body">
        <div class="field"><label>Application Name</label><input class="input" value="${app.name}"></div>
        <div class="field"><label>Description</label><textarea class="textarea" rows="2">Production API deployed with DeployEase</textarea></div>
        <div class="form-grid">
          <div class="field"><label>Application Type (locked)</label><input class="input" value="${app.typeLabel}" disabled></div>
          <div class="field"><label>Health Check Path</label><input class="input mono" value="${app.health}"></div>
        </div>
        <div class="head-actions">
          <button class="btn btn-primary" data-nav="app-detail">Save changes</button>
          <button class="btn" data-nav="app-detail">Cancel</button>
        </div>
      </div></div>`;
  }

  function viewDeployments() {
    const rows = state.depStatusFilter ? state.deployments.filter(d => d.status === state.depStatusFilter) : state.deployments;
    return `
      <div class="page-head">
        <div><h1 class="page-title">Deployment History</h1><p class="page-sub">Every deployment execution, artifact hash, instance target, and duration.</p></div>
        <div class="head-actions">
          <select class="select" id="dep-filter" style="width:180px;">
            <option value="">All statuses</option>
            ${["Running", "Deploying", "Failed", "Rolled Back"].map(s => `<option ${state.depStatusFilter === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="card"><div class="table-wrap">
        <table>
          <thead><tr><th>#</th><th>Application</th><th>Status</th><th>Trigger</th><th>Package</th><th>Instance</th><th>Started (UTC)</th><th>Duration</th><th>By</th></tr></thead>
          <tbody>
            ${rows.map(d => `
              <tr>
                <td><button class="link-btn mono" data-dep="${d.id}">#${d.id}</button></td>
                <td><button class="link-btn" data-app="${d.appId}">${d.appName}</button></td>
                <td>${badge(d.status)}</td>
                <td class="muted">${d.trigger}</td>
                <td class="mono muted">${d.pkg}</td>
                <td class="mono muted">${d.instance}</td>
                <td class="mono muted">${d.time}</td>
                <td class="mono">${d.duration}</td>
                <td class="muted">${d.by}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div></div>`;
  }

  function viewDeploymentDetail() {
    const dep = state.deployments.find(d => d.id === state.selectedDepId) || state.deployments[0];
    const stages = ["Pending", "Validating", "Provisioning", "Installing", "Deploying", "Health Checking", "Running"];
    const activeIdx = dep.status === "Running" ? 7 : 4;
    return `
      <div class="page-head">
        <div>
          <h1 class="page-title">Deployment #${dep.id} ${badge(dep.status)}</h1>
          <p class="page-sub"><button class="link-btn" data-app="${dep.appId}">${dep.appName}</button> · ${dep.trigger} · package ${dep.pkg} · by ${dep.by}</p>
        </div>
        <div class="head-actions">
          <button class="btn" data-nav="app-detail" data-app="${dep.appId}">← App Workspace</button>
          <button class="btn" data-action="Downloaded deployment-${dep.id}.log">Download log</button>
        </div>
      </div>

      <div class="stages">
        ${stages.map((s, i) => `<div class="stage-pill ${i < activeIdx ? "done" : i === activeIdx ? "active" : ""}">${s}</div>`).join("")}
      </div>

      ${dep.status === "Running" ? `
        <div class="banner banner-ok">
          <span>Application URL: <strong class="mono">http://${dep.ip}/</strong></span>
          <span class="mono">HTTP 200 OK · 28 ms</span>
        </div>` : ""}

      <div class="kpi-grid" style="margin-bottom:18px;">
        <div class="kpi-card"><div class="kpi-label"><span>Instance</span></div><div class="kpi-val mono" style="font-size:16px;">${dep.instance}</div></div>
        <div class="kpi-card"><div class="kpi-label"><span>Public IP</span></div><div class="kpi-val mono" style="font-size:16px;">${dep.ip}</div></div>
        <div class="kpi-card"><div class="kpi-label"><span>Region</span></div><div class="kpi-val mono" style="font-size:16px;">${dep.region}</div></div>
        <div class="kpi-card"><div class="kpi-label"><span>Duration</span></div><div class="kpi-val mono" style="font-size:16px;">${dep.duration}</div></div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Live Deployment Log</h2>
          <label class="check-row"><input type="checkbox" ${state.followLogs ? "checked" : ""} id="follow-toggle"> Follow stream</label>
        </div>
        <div class="card-body">
          <div class="terminal">
            <div class="log-stage">=== Validating ===</div>
            <div><span class="log-time">10:14:01</span>AWS account 482910443190 as arn:aws:iam::482910443190:user/deployease-bot in ${dep.region}</div>
            <div><span class="log-time">10:14:02</span>SSH will be allowed only from this platform's IP 103.21.140.9/32</div>
            <div class="log-stage">=== Provisioning ===</div>
            <div><span class="log-time">10:14:04</span>Reusing instance i-09fa31bc2e at ${dep.ip}</div>
            <div class="log-stage">=== Installing ===</div>
            <div class="log-ok"><span class="log-time">10:14:07</span>SSH connected (TOFU host key verified).</div>
            <div class="log-ok"><span class="log-time">10:14:09</span>Server software already installed for template flask v1.2.</div>
            <div class="log-stage">=== Deploying ===</div>
            <div><span class="log-time">10:14:11</span>Uploading package #18 (2.4 MB)... sha256 verified.</div>
            <div><span class="log-time">10:14:14</span>▸ Installing virtualenv &amp; pip dependencies</div>
            <div><span class="log-time">10:14:46</span>▸ Activating atomic release symlink /opt/deployease/apps/flask-billing-api/current</div>
            <div><span class="log-time">10:14:49</span>▸ Restarting gunicorn &amp; reloading nginx</div>
            <div class="log-stage">=== Health Checking ===</div>
            <div class="log-ok"><span class="log-time">10:14:52</span>Health check OK: HTTP 200 in 28 ms</div>
            <div class="log-ok"><span class="log-time">10:14:52</span>Deployment successful. Application URL: http://${dep.ip}/</div>
          </div>
        </div>
      </div>`;
  }

  function viewAws() {
    return `
      <div class="page-head">
        <div><h1 class="page-title">AWS Connections</h1><p class="page-sub">Encrypted IAM credentials, EC2 key pairs, and server .pem paths.</p></div>
        <button class="btn btn-primary" data-nav="aws-new">+ Connect AWS account</button>
      </div>
      <div class="grid-cards">
        ${state.connections.map(c => `
          <div class="card" style="cursor:pointer;" data-conn="${c.id}">
            <div class="card-head"><h2 class="card-title">${c.name}</h2>${badge(c.status)}</div>
            <div class="card-body">
              <dl class="kv-list">
                <dt>Access key</dt><dd class="mono">AKIA••••${c.keyLast4}</dd>
                <dt>Region</dt><dd class="mono">${c.region}</dd>
                <dt>Key pair</dt><dd class="mono">${c.keyPair}</dd>
                <dt>Account</dt><dd class="mono">${c.accountId}</dd>
              </dl>
              <div style="margin-top:14px;"><button class="btn btn-sm" data-conn="${c.id}">Inspect &amp; Verify →</button></div>
            </div>
          </div>`).join("")}
      </div>`;
  }

  function viewAwsDetail() {
    const conn = state.connections.find(c => c.id === state.selectedConnId) || state.connections[0];
    return `
      <div class="page-head">
        <div><h1 class="page-title">${conn.name} ${badge(conn.status)}</h1><p class="page-sub">Account ${conn.accountId} · Last verified ${conn.verifiedAt}</p></div>
        <div class="head-actions">
          <button class="btn" data-nav="aws">← All Connections</button>
          <button class="btn" data-nav="aws-new">Edit</button>
          <button class="btn btn-primary" id="verify-conn-btn">Verify connection</button>
        </div>
      </div>
      <div class="grid-2">
        <div class="card"><div class="card-head"><h2 class="card-title">Connection Details</h2></div><div class="card-body">
          <dl class="kv-list">
            <dt>Access key</dt><dd class="mono">AKIA••••${conn.keyLast4}</dd>
            <dt>Secret key</dt><dd class="muted">•••••••• (Fernet encrypted)</dd>
            <dt>Region</dt><dd class="mono">${conn.region}</dd>
            <dt>Key pair</dt><dd class="mono">${conn.keyPair}</dd>
            <dt>PEM path</dt><dd class="mono">${conn.pemPath}</dd>
            <dt>IAM identity</dt><dd class="mono">${conn.iamArn}</dd>
          </dl>
        </div></div>
        <div class="card"><div class="card-head"><h2 class="card-title">Pre-flight Verification Checklist</h2></div><div class="card-body">
          <ul class="checklist">
            <li><span>STS GetCallerIdentity</span>${badge("Passed")}</li>
            <li><span>Region ${conn.region} enabled</span>${badge("Passed")}</li>
            <li><span>EC2 KeyPair &amp; local .pem fingerprint match</span>${badge(conn.status === "verified" ? "Passed" : "Pending")}</li>
            <li><span>EC2 RunInstances DryRun permission</span>${badge(conn.status === "verified" ? "Passed" : "Pending")}</li>
          </ul>
        </div></div>
      </div>`;
  }

  function viewAwsNew() {
    return `
      <div class="page-head">
        <div><h1 class="page-title">Connect Your AWS Account</h1><p class="page-sub">Use a dedicated least-privilege IAM user tagged Project=DeployEase.</p></div>
        <button class="btn" data-nav="aws">← Back to AWS Connections</button>
      </div>
      <div class="grid-form">
        <div class="card"><div class="card-body">
          <div class="field"><label>Connection Name</label><input class="input" value="AWS Production (Mumbai)"></div>
          <div class="form-grid">
            <div class="field"><label>Access Key ID</label><input class="input mono" placeholder="AKIA..."></div>
            <div class="field"><label>Secret Access Key</label><input class="input mono" type="password" placeholder="40-char secret"></div>
            <div class="field"><label>Default Region</label><input class="input mono" value="ap-south-1"></div>
            <div class="field"><label>EC2 Key Pair Name</label><input class="input mono" value="deployease-mumbai"></div>
          </div>
          <div class="field"><label>Absolute .pem Path on Server</label><input class="input mono" value="C:/Users/anish/.ssh/deployease-mumbai.pem"></div>
          <div class="head-actions">
            <button class="btn btn-primary" data-nav="aws-detail">Save &amp; inspect →</button>
            <button class="btn" data-nav="aws">Cancel</button>
          </div>
        </div></div>
        <div class="card"><div class="card-head"><h2 class="card-title">How Credentials Are Handled</h2></div><div class="card-body">
          <ul class="checklist">
            <li><span>Encrypted at rest with Fernet AES-128-CBC + HMAC</span></li>
            <li><span>Decrypted only in worker memory for AWS API calls</span></li>
            <li><span>Automatically redacted from all deployment logs</span></li>
          </ul>
        </div></div>
      </div>`;
  }

  function viewActivity() {
    const items = state.actFilter ? state.activities.filter(a => a.type === state.actFilter) : state.activities;
    return `
      <div class="page-head">
        <div><h1 class="page-title">Activity Log</h1><p class="page-sub">Security and deployment audit trail.</p></div>
        <select class="select" id="act-filter" style="width:220px;">
          <option value="">All activity types</option>
          ${["deployment_success", "deployment_requested", "duplicate_blocked", "aws_connection", "ec2_operation"].map(t =>
            `<option value="${t}" ${state.actFilter === t ? "selected" : ""}>${t}</option>`).join("")}
        </select>
      </div>
      <div class="card"><div class="table-wrap">
        <table>
          <thead><tr><th>Time (UTC)</th><th>User</th><th>Type</th><th>Activity</th><th>Status</th></tr></thead>
          <tbody>
            ${items.map(a => `
              <tr>
                <td class="mono muted">${a.time}</td>
                <td class="muted">${a.user}</td>
                <td class="mono">${a.type}</td>
                <td>${a.text}</td>
                <td>${badge(a.status)}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div></div>`;
  }

  function viewNotifications() {
    return `
      <div class="page-head">
        <div><h1 class="page-title">Notifications</h1><p class="page-sub">Deployment status updates and security alerts.</p></div>
        <button class="btn" id="read-all-btn">Mark all as read</button>
      </div>
      <div class="card"><div class="card-body">
        <ul class="checklist">
          ${state.notifications.map(n => `
            <li style="cursor:pointer;" data-notif="${n.id}">
              <div>
                <div style="font-weight:${n.read ? "500" : "700"};">${!n.read ? '<span class="dot dot-emerald" style="margin-right:8px;"></span>' : ""}${n.title}</div>
                <div class="muted" style="font-size:12px;">${n.msg}</div>
              </div>
              <span class="mono muted">${n.time}</span>
            </li>`).join("")}
        </ul>
      </div></div>`;
  }

  function viewAdminUsers() {
    return `
      <div class="page-head"><div><h1 class="page-title">Admin · Users</h1><p class="page-sub">Manage roles and account activation.</p></div></div>
      <div class="card"><div class="table-wrap">
        <table>
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Last Login</th><th></th></tr></thead>
          <tbody>
            ${state.users.map(u => `
              <tr>
                <td>${u.name}</td><td class="muted">${u.email}</td>
                <td><span class="role-tag">${u.role}</span></td>
                <td>${badge(u.active ? "Enabled" : "Disabled")}</td>
                <td class="mono muted">${u.lastLogin}</td>
                <td style="text-align:right;">
                  ${u.self ? "<span class='muted'>Current user</span>" : `
                    <button class="btn btn-sm" data-toggle-role="${u.id}">Make ${u.role === "admin" ? "developer" : "admin"}</button>
                    <button class="btn btn-sm" data-toggle-active="${u.id}">${u.active ? "Deactivate" : "Activate"}</button>`}
                </td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div></div>`;
  }

  function viewAdminTemplates() {
    return `
      <div class="page-head"><div><h1 class="page-title">Admin · Deployment Templates</h1><p class="page-sub">Runtime stacks synced from deploy_templates/.</p></div></div>
      <div class="grid-cards">
        ${state.templates.map(t => `
          <div class="card">
            <div class="card-head"><h2 class="card-title">${t.name}</h2>${badge(t.status)}</div>
            <div class="card-body">
              <p class="muted" style="margin-top:0;font-size:13px;">${t.desc}</p>
              <div class="mono muted" style="margin-bottom:14px;">v${t.version} · ${t.path}${t.port ? ` · port ${t.port}` : ""}</div>
              <button class="btn btn-sm" data-toggle-tmpl="${t.id}">${t.status === "enabled" ? "Disable" : "Enable"}</button>
            </div>
          </div>`).join("")}
      </div>`;
  }

  function viewAuth() {
    return `
      <div class="auth-wrap">
        <div class="auth-card">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:24px;">
            <strong style="font-size:18px;">DeployEase</strong>
            <a href="../index.html" class="demo-back">← All Demos</a>
          </div>
          <h1 style="margin:0 0 6px;font-size:20px;">${state.authMode === "login" ? "Sign in to workspace" : "Create an account"}</h1>
          <p class="muted" style="margin:0 0 20px;font-size:13px;">One-click AWS EC2 deployment platform.</p>
          ${state.authMode === "register" ? `<div class="field"><label>Name</label><input class="input" value="Anish Rao"></div>` : ""}
          <div class="field"><label>Email</label><input class="input" value="anish@deployease.io"></div>
          <div class="field"><label>Password</label><input class="input" type="password" value="••••••••••••"></div>
          <button class="btn btn-primary" style="width:100%;margin-top:6px;" data-nav="dashboard">${state.authMode === "login" ? "Sign in →" : "Register →"}</button>
          <div style="display:flex;justify-content:space-between;margin-top:16px;font-size:12px;" class="muted">
            <button class="link-btn" id="switch-auth">${state.authMode === "login" ? "Create an account" : "Already have an account? Sign in"}</button>
            <button class="link-btn" data-action="Password reset link generated">Forgot password?</button>
          </div>
        </div>
      </div>`;
  }

  function bindViewEvents() {
    document.querySelectorAll("[data-nav]").forEach(el => {
      el.addEventListener("click", (e) => {
        if (el.dataset.filter) state.depStatusFilter = el.dataset.filter;
        const dep = el.dataset.dep ? Number(el.dataset.dep) : undefined;
        const app = el.dataset.app ? Number(el.dataset.app) : undefined;
        go(el.dataset.nav, { depId: dep, appId: app });
        e.stopPropagation();
      });
    });
    document.querySelectorAll("[data-app]").forEach(el => {
      if (!el.dataset.nav) el.addEventListener("click", () => go("app-detail", { appId: Number(el.dataset.app) }));
    });
    document.querySelectorAll("[data-dep]").forEach(el => {
      if (!el.dataset.nav) el.addEventListener("click", () => go("deployment-detail", { depId: Number(el.dataset.dep) }));
    });
    document.querySelectorAll("[data-conn]").forEach(el => {
      el.addEventListener("click", () => go("aws-detail", { connId: Number(el.dataset.conn) }));
    });
    document.querySelectorAll("[data-range]").forEach(el => {
      el.addEventListener("click", () => { state.range = el.dataset.range; render(); });
    });
    document.querySelectorAll("[data-action]").forEach(el => {
      el.addEventListener("click", () => toast(el.dataset.action));
    });
    const depFilter = document.getElementById("dep-filter");
    if (depFilter) depFilter.addEventListener("change", () => { state.depStatusFilter = depFilter.value; render(); });
    const actFilter = document.getElementById("act-filter");
    if (actFilter) actFilter.addEventListener("change", () => { state.actFilter = actFilter.value; render(); });
    const toggleJson = document.getElementById("toggle-json-btn");
    if (toggleJson) toggleJson.addEventListener("click", () => document.getElementById("json-preview").classList.toggle("hidden"));
    const demoUpload = document.getElementById("demo-upload-btn");
    if (demoUpload) demoUpload.addEventListener("click", () => toast("SHA-256 precheck passed · ZIP validation complete"));
    const demoVal = document.getElementById("demo-validate-btn");
    if (demoVal) demoVal.addEventListener("click", () => toast("AWS DryRun checks passed (nothing created)"));
    const verifyBtn = document.getElementById("verify-conn-btn");
    if (verifyBtn) verifyBtn.addEventListener("click", () => {
      const c = state.connections.find(x => x.id === state.selectedConnId);
      if (c) { c.status = "verified"; c.verifiedAt = "just now"; }
      toast("AWS connection verified");
      render();
    });
    const readAll = document.getElementById("read-all-btn");
    if (readAll) readAll.addEventListener("click", () => {
      state.notifications.forEach(n => n.read = true);
      state.unreadCount = 0;
      toast("All notifications marked as read");
      render();
    });
    document.querySelectorAll("[data-notif]").forEach(el => {
      el.addEventListener("click", () => {
        const n = state.notifications.find(x => x.id === Number(el.dataset.notif));
        if (n && !n.read) { n.read = true; state.unreadCount = Math.max(0, state.unreadCount - 1); }
        go(n.target, { depId: n.depId, appId: n.appId });
      });
    });
    document.querySelectorAll("[data-toggle-role]").forEach(el => {
      el.addEventListener("click", () => {
        const u = state.users.find(x => x.id === Number(el.dataset.toggleRole));
        if (u) u.role = u.role === "admin" ? "developer" : "admin";
        render();
      });
    });
    document.querySelectorAll("[data-toggle-active]").forEach(el => {
      el.addEventListener("click", () => {
        const u = state.users.find(x => x.id === Number(el.dataset.toggleActive));
        if (u) u.active = !u.active;
        render();
      });
    });
    document.querySelectorAll("[data-toggle-tmpl]").forEach(el => {
      el.addEventListener("click", () => {
        const t = state.templates.find(x => x.id === Number(el.dataset.toggleTmpl));
        if (t) t.status = t.status === "enabled" ? "disabled" : "enabled";
        render();
      });
    });
    const newType = document.getElementById("new-app-type");
    if (newType) newType.addEventListener("change", () => {
      const v = newType.value;
      document.getElementById("new-port-wrap").classList.toggle("hidden", !["flask", "nodejs"].includes(v));
      document.getElementById("new-entry-wrap").classList.toggle("hidden", v !== "flask");
    });
    const switchAuth = document.getElementById("switch-auth");
    if (switchAuth) switchAuth.addEventListener("click", () => {
      state.authMode = state.authMode === "login" ? "register" : "login";
      render();
    });
  }

  render();
})();
