"""Persistent Quest trust and explicit, recoverable policy changes; isolated stores."""
import hashlib
import json
import time

import pytest

import auth
import audit_log
import runtime_security as security
import sessions


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(auth, "SUPERADMIN_FILE", tmp_path / "company.json")
    monkeypatch.setattr(security, "DEVICES_FILE", tmp_path / "devices.json")
    monkeypatch.setattr(audit_log, "LOG_FILE", tmp_path / "audit.jsonl")
    auth.add_user("fixture", "owner", "fixture-password", "Owner", role="admin")
    return tmp_path


def test_default_trust_survives_time_and_browser_session_loss(store, monkeypatch):
    token, expiry = security.issue_device("quest", "owner")
    assert expiry is None
    original = security.DEVICES_FILE.read_bytes()
    future = time.time() + 365 * 24 * 3600
    monkeypatch.setattr(security.time, "time", lambda: future)
    sessions._sessions.clear()
    assert sessions.get_session(token)["device_id"] == "quest"
    assert security.DEVICES_FILE.read_bytes() == original
    # A fresh read from disk, rather than a browser/session cache, resolves trust.
    assert security._devices()[hashlib.sha256(token.encode()).hexdigest()]["persistent"] is True


def test_explicit_temporary_credential_still_expires(store, monkeypatch):
    token, expiry = security.issue_device("borrowed-quest", "owner", hours=12)
    assert security.device_session(token)
    monkeypatch.setattr(security.time, "time", lambda: expiry + 1)
    assert security.device_session(token) is None


def test_persistent_trust_is_revocable(store):
    token, _ = security.issue_device("quest", "owner")
    security.revoke_device("quest")
    assert security.device_session(token) is None


def test_reissue_replaces_old_trust(store):
    old, _ = security.issue_device("quest", "owner")
    new, _ = security.issue_device("quest", "owner")
    assert security.device_session(old) is None
    assert security.device_session(new)


def test_persistent_device_cannot_outlive_issuer_approval(store):
    token, _ = security.issue_device("quest", "owner")
    auth.add_user("fixture", "backup", "fixture-password", "Backup", role="admin")
    auth.update_user_account("fixture", "owner", "Owner", "user")
    assert security.device_session(token) is None


def test_legacy_temporary_store_is_not_silently_promoted(store, monkeypatch):
    token, expiry = security.issue_device("quest", "owner", hours=12)
    data = json.loads(security.DEVICES_FILE.read_text())
    data["devices"][hashlib.sha256(token.encode()).hexdigest()].pop("persistent")
    security.atomic_json(security.DEVICES_FILE, data)
    original = security.DEVICES_FILE.read_bytes()
    assert security.device_session(token)
    monkeypatch.setattr(security.time, "time", lambda: expiry + 1)
    assert security.device_session(token) is None
    assert security.DEVICES_FILE.read_bytes() == original


def test_explicit_trust_change_backs_up_bytes_and_retains_existing_token(store, monkeypatch):
    token, _ = security.issue_device("quest", "owner", hours=12)
    other, _ = security.issue_device("other", "owner", hours=2)
    original = security.DEVICES_FILE.read_bytes()
    other_digest = hashlib.sha256(other.encode()).hexdigest()
    old_other = json.loads(original)["devices"][other_digest]
    backup = security.trust_existing_device("quest", store / "backups")
    assert backup.read_bytes() == original
    assert json.loads(security.DEVICES_FILE.read_text())["devices"][other_digest] == old_other
    future = time.time() + 13 * 3600
    monkeypatch.setattr(security.time, "time", lambda: future)
    assert security.device_session(token)["persistent"] is True
    assert security.device_session(other) is None
    assert security.trust_existing_device("quest", store / "backups") is None


@pytest.mark.parametrize("failure", ["backup", "commit"])
def test_failed_trust_change_preserves_original_and_supports_retry(store, monkeypatch, failure):
    security.issue_device("quest", "owner", hours=12)
    original = security.DEVICES_FILE.read_bytes()
    function = "restrict_file" if failure == "backup" else "atomic_json"
    with monkeypatch.context() as patcher:
        patcher.setattr(security, function, lambda *a, **kw: (_ for _ in ()).throw(OSError("injected")))
        with pytest.raises(OSError):
            security.trust_existing_device("quest", store / "backups")
    assert security.DEVICES_FILE.read_bytes() == original
    backup = security.trust_existing_device("quest", store / "backups")
    assert backup.read_bytes() == original


def test_expired_device_cannot_be_locally_promoted(store, monkeypatch):
    _, expiry = security.issue_device("quest", "owner", hours=12)
    original = security.DEVICES_FILE.read_bytes()
    monkeypatch.setattr(security.time, "time", lambda: expiry + 1)
    with pytest.raises(ValueError, match="Expired"):
        security.trust_existing_device("quest", store / "backups")
    assert security.DEVICES_FILE.read_bytes() == original


@pytest.mark.parametrize("persistent", [None, "true", 1, False])
def test_null_expiry_requires_explicit_boolean_trust(store, persistent):
    token, _ = security.issue_device("quest", "owner")
    data = json.loads(security.DEVICES_FILE.read_text())
    data["devices"][hashlib.sha256(token.encode()).hexdigest()]["persistent"] = persistent
    security.atomic_json(security.DEVICES_FILE, data)
    assert security.device_session(token) is None


def test_explicit_device_trust_cli_never_changes_or_prompts_for_company_password(store, monkeypatch):
    import audit_log
    import provision_security
    import sys
    token, _ = security.issue_device("quest", "owner", hours=12)
    monkeypatch.setattr(audit_log, "LOG_FILE", store / "audit.jsonl")
    monkeypatch.setattr(sys, "argv", ["provision_security.py", "--trust-device", "quest", "--backup-dir", str(store / "backups")])
    monkeypatch.setattr(provision_security.getpass, "getpass", lambda *a: (_ for _ in ()).throw(AssertionError("Company provisioning was entered")))
    provision_security.main()
    assert not auth.SUPERADMIN_FILE.exists()
    assert security.device_session(token)["expires_at"] is None


def test_admin_pair_api_defaults_to_trust_and_can_issue_an_explicit_timed_lease(store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    principal = lambda: {"username": "owner", "role": "admin"}
    app.include_router(security.create_router(principal, principal))
    with TestClient(app) as client:
        trusted = client.post("/security/devices", json={"device_id": "quest"})
        assert trusted.status_code == 200
        assert trusted.json()["persistent"] is True
        assert trusted.json()["expires_at"] is None
        timed = client.post("/security/devices", json={"device_id": "borrowed", "hours": 12})
        assert timed.status_code == 200
        assert timed.json()["persistent"] is False
        assert timed.json()["expires_at"] > time.time()
