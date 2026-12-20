"""Deployment templates on disk (deploy_templates/<slug>/) and their metadata rows (SRS Module 5)."""
import json
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import DeploymentTemplate


def templates_dir() -> Path:
    return Path(current_app.config["DEPLOY_TEMPLATES_DIR"])


def load_meta(slug: str) -> dict:
    path = templates_dir() / slug / "template.json"
    return json.loads(path.read_text(encoding="utf-8"))


def all_meta() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(templates_dir().glob("*/template.json")) if not p.parent.name.startswith("_")]


def sync_to_db() -> int:
    """Insert/update template rows from disk; keeps the admin's enabled/disabled choice."""
    count = 0
    for meta in all_meta():
        row = DeploymentTemplate.query.filter_by(slug=meta["slug"]).first()
        if row is None:
            row = DeploymentTemplate(slug=meta["slug"], status="enabled")
            db.session.add(row)
        row.template_name = meta["name"]
        row.application_type = meta["app_type"]
        row.description = meta.get("description")
        row.script_path = f"deploy_templates/{meta['slug']}"
        row.version = meta["version"]
        row.default_port = meta.get("default_port")
        row.needs_port = bool(meta.get("needs_port"))
        count += 1
    db.session.commit()
    return count


def _strip_shebang(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    return "\n".join(lines)


def build_script(slug: str, kind: str, version: str) -> str:
    """Self-contained bash script: header + shared lib + template script ('bootstrap' or 'deploy')."""
    base = templates_dir()
    lib = (base / "_common" / "lib.sh").read_text(encoding="utf-8")
    body = (base / slug / f"{kind}.sh").read_text(encoding="utf-8")
    header = f"#!/usr/bin/env bash\nDE_TEMPLATE='{slug}'\nDE_TEMPLATE_VERSION='{version}'\n"
    # Normalize line endings: files edited on Windows must still run on Linux.
    return (header + _strip_shebang(lib) + "\n" + _strip_shebang(body) + "\n").replace("\r\n", "\n")
