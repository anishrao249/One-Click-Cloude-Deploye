import zipfile

import pytest

from app.services import packaging
from app.services.packaging import PackageError

from .conftest import FLASK_FILES, make_zip


def analyze(tmp_path, data: bytes, app_type="flask", entry="app:app", name="p"):
    path = tmp_path / f"{name}.zip"
    path.write_bytes(data)
    return packaging.analyze(path, tmp_path / f"staging-{name}", app_type, entry)


def test_valid_flask_project_passes(tmp_path):
    a = analyze(tmp_path, make_zip(FLASK_FILES))
    assert a.validation_status == "Passed"
    assert a.detected_type == "flask"
    assert a.file_count == 3


def test_content_hash_is_stable_across_rezipping(tmp_path):
    plain = analyze(tmp_path, make_zip(FLASK_FILES), name="a").content_hash
    with_folder = analyze(tmp_path, make_zip({f"my-project/{k}": v for k, v in FLASK_FILES.items()}),
                          name="b").content_hash
    mac = analyze(tmp_path, make_zip({**{f"proj/{k}": v for k, v in FLASK_FILES.items()},
                                      "__MACOSX/proj/._app.py": "x", "proj/.DS_Store": "x"}), name="c").content_hash
    stored = analyze(tmp_path, make_zip(FLASK_FILES, compression=zipfile.ZIP_STORED, date=(2020, 5, 5, 1, 2, 3)),
                     name="d").content_hash
    assert plain == with_folder == mac == stored


def test_dependency_folders_are_ignored_for_node(tmp_path):
    files = {"package.json": '{"scripts": {"start": "node server.js"}}',
             "server.js": "require('http').createServer().listen(process.env.PORT)"}
    without = analyze(tmp_path, make_zip(files), "nodejs", None, name="a")
    with_modules = analyze(tmp_path, make_zip({**files, "node_modules/x/index.js": "module.exports=1"}), "nodejs",
                           None, name="b")
    assert without.content_hash == with_modules.content_hash
    assert with_modules.report["stats"]["dropped"]["dependencies"] == 1
    assert without.validation_status == "Passed"


def test_changed_file_changes_hash(tmp_path):
    a = analyze(tmp_path, make_zip(FLASK_FILES), name="a")
    b = analyze(tmp_path, make_zip({**FLASK_FILES, "app.py": FLASK_FILES["app.py"] + "# v2\n"}), name="b")
    assert a.content_hash != b.content_hash


@pytest.mark.parametrize("name", ["../evil.py", "a/../../evil.py", "/etc/passwd", "C:/Windows/evil.py",
                                  "..\\evil.py"])
def test_path_traversal_rejected(tmp_path, name):
    with pytest.raises(PackageError) as err:
        analyze(tmp_path, make_zip({**FLASK_FILES, name: "x"}))
    assert err.value.code == "UNSAFE_PATH"
    assert not (tmp_path / "evil.py").exists()


def test_symlink_rejected(tmp_path):
    with pytest.raises(PackageError) as err:
        analyze(tmp_path, make_zip(FLASK_FILES, symlinks={"link": "/etc/passwd"}))
    assert err.value.code == "SYMLINK"


def test_zip_bomb_rejected(tmp_path):
    with pytest.raises(PackageError) as err:
        analyze(tmp_path, make_zip({**FLASK_FILES, "zeros.bin": b"\0" * (5 * 1024 * 1024)}))
    assert err.value.code == "ZIP_BOMB"


def test_uncompressed_limit(tmp_path):
    path = tmp_path / "big.zip"
    path.write_bytes(make_zip({**FLASK_FILES, "data.txt": "a" * 5000}))
    with pytest.raises(PackageError) as err:
        packaging.analyze(path, tmp_path / "s", "flask", "app:app", packaging.Limits(max_uncompressed_bytes=1000))
    assert err.value.code == "TOO_LARGE"


def test_not_a_zip_and_empty_zip(tmp_path):
    with pytest.raises(PackageError) as err:
        analyze(tmp_path, b"this is not a zip")
    assert err.value.code == "NOT_A_ZIP"
    with pytest.raises(PackageError) as err:
        analyze(tmp_path, make_zip({}), name="empty")
    assert err.value.code == "EMPTY"


def test_missing_entry_point_fails_validation(tmp_path):
    a = analyze(tmp_path, make_zip({"requirements.txt": "flask", "main.py": "print(1)"}), entry="app:app")
    assert a.validation_status == "Failed"
    assert any(c["status"] == "fail" and "Entry point" in c["name"] for c in a.report["checks"])


FACTORY_APP = ("from flask import Flask\n\ndef create_app():\n    app = Flask(__name__)\n    return app\n\n"
               "if __name__ == '__main__':\n    create_app().run()\n")


def test_app_factory_with_wrong_entry_point_fails_with_hint(tmp_path):
    a = analyze(tmp_path, make_zip({"app.py": FACTORY_APP, "requirements.txt": "flask"}), entry="app:app")
    check = next(c for c in a.report["checks"] if c["name"] == "Entry point object")
    assert check["status"] == "fail" and "app:create_app()" in check["message"]


def test_app_factory_entry_point_passes(tmp_path):
    a = analyze(tmp_path, make_zip({"app.py": FACTORY_APP, "requirements.txt": "flask"}), entry="app:create_app()")
    assert a.validation_status == "Passed"


def test_entry_point_checked_inside_stored_artifact(tmp_path):
    a = analyze(tmp_path, make_zip({"app.py": FACTORY_APP, "requirements.txt": "flask"}), entry="app:create_app()")
    artifact = tmp_path / "release.tar.gz"
    packaging.build_artifact(a, artifact)
    assert packaging.check_flask_entry_in_artifact(str(artifact), "app:create_app()")["status"] == "pass"
    assert packaging.check_flask_entry_in_artifact(str(artifact), "app:app")["status"] == "fail"
    assert packaging.check_flask_entry_in_artifact(str(artifact), "wsgi:app")["status"] == "fail"


def test_imported_app_object_counts(tmp_path):
    files = {"wsgi.py": "from myapp import app\n", "myapp.py": "from flask import Flask\napp = Flask(__name__)\n",
             "requirements.txt": "flask"}
    assert analyze(tmp_path, make_zip(files), entry="wsgi:app").validation_status == "Passed"


def test_php_without_index_fails_and_type_mismatch_warns(tmp_path):
    assert analyze(tmp_path, make_zip({"about.php": "<?php"}), "php", None, name="a").validation_status == "Failed"
    warn = analyze(tmp_path, make_zip(FLASK_FILES), "php", None, name="b")
    assert any(c["name"] == "Application type" and c["status"] == "warn" for c in warn.report["checks"])


def test_env_file_in_zip_warns(tmp_path):
    a = analyze(tmp_path, make_zip({**FLASK_FILES, ".env": "SECRET=1"}))
    assert a.validation_status == "Warning"


def test_artifact_is_deterministic(tmp_path):
    a = analyze(tmp_path, make_zip(FLASK_FILES), name="a")
    b = analyze(tmp_path, make_zip(FLASK_FILES, date=(2021, 1, 1, 0, 0, 0)), name="b")
    assert packaging.build_artifact(a, tmp_path / "1.tar.gz") == packaging.build_artifact(b, tmp_path / "2.tar.gz")
