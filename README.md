# DeployEase

One-click deployment of PHP, Laravel, Flask, Node.js and WordPress projects to **your own AWS account**.
Upload a project ZIP, configure the EC2 instance, click **Deploy**.

- Plan: [docs/project-plan.md](docs/project-plan.md)
- Architecture: [docs/architecture.md](docs/architecture.md)

## How it works

1. **Connect AWS.** Add an IAM user's access key and secret key, a region, an EC2 key pair name and the path
   of its `.pem` file. **Verify** checks the keys, the key pair, the PEM fingerprint and runs AWS dry-run
   permission checks. Nothing is created.
2. **Upload ZIP.** The project is checked for unsafe paths and zip bombs, extracted, validated for its type,
   fingerprinted and re-packed. **Duplicate projects are blocked** before the upload starts, again after
   extraction (re-zipped copies), and again before deploy.
3. **Configure EC2.** The form becomes a JSON spec. The backend validates it and dry-runs it against your AWS
   account.
4. **Deploy.** The worker creates a tagged security group (SSH only from this server's IP), launches an Ubuntu
   24.04 instance, installs the stack, uploads the code over SFTP, starts it and health-checks it. You watch
   the live log. A failed redeploy rolls back automatically.

## Requirements

- Python 3.11+ (developed on 3.14)
- MySQL 8.0+ (optional for a first try: without `DATABASE_URL` a local SQLite file is used)
- An AWS account with a **dedicated IAM user** (policy: `docs/architecture.md §11.3`) and an EC2 key pair

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\init_env.py          # creates .env with random SECRET_KEY + encryption key
# optional: put your MySQL URL in .env  (DATABASE_URL=mysql+pymysql://user:pass@localhost:3306/deployease?charset=utf8mb4)
.\.venv\Scripts\python.exe -m flask --app run db upgrade
.\.venv\Scripts\python.exe -m flask --app run sync-templates
```

Create the MySQL database first if you use MySQL:

```sql
CREATE DATABASE deployease CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'deployease'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON deployease.* TO 'deployease'@'localhost';
```

## Run

Two terminals:

```powershell
.\.venv\Scripts\python.exe run.py       # web app  -> http://127.0.0.1:5000
.\.venv\Scripts\python.exe worker.py    # background worker (deployments, EC2 actions, destroy)
```

There are no default credentials: open http://127.0.0.1:5000/register and create an account. The **first account
you register becomes the administrator.** To create or promote an admin from the terminal:

```powershell
.\.venv\Scripts\python.exe -m flask --app run create-admin
```

> Always use `.\.venv\Scripts\python.exe` (or activate the venv with `.\.venv\Scripts\Activate.ps1`). The plain
> `python` / `flask` commands use your system Python, which does not have the project's packages.

## Try it

The `samples/` folder has hello-world apps (see `samples/README.md`):

```powershell
Compress-Archive -Path samples\flask-hello -DestinationPath flask-hello.zip
```

Register an application (Flask, port 8000, entry point `app:app`, health path `/health`), upload the ZIP,
save the configuration (t3.micro is free-tier eligible) and click **Deploy**.

> **Costs:** deploying creates a real EC2 instance in your account. Use **Destroy environment** on the
> application page when you are done; it terminates the instance and deletes the DeployEase security group.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

AWS is mocked with `moto` and SSH with a fake host, so the tests never touch your account.

## Security notes

- AWS keys and sensitive env vars are encrypted with Fernet (`DEPLOYEASE_FERNET_KEYS` in `.env`). **Back up that
  key**: without it, stored credentials cannot be decrypted.
- `.env`, `*.pem` and `storage/` are git-ignored. Never commit them, and never paste keys into chat or tickets.
- The `.pem` file stays where it is; DeployEase reads it only to open SSH connections.
