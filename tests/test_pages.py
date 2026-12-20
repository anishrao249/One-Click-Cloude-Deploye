"""Every page renders for a logged-in admin (catches template errors)."""
import json
import re

from app.extensions import db
from app.models import AwsConnection, User
from app.services.crypto import encrypt

from .conftest import FLASK_FILES, create_application, make_zip, upload


def test_all_pages_render(logged_in, tmp_path):
    client = logged_in
    user = User.query.one()
    conn = AwsConnection(user_id=user.id, name="c", access_key_id_enc=encrypt("AKIAIOSFODNN7EXAMPLE"),
                         secret_access_key_enc=encrypt("x" * 40), access_key_last4="MPLE",
                         default_region="us-east-1", key_pair_name="k", pem_path=str(tmp_path / "k.pem"))
    db.session.add(conn)
    db.session.commit()
    app_id = create_application(client)
    upload(client, app_id, make_zip(FLASK_FILES))
    for url in ["/", "/?range=today", "/applications", "/applications/new", f"/applications/{app_id}",
                f"/applications/{app_id}/edit", "/deployments", "/aws/connections", "/aws/connections/new",
                f"/aws/connections/{conn.id}", f"/aws/connections/{conn.id}/edit", "/notifications", "/activity",
                "/admin/users", "/admin/templates"]:
        resp = client.get(url)
        assert resp.status_code == 200, url
    page = client.get(f"/applications/{app_id}").get_data(as_text=True)
    data = json.loads(re.search(r'<script type="application/json" id="config-data">(.*?)</script>', page, re.S)[1])
    assert data["defaults"]["aws"]["connection_id"] == conn.id
    assert data["meta_url"].endswith("/__ID__/meta")


def test_secret_never_rendered(logged_in, tmp_path):
    user = User.query.one()
    secret = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    conn = AwsConnection(user_id=user.id, name="c", access_key_id_enc=encrypt("AKIAIOSFODNN7EXAMPLE"),
                         secret_access_key_enc=encrypt(secret), access_key_last4="MPLE",
                         default_region="us-east-1", key_pair_name="k", pem_path="C:/k.pem")
    db.session.add(conn)
    db.session.commit()
    for url in [f"/aws/connections/{conn.id}", f"/aws/connections/{conn.id}/edit", "/aws/connections"]:
        body = logged_in.get(url).get_data(as_text=True)
        assert secret not in body and "AKIAIOSFODNN7EXAMPLE" not in body
