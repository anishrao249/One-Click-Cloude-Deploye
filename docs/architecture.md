# DeployEase — Architecture

> Smart AWS Application Deployment and Management Platform
> Architecture version 1.0 · derived from *DeployEase SRS v1.0* · last updated 2026-12-20

This document describes **how DeployEase is built**: its components, data flow, data model, security model and the
contracts between the web app, the background worker, MySQL and AWS. The delivery schedule lives in
[project-plan.md](project-plan.md).

---

## 1. What changed from the SRS

| SRS v1.0 | This architecture | Why |
|---|---|---|
| Module 4 — GitHub Repository Integration (URL + branch, clone on EC2) | **Module 4 — Source Package Upload (ZIP)**. The user uploads a `.zip`; the platform validates, extracts, fingerprints and re-packs it, then pushes it to EC2 over SFTP | Project decision: no GitHub dependency, works for private code without tokens |
| `applications.repository_url`, `applications.branch_name` | Replaced by `source_packages` table; `applications.source_type = 'zip'` | Source is now a versioned package, not a repo |
| `deployments.repository_branch`, `deployments.commit_id` | Replaced by `deployments.package_id` + `package_hash` | A package hash is the "commit id" of a ZIP |
| Duplicate deployment requests "prevented where possible" (NFR 5.6) | **Duplicate project detection** in MySQL: blocks duplicate uploads *before upload* and *before deploy* (§10) | Project requirement |
| AWS access "configured by admin" | Per-user **AWS Connection** (IAM access key + secret, region, key-pair name, PEM path), encrypted at rest | One-click deploy into the user's own AWS account |

Everything else in the SRS (modules 1–3 and 5–19, NFRs, roles, technology stack) is kept. GitHub becomes a future
`source_type` (the data model is already pluggable).

---

## 2. System context

```mermaid
flowchart LR
    Dev["Developer / Admin<br/>(browser)"]
    subgraph Platform["DeployEase platform (Python / Flask)"]
        Web["Web app<br/>Flask + Jinja + Bootstrap 5"]
        Worker["Background worker<br/>job runner + scheduler"]
        Store[("Artifact storage<br/>storage/packages")]
        DB[("MySQL 8")]
    end
    subgraph AWS["User's AWS account"]
        STS["STS"]
        SSM["SSM public parameters<br/>(latest AMI IDs)"]
        EC2API["EC2 API<br/>instances, SGs, tags"]
        VM["EC2 instance<br/>Ubuntu 24.04 + app"]
    end

    Dev -- "HTTPS: pages, ZIP upload,<br/>JSON config, Deploy click" --> Web
    Web -- "SQL" --> DB
    Web -- "write ZIP" --> Store
    Web -- "enqueue job" --> DB
    Worker -- "claim jobs, write logs/status" --> DB
    Worker -- "read artifact" --> Store
    Worker -- "Boto3 (HTTPS, SigV4)" --> STS
    Worker -- "Boto3" --> SSM
    Worker -- "Boto3" --> EC2API
    EC2API -- "launch + user data" --> VM
    Worker -- "SSH/SFTP with .pem (port 22)" --> VM
    Worker -- "HTTP health checks (80/443)" --> VM
    Dev -- "opens app URL" --> VM
```

**Two processes, one database.** The web app never talks to EC2 over SSH and never blocks on AWS waiters. It validates
input, writes rows, enqueues a job and returns within the SRS budget (< 10 s acknowledgement). The worker does all
long-running work and reports progress through MySQL, which the browser polls.

---

## 3. Components

### 3.1 Web app (Flask)

Application factory with one blueprint per SRS module:

| Blueprint | SRS module | Responsibility |
|---|---|---|
| `auth` | 1 | Register, login/logout, password reset, sessions, RBAC decorators |
| `dashboard` | 2 | KPIs, charts (Chart.js), date-range filters |
| `aws_connections` | 7 (setup) | Add/verify IAM credentials, key pair, PEM path, region |
| `applications` | 3 | CRUD for applications, status, URL |
| `packages` | **4 (new)** | ZIP pre-check, upload, validation report, duplicate check |
| `deploy_templates` | 5 | List/view/enable/disable/version templates (admin edit) |
| `configs` | 6, 7 | EC2 configuration form → JSON spec → validation + AWS dry run |
| `deployments` | 8, 10, 11, 12 | Start deploy, live status, logs, history, compare, rollback |
| `envvars` | 9 | Environment variables (encrypted, masked) |
| `environments` | 14, 19 | Instance info, start/stop/reboot, app restart, destroy |
| `monitoring` | 13 | Health status and history |
| `costs` | 15 | Estimated cost views, budget warnings |
| `schedules` | 16 | Scheduled start/stop |
| `resources` | 17 | Managed AWS resources, tags, orphans |
| `activity` | 18 | Activity log search/filter |
| `notifications` | 12 | In-app notifications, mark read |
| `admin` | 3.1 roles | Users, roles, pricing table, platform settings |

Pages are server-rendered (Jinja2 + Bootstrap 5). Interactive parts (upload progress, wizard steps, live deployment
tracker, log tail) use small vanilla-JS modules calling JSON endpoints under `/api/*`.

### 3.2 Service layer (pure Python, no Flask imports)

Shared by the web app and the worker, so business rules live in one place and are unit-testable.

| Package | Contents |
|---|---|
| `services/aws/` | `session.py` (build Boto3 session from a decrypted connection), `preflight.py` (STS identity + `DryRun` permission checks), `ec2.py` (launch, describe, start/stop/terminate, waiters), `security_groups.py`, `ami.py` (resolve AMI via SSM), `ip.py` (platform egress IP detection) |
| `services/packaging/` | `zip_guard.py` (safety checks), `extractor.py`, `normalizer.py` (strip top folder, ignore list), `detector.py` (app-type detection), `fingerprint.py` (archive + content hashes), `artifact.py` (re-pack to `release.tar.gz`) |
| `services/dedupe/` | Duplicate-detection rules and queries (§10) |
| `services/remote/` | `ssh.py` (Paramiko client: connect with retries, run with streamed output, SFTP put + checksum verify) |
| `services/deploy/` | `pipeline.py` (stage orchestration), `stages/*.py`, `rollback.py`, `destroy.py`, `templates.py` (load + render deployment templates) |
| `services/security/` | `crypto.py` (Fernet encrypt/decrypt), `redact.py` (log redaction filter) |
| `services/health.py`, `services/costs.py`, `services/notify.py`, `services/activity.py` | Supporting modules |

