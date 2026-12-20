import io
import os
import zipfile

import pytest

os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

from app import create_app  # noqa: E402
from app.config import TestConfig  # noqa: E402
from app.extensions import db  # noqa: E402
from app.services.templates import sync_to_db  # noqa: E402


@pytest.fixture
def app(tmp_path):
    class Cfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}"
        STORAGE_DIR = tmp_path / "storage"
        HEALTH_CHECK_TIMEOUT_SECONDS = 1
        SSH_CONNECT_TIMEOUT_SECONDS = 1

    application = create_app(Cfg)
    with application.app_context():
        db.create_all()
        sync_to_db()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, email="dev@example.com", name="Dev", password="Password123!"):
    return client.post("/register", data={"name": name, "email": email, "password": password,
                                          "confirm_password": password})


def login(client, email="dev@example.com", password="Password123!"):
    return client.post("/login", data={"email": email, "password": password})


def logout(client):
    return client.post("/logout")


@pytest.fixture
def logged_in(client):
    register(client)
    login(client)
    return client


def make_zip(files: dict[str, bytes | str], *, symlinks: dict[str, str] | None = None,
             compression=zipfile.ZIP_DEFLATED, date=(2024, 1, 1, 0, 0, 0)) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as zf:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=date)
            info.compress_type = compression
            zf.writestr(info, content if isinstance(content, bytes) else content.encode())
        for name, target in (symlinks or {}).items():
            info = zipfile.ZipInfo(name, date_time=date)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, target)
    return buf.getvalue()


FLASK_FILES = {
    "app.py": "from flask import Flask\napp = Flask(__name__)\n\n@app.get('/')\ndef index():\n    return 'hi'\n",
    "requirements.txt": "flask\n",
    "templates/index.html": "<h1>hi</h1>",
}


def create_application(client, name="Demo API", app_type="flask", port=8000):
    resp = client.post("/applications/new", data={"app_name": name, "deployment_type": app_type,
                                                  "application_port": port, "entry_point": "app:app",
                                                  "health_check_path": "/"})
    assert resp.status_code == 302, resp.data
    return int(resp.headers["Location"].rstrip("/").split("/")[-1])


def upload(client, app_id, data: bytes, filename="project.zip"):
    return client.post(f"/api/applications/{app_id}/packages",
                       data={"file": (io.BytesIO(data), filename)}, content_type="multipart/form-data")
