"""Verify API authentication (401 JSON), CSRF enforcement (400 JSON), and database/ layout."""
import io
import re

from app import create_app
from app.config import Config, TestConfig
from app.extensions import db

from .conftest import create_application, login, make_zip, register, FLASK_FILES


def _csrf_token(client, path="/login") -> str:
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'<meta name="csrf-token" content="([^"]+)">', html)
    assert m, "csrf-token meta tag missing"
    return m.group(1)


def test_default_database_path_in_database_folder():
    assert Config.SQLALCHEMY_DATABASE_URI.endswith("/database/deployease.sqlite") or Config.SQLALCHEMY_DATABASE_URI.startswith("mysql")
    assert Config.DATABASE_DIR.name == "database"


def test_auto_init_db_without_migrations(tmp_path):
    class FreshCfg(Config):
        TESTING = False
        SECRET_KEY = "test-secret"
        FERNET_KEYS = "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg="
        DATABASE_DIR = tmp_path / "database"
        STORAGE_DIR = tmp_path / "storage"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'database' / 'fresh.sqlite').as_posix()}"
        WTF_CSRF_ENABLED = True

    fresh_app = create_app(FreshCfg)
    assert (tmp_path / "database" / "fresh.sqlite").exists()
    with fresh_app.app_context():
        from app.models import DeploymentTemplate
        assert DeploymentTemplate.query.count() == 5


def test_unauthenticated_api_returns_401_json(client):
    for method, url in [
        ("GET", "/api/aws/connections/1/meta"),
        ("GET", "/api/deployments/1"),
        ("GET", "/api/deployments/1/logs"),
        ("POST", "/api/packages/precheck"),
        ("POST", "/api/applications/1/packages"),
        ("POST", "/api/applications/1/config"),
        ("POST", "/api/applications/1/deployments"),
    ]:
        resp = client.open(url, method=method, json={} if method == "POST" else None)
        assert resp.status_code == 401, (method, url, resp.status_code)
        assert resp.json["error"]["code"] == "UNAUTHORIZED"


def test_csrf_enforced_on_mutating_api_endpoints(tmp_path):
    class CsrfCfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'csrf.sqlite').as_posix()}"
        STORAGE_DIR = tmp_path / "storage"
        WTF_CSRF_ENABLED = True

    csrf_app = create_app(CsrfCfg)
    with csrf_app.app_context():
        db.create_all()
        from app.services.templates import sync_to_db
        sync_to_db()

    c = csrf_app.test_client()
    token = _csrf_token(c, "/register")
    r = c.post("/register", data={"name": "Admin", "email": "admin@example.com",
                                  "password": "Password123!", "confirm_password": "Password123!",
                                  "csrf_token": token})
    assert r.status_code == 302
    login_token = _csrf_token(c, "/login")
    r = c.post("/login", data={"email": "admin@example.com", "password": "Password123!", "csrf_token": login_token})
    assert r.status_code == 302

    # Missing CSRF token must be blocked with 400 JSON on all mutating API endpoints
    for url in [
        "/api/packages/precheck",
        "/api/applications/1/packages",
        "/api/applications/1/config",
        "/api/applications/1/deployments",
    ]:
        resp = c.post(url, json={"archive_sha256": "0" * 64, "size": 10, "application_id": 1})
        assert resp.status_code == 400, (url, resp.status_code)
        assert resp.json["error"]["code"] == "CSRF_ERROR"

    # With valid X-CSRFToken header, precheck proceeds past CSRF (returns 404 for missing app, not CSRF_ERROR)
    api_token = _csrf_token(c, "/")
    resp = c.post("/api/packages/precheck",
                  json={"archive_sha256": "0" * 64, "size": 10, "application_id": 999},
                  headers={"X-CSRFToken": api_token})
    assert resp.status_code == 404


def test_malformed_ids_and_size_return_400(logged_in):
    app_id = create_application(logged_in)
    r1 = logged_in.post("/api/packages/precheck",
                        json={"archive_sha256": "0" * 64, "size": "abc", "application_id": app_id})
    assert r1.status_code == 400 and r1.json["error"]["code"] == "BAD_REQUEST"
    r2 = logged_in.post(f"/api/applications/{app_id}/deployments", json={"package_id": "not-an-int"})
    assert r2.status_code == 400 and r2.json["error"]["code"] == "BAD_REQUEST"


def test_theme_toggle_and_demo1_shell_rendered(logged_in):
    html = logged_in.get("/").get_data(as_text=True)
    assert "data-theme-toggle" in html
    assert "js/theme.js" in html
    assert "de-rail" in html
    assert "de-topbar" in html
    assert "de-kpi-grid" in html
    # Notification bell icon removed from topbar, exact Demo 1 SVG icons used in vertical rail
    assert "bi-bell" not in html
    assert 'data-icon-sun' in html and 'data-icon-moon' in html
    assert "M12 2L3 7v10l9 5 9-5V7l-9-5z" in html
    login_html = logged_in.post("/logout", follow_redirects=True).get_data(as_text=True)
    assert "data-theme-toggle" in login_html
