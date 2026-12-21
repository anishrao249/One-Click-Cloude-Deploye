"""ZIP ingestion pipeline — replaces the SRS GitHub integration (architecture §5).

    analyze()        : zip guard -> safe extraction -> normalization -> fingerprint -> type detection -> validation
    build_artifact() : re-pack the validated tree into a deterministic release.tar.gz (what is validated is deployed)

Nothing in here imports Flask, so it is reusable from the web app, the worker and tests.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import stat
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

APP_TYPES = ("php", "laravel", "flask", "nodejs", "wordpress")

JUNK_DIRS = {"__MACOSX", ".git", ".svn", ".hg", "__pycache__", ".idea", ".vscode", ".pytest_cache", ".mypy_cache"}
JUNK_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
_WINDOWS_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
_FLASK_ENTRY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*(\(\))?$")


class PackageError(Exception):
    """The upload is unsafe or unusable; message is safe to show to the user."""

    def __init__(self, message: str, code: str = "INVALID_PACKAGE"):
        super().__init__(message)
        self.code = code


@dataclass
class Limits:
    max_entries: int = 20000
    max_uncompressed_bytes: int = 1024 * 1024 * 1024
    max_ratio: int = 200


@dataclass
class Analysis:
    archive_sha256: str
    size_bytes: int
    content_hash: str
    file_count: int
    total_bytes: int
    detected_type: str | None
    report: dict
    staging_dir: Path
    files: dict[str, str] = field(default_factory=dict)  # relative path -> sha256
    executables: set[str] = field(default_factory=set)

    @property
    def validation_status(self) -> str:
        return self.report["status"]


# --------------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _entry_parts(name: str) -> list[str]:
    """Split a ZIP entry name into safe path parts, or raise for absolute / traversal paths."""
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise PackageError(f"Absolute path is not allowed in the ZIP: {name!r}", "UNSAFE_PATH")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise PackageError(f"Path traversal ('..') is not allowed in the ZIP: {name!r}", "UNSAFE_PATH")
    for p in parts:
        if _WINDOWS_BAD_CHARS.search(p):
            raise PackageError(f"Unsupported character in file name: {name!r}", "UNSAFE_PATH")
    return parts


def _is_junk(parts: list[str]) -> bool:
    if any(p in JUNK_DIRS for p in parts[:-1]):
        return True
    base = parts[-1]
    return base in JUNK_FILES or base.startswith("._")


def content_hash_of(files: dict[str, str]) -> str:
    """Stable fingerprint of a normalized tree: independent of zip tool, timestamps and top folder name."""
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(f"{rel}\0{files[rel]}\n".encode("utf-8"))
    return h.hexdigest()


# --------------------------------------------------------------------------- 1. zip guard
def _guard(zf: zipfile.ZipFile, limits: Limits) -> list[tuple[zipfile.ZipInfo, list[str]]]:
    infos = zf.infolist()
    if len(infos) > limits.max_entries:
        raise PackageError(f"ZIP has {len(infos)} entries; the limit is {limits.max_entries}.", "TOO_MANY_FILES")
    total = 0
    files = []
    for info in infos:
        parts = _entry_parts(info.filename)
        if not parts:
            continue
        if info.flag_bits & 0x1:
            raise PackageError("Password-protected (encrypted) ZIP files are not supported.", "ENCRYPTED")
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise PackageError(f"Symbolic links are not allowed in the ZIP: {info.filename!r}", "SYMLINK")
        if info.is_dir():
            continue
        total += info.file_size
        if total > limits.max_uncompressed_bytes:
            raise PackageError("ZIP expands to more than the allowed uncompressed size.", "TOO_LARGE")
        if info.file_size > 1024 * 1024 and info.compress_size > 0 \
                and info.file_size / info.compress_size > limits.max_ratio:
            raise PackageError(f"Suspicious compression ratio for {info.filename!r} (possible zip bomb).",
                               "ZIP_BOMB")
        files.append((info, parts))
    if not files:
        raise PackageError("The ZIP file is empty.", "EMPTY")
    return files


# --------------------------------------------------------------------------- 2. normalization
def _normalize(entries: list[tuple[zipfile.ZipInfo, list[str]]]):
    """Drop junk, strip a single top-level folder, drop rebuildable dependency folders."""
    dropped = {"os_junk": 0, "dependencies": 0}
    kept = []
    for info, parts in entries:
        if _is_junk(parts):
            dropped["os_junk"] += 1
        else:
            kept.append((info, parts))
    if not kept:
        raise PackageError("The ZIP only contains system files (e.g. __MACOSX, .DS_Store).", "EMPTY")

    tops = {parts[0] for _, parts in kept}
    if len(tops) == 1 and all(len(parts) > 1 for _, parts in kept):
        kept = [(info, parts[1:]) for info, parts in kept]

    root_files = {parts[0] for _, parts in kept if len(parts) == 1}
    all_paths = {"/".join(parts) for _, parts in kept}
    drop_node_modules = "package.json" in root_files
    drop_vendor = "composer.json" in root_files
    venv_roots = {d for d in ("venv", ".venv", "env") if f"{d}/pyvenv.cfg" in all_paths}

    result = []
    seen = set()
    for info, parts in kept:
        if (drop_node_modules and "node_modules" in parts[:-1]) \
                or (drop_vendor and parts[0] == "vendor" and len(parts) > 1) \
                or (parts[0] in venv_roots and len(parts) > 1):
            dropped["dependencies"] += 1
            continue
        rel = "/".join(parts)
        key = rel.lower()  # case-insensitive clash would break extraction on Windows/macOS
        if key in seen:
            raise PackageError(f"Duplicate path in ZIP (case-insensitive): {rel!r}", "DUPLICATE_PATH")
        seen.add(key)
        result.append((info, rel))
    if not result:
        raise PackageError("The ZIP contains no application files after removing dependency folders.", "EMPTY")
    return result, dropped


# --------------------------------------------------------------------------- 3. safe extraction
def _extract(zf, entries, dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    hashes: dict[str, str] = {}
    executables: set[str] = set()
    total = 0
    for info, rel in entries:
        target = (dest / rel).resolve()
        if not target.is_relative_to(dest_resolved):
            raise PackageError(f"Entry escapes the extraction folder: {rel!r}", "UNSAFE_PATH")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            written = 0
            with zf.open(info) as src, open(target, "wb") as out:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    written += len(chunk)
                    if written > info.file_size:
                        raise PackageError(f"Entry {rel!r} is larger than declared.", "ZIP_BOMB")
                    out.write(chunk)
                    h.update(chunk)
        except OSError as exc:
            raise PackageError(f"Cannot extract {rel!r}: {exc.strerror or exc}", "EXTRACT_FAILED") from exc
        except (zipfile.BadZipFile, EOFError) as exc:
            raise PackageError(f"Corrupted ZIP entry {rel!r}.", "CORRUPT") from exc
        hashes[rel] = h.hexdigest()
        total += written
        if (info.external_attr >> 16) & 0o111:
            executables.add(rel)
    return hashes, executables, total


# --------------------------------------------------------------------------- 4. detection & validation
def detect_type(paths: set[str]) -> str | None:
    if "artisan" in paths and "composer.json" in paths:
        return "laravel"
    if "wp-login.php" in paths and any(p.startswith("wp-includes/") for p in paths):
        return "wordpress"
    if "package.json" in paths:
        return "nodejs"
    if "requirements.txt" in paths and any(p.endswith(".py") for p in paths):
        return "flask"
    if "index.php" in paths:
        return "php"
    return None


def _check(name, status, message):
    return {"name": name, "status": status, "message": message}


def flask_module_file(entry_point: str) -> tuple[str, str]:
    module = entry_point.split(":", 1)[0]
    base = module.replace(".", "/")
    return f"{base}.py", f"{base}/__init__.py"


def _module_names(source: str) -> tuple[set[str], set[str]]:
    """Top-level variable/import names and function names of a Python module (static, never executed)."""
    import ast
    tree = ast.parse(source)
    names, functions = set(), set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
    return names, functions


def check_flask_entry(module_file: Path, entry_point: str) -> dict:
    return check_flask_entry_source(module_file.name, module_file.read_text(encoding="utf-8", errors="replace"),
                                    entry_point)


def check_flask_entry_in_artifact(artifact_path: str, entry_point: str) -> dict:
    """Same check against an already-uploaded package (used when the entry point changes in the config)."""
    if not _FLASK_ENTRY.match(entry_point or ""):
        return _check("Entry point object", "fail", f"Invalid entry point {entry_point!r}; expected 'module:app'.")
    with tarfile.open(artifact_path, "r:gz") as tar:
        names = set(tar.getnames())
        found = next((c for c in flask_module_file(entry_point) if c in names), None)
        if not found:
            return _check("Entry point object", "fail",
                          f"Module for '{entry_point}' not found in the uploaded package.")
        source = tar.extractfile(found).read().decode("utf-8", errors="replace")
    return check_flask_entry_source(Path(found).name, source, entry_point)


def check_flask_entry_source(filename: str, source: str, entry_point: str) -> dict:
    """Does `module:attr` (or `module:factory()`) exist? Catches the classic app-factory mismatch."""
    attr = entry_point.split(":", 1)[1]
    is_call = attr.endswith("()")
    attr = attr.removesuffix("()")
    try:
        names, functions = _module_names(source)
    except SyntaxError as exc:
        return _check("Entry point object", "fail", f"{filename} has a syntax error on line {exc.lineno}.")
    if is_call:
        ok = attr in functions or attr in names
        return _check("Entry point object", "pass" if ok else "fail",
                      f"Factory {attr}() found." if ok else f"No function {attr}() in {filename}.")
    if attr in names:
        return _check("Entry point object", "pass", f"'{attr}' is defined in {filename}.")
    if attr in functions:
        return _check("Entry point object", "fail",
                      f"'{attr}' is a function in {filename}. Use '{entry_point}()' as the entry point.")
    factory = next((f for f in ("create_app", "make_app", "get_app") if f in functions), None)
    module = entry_point.split(":", 1)[0]
    if factory:
        return _check("Entry point object", "fail",
                      f"{filename} has no top-level '{attr}' (it uses the application factory "
                      f"{factory}()). Set the entry point to '{module}:{factory}()'.")
    return _check("Entry point object", "warn",
                  f"Could not find a top-level '{attr}' in {filename}; Gunicorn may fail to load it.")


def validate(paths: set[str], staging: Path, app_type: str, entry_point: str | None) -> list[dict]:
    checks: list[dict] = []
    detected = detect_type(paths)
    if detected is None:
        checks.append(_check("Application type", "warn",
                             f"Could not recognise the project type; validating as '{app_type}'."))
    elif detected != app_type:
        checks.append(_check("Application type", "warn",
                             f"Files look like a '{detected}' project but '{app_type}' was selected."))
    else:
        checks.append(_check("Application type", "pass", f"Detected '{detected}'."))

    def require(path, label=None, hint=""):
        ok = path in paths or (path.endswith("/") and any(p.startswith(path) for p in paths))
        checks.append(_check(label or f"Required file {path}", "pass" if ok else "fail",
                             "Found." if ok else f"Missing {path}. {hint}".strip()))
        return ok

    if app_type == "php":
        require("index.php", hint="PHP apps need index.php in the project root.")
    elif app_type == "laravel":
        require("artisan", hint="Is this the Laravel project root?")
        require("composer.json")
        require("public/index.php")
        if "composer.lock" not in paths:
            checks.append(_check("composer.lock", "warn", "No composer.lock; dependency versions may differ."))
    elif app_type == "wordpress":
        require("wp-login.php", hint="Upload the full WordPress site folder.")
        require("wp-includes/version.php")
        require("wp-admin/")
        require("wp-content/")
    elif app_type == "flask":
        require("requirements.txt", hint="List your dependencies (including Flask) in requirements.txt.")
        ep = entry_point or "app:app"
        if not _FLASK_ENTRY.match(ep):
            checks.append(_check("Entry point", "fail", f"Invalid entry point {ep!r}; expected 'module:variable'."))
        else:
            candidates = flask_module_file(ep)
            found = next((c for c in candidates if c in paths), None)
            checks.append(_check(f"Entry point {ep}", "pass" if found else "fail",
                                 "Found." if found else f"Neither {candidates[0]} nor {candidates[1]} exists."))
            if found:
                checks.append(check_flask_entry(staging / found, ep))
        if "requirements.txt" in paths:
            reqs = (staging / "requirements.txt").read_text(encoding="utf-8", errors="replace").lower()
            if "flask" not in reqs:
                checks.append(_check("Flask dependency", "warn", "requirements.txt does not mention Flask."))
    elif app_type == "nodejs":
        if require("package.json"):
            try:
                pkg = json.loads((staging / "package.json").read_text(encoding="utf-8"))
                start = (pkg.get("scripts") or {}).get("start")
                main = pkg.get("main")
                fallback = next((f for f in ("server.js", "index.js", "app.js") if f in paths), None)
                if start or (main and main in paths) or fallback:
                    checks.append(_check("Start command", "pass",
                                         f"Using {'npm start' if start else (main if main in paths else fallback)}."))
                else:
                    checks.append(_check("Start command", "fail",
                                         "Add a \"start\" script or a \"main\" file to package.json."))
            except (ValueError, UnicodeDecodeError):
                checks.append(_check("package.json", "fail", "package.json is not valid JSON."))
        js_files = [p for p in paths if p.endswith((".js", ".mjs", ".cjs", ".ts")) and "/" not in p.strip("/")]
        uses_port = any("process.env.PORT" in (staging / p).read_text(encoding="utf-8", errors="ignore")
                        for p in js_files[:50])
        if js_files and not uses_port:
            checks.append(_check("Listening port", "warn",
                                 "No root-level file reads process.env.PORT; the app must listen on the "
                                 "configured application port."))

    if ".env" in paths:
        checks.append(_check(".env file", "warn",
                             "The ZIP contains a .env file. It will be replaced by the variables managed in "
                             "DeployEase — avoid shipping secrets inside the ZIP."))
    return checks


def summarize(checks: list[dict]) -> str:
    if any(c["status"] == "fail" for c in checks):
        return "Failed"
    if any(c["status"] == "warn" for c in checks):
        return "Warning"
    return "Passed"


# --------------------------------------------------------------------------- public API
def analyze(zip_path: Path, staging_dir: Path, app_type: str, entry_point: str | None = None,
            limits: Limits | None = None) -> Analysis:
    limits = limits or Limits()
    if app_type not in APP_TYPES:
        raise PackageError(f"Unsupported application type {app_type!r}.", "BAD_TYPE")
    with open(zip_path, "rb") as fh:
        magic = fh.read(4)
    if magic == b"PK\x05\x06":
        raise PackageError("The ZIP file is empty.", "EMPTY")
    if magic != b"PK\x03\x04":
        raise PackageError("The file is not a ZIP archive.", "NOT_A_ZIP")

    archive_sha256 = sha256_file(zip_path)
    size_bytes = zip_path.stat().st_size
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            entries = _guard(zf, limits)
            normalized, dropped = _normalize(entries)
            hashes, executables, total = _extract(zf, normalized, staging_dir)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise PackageError("The ZIP archive is corrupted.", "CORRUPT") from exc
    except PackageError:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise

    paths = set(hashes)
    checks = validate(paths, staging_dir, app_type, entry_point)
    report = {
        "status": summarize(checks),
        "detected_type": detect_type(paths),
        "checks": checks,
        "stats": {"files": len(hashes), "bytes": total, "dropped": dropped},
    }
    return Analysis(archive_sha256=archive_sha256, size_bytes=size_bytes, content_hash=content_hash_of(hashes),
                    file_count=len(hashes), total_bytes=total, detected_type=report["detected_type"],
                    report=report, staging_dir=staging_dir, files=hashes, executables=executables)


def build_artifact(analysis: Analysis, artifact_path: Path) -> str:
    """Deterministic tar.gz of the normalized tree. Returns its SHA-256."""
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    with open(artifact_path, "wb") as raw, \
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel in sorted(analysis.files):
            src = analysis.staging_dir / rel
            info = tarfile.TarInfo(name=rel)
            info.size = src.stat().st_size
            info.mtime = 0
            info.mode = 0o755 if rel in analysis.executables or rel == "artisan" else 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            with open(src, "rb") as fh:
                tar.addfile(info, fh)
    return sha256_file(artifact_path)
