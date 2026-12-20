"""Duplicate project detection — architecture §10 (three checkpoints + MySQL unique index)."""
import hashlib

from app.models import PackageStatus, SourcePackage

from .conftest import FLASK_FILES, create_application, login, logout, make_zip, register, upload


def test_upload_accepts_valid_zip(logged_in):
    app_id = create_application(logged_in)
    resp = upload(logged_in, app_id, make_zip(FLASK_FILES))
    assert resp.status_code == 201, resp.json
    assert resp.json["validation_status"] == "Passed"
    pkg = SourcePackage.query.one()
    assert pkg.status == PackageStatus.ACCEPTED and pkg.dedupe_key == pkg.content_hash
    assert pkg.artifact_path and pkg.artifact_sha256


def test_precheck_blocks_identical_file_before_upload(logged_in):
    app_id = create_application(logged_in)
    data = make_zip(FLASK_FILES)
    upload(logged_in, app_id, data)
    resp = logged_in.post("/api/packages/precheck", json={"archive_sha256": hashlib.sha256(data).hexdigest(),
                                                          "size": len(data), "application_id": app_id})
    assert resp.status_code == 409
    assert resp.json["error"]["code"] == "DUPLICATE_PACKAGE"
    assert resp.json["error"]["details"]["package_id"]


def test_precheck_allows_new_project(logged_in):
    app_id = create_application(logged_in)
    resp = logged_in.post("/api/packages/precheck", json={"archive_sha256": "a" * 64, "size": 10,
                                                          "application_id": app_id})
    assert resp.status_code == 200


def test_rezipped_project_blocked_after_extraction(logged_in):
    app_id = create_application(logged_in)
    upload(logged_in, app_id, make_zip(FLASK_FILES))
    other_app = create_application(logged_in, "Copy")
    rezipped = make_zip({f"renamed-folder/{k}": v for k, v in FLASK_FILES.items()}, date=(2023, 3, 3, 3, 3, 3))
    resp = upload(logged_in, other_app, rezipped)
    assert resp.status_code == 409
    assert SourcePackage.query.count() == 1


def test_changed_project_is_a_new_version(logged_in):
    app_id = create_application(logged_in)
    upload(logged_in, app_id, make_zip(FLASK_FILES))
    resp = upload(logged_in, app_id, make_zip({**FLASK_FILES, "app.py": FLASK_FILES["app.py"] + "# v2\n"}))
    assert resp.status_code == 201
    assert SourcePackage.query.count() == 2


def test_other_user_gets_generic_message(client):
    register(client, "admin@example.com")
    register(client, "alice@example.com")
    register(client, "bob@example.com")
    login(client, "alice@example.com")
    upload(client, create_application(client, "Alice"), make_zip(FLASK_FILES))
    logout(client)
    login(client, "bob@example.com")
    resp = upload(client, create_application(client, "Bob"), make_zip(FLASK_FILES))
    assert resp.status_code == 409
    assert resp.json["error"]["details"] == {}
    assert "Alice" not in resp.json["error"]["message"]


def test_failed_validation_does_not_hold_the_slot(logged_in):
    app_id = create_application(logged_in)
    broken = make_zip({"requirements.txt": "flask", "main.py": "x"})
    resp = upload(logged_in, app_id, broken)
    assert resp.status_code == 422
    pkg = SourcePackage.query.one()
    assert pkg.status == PackageStatus.REJECTED and pkg.dedupe_key is None
    # Uploading the same broken ZIP again is not reported as a duplicate.
    assert upload(logged_in, app_id, broken).status_code == 422


def test_unsafe_zip_returns_400(logged_in):
    app_id = create_application(logged_in)
    resp = upload(logged_in, app_id, make_zip({**FLASK_FILES, "../escape.py": "x"}))
    assert resp.status_code == 400 and resp.json["error"]["code"] == "UNSAFE_PATH"


def test_database_unique_index_enforces_dedupe(app, logged_in):
    """Even if the application-level check were bypassed, the UNIQUE index rejects a second copy."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.extensions import db
    app_id = create_application(logged_in)
    upload(logged_in, app_id, make_zip(FLASK_FILES))
    first = SourcePackage.query.one()
    db.session.add(SourcePackage(application_id=app_id, uploaded_by=first.uploaded_by, original_filename="x.zip",
                                 size_bytes=1, archive_sha256="b" * 64, content_hash=first.content_hash,
                                 dedupe_key=first.dedupe_key, validation_status="Passed"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