### 3.3 Background worker

A separate process (`python worker.py`) with three loops:

1. **Job runner**: claims rows from the `jobs` table with an atomic conditional update
   (`UPDATE jobs SET status='running' … WHERE id=? AND status='queued'`; only a row count of 1 wins, which is
   portable to SQLite) and runs them in a `ThreadPoolExecutor` (configurable concurrency, default 3 deployments). Job types: `deploy`, `redeploy`,
   `rollback`, `instance_action`, `app_action`, `destroy`, `env_apply`.
2. **Scheduler** (APScheduler): health checks (every 30–60 s, configurable), scheduled start/stop tasks (every minute),
   cost snapshot (hourly), stale-job recovery (every 5 min).
3. **Heartbeat**: writes `worker_heartbeat` so the UI can warn "worker not running" and so jobs locked by a dead worker
   can be safely failed and retried.

**Why a MySQL-backed queue instead of Celery/Redis?** It keeps the stack to what the SRS lists (Flask + MySQL). It
works on Windows dev machines (Celery and RQ are awkward there), jobs survive restarts, and job state can be queried
with the same SQL as everything else. The `jobs` interface (`enqueue(type, payload)`) is small, so moving to
Celery later only changes the runner.

### 3.4 Artifact storage

Local filesystem under `storage/` (git-ignored). Abstracted behind `ArtifactStore` (`put`, `open`, `delete`) so S3 can
replace it later.

```
storage/
  incoming/<upload-uuid>.zip          # raw upload, deleted after processing
  staging/<upload-uuid>/              # extracted tree used for validation, deleted after re-pack
  packages/<package-id>/release.tar.gz  # sanitized artifact that is actually deployed (kept for rollback)
```

### 3.5 Target EC2 instance

Ubuntu Server 24.04 LTS (x86_64) is the single supported OS in v1, because every template script is `apt`-based.
Amazon Linux 2023 can be added later as a second template variant.

---

## 4. End-to-end flow (upload → configure → one-click deploy)

```mermaid
sequenceDiagram
    autonumber
    actor U as Developer
    participant B as Browser
    participant W as Flask web app
    participant DB as MySQL
    participant K as Worker
    participant A as AWS (STS/SSM/EC2)
    participant E as EC2 instance

    Note over U,A: Step 0 — once per user: connect AWS
    U->>B: Enter access key, secret, region, key-pair name, PEM path
    B->>W: POST /aws/connections
    W->>A: sts.get_caller_identity, ec2 describe_key_pairs, DryRun checks
    W->>DB: store connection (secret encrypted)

    Note over U,DB: Step 1 — upload ZIP
    B->>B: SHA-256 of the file (Web Crypto, before sending)
    B->>W: POST /api/packages/precheck {sha256, size, name}
    W->>DB: duplicate lookup
    W-->>B: 200 OK, or 409 Duplicate (upload blocked)
    B->>W: POST /api/applications/{id}/packages (multipart)
    W->>W: zip guard → extract → normalize → detect type → fingerprint
    W->>DB: duplicate check on content_hash (unique index)
    W->>W: re-pack sanitized release.tar.gz
    W-->>B: validation report (Passed / Warning / Failed)

    Note over U,A: Step 2 — configure EC2
    U->>B: Fill configuration form
    B->>W: POST /api/applications/{id}/config (JSON spec)
    W->>W: schema validation (pydantic)
    W->>A: DryRun run_instances, offerings, key pair, subnet checks
    W->>DB: save deployment_config (versioned)
    W-->>B: config valid → Deploy button enabled

    Note over U,E: Step 3 — one click
    U->>B: Click Deploy
    B->>W: POST /api/applications/{id}/deployments
    W->>DB: re-check duplicate + no active deployment, insert deployment (Pending) + job
    W-->>B: 202 Accepted {deployment_id}
    K->>DB: claim job
    K->>A: create/ensure SG, resolve AMI, run_instances (+ user data, tags)
    A->>E: boot + bootstrap script
    K->>E: SSH: wait for cloud-init, SFTP release.tar.gz, run deploy.sh
    K->>E: HTTP GET health check
    K->>DB: status Running, app URL, logs, notification
    loop every 3–5 s while active
        B->>W: GET /api/deployments/{id} and /logs?after=n
    end
    B-->>U: Live stage tracker → "Running at http://<public-ip>/"
```

---

## 5. ZIP ingestion pipeline (Module 4, replaces GitHub integration)

