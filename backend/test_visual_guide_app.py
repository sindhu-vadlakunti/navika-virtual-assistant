"""Visual Guidance headset app: APK identity and the install/upgrade decision."""
import shutil
from pathlib import Path

import pytest

import visual_guide_app

CAST_APK = Path(__file__).resolve().parent.parent / "Tools" / "quest-cast" / "navika-cast.apk"


def test_reads_identity_from_binary_manifest():
    # Same values aapt2 reports for this APK (Tools/quest-cast/navika-cast.json).
    assert visual_guide_app.read_manifest(CAST_APK) == {
        "package": "com.navika.cast", "version_code": 1, "version_name": "0.1.0", "min_sdk": 32}


def test_bundle_refuses_a_different_package(tmp_path, monkeypatch):
    shutil.copy(CAST_APK, tmp_path / "other.apk")
    monkeypatch.setattr(visual_guide_app, "APK_DIR", tmp_path)
    app = visual_guide_app.bundle()
    assert app["available"] is False and app["code"] == "wrong_package"
    monkeypatch.setattr(visual_guide_app, "PACKAGE", "com.navika.cast")
    app = visual_guide_app.bundle()
    assert app["available"] is True and app["version_code"] == 1 and len(app["sha256"]) == 64


def test_bundle_reports_an_empty_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(visual_guide_app, "APK_DIR", tmp_path)
    assert visual_guide_app.bundle()["code"] == "apk_missing"


APP = {"available": True, "version_code": 3, "version_name": "0.3", "sha256": "a" * 64}


@pytest.mark.parametrize("installed, action", [
    (None, "connect"),
    ({"installed": False}, "install"),
    ({"installed": True, "version_code": 2, "version_name": "0.2", "sha256": "b" * 64}, "upgrade"),
    ({"installed": True, "version_code": 3, "version_name": "0.3", "sha256": "a" * 64}, "up_to_date"),
    # A Unity rebuild that kept its Bundle Version Code is a different build, not "up to date".
    ({"installed": True, "version_code": 3, "version_name": "0.3", "sha256": "b" * 64}, "reinstall"),
    ({"installed": True, "version_code": 4, "version_name": "0.4", "sha256": "b" * 64}, "downgrade"),
])
def test_next_action_compares_version_code_and_build(installed, action):
    assert visual_guide_app._compare(APP, installed)["action"] == action
