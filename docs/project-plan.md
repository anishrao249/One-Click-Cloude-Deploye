# DeployEase — Project Plan

> Smart AWS Application Deployment and Management Platform
> Plan version 1.0 · based on *DeployEase SRS v1.0* with the ZIP-upload change · last updated 2026-12-20
> Technical design: [architecture.md](architecture.md)

---

## 0. Progress (updated 2026-12-20)

| Phase | Status |
|---|---|
| P0 Setup & skeleton | ✅ Done: Flask factory, config/.env, SQLAlchemy + Alembic, Bootstrap UI, worker, samples |
| P1 Auth, RBAC, activity | ✅ Done: register/login/logout/reset, scrypt hashing, CSRF, rate limits, admin/developer roles, ownership checks, activity log |
| P2 AWS connection & preflight | ✅ Done: encrypted credentials, STS/key pair/PEM fingerprint checks, dry-run permission checklist, metadata API |
| P3 Apps + ZIP upload & validation | ✅ Done: zip guard, normalization, type detection, validation report, fingerprints, deterministic artifact |
| P4 EC2 config JSON & provisioning | ✅ Done: JSON spec (pydantic), AWS dry-run validation, tagged SG + EC2 (IMDSv2, encrypted EBS), resource tracking |
| P5 Deploy engine + 5 templates | ✅ Code done and tested against mocked AWS/SSH. ⏳ **Needs a first real run on AWS** for each template |
| P6 Duplicate detection | ✅ Done early: all three checkpoints + UNIQUE index |
| P7 Management features | 🟡 Partly: env vars, auto-rollback, notifications, EC2 start/stop/reboot done. Still to do: manual rollback UI, deployment compare, periodic health monitoring |
| P8 Monitoring & cost | 🟡 Partly: dashboard KPIs, environment destroy, activity log done. Still to do: cost estimation, schedules, resources page, charts |
| P9 Hardening & release | ⏳ Not started |

The open questions in §9 currently use their defaults.

---

## 1. Goal

Build a web platform where a developer:

1. **Connects their AWS account** as an IAM user (access key + secret key, region, EC2 key-pair name and `.pem` path).
2. **Uploads a project as a ZIP file.** The platform validates it, extracts it, detects the app type and blocks
   duplicates.
3. **Configures the EC2 deployment** in a form (region, instance type, OS, storage, network, security group, port,
   env vars). The form is sent to the backend as a **JSON spec**, validated against the AWS account and saved.
4. **Clicks Deploy once.** The platform provisions the EC2 instance in the user's account, installs the right stack
   (PHP, Laravel, Flask, Node.js or WordPress), pushes the code, starts it, health-checks it and shows the live URL.

It then covers the rest of the SRS: history, rollback, health monitoring, notifications, start/stop, cost estimation,
scheduling, resource tracking, activity logs and environment destruction.

### 1.1 Change from the SRS

| SRS | Now |
|---|---|
| Module 4: GitHub repository URL + branch, cloned on EC2 | **ZIP upload.** The platform extracts and validates it, then pushes a sanitized artifact to EC2 over SFTP |
| Repo/branch/commit fields | Package ID + content hash (the "commit id" of a ZIP) |
| — | **Duplicate project detection in MySQL.** Blocks re-upload of an existing project before upload and before deploy |

All other SRS modules (1–3, 5–19), non-functional requirements, roles and the tech stack (Flask, MySQL,
SQLAlchemy, Flask-Login, Bootstrap 5, Chart.js, Boto3) are unchanged.

---

## 2. Decisions and assumptions (defaults; change any of them before Phase 1 starts)