Runs synchronously in the web request for typical sizes (the SRS's 10 s acknowledgement covers it). Packages above a
configurable threshold are processed as a `package_process` job.

| # | Step | Rules |
|---|---|---|
| 1 | **Pre-check** (before bytes are sent) | Browser computes SHA-256 with Web Crypto (`crypto.subtle`, available on localhost/HTTPS; without it the pre-check is skipped and checkpoint 2 still applies). `POST /api/packages/precheck` returns `409` if a matching package exists (§10). Client hashes are a UX optimisation only; the server always recomputes |
| 2 | **Receive** | `MAX_CONTENT_LENGTH` (default 200 MB). Must be a real ZIP (magic bytes `PK\x03\x04`), not just a `.zip` extension. Stream to `storage/incoming/` while computing `archive_sha256` |
| 3 | **Zip guard** | Reject: absolute paths, `..` segments (zip-slip), drive letters, symlinks (Unix mode in `external_attr`), encrypted entries, > 20 000 entries, total uncompressed > 1 GB, per-entry compression ratio > 100:1 (zip bomb). Never use `ZipFile.extractall` on unchecked input; extract entry by entry to a resolved path that is verified to stay inside the staging dir |
| 4 | **Normalize** | If every entry shares one top-level folder (typical "zip the folder" output), strip it. Drop OS junk: `__MACOSX/`, `.DS_Store`, `Thumbs.db`, `desktop.ini`. Drop rebuildable or secret-bearing dirs: `.git/`, `node_modules/`, `vendor/`, `venv/`, `.venv/`, `__pycache__/` (dependencies are installed on the server). Normalize paths to `/` |
| 5 | **Detect app type** | First match wins: `artisan` + `composer.json` → **Laravel**; `wp-includes/` + `wp-login.php` → **WordPress**; `package.json` → **Node.js**; `requirements.txt` + (`app.py` \| `wsgi.py` \| configured entry) → **Flask**; `index.php` → **PHP**. If it disagrees with the type the user selected, show a **Warning** |
| 6 | **Validate (Module 6)** | Required files per template (SRS: `index.php`, `artisan`, `app.py`/entry point, `package.json`, WordPress core files). Dependency files present (`requirements.txt`, `package.json`, `composer.json`). Port declared for Flask/Node. A `.env` file inside the ZIP gives a **Warning** ("values will be overridden by Environment Configuration Manager; avoid shipping secrets"). Result: **Passed / Warning / Failed** plus a per-check report stored as JSON |
| 7 | **Fingerprint** | `archive_sha256`: hash of the uploaded bytes. `content_hash`: SHA-256 over the sorted list of `"<relative-path>\0<sha256(file bytes)>\n"` for the normalized tree. This is stable across re-zipping, different zip tools, timestamps and an extra top-level folder |
| 8 | **Duplicate check** | §10. On conflict: delete staged files, mark the package `rejected`, return `409` |
| 9 | **Re-pack** | Build `storage/packages/<id>/release.tar.gz` from the normalized tree (+ its SHA-256). **What was validated is exactly what is deployed**; the raw ZIP is discarded |

---

## 6. Deployment configuration — the JSON spec

The configuration form (wizard step 3) produces one JSON document. The browser `POST`s it to the backend. The backend
validates it, checks it against the AWS account with dry-run calls, and stores it as a versioned `deployment_configs`
row. **AWS does not receive this JSON directly**: the worker translates it into Boto3 API calls (§6.2). Keeping one
spec means the same config can be reviewed, diffed (Module 10 comparison) and replayed for redeploys.

### 6.1 Example spec

```json
{
  "spec_version": "1.0",
  "application": {
    "app_id": 12,
    "package_id": 42,
    "type": "flask",
    "template": "flask-gunicorn-nginx",
    "template_version": "1.0.0",
    "entry_point": "app:app",
    "app_port": 8000,
    "health_check_path": "/"
  },
  "environment": "dev",
  "aws": {
    "connection_id": 3,
    "region": "ap-south-1",
    "instance_type": "t3.micro",
    "os": "ubuntu-24.04",
    "ami_id": null,
    "storage": { "size_gb": 16, "volume_type": "gp3" },
    "key_pair_name": "deployease-key",
    "network": { "vpc_id": "default", "subnet_id": null, "associate_public_ip": true },
    "security_group": {
      "mode": "create",
      "existing_id": null,
      "ingress": [
        { "port": 22,  "cidr": "auto-platform-ip/32", "description": "SSH from DeployEase server" },
        { "port": 80,  "cidr": "0.0.0.0/0",           "description": "HTTP" },
        { "port": 443, "cidr": "0.0.0.0/0",           "description": "HTTPS" }
      ]
    },
    "extra_tags": { "CostCenter": "training" }
  },
  "env_var_refs": ["APP_ENV", "DATABASE_HOST", "SECRET_KEY"],
  "options": {
    "on_failure": "keep_instance",
    "auto_rollback": true,
    "keep_releases": 5,
    "install_local_mysql": false
  }
}
```

Rules enforced by the pydantic schema:

* `region` must be enabled for the account (`describe_regions`); `instance_type` must be offered in it
  (`describe_instance_type_offerings`).
* `storage.size_gb` from 8 to 100 (admin-configurable cap). `app_port` from 1024 to 65535, excluding 22/80/443.
* `key_pair_name` must exist in the region and match the PEM file on the connection (§11.2).
* `env_var_refs` are **names only**. Values stay encrypted in `environment_configurations` and are never part of the
  spec, so the spec is safe to store, log and diff.
* `auto-platform-ip/32` is resolved at deploy time to the platform server's current public egress IP (§11.4).
* `environment = "prod"` requires admin approval for destructive or scheduled-stop actions (SRS Module 16 note).

### 6.2 Spec → AWS API mapping

| Spec field(s) | Boto3 call(s) | Notes |
|---|---|---|
| `aws.connection_id` | `boto3.Session(aws_access_key_id, aws_secret_access_key, region_name)` | Credentials are decrypted in memory only, inside the worker |
| (preflight) | `sts.get_caller_identity()` | Confirms the keys work; records account ID + IAM ARN |
| `os`, `ami_id` | `ssm.get_parameter(Name="/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id")`, then `ec2.describe_images` | Always the current patched AMI; root device name is read from the image, not hard-coded |
| `security_group` | `ec2.create_security_group(TagSpecifications=…)`, `ec2.authorize_security_group_ingress` | Name `deployease-<app-slug>-<env>`; reused if it already exists and is tagged by us |
| `instance_type`, `storage`, `key_pair_name`, `network` | `ec2.run_instances(ImageId, InstanceType, KeyName, MinCount=1, MaxCount=1, BlockDeviceMappings=[{DeviceName: <root>, Ebs: {VolumeSize, VolumeType, DeleteOnTermination: True, Encrypted: True}}], NetworkInterfaces=[{DeviceIndex: 0, SubnetId, Groups, AssociatePublicIpAddress}], UserData=<bootstrap.sh>, MetadataOptions={HttpTokens: "required"}, TagSpecifications=[instance, volume])` | IMDSv2 enforced; volumes encrypted |
| tags | `TagSpecifications` on create (no separate untagged window) | `Project=DeployEase, Application, Environment, Owner, DeploymentId, ManagedBy=DeployEase` |
| (wait) | `ec2.get_waiter("instance_running")`, `describe_instances` | Public IP / DNS captured |
| config validation (no resources created) | `ec2.run_instances(..., DryRun=True)` | `DryRunOperation` = allowed; `UnauthorizedOperation` = permission missing, shown to the user |

---

## 7. Deployment pipeline (Module 8)

### 7.1 State machine

States match SRS Module 8 exactly.

```mermaid
stateDiagram-v2
    [*] --> Pending: Deploy clicked
    Pending --> Validating: worker claims job
    Validating --> Provisioning: no environment yet / infra changed
    Validating --> Installing: environment exists
    Provisioning --> Installing: instance running, IP known
    Installing --> Deploying: bootstrap complete
    Deploying --> HealthChecking: services restarted
    HealthChecking --> Running: HTTP 2xx/3xx
    Validating --> Failed
    Provisioning --> Failed
    Installing --> Failed
    Deploying --> Failed
    HealthChecking --> Failed
    Failed --> RollingBack: auto_rollback and a previous good release exists
    RollingBack --> RolledBack: previous release healthy
    RollingBack --> Failed: rollback unhealthy
    Running --> [*]
    RolledBack --> [*]
```

### 7.2 Stages

| Stage | What happens | Typical time |
|---|---|---|
| **Validating** | Re-check package status and duplicates, re-verify credentials (STS), check that no other deployment of this app is active, resolve `auto-platform-ip` and update the SG SSH rule if the IP changed | < 10 s |
| **Provisioning** | Ensure SG, resolve AMI, `run_instances` with tags + user data, wait `instance_running`, read public IP, write `environments` + `resource_tracking` rows | 30–90 s |
| **Installing** | Wait for SSH (port 22, retries with backoff), run `cloud-init status --wait`, verify bootstrap marker `/opt/deployease/.bootstrap-<template>-<version>`. If the marker is missing or older (template upgraded), re-run `bootstrap.sh` over SSH (scripts are idempotent) | 2–6 min first time, seconds afterwards |
| **Deploying** | SFTP `release.tar.gz` to `/opt/deployease/incoming/`, verify `sha256sum`, extract to `releases/<deployment-id>/`, render `shared/.env` (mode 600) from decrypted env vars, run template `deploy.sh` (deps, build, migrations where the template defines them), atomically switch the `current` symlink, restart the service | 1–5 min |
| **Health Checking** | `GET http://<public-ip><health_check_path>` every 5 s for up to 120 s; healthy = 2xx/3xx under 5 s. Also checks `systemctl is-active` / `pm2 status` over SSH | < 2 min |
| **Running** | Set `environments.current_deployment_id`, app URL, duration; prune releases beyond `keep_releases`; notification + activity log | — |

**User data versus SSH.** User data (≤ 16 KB) carries only the template's `bootstrap.sh` (system packages, swap,
directories), so the machine prepares itself while the worker waits. All per-release steps go over SSH, which gives
line-by-line logs, exit codes and control. That is the visibility Module 12 asks for.

