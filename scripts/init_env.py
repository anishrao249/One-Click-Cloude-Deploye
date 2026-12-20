"""Create .env from .env.example with freshly generated secrets. Never overwrites an existing .env.

    python scripts/init_env.py
    python scripts/init_env.py --database-url "mysql+pymysql://user:pass@localhost:3306/deployease?charset=utf8mb4"
"""
import argparse
import secrets
import sys
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", default="")
    args = parser.parse_args()
    target = ROOT / ".env"
    if target.exists():
        print(".env already exists — not overwriting it.")
        return 1
    lines = []
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith("SECRET_KEY="):
            line = f"SECRET_KEY={secrets.token_urlsafe(48)}"
        elif line.startswith("DEPLOYEASE_FERNET_KEYS="):
            line = f"DEPLOYEASE_FERNET_KEYS={Fernet.generate_key().decode()}"
        elif line.startswith("DATABASE_URL=") and args.database_url:
            line = f"DATABASE_URL={args.database_url}"
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Created {target} with new SECRET_KEY and DEPLOYEASE_FERNET_KEYS.")
    print("Keep a backup of DEPLOYEASE_FERNET_KEYS: without it stored AWS credentials cannot be decrypted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