| # | Decision | Default chosen | Reason |
|---|---|---|---|
| D1 | Target OS on EC2 | **Ubuntu Server 24.04 LTS (x86_64)** | One `apt`-based script set for all 5 templates; AMI resolved automatically via AWS SSM |
| D2 | How code reaches EC2 | **SFTP over SSH using your `.pem`**; bootstrap via EC2 User Data | Real-time logs and exit codes per step; no S3 needed (SRS lists only EC2, IAM, Security Groups) |
| D3 | What "send config as JSON to AWS" means | Browser → backend as JSON; backend validates and **dry-runs** it against AWS (`DryRun=True`), then the worker translates it into Boto3 calls at deploy time | AWS has no endpoint that takes our JSON; Boto3 is the bridge. Dry-run proves the config works *before* anything is created or billed |
| D4 | When the EC2 instance is created | On **Deploy** (one click = provision + install + deploy) | Nothing is billed until the user commits. See open question Q1 |
| D5 | Background jobs | **MySQL-backed job queue + separate worker process** (APScheduler for periodic tasks) | Works on Windows, no Redis/Celery; jobs survive restarts |
| D6 | Credential storage | **Fernet-encrypted** in MySQL; encryption key in `.env` | SRS: "AWS credentials must never be stored in plain text" |
| D7 | Duplicate detection scope | **Global**: the same project cannot be uploaded twice on the platform. Details are shown only to its owner | See Q2 |
| D8 | Duplicate definition | Same **content hash** of the normalized file tree (survives re-zipping, timestamps, top-folder rename, `node_modules` present or not) | Byte-level hash alone is easy to bypass by re-zipping |
| D9 | MySQL from day 1? | **Yes**, through SQLAlchemy + Alembic migrations (SRS stack). Duplicate *blocking* is switched on in Phase 6, but fingerprints are stored from Phase 3, so old uploads are covered | No data migration later |
| D10 | Platform host for development | Your Windows machine (Flask via `waitress`, worker as a second terminal) | Paramiko, Boto3 and PyMySQL all work on Windows. Gunicorn/PM2 run only on the EC2 targets |
| D11 | Max upload size | 200 MB compressed / 1 GB uncompressed (admin-configurable) | Protects against zip bombs |
| D12 | Database for Laravel / WordPress apps | User supplies DB env vars; optional "install MySQL on the instance" checkbox | RDS is a future enhancement in the SRS |

---

## 3. What I need from you, and how to hand it over safely

> ⚠️ **Do not paste the AWS secret key or the PEM file contents into chat, email or any file that goes into git.**
> Put them in the local `.env` file (git-ignored; `.env.example` will be provided), or enter them on the
> website's **AWS Connection** page once Phase 2 is done. If a key has already been shared anywhere, rotate it in the
> IAM console.