**Redeploy** (new package or new config on an existing environment) skips Provisioning unless `instance_type`, `os`,
`storage` or `network` changed. Those need a new instance (blue/green replace is a future enhancement; v1 asks the
user to confirm "replace instance").

**Concurrency guard.** There is at most one active deployment per application, enforced by the
`applications.active_deployment_id` column, which is set in the same transaction that inserts the deployment and
cleared on any terminal state. A second click returns `409 Deployment already in progress` (NFR 5.6).

### 7.3 Logging

Every stage writes `deployment_logs` rows (`INFO / WARNING / ERROR / SUCCESS`, plus a `stage` column). Remote
stdout/stderr is streamed line by line through the redaction filter (§11.5). The browser tails logs with
`GET /api/deployments/{id}/logs?after=<last_id>`. Logs can be downloaded as `.txt` (Module 12).

---

## 8. Layout on the EC2 instance

```
/opt/deployease/
  .bootstrap-<template>-<version>      # marker written by bootstrap.sh
  incoming/                            # uploaded artifacts (cleaned after extract)
  apps/<app-slug>/
    releases/
      41/                              # previous release (kept for rollback)
      42/                              # new release: code + its own deps (.venv / node_modules / vendor)
    shared/
      .env                             # rendered env vars, chmod 600, owner = app user
      storage/  uploads/               # persistent dirs symlinked into each release (Laravel storage, WP uploads)
    current -> releases/42             # atomic symlink switch = deploy / rollback
  logs/<app-slug>/
```

Because each release carries its own dependencies, **rollback (Module 11) is a symlink switch plus a service restart**,
with no reinstall. That is fast and reliable. If the instance was replaced, rollback re-pushes the stored
`release.tar.gz` of the target deployment.

| Template | Web server | Process manager | Document root / upstream |
|---|---|---|---|
| PHP | Apache 2 + `libapache2-mod-php` | Apache | `current/` |
| Laravel | Apache 2 + PHP 8.3 with required extensions, Composer | Apache (+ `queue` worker optional later) | `current/public/`; `php artisan key:generate` if `APP_KEY` missing; `storage/` from `shared/` |
| Flask | Nginx | systemd unit `deployease-<app>.service` running Gunicorn on `127.0.0.1:<app_port>` | Nginx `proxy_pass` → Gunicorn |
| Node.js | Nginx | PM2 (`pm2 startup systemd`, `pm2 save`) | Nginx `proxy_pass` → `127.0.0.1:<app_port>` |
| WordPress | Apache 2 + PHP | Apache | `current/`; `wp-config.php` rendered from env vars; `wp-content/uploads` from `shared/` |

