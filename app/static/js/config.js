/* EC2 configuration form -> JSON spec (architecture §6) -> backend validation + AWS dry run. */
(function () {
  "use strict";
  const dataNode = document.getElementById("config-data");
  const form = document.getElementById("config-form");
  if (!dataNode || !form) return;
  const D = JSON.parse(dataNode.textContent);
  const spec = D.defaults;
  const $ = (id) => document.getElementById(id);
  const status = $("cfg-status");
  const AUTO_IP = "auto-platform-ip/32";

  function setOptions(select, items, selected, label) {
    const current = selected ?? select.value;
    select.replaceChildren();
    for (const item of items) select.append(DE.el("option", { value: item.value }, label ? label(item) : item.value));
    if (current && !items.some((i) => i.value === current)) select.append(DE.el("option", { value: current }, current));
    if (current) select.value = current;
  }

  // ---- initial values from the saved spec (or defaults)
  const a = spec.aws, app = spec.application, opt = spec.options || {};
  if (a.connection_id) $("cfg-connection").value = String(a.connection_id);
  $("cfg-environment").value = spec.environment || "dev";
  setOptions($("cfg-region"), [{ value: a.region }], a.region);
  setOptions($("cfg-instance-type"), [{ value: a.instance_type }], a.instance_type);
  $("cfg-storage").value = a.storage.size_gb;
  $("cfg-volume").value = a.storage.volume_type;
  $("cfg-public-ip").checked = a.network.associate_public_ip !== false;
  if (a.network.subnet_id) setOptions($("cfg-subnet"), [{ value: "" }, { value: a.network.subnet_id }], a.network.subnet_id,
    (i) => i.value || "Default VPC (automatic subnet)");
  if ($("cfg-port")) $("cfg-port").value = app.app_port || "";
  if ($("cfg-entry")) $("cfg-entry").value = app.entry_point || "app:app";
  $("cfg-health").value = app.health_check_path || "/";
  const rules = a.security_group.ingress || [];
  $("cfg-https").checked = rules.some((r) => r.port === 443);
  const mySsh = rules.find((r) => r.port === 22 && r.cidr !== AUTO_IP);
  $("cfg-my-ssh").value = mySsh ? mySsh.cidr : "";
  $("cfg-on-failure").value = opt.on_failure || "keep_instance";
  $("cfg-keep").value = opt.keep_releases || 5;
  $("cfg-rollback").checked = opt.auto_rollback !== false;
  if ($("cfg-local-mysql")) $("cfg-local-mysql").checked = !!opt.install_local_mysql;

  function syncKeyPair() {
    const info = D.connections[$("cfg-connection").value];
    $("cfg-keypair").value = info ? info.key_pair : "";
  }

  // ---- AWS metadata (regions, instance types, subnets)
  async function loadMeta() {
    const connId = $("cfg-connection").value;
    if (!connId || !D.connections[connId]) return;
    status.textContent = "Loading options from AWS…";
    const url = D.meta_url.replace("__ID__", connId) + "?region=" + encodeURIComponent($("cfg-region").value);
    const res = await DE.api(url, { method: "GET" });
    if (!res.ok) { status.textContent = "Could not load AWS options: " + DE.errorMessage(res.data); return; }
    const m = res.data;
    setOptions($("cfg-region"), m.regions.map((r) => ({ value: r })), m.region);
    setOptions($("cfg-instance-type"), m.instance_types.map((t) => ({ value: t.name, ...t })), null,
      (t) => t.vcpu ? `${t.name} — ${t.vcpu} vCPU, ${t.memory_gib} GiB, ~$${t.approx_hourly_usd}/h` : t.value);
    setOptions($("cfg-subnet"), [{ value: "" }].concat(m.subnets.map((s) => ({ value: s.id, ...s }))), null,
      (s) => s.id ? `${s.id} — ${s.az} ${s.cidr}${s.public ? " (public)" : ""}` : "Default VPC (automatic subnet)");
    if (!m.key_pairs.includes($("cfg-keypair").value)) {
      status.textContent = `Key pair '${$("cfg-keypair").value}' does not exist in ${m.region}.`;
    } else {
      status.textContent = "";
    }
    preview();
  }

  // ---- build the JSON spec
  function buildSpec() {
    const ingress = [
      { port: 22, cidr: AUTO_IP, description: "SSH from DeployEase" },
      { port: 80, cidr: "0.0.0.0/0", description: "HTTP" },
    ];
    if ($("cfg-https").checked) ingress.push({ port: 443, cidr: "0.0.0.0/0", description: "HTTPS" });
    const extraSsh = $("cfg-my-ssh").value.trim();
    if (extraSsh) ingress.push({ port: 22, cidr: extraSsh, description: "SSH from developer" });
    const num = (id) => ($(id) && $(id).value !== "" ? parseInt($(id).value, 10) : null);
    return {
      spec_version: "1.0",
      application: {
        app_id: app.app_id, type: app.type, template: app.template, template_version: app.template_version,
        entry_point: $("cfg-entry") ? $("cfg-entry").value.trim() || null : null,
        app_port: num("cfg-port"),
        health_check_path: $("cfg-health").value.trim() || "/",
      },
      environment: $("cfg-environment").value,
      aws: {
        connection_id: parseInt($("cfg-connection").value, 10),
        region: $("cfg-region").value,
        instance_type: $("cfg-instance-type").value,
        os: $("cfg-os").value,
        ami_id: null,
        storage: { size_gb: num("cfg-storage"), volume_type: $("cfg-volume").value },
        key_pair_name: $("cfg-keypair").value,
        network: { vpc_id: "default", subnet_id: $("cfg-subnet").value || null, associate_public_ip: $("cfg-public-ip").checked },
        security_group: { mode: "create", ingress },
        extra_tags: {},
      },
      env_var_refs: [],
      options: {
        on_failure: $("cfg-on-failure").value,
        auto_rollback: $("cfg-rollback").checked,
        keep_releases: num("cfg-keep") || 5,
        install_local_mysql: $("cfg-local-mysql") ? $("cfg-local-mysql").checked : false,
      },
    };
  }

  function preview() { $("cfg-json").textContent = JSON.stringify(buildSpec(), null, 2); }

  // ---- save
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("cfg-save");
    btn.disabled = true;
    status.textContent = "Validating against your AWS account (dry run)…";
    const res = await DE.api(D.save_url, { body: buildSpec() });
    btn.disabled = false;
    status.textContent = "";
    const out = $("cfg-result");
    if (res.status === 400 && res.data.error && res.data.error.details && res.data.error.details.errors) {
      const ul = DE.el("ul", { class: "mb-0" });
      res.data.error.details.errors.forEach((er) => ul.append(DE.el("li", {}, `${er.field}: ${er.message}`)));
      out.replaceChildren(DE.alertBox("danger", "The configuration is not valid:"), ul);
      return;
    }
    if (!res.data.checks) { out.replaceChildren(DE.alertBox("danger", DE.errorMessage(res.data))); return; }
    const kind = { Passed: "success", Warning: "warning", Failed: "danger" }[res.data.validation_status];
    out.replaceChildren(DE.alertBox(kind, `Configuration v${res.data.version}: ${res.data.validation_status}.` +
      (res.data.validation_status === "Failed" ? " Fix the failed checks and save again." : " The Deploy button is now enabled.")),
      DE.checkList(res.data.checks));
    if (res.data.validation_status !== "Failed") setTimeout(() => window.location.reload(), 2000);
  });

  $("cfg-connection").addEventListener("change", () => {
    syncKeyPair();
    const info = D.connections[$("cfg-connection").value];
    if (info) setOptions($("cfg-region"), [{ value: info.region }], info.region);
    loadMeta();
  });
  $("cfg-region").addEventListener("change", loadMeta);
  form.addEventListener("input", preview);
  form.addEventListener("change", preview);

  syncKeyPair();
  preview();
  loadMeta();
})();
