# DeployEase Database Folder

The local SQLite database file lives here: `database/deployease.sqlite` (created automatically on startup when `DATABASE_URL` is blank in `.env`).

> `*.sqlite` files are excluded by `.gitignore` so encrypted AWS credentials, user password hashes, and audit logs are never committed to Git.

## Tables Stored Here
- `users` — admin and developer accounts (scrypt password hashes, roles, last login)
- `activity_logs` — registration, sign-in/sign-out, failed login, uploads, duplicate blocks, AWS verification, and deployment events
- `applications` — registered apps (Flask, Laravel, Node.js, PHP, WordPress) and active deployment guard
- `source_packages` — uploaded ZIP metadata, `archive_sha256`, `content_hash`, and UNIQUE `dedupe_key` (enforces duplicate detection at the DB layer)
- `deployment_configs` — validated EC2 JSON specifications and dry-run reports
- `deployments` & `deployment_logs` — deployment status, live URL, instance ID, duration, and streamed log lines
- `environments` & `resource_tracking` — live EC2 instances, security groups, and public IPs
- `aws_connections` & `environment_configurations` — Fernet-encrypted AWS keys and app env vars
- `deployment_templates`, `jobs`, `notifications`, `platform_settings` — templates, worker queue, notifications, and worker heartbeats

## How Duplicate Detection Works
1. **Before upload (`POST /api/packages/precheck`)** — browser computes SHA-256 of the `.zip` and checks `source_packages.archive_sha256`.
2. **After extraction (`POST /api/applications/<id>/packages`)** — server computes canonical `content_hash` (so re-zipped copies are still caught) and enforces uniqueness via the `UNIQUE` index on `source_packages.dedupe_key`.
3. **Before deploy (`POST /api/applications/<id>/deployments`)** — server re-checks `dedupe_key` before creating the deployment row.

To initialize or recreate the schema manually:

```powershell
.\.venv\Scripts\python.exe -m flask --app run init-db
```