`bootstrap.sh` for every template adds a **2 GB swap file**. t2/t3.micro instances have 1 GB RAM, and `composer
install` / `npm install` regularly run out of memory without swap.

**Database for Laravel/WordPress.** v1 uses the connection the user supplies as env vars (`DB_HOST`, …). As an
option, `options.install_local_mysql = true` installs MySQL server on the same instance and generates credentials
into the encrypted env store. RDS stays a future enhancement, as in the SRS.

---

## 9. Deployment templates (Module 5)

Templates are versioned folders in the repo. The `deployment_templates` table holds their metadata, and
`script_path` points at the folder.

```
deploy_templates/
  _common/
    lib.sh                 # log(), fail(), switch_release(), prune_releases(), wait_for_port()
  flask/
    template.yaml          # name, version, app_type, required_files, default_port, ports, env defaults
    bootstrap.sh           # runs once via user data: apt packages, python3-venv, nginx, swap, dirs
    deploy.sh              # per release: venv, pip install -r requirements.txt, gunicorn, systemd, nginx reload
    nginx.conf.j2
    service.j2
  nodejs/  php/  laravel/  wordpress/   # same shape
```

* Scripts are **idempotent** (safe to re-run) and use `set -euo pipefail`.
* Every script prints `::stage::<name>` markers that the worker parses to show sub-steps in the UI.
* Admins can enable/disable a template and create **custom template configurations**: overrides of
  `template.yaml` values (PHP extensions, Node version, extra apt packages). Custom shell is not allowed in v1, for
  safety.
* Templates are rendered with Jinja2 `StrictUndefined`. Values substituted into shell use `shlex.quote`.

---

## 10. Duplicate project detection (MySQL)

**Goal:** if a user tries to upload a project that was already uploaded, block it **before the upload is sent**,
and again **before deployment**.

### 10.1 Fingerprints

| Fingerprint | Computed from | Catches | Where |
|---|---|---|---|
| `archive_sha256` | Raw ZIP bytes | The exact same file uploaded again | Browser (pre-upload) and server |
| `content_hash` | Normalized tree: sorted `(path, sha256(content))` pairs, junk/dep folders excluded, top folder stripped | The same project re-zipped, with different timestamps, another zip tool, a different top-level folder name, or with/without `node_modules` | Server, after extraction |

### 10.2 Three checkpoints

```mermaid
flowchart TD
    A["User selects ZIP"] --> B["Browser computes archive_sha256"]
    B --> C{"POST /api/packages/precheck<br/>archive_sha256 seen?"}
    C -- yes --> X1["409 Blocked: shown before upload"]
    C -- no --> D["Upload + extract + normalize"]
    D --> E{"content_hash seen?<br/>(unique index)"}
    E -- yes --> X2["409 Blocked: staged files deleted"]
    E -- no --> F["Package accepted"]
    F --> G["User clicks Deploy"]
    G --> H{"Re-check in deploy transaction"}
    H -- duplicate --> X3["409 Blocked before any AWS call"]
    H -- ok --> I["Deployment job enqueued"]
```

### 10.3 Enforcement in MySQL

The database itself enforces uniqueness, so two simultaneous uploads cannot both slip through:

```sql
-- source_packages (created by the Alembic migration)
dedupe_key   VARCHAR(80) NULL,          -- content_hash (global scope) or "<owner_id>:<content_hash>" (per_user)
UNIQUE KEY uq_source_packages_dedupe_key (dedupe_key),
KEY ix_source_packages_archive_sha256 (archive_sha256),
KEY ix_source_packages_content_hash (content_hash)
```

* The application sets `dedupe_key` when a package is accepted and leaves it `NULL` for rejected, failed and
  archived packages. Those therefore do **not** hold the slot, because MySQL unique indexes allow many
  `NULL`s. *(Implementation note: an app-maintained column was chosen over a MySQL `GENERATED` column so the same
  schema also runs on SQLite for tests and quick starts.)*
* Insert inside a transaction and catch `IntegrityError` → duplicate. No check-then-insert race.
* **Scope** is a platform setting: `global` (default, a project can exist once on the platform) or `per_user`. For
  `per_user` the generated key becomes `CONCAT(owner_id, ':', content_hash)`.

### 10.4 What the user sees

* **Same owner:** "This project was already uploaded as **inventory-api** on 2026-12-01 (package #42)." Buttons:
  *Open application*, *Redeploy existing package*.
* **Different owner:** "This project already exists on the platform. Contact an administrator." No details are
  shown, so nothing leaks between users.
* Redeploying the same code never needs a re-upload: *Redeploy* reuses the stored package.
* Deleting an application archives its packages (`status='archived'`), which releases the dedupe slot.

Application **names** are also unique per owner (`UNIQUE(created_by, app_name)`).

---

## 11. Security architecture (NFR 5.2)

### 11.1 AWS credentials

* Entered on the **AWS Connection** page, never committed and never put in templates or logs.
* Stored encrypted with **Fernet** (AES-128-CBC + HMAC-SHA256) using `DEPLOYEASE_FERNET_KEY` from the environment
  (`.env`, git-ignored). The key ID is stored with the ciphertext so the key can be rotated.
* The UI shows only `AKIA…XYZ1` (last 4 characters). The secret is write-only and cannot be viewed again.
* Decrypted only inside the worker / preflight call, for the duration of the call.
* Future: when the platform itself runs on EC2, use an **IAM role** (instance profile) + `sts:AssumeRole` into user
  accounts instead of long-lived keys (the SRS allows "an appropriate IAM role").

### 11.2 PEM key

* The connection stores the **key-pair name** (as in AWS) and the **absolute path** of the `.pem` file on the
  platform host. The file is never uploaded to the browser, copied into MySQL or logged.