| Item | Needed by | How to provide |
|---|---|---|
| A **dedicated IAM user** (not root, not an admin user) with the policy in [architecture.md §11.3](architecture.md#113-least-privilege-iam-policy-starting-point) attached | Phase 2 | Create in IAM console → *Users → Create user → Attach policy (JSON)* |
| IAM **Access key ID** + **Secret access key** for that user | Phase 2 | `.env` (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) for the first tests, then the AWS Connection page |
| **AWS region** to use (e.g. `ap-south-1` Mumbai, `us-east-1`) | Phase 2 | Tell me the region name; it isn't sensitive |
| **EC2 key pair name** as shown in *EC2 → Key Pairs*, in that region | Phase 2 | Tell me the name; it isn't sensitive |
| **Absolute path of the `.pem` file** on this machine (e.g. `C:\Users\<you>\.ssh\deployease-key.pem`) | Phase 2 | Tell me the path only, not the file contents |
| MySQL 8.0+ server: host, port, database name, user, password | Phase 0 | `.env` (`DATABASE_URL=mysql+pymysql://user:pass@host:3306/deployease`) |
| Python 3.11 or 3.12 installed | Phase 0 | `python --version` |
| Answers to the open questions in §9 | Before Phase 3 | Reply in chat |

---

## 4. Phases

Durations assume the SRS team size (5–8 people) and add up to the SRS's 16 weeks. The order differs from the SRS
milestones in one way: **the one-click ZIP deploy (the core value) is delivered as an MVP by week 9**, before the
management features.

```mermaid
gantt
    title DeployEase delivery plan (16 weeks)
    dateFormat  YYYY-MM-DD
    axisFormat  W%W
    section Foundation
    P0 Setup & skeleton              :p0, 2027-01-04, 1w
    P1 Auth, RBAC, activity log      :p1, after p0, 1w
    section Core one-click deploy (MVP)
    P2 AWS connection & preflight    :p2, after p1, 1w
    P3 Apps + ZIP upload & validation:p3, after p2, 2w
    P4 EC2 config JSON & provisioning:p4, after p3, 1w
    P5 Deploy engine + 5 templates   :p5, after p4, 3w
    section Data integrity
    P6 Duplicate detection (MySQL)   :p6, after p5, 1w
    section Management
    P7 Env vars, history, rollback, health, notifications, controls :p7, after p6, 3w
    P8 Dashboard, cost, schedules, resources, destroy :p8, after p7, 2w
    section Release
    P9 Hardening, testing, docs, demo:p9, after p8, 1w
```

*Dates are placeholders from a 2027-01-04 start; shift them to the real kickoff date.*

---

### Phase 0: Project setup and skeleton (week 1)

**Tasks**
- Repository layout per [architecture.md §14](architecture.md#14-code-layout); `git init`, `.gitignore`
  (`.env`, `storage/`, `*.pem`, `__pycache__/`, `.venv/`).
- Flask application factory, config classes (Dev/Test/Prod), `.env` loading, `.env.example`.
- MySQL connection (PyMySQL + SQLAlchemy), Flask-Migrate initialised, first migration.
- Base layout with Bootstrap 5: navbar, sidebar, flash messages, responsive grid (NFR 5.5).
- `worker.py` skeleton: heartbeat + empty job loop.
- Tooling: `pytest` + coverage, `ruff` lint, `pre-commit`, `README.md` with run instructions.
- Sample apps in `samples/`: hello-world PHP, Laravel, Flask, Node.js and WordPress (used by every later test).

**Deliverable:** `python run.py` serves an empty dashboard backed by MySQL. `python worker.py` runs and writes a
heartbeat.
**Exit criteria:** fresh clone → `pip install -r requirements.txt` → `flask db upgrade` → app runs; CI-style
`pytest` passes.

---

### Phase 1: Authentication, RBAC and activity logging (week 2) · SRS Module 1, Module 18 (base)

**Tasks**
- `users` table + migration; register / login / logout / password reset (signed expiring token; email is logged to
  the console in dev).
- Password hashing (scrypt), session hardening, login rate limiting, CSRF on all forms.
- Roles **Administrator** and **Developer**; `@role_required` decorator; `get_owned_or_404` ownership helper used by
  every later module.
- `activity_logs` service + login/logout tracking.
- Admin page: list users, change role, activate/deactivate.
- Seed command: `flask seed-admin`.

**Exit criteria:** SRS Module 1 outputs all reachable (Registration Successful, Login Successful, Invalid
Credentials, Password Reset Confirmation, Access Denied). Developer cannot open admin pages. Tests cover RBAC and
CSRF.

---

### Phase 2: AWS connection and preflight (week 3) · SRS Module 7 (setup), Module 6 (AWS checks)

**Tasks**
- `aws_connections` table; Fernet encryption service with key rotation support.
- **AWS Connection page**: access key ID, secret (write-only), default region, key-pair name, PEM path.
- **Verify** button:
  - `sts.get_caller_identity` → show account ID and IAM ARN.
  - `describe_key_pairs` → key pair exists in the region.
  - PEM file exists, Paramiko can load it, fingerprint matches the AWS key pair.
  - `DryRun=True` checks for `RunInstances`, `CreateSecurityGroup`, `StopInstances`, etc. → per-permission checklist.
- Metadata endpoints for the config form: regions, instance types offered in region, key pairs, VPCs/subnets.
- Platform egress IP detection (for the SSH rule).
- Unit tests with `moto`; one manual smoke test against your real account (read-only calls only).

**Exit criteria:** with your IAM user, Verify shows green for identity, key pair, PEM and permissions. A wrong
secret, a wrong key name or a missing permission each show a clear, specific error. The secret never appears in
logs, HTML or the database in plain text.

---

### Phase 3: Applications, ZIP upload and pre-deployment validation (weeks 4–5) · SRS Module 3, **new Module 4**, Module 6, Module 5 (metadata)

**Tasks**
- `applications` (modified per architecture §12.1), `deployment_templates` (seeded with the 5 templates' metadata),
  `source_packages`.
- **New Application wizard:** Step 1 *Details* (name, description, type, template, port, entry point) → Step 2
  *Upload ZIP*.
- Upload UI: drag-and-drop, progress bar, browser-side SHA-256 (stored now; used for blocking in Phase 6).
- Server pipeline ([architecture §5](architecture.md#5-zip-ingestion-pipeline-module-4-replaces-github-integration)):
  zip guard (zip-slip, symlinks, bombs, limits) → safe extraction → normalize → app-type detection → validation report
  (Passed / Warning / Failed with suggestions) → `archive_sha256` + `content_hash` → re-pack `release.tar.gz`.
- Application detail page: status (Registered / Not Deployed / …), packages list, validation report.
- Test fixtures: malicious ZIPs (zip-slip, symlink, bomb, encrypted, fake `.zip`), and each sample app zipped in
  three ways (Windows Explorer, macOS Finder with `__MACOSX`, 7-Zip with a top folder). All three must produce the
  **same `content_hash`**.

**Exit criteria:** all 5 sample apps upload and validate as **Passed**. Wrong-type uploads give a **Warning**, and
missing entry files give **Failed**. Every malicious fixture is rejected without writing outside `storage/staging/`.

---

### Phase 4: EC2 configuration (JSON spec) and infrastructure provisioning (week 6) · SRS Module 7

**Tasks**
- Wizard Step 3 **Configure EC2**: region, instance type (with hourly price shown), OS, storage size, VPC/subnet,
  public IP, security group (create new / use existing), allowed ports, SSH source (auto = platform IP), environment
  (dev/staging/prod), extra tags.
- Build the **JSON spec** in the browser ([architecture §6](architecture.md#6-deployment-configuration--the-json-spec)) →
  `POST /api/applications/{id}/config`.
- Backend: pydantic schema validation → AWS dry run (`run_instances DryRun`, offerings, key pair, subnet) → save as
  versioned `deployment_configs`.
- Provisioning services (worker-side): ensure security group, resolve AMI via SSM, `run_instances` with tags,
  IMDSv2 and encrypted EBS, wait for running, read public IP; record `environments` + `resource_tracking`.
- `jobs` table + worker job runner (claim with `SKIP LOCKED`, retries, backoff, stale-lock recovery).
- Temporary admin-only "Provision only" button to test this phase in isolation.

**Exit criteria:** a saved config dry-runs green. "Provision only" creates a tagged t3.micro + SG in your account and
shows instance ID, public IP, region, type, SG ID and status (SRS Module 7 outputs). Terminating it from the platform
leaves no orphan resources.

---

### Phase 5: Deployment engine and templates, the MVP (weeks 7–9) · SRS Modules 5, 8, 12 (logs)

**Tasks**
- Pipeline stages and state machine ([architecture §7](architecture.md#7-deployment-pipeline-module-8)):
  Pending → Validating → Provisioning → Installing → Deploying → Health Checking → Running / Failed.
- Paramiko SSH/SFTP client: connect with retry, trust-on-first-use host key, streamed command output, upload with
  checksum verify.
- Release layout on EC2 (`releases/<id>`, `shared/.env`, `current` symlink), env-file rendering.
- `deploy_templates/` with `bootstrap.sh` + `deploy.sh` + config templates, in this order:
  1. **Flask** (Gunicorn + systemd + Nginx) and **Node.js** (PM2 + Nginx), week 7
  2. **PHP** (Apache) and **Laravel** (Apache + Composer, `public/` docroot, `storage` link), week 8
  3. **WordPress** (Apache, `wp-config.php` from env), week 9
- **Deploy button** (wizard Step 4 *Review & Deploy*): enabled only when connection verified + package Passed/Warning
  + config valid + no active deployment. Returns `202` immediately.
- **Live deployment page:** stage tracker, log tail (polls every 3–5 s while active), final app URL. Logs stored in
  `deployment_logs` with levels and stages, searchable, downloadable.
- Redeploy (new package on an existing environment, which skips provisioning).
- Failure handling: meaningful error messages, `on_failure` keep/terminate, all created resources tracked.
- Notifications: deployment started / succeeded / failed (in-app).

**🎯 MVP exit criteria (demo at the end of week 9):** for each of the 5 sample apps, the full flow
**connect → upload ZIP → configure → one click Deploy** ends with the app reachable at `http://<public-ip>/`, with a
complete log, on a fresh t3.micro in your account. A deliberately broken app ends in **Failed** with the failing step
and error visible.

---

### Phase 6: Duplicate project detection with MySQL (week 10)

**Tasks**
- `dedupe_key` generated column + unique index on `source_packages`
  ([architecture §10](architecture.md#10-duplicate-project-detection-mysql)); backfill check on existing packages.
- **Checkpoint 1 (before upload):** `POST /api/packages/precheck` with the browser-computed hash. On a hit, the upload
  never starts and the user sees the duplicate message.
- **Checkpoint 2 (after extraction):** `content_hash` insert guarded by the unique index; catch `IntegrityError` →
  reject, delete staged files.
- **Checkpoint 3 (before deploy):** re-check inside the deploy transaction, before any AWS call.
- Owner-aware messages (details plus "Open application / Redeploy existing package" for the owner; generic message for
  others). Scope setting `global | per_user` in admin settings.
- Packages are released (archived) when their application is deleted.
- Unique app name per owner.
- Activity log entries for blocked attempts.

**Exit criteria:** uploading the same sample twice is blocked **before the upload starts**. The same project
re-zipped with another tool or folder name is blocked after extraction. Two parallel uploads of the same project
result in exactly one accepted package. Changing one file in the project makes it upload normally.

---

### Phase 7: Application management and deployment intelligence (weeks 11–13) · SRS Modules 9, 10, 11, 12, 13, 14

**Tasks**
- **Environment Configuration Manager (9):** add/update/delete variables; mark sensitive; encrypted at rest; masked
  in UI; excluded from logs; "apply and restart" job.
- **Deployment history and comparison (10):** filters by app/status/date; detail view; side-by-side compare (date,
  package hash, template + version, instance type, config diff from JSON specs, status, duration).
- **One-click rollback (11):** pick a previous successful deployment → confirm → symlink switch + restart → health
  check → Rollback Successful/Failed; `rollback_records`; auto-rollback on failed redeploy.
- **Notifications (12):** health failures, rollback completion, server start/stop; bell icon, unread count, mark read,
  link to deployment.
- **Health monitoring (13):** worker checks every 30–60 s (configurable); Healthy/Unhealthy/Unknown, HTTP status,
  response time, last checked, history chart.
- **Server and app controls (14):** EC2 start/stop/reboot; app start/stop/restart (systemd/PM2/Apache); public IP
  refresh after start; separate controls as the SRS requires.

**Exit criteria:** every SRS output listed for Modules 9–14 is visible in the UI. Rolling back a broken release
restores the previous one and passes the health check within 1 minute.

---

### Phase 8: Monitoring, cost and resource management (weeks 14–15) · SRS Modules 2, 15, 16, 17, 18, 19

**Tasks**
- **Dashboard (2):** totals, success rate `(successful / completed) × 100`, running/stopped instances, cost and
  health summary, recent activity, filters Today / 7 days / 30 days / custom; Chart.js.
- **Cost estimation (15):** `instance_pricing` table seeded for chosen regions; hourly/daily/monthly/total estimates;
  long-running and budget warnings; "estimate, not a bill" disclaimer.
- **Scheduled start/stop (16):** one-off and weekday recurrence (e.g. start 09:00, stop 19:00); enable/disable;
  execution status and notification; prod requires admin authorization.
- **Resource management (17):** list EC2 instances and SGs by tag; app ↔ instance mapping; detect unused/orphaned
  `Project=DeployEase` resources.
- **Activity tracking (18):** complete coverage of all listed events; search/filter by user/date/type.
- **Environment destruction (19):** show resources → type app name to confirm → stop app → terminate instance →
  delete SG only if unused → update records → history. Partial failures are retried safely.

**Exit criteria:** destroying an environment leaves zero `Project=DeployEase` resources for that app in the AWS
console. A schedule stops and starts a dev instance on time and the new public IP shows up in the UI.

---

### Phase 9: Hardening, testing, documentation and demo (week 16) · SRS Phase 6

**Tasks**
- Security pass against NFR 5.2: OWASP checks (CSRF, XSS, IDOR, SQLi), secret-in-log scan, dependency audit
  (`pip-audit`), IAM policy tightened to what the dry-run checks prove is needed.
- Performance check against NFR 5.1: dashboard < 3 s, deploy acknowledged < 10 s, status refresh as specified.
- Full end-to-end run on AWS for all 5 templates; fix list.
- Docs: README (setup, `.env`, IAM setup), user guide (with screenshots), admin guide, updated architecture.
- Optional: deploy the platform itself to an EC2 instance using an IAM role (no long-lived keys).
- Final demonstration.

---

## 5. SRS module coverage map

| SRS module | Phase |
|---|---|
| 1 Authentication & Authorization | P1 |
| 2 Dashboard & Analytics | P0 (shell), P8 |
| 3 Application Registration | P3 |
| 4 ~~GitHub Integration~~ → **ZIP Source Package Upload** | P3 |
| 5 Deployment Templates | P3 (metadata), P5 (scripts), P7/P8 (admin editing) |
| 6 Pre-Deployment Validation | P2 (AWS checks), P3 (package checks), P4 (config checks) |
| 7 AWS Infrastructure Provisioning | P2, P4 |
| 8 Automated Deployment Engine | P5 |
| 9 Environment Configuration Manager | P5 (render), P7 (UI) |
| 10 Deployment History & Comparison | P7 |
| 11 One-Click Rollback | P7 |
| 12 Logs & Notifications | P5 (logs), P7 (notifications) |
| 13 Health Monitoring | P5 (post-deploy check), P7 (periodic) |
| 14 Server & Application Management | P7 |
| 15 AWS Cost Estimation | P4 (price hint), P8 |
| 16 Scheduled Server Management | P8 |
| 17 AWS Resource Management | P4 (tracking), P8 (UI) |
| 18 User Activity Tracking | P1 (base), P8 (complete) |
| 19 Environment Destruction | P8 |
| **New:** Duplicate Project Detection (MySQL) | P3 (fingerprints), P6 (blocking) |

---

## 6. Testing strategy

| Level | What | Tools |
|---|---|---|
| Unit | Zip guard (every malicious fixture), normalizer, detector, `content_hash` determinism, spec schema, dedupe rules, redaction filter, cost math, RBAC helpers | `pytest` |
| AWS integration (mocked) | Provisioning, SG logic, tagging, destroy and orphan detection | `moto` |
| Remote integration (mocked) | Pipeline stage ordering, retries, resumability, failure → rollback | Fake SSH client |
| Real AWS (opt-in, costs cents) | Full deploy of each sample app on t3.micro, then automatic destroy | `pytest -m aws` with `DEPLOYEASE_AWS_TESTS=1`; always cleans up by tag |
| Security | CSRF, XSS payloads in app names and logs, IDOR across two users, secrets absent from logs/DB plaintext | `pytest` + manual |
| Manual functional | SRS outputs per module, mobile/desktop layout | Checklist per phase |

**Definition of done for every task:** code + tests + migration (if schema changed) + activity log events (if
user-facing) + no secrets in logs.

---

## 7. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Forgotten instances keep billing | Unexpected AWS charges | Everything tagged `Project=DeployEase`; resource tracking + orphan detection; budget warnings; real-AWS tests auto-destroy; use free-tier t2/t3.micro |
| Leaked AWS keys | Account compromise | Dedicated least-privilege IAM user, encryption at rest, never in chat/git, rotate on suspicion; future IAM role |
| Platform's public IP changes (home ISP) | SSH blocked by SG | Worker re-syncs the SSH rule to the current egress IP before connecting |
| 1 GB RAM instances run out of memory during `composer`/`npm install` | Failed deploys | 2 GB swap in bootstrap; suggest t3.small for heavy apps |
| Malicious ZIP (zip-slip, bomb) | Platform compromise or disk exhaustion | Zip guard with strict limits; per-entry safe extraction; fixtures in tests |
| Public IP changes after stop/start | Broken app URL | Refresh IP after start + notify; Elastic IP as future enhancement |
| Template script drift across Ubuntu updates | Broken installs | Pin Ubuntu 24.04 LTS, versioned templates, weekly real-AWS smoke test |
| Duplicate check bypassed by race | Two copies accepted | DB unique index on generated `dedupe_key`, not check-then-insert |
| Windows-specific issues on the platform host | Dev friction | No fork-based libraries (no Celery/RQ), `waitress` instead of gunicorn locally, path handling via `pathlib` |

---

## 8. Future enhancements (from SRS §9, plus items this design enables)

GitHub as a second `source_type` (the original Module 4) · Let's Encrypt SSL · custom domains · Elastic IPs ·
Docker-based deploy · CI/CD and webhooks · S3 artifact storage · AWS SSM Run Command instead of SSH (no PEM needed) ·
blue/green instance replacement · RDS provisioning · Cost Explorer integration · Amazon Linux 2023 templates ·
multi-cloud.

---

## 9. Open questions for you

| # | Question | Default if no answer |
|---|---|---|
| Q1 | Should **saving the configuration** already create the security group/instance in AWS (two steps: "Apply config" then "Deploy"), or should everything happen on **Deploy**? | Everything on Deploy; config is only validated (dry run) |
| Q2 | Duplicate scope: block the same project **across all users** or only **per user**? | Across all users |
| Q3 | Should uploading a **changed version** of an existing project (same app, new files) be allowed as a new release of that app? | Yes. Only identical content is blocked |
| Q4 | One shared AWS account for the whole team (admin-configured), or **each developer connects their own** account? | Each developer their own; admin can also add a shared one |
| Q5 | On failed **first** deployment, keep the instance for debugging or terminate it automatically? | Keep in `dev`, terminate in `staging`/`prod` |
| Q6 | Which region(s) should the cost table be seeded for? | Your chosen region + `us-east-1` |
