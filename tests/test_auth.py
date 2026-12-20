from app.models import Role, User

from .conftest import create_application, login, logout, register


def test_first_user_is_admin_then_developers(client, app):
    register(client, "admin@example.com")
    register(client, "dev2@example.com")
    assert User.query.filter_by(email="admin@example.com").one().role == Role.ADMIN
    assert User.query.filter_by(email="dev2@example.com").one().role == Role.DEVELOPER


def test_duplicate_email_rejected(client):
    register(client)
    resp = register(client)
    assert b"already exists" in resp.data


def test_weak_password_rejected(client):
    resp = register(client, password="short")
    assert resp.status_code == 200 and User.query.count() == 0


def test_login_and_invalid_credentials(client):
    register(client)
    assert b"Invalid credentials" in login(client, password="wrong-password1").data
    resp = login(client)
    assert resp.status_code == 302
    assert client.get("/").status_code == 200


def test_pages_require_login(client):
    resp = client.get("/applications")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]


def test_developer_cannot_open_admin_pages(client):
    register(client, "admin@example.com")
    register(client, "dev@example.com")
    login(client, "dev@example.com")
    assert client.get("/admin/users").status_code == 403


def test_users_cannot_see_each_others_applications(client):
    register(client, "admin@example.com")
    register(client, "alice@example.com")
    register(client, "bob@example.com")
    login(client, "alice@example.com")
    app_id = create_application(client, "Alice App")
    logout(client)
    login(client, "bob@example.com")
    assert client.get(f"/applications/{app_id}").status_code == 404
    assert client.post(f"/api/applications/{app_id}/deployments", json={}).status_code == 404


def test_security_headers(client):
    resp = client.get("/login")
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["X-Frame-Options"] == "DENY"