* On save, the platform checks that the file exists and is readable, that Paramiko can parse it (RSA or Ed25519, no
  passphrase in v1), and that its **fingerprint matches** `describe_key_pairs` for that name. AWS-created RSA keys use the
  SHA-1 of the private key (PKCS#8 DER), imported RSA keys the MD5 of the public key, and ED25519 keys a SHA-256
  fingerprint. A mismatch is a validation error.
* SSH uses host-key **trust-on-first-use**: the host key seen at first connect is stored per instance and verified on
  every later connection.

### 11.3 Least-privilege IAM policy (starting point)

Attach this to the dedicated IAM user (not root, not an admin user). Phase 2 verifies it with `DryRun` calls and
tightens it. Every mutating action is limited to resources tagged `Project=DeployEase`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadOnlyDiscovery",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ec2:DescribeRegions", "ec2:DescribeAvailabilityZones",
        "ec2:DescribeInstances", "ec2:DescribeInstanceStatus",
        "ec2:DescribeInstanceTypes", "ec2:DescribeInstanceTypeOfferings",
        "ec2:DescribeImages", "ec2:DescribeKeyPairs",
        "ec2:DescribeSecurityGroups", "ec2:DescribeVpcs", "ec2:DescribeSubnets",
        "ec2:DescribeVolumes", "ec2:DescribeTags"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ResolvePublicAmiParameters",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:*::parameter/aws/service/*"
    },
    {
      "Sid": "RunInstancesOnlyWhenTagged",
      "Effect": "Allow",
      "Action": "ec2:RunInstances",
      "Resource": ["arn:aws:ec2:*:*:instance/*", "arn:aws:ec2:*:*:volume/*"],
      "Condition": { "StringEquals": { "aws:RequestTag/Project": "DeployEase" } }
    },
    {
      "Sid": "RunInstancesSupportingResources",
      "Effect": "Allow",
      "Action": "ec2:RunInstances",
      "Resource": [
        "arn:aws:ec2:*::image/*",
        "arn:aws:ec2:*:*:subnet/*",
        "arn:aws:ec2:*:*:network-interface/*",
        "arn:aws:ec2:*:*:security-group/*",
        "arn:aws:ec2:*:*:key-pair/*"
      ]
    },
    {
      "Sid": "CreateTaggedSecurityGroups",
      "Effect": "Allow",
      "Action": "ec2:CreateSecurityGroup",
      "Resource": "arn:aws:ec2:*:*:security-group/*",
      "Condition": { "StringEquals": { "aws:RequestTag/Project": "DeployEase" } }
    },
    {
      "Sid": "CreateSecurityGroupInVpc",
      "Effect": "Allow",
      "Action": "ec2:CreateSecurityGroup",
      "Resource": "arn:aws:ec2:*:*:vpc/*"
    },
    {
      "Sid": "TagOnCreate",
      "Effect": "Allow",
      "Action": "ec2:CreateTags",
      "Resource": ["arn:aws:ec2:*:*:instance/*", "arn:aws:ec2:*:*:volume/*", "arn:aws:ec2:*:*:security-group/*"],
      "Condition": { "StringEquals": { "ec2:CreateAction": ["RunInstances", "CreateSecurityGroup"] } }
    },
    {
      "Sid": "ManageOnlyDeployEaseResources",
      "Effect": "Allow",
      "Action": [
        "ec2:StartInstances", "ec2:StopInstances", "ec2:RebootInstances", "ec2:TerminateInstances",
        "ec2:AuthorizeSecurityGroupIngress", "ec2:RevokeSecurityGroupIngress", "ec2:DeleteSecurityGroup",
        "ec2:CreateTags"
      ],
      "Resource": ["arn:aws:ec2:*:*:instance/*", "arn:aws:ec2:*:*:security-group/*"],
      "Condition": { "StringEquals": { "aws:ResourceTag/Project": "DeployEase" } }
    }
  ]
}
```

The **AWS Connection → Verify** button runs `DryRun=True` versions of the key calls and shows a green/red checklist
per permission (SRS Module 6, "basic IAM permission checks").

### 11.4 Network

* SSH (22) is opened **only to the platform server's public egress IP /32**, because the platform is the one that
  SSHes in. The developer's own IP can be added optionally. The IPs are detected at deploy time by asking several
  services (`checkip.amazonaws.com`, `api.ipify.org`, `icanhazip.com`, `ifconfig.me`) twice, because many ISPs
  spread connections over **several** public IPs, and one lookup can return a different IP from the one SSH uses.
  Every detected IP is allowed as a /32. Stale DeployEase rules are revoked before connecting. While SSH is
  unreachable, the worker re-detects and adds any newly seen IP. For ISPs that rotate through a whole range,
  `DEPLOYEASE_SSH_ALLOWED_CIDRS` in `.env` adds fixed ranges (IPv4, /16 or narrower).
* 80/443 are open to the world because the app is public. HTTPS/Let's Encrypt is a future enhancement (SRS §9).
* IMDSv2 is required on every instance, and EBS volumes are encrypted.

### 11.5 Application security

| Concern | Control |
|---|---|
| Passwords | `werkzeug.security` scrypt hashes; minimum length and complexity rules; password reset via signed, expiring token (`itsdangerous`) |
| Sessions | Flask-Login; `SESSION_COOKIE_HTTPONLY`, `SAMESITE=Lax`, `SECURE` in prod; session rotation on login; idle timeout |
| RBAC | `@role_required("admin")` decorators plus an **ownership check on every object lookup** (`get_owned_or_404`) to prevent IDOR |
| CSRF | Flask-WTF `CSRFProtect` on all forms and JSON `POST`/`DELETE` (header `X-CSRFToken`) |
| XSS | Jinja2 autoescape; logs rendered as text, never HTML; strict Content-Security-Policy header |
| SQL injection | SQLAlchemy ORM / bound parameters only |
| Brute force | Flask-Limiter on login, register, reset, precheck and upload |
| Uploads | §5 zip guard; files are never executed or served by the platform |
| Secrets in logs | Logging filter redacts known secret values (env vars marked sensitive, AWS secret, DB passwords) and patterns (`AKIA[0-9A-Z]{16}`, `-----BEGIN … PRIVATE KEY-----`, `password=…`) |
| Destructive actions | Destroy requires typing the application name. `prod` environments additionally require an admin. Every action goes to `activity_logs` |

---

## 12. Data model

SRS §6 tables are kept. **New** tables and **changed** columns are marked.

```mermaid
erDiagram
    users ||--o{ aws_connections : owns
    users ||--o{ applications : creates
    applications ||--o{ source_packages : has
    applications ||--o{ deployment_configs : has
    applications ||--o{ environments : has
    applications ||--o{ deployments : has
    deployment_templates ||--o{ applications : used_by
    environments ||--o{ deployments : hosts
    source_packages ||--o{ deployments : deployed_as
    deployment_configs ||--o{ deployments : uses
    deployments ||--o{ deployment_logs : writes
    applications ||--o{ environment_configurations : has
    applications ||--o{ health_checks : monitored_by
    applications ||--o{ scheduled_tasks : has
    applications ||--o{ resource_tracking : owns
    applications ||--o{ rollback_records : has
    users ||--o{ notifications : receives
    users ||--o{ activity_logs : performs

    aws_connections {
        int id PK
        int user_id FK
        varchar name
        varchar access_key_id_enc
        text secret_access_key_enc
        varchar access_key_last4
        varchar default_region
        varchar account_id
        varchar iam_arn
        varchar key_pair_name
        varchar pem_path
        varchar status
        datetime last_verified_at
    }
    source_packages {
        int id PK
        int application_id FK
        int uploaded_by FK
        varchar original_filename
        bigint size_bytes
        char archive_sha256
        char content_hash
        char dedupe_key "generated, unique"
        int file_count
        varchar detected_type
        varchar validation_status
        json validation_report
        varchar artifact_path
        char artifact_sha256
        varchar status
        datetime created_at
    }
    deployment_configs {
        int id PK
        int application_id FK
        int version
        json spec
        varchar validation_status
        json validation_report
        int created_by FK
        datetime created_at
    }
    environments {
        int id PK
        int application_id FK
        int aws_connection_id FK
        varchar name
        varchar region
        varchar instance_id
        varchar instance_type
        varchar public_ip
        varchar security_group_id
        varchar ssh_host_key
        int current_deployment_id FK
        varchar status
        datetime created_at
        datetime destroyed_at
    }
    deployments {
        int id PK
        int application_id FK
        int environment_id FK
        int package_id FK
        int config_id FK
        char package_hash
        varchar trigger
        varchar deployment_status
        varchar current_stage
        varchar release_path
        text error_message
        int deployed_by FK
        datetime deployed_at
        datetime completed_at
        int deployment_duration
    }
```

### 12.1 Table changes versus SRS §6

| Table | Change |
|---|---|
| `users` | + `is_active`, `last_login_at`, `failed_login_count` |
| `applications` | − `repository_url`, − `branch_name`; + `slug`, `source_type` (`zip`), `status` (Registered / Not Deployed / Deploying / Running / Failed / Stopped), `active_deployment_id`, `entry_point`, `health_check_path`; `UNIQUE(created_by, app_name)` |
| `deployments` | − `repository_branch`, − `commit_id`; + `environment_id`, `package_id`, `config_id`, `package_hash`, `trigger` (deploy / redeploy / rollback), `current_stage`, `release_path`, `error_message`. Keeps `instance_id`, `public_ip`, `region`, `instance_type` as a **snapshot** for history and compare |
| `deployment_logs` | + `stage`; index `(deployment_id, id)` for tailing |
| `health_monitoring` | Unchanged (named `health_checks` in code); index `(application_id, checked_at)` |
| `scheduled_tasks` | + `recurrence` (e.g. `weekdays`), `enabled`, `last_run_at`, `last_status` (SRS example "9 AM–7 PM on weekdays") |
| `resource_tracking` | + `environment_id`, `aws_connection_id`, `tags` JSON, `deleted_at` |
| **New** `aws_connections` | Encrypted IAM credentials + key pair + PEM path (§11) |
| **New** `source_packages` | Uploaded projects + fingerprints + dedupe key (§5, §10) |
| **New** `deployment_configs` | Versioned JSON specs (§6) |
| **New** `environments` | Application ↔ EC2 instance mapping (Modules 14, 17, 19) |
| **New** `jobs` | `id, type, payload JSON, status, priority, attempts, max_attempts, run_after, locked_by, locked_at, last_error, created_at`; index `(status, run_after)` |
| **New** `instance_pricing` | `region, instance_type, hourly_usd, updated_at`, seeded from AWS public on-demand prices; admin-editable (Module 15) |
| **New** `platform_settings` | Key/value: health interval, dedupe scope, max upload size, budget, concurrency |

Migrations use Flask-Migrate (Alembic). Every schema change is a migration; no manual DDL.

---

## 13. Background processing details

```mermaid
flowchart LR
    subgraph Web
      R["POST /deployments"] --> T["tx: insert deployment (Pending)<br/>set active_deployment_id<br/>insert job"]
    end
    T --> J[("jobs")]
    subgraph Worker
      C["claim: UPDATE jobs SET status='running'<br/>WHERE id=? AND status='queued' (rowcount = 1 wins)"] --> X["run pipeline in thread pool"]
      X --> S["update deployment stage + logs"]
      X --> D{"result"}
      D -- ok --> OK["job done, deployment Running"]
      D -- transient AWS error --> RT["attempts+1, run_after = now + backoff"]
      D -- fatal --> F["job failed, deployment Failed (+ auto rollback)"]
    end
    J --> C
```

* **Transient AWS errors** (`Throttling`, `RequestLimitExceeded`, `InsufficientInstanceCapacity`, connection resets)
  are retried with exponential backoff using Boto3's `adaptive` retry mode plus job-level retries (NFR 5.3).
  `InsufficientInstanceCapacity` retries in another AZ subnet.
* Each stage is **resumable**: before acting, a stage checks whether its result already exists (an instance with
  this `DeploymentId` tag, a marker file, the symlink target). A retried job continues instead of duplicating
  resources.
* **Cleanup on failure** (NFR 5.6, "partial failures safely"): `on_failure = keep_instance` (default in `dev`, for
  debugging) or `terminate`. Every created resource is in `resource_tracking` *before* the next step, so nothing is
  orphaned and Module 17 can list leftovers.

---

## 14. Code layout

```
One click deployment/
  app/
    __init__.py               # create_app()
    config.py                 # Dev/Test/Prod config from environment
    extensions.py             # db, migrate, login_manager, csrf, limiter
    models/                   # one module per table group
    blueprints/               # auth, dashboard, aws_connections, applications, packages, configs,
                              # deployments, envvars, environments, monitoring, costs, schedules,
                              # resources, activity, notifications, admin, api
    services/                 # §3.2 (no Flask imports)
    schemas/                  # pydantic models: DeploymentSpec, PackageReport, …
    templates/                # Jinja2 pages (Bootstrap 5)
    static/                   # css, js (wizard.js, upload.js, tracker.js, logs.js), vendor (Chart.js, hash-wasm)
  deploy_templates/           # §9 (bash + jinja, runs on EC2)
  worker.py                   # worker entry point
  run.py                      # web entry point (waitress on Windows, gunicorn on Linux)
  migrations/                 # Alembic
  samples/                    # tiny hello-world apps per type, zipped for tests and demos
  tests/
    unit/  integration/  e2e/  fixtures/zips/   # incl. zip-slip and zip-bomb fixtures
  storage/                    # runtime artifacts (git-ignored)
  docs/
    architecture.md  project-plan.md
  .env.example  requirements.txt  pytest.ini  README.md
```

### 14.1 Python dependencies

`Flask`, `Flask-SQLAlchemy`, `Flask-Migrate`, `Flask-Login`, `Flask-WTF`, `Flask-Limiter`, `PyMySQL`, `boto3`,
`paramiko`, `cryptography`, `pydantic>=2`, `APScheduler`, `requests`, `python-dotenv`, `waitress`; dev/test:
`pytest`, `pytest-cov`, `moto[ec2,ssm,sts]`, `freezegun`.

Front-end: Bootstrap 5 + Bootstrap Icons (vendored in `app/static/vendor`, no build step, no CDN so the CSP can
stay `'self'`), Web Crypto for SHA-256. Chart.js is added with the Phase 8 dashboard charts.

---

## 15. HTTP API (JSON, used by the UI)

| Method & path | Purpose | Module |
|---|---|---|
| `POST /api/aws/connections` / `POST …/{id}/verify` | Save / verify IAM connection, key pair, PEM | 7 |
| `GET /api/aws/meta/regions`, `…/instance-types?region=`, `…/key-pairs?region=`, `…/subnets?region=` | Populate the config form | 7 |
| `POST /api/packages/precheck` | Duplicate check by `archive_sha256` before upload | 4, dedupe |
| `POST /api/applications/{id}/packages` | Upload ZIP (multipart) → validation report | 4, 6 |
| `GET /api/packages/{id}` | Package details + report | 4 |
| `POST /api/applications/{id}/config` | Submit JSON spec → schema + AWS dry run → saved version | 6, 7 |
| `POST /api/applications/{id}/deployments` | **One-click deploy** → `202 {deployment_id}` | 8 |
| `GET /api/deployments/{id}` / `…/logs?after=` / `…/logs.txt` | Live status, log tail, download | 8, 12 |
| `GET /api/deployments/compare?a=&b=` | Compare two deployments | 10 |
| `POST /api/deployments/{id}/rollback` | Roll back to this deployment | 11 |
| `POST /api/environments/{id}/actions` `{action: start\|stop\|reboot\|app_restart\|app_stop\|app_start}` | Server/app control | 14 |
| `DELETE /api/environments/{id}` `{confirm_name}` | Destroy environment | 19 |
| `GET/POST/PUT/DELETE /api/applications/{id}/env` | Env vars (values masked on read) | 9 |
| `GET /api/health/{app_id}` | Health status + history | 13 |
| `GET /api/costs`, `/api/resources`, `/api/activity`, `/api/notifications` | Views | 15, 17, 18, 12 |
| `GET/POST/PUT/DELETE /api/schedules` | Scheduled start/stop | 16 |

Errors use one shape: `{"error": {"code": "DUPLICATE_PACKAGE", "message": "...", "details": {...}}}` with proper
status codes (`400` validation, `403` RBAC, `404` not found or not owned, `409` duplicate or conflict, `422` AWS
preflight failed, `502` AWS error).

---

## 16. Operational caveats (designed for, not hidden)

1. **Public IP changes on stop/start.** EC2 without an Elastic IP gets a new public IP after a stop/start, which
   scheduled stop/start (Module 16) will cause. The worker refreshes `environments.public_ip` after every start,
   updates the app URL and notifies the user. Elastic IP / custom domain is a future enhancement.
2. **Costs are estimates** (`hourly rate × running hours`), excluding EBS, data transfer and taxes, as the SRS
   states. A banner says so.
3. **Free-tier sizing.** t2.micro / t3.micro work for demos thanks to the swap file. Heavier Laravel/Node builds may
   need t3.small.
4. **The platform host must stay online** during a deployment, because the worker drives SSH. Jobs resume after a
   restart (resumable stages), but an in-flight SSH command is re-run, which the idempotent scripts make safe.
5. **One OS (Ubuntu 24.04) in v1.** Template scripts are `apt`-based.
