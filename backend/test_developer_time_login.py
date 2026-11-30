"""The opt-in server-clock fallback only authenticates Platform Admin."""
import time
import pytest
import auth
import settings_store
from test_phase1_security import isolated


def _epoch(hour=10, minute=15, second=30):
    return time.mktime((2026, 10, 27, hour, minute, second, 0, 0, -1))


def _enabled(monkeypatch, value="true"):
    monkeypatch.setenv("NAVIKA_DEV_TIME_PASSWORD", value)
    auth._failed_attempts.clear()


def test_current_and_previous_server_local_minute_authenticate(isolated, monkeypatch):
    _enabled(monkeypatch)
    auth.provision_superadmin("PlatformAdmin", "fixed-company-password-2036")
    instant = _epoch()
    monkeypatch.setattr(auth.time, "time", lambda: instant)
    current, previous = auth._dev_time_password_candidates(instant)
    assert auth.verify_login("PlatformAdmin", current.decode(), "admin").success
    assert auth.verify_login("PlatformAdmin", previous.decode(), "admin").success
    assert auth.verify_login("PlatformAdmin", "wrong", "admin").success is False


def test_two_minute_old_wrong_and_disabled_clock_password_fail(isolated, monkeypatch):
    auth.provision_superadmin("PlatformAdmin", "fixed-company-password-2036")
    instant = _epoch()
    monkeypatch.setattr(auth.time, "time", lambda: instant)
    old = auth._dev_time_password_candidates(instant - 120)[0].decode()
    _enabled(monkeypatch)
    assert not auth.verify_login("PlatformAdmin", old, "admin").success
    assert not auth.verify_login("PlatformAdmin", "incorrect", "admin").success
    monkeypatch.setenv("NAVIKA_DEV_TIME_PASSWORD", "off")
    auth._failed_attempts.clear()
    assert not auth.verify_login("PlatformAdmin", auth._dev_time_password_candidates(instant)[0].decode(), "admin").success
    assert auth.verify_login("PlatformAdmin", "fixed-company-password-2036", "admin").success


def test_platform_clock_attempts_share_existing_lockout(isolated, monkeypatch):
    _enabled(monkeypatch)
    auth.provision_superadmin("PlatformAdmin", "fixed-company-password-2036")
    instant = _epoch()
    monkeypatch.setattr(auth.time, "time", lambda: instant)
    monkeypatch.setattr(settings_store, "get", lambda key, default=None: 2 if key == "lockout_threshold" else 15)
    assert not auth.verify_login("PlatformAdmin", "bad-one", "admin").success
    assert not auth.verify_login("PlatformAdmin", "bad-two", "admin").success
    valid = auth._dev_time_password_candidates(instant)[0].decode()
    result = auth.verify_login("PlatformAdmin", valid, "admin")
    assert not result.success and "Too many failed" in result.message


@pytest.mark.parametrize("role", ["admin", "user"])
def test_ordinary_authentication_unchanged(isolated, monkeypatch, role):
    monkeypatch.setenv("NAVIKA_DEV_TIME_PASSWORD", "true")
    auth.add_user("fixture", "operator", "ordinary-password", "Operator", role=role)
    before = auth.USERS_FILE.read_bytes()
    assert auth.verify_login("operator", "ordinary-password", role).success
    assert not auth.verify_login("operator", "Edgeforce@5101", role).success
    assert auth.USERS_FILE.read_bytes() == before


def test_ship_superadmin_authentication_remains_separate(isolated, monkeypatch):
    monkeypatch.setenv("NAVIKA_DEV_TIME_PASSWORD", "true")
    monkeypatch.setattr(auth, "_load_users", lambda: [{"username":"superadmin","password":auth._hash_password("ship-password"),"role":"ship_superadmin"}])
    assert auth.verify_login("superadmin", "ship-password", "admin").success
    assert not auth.verify_login("superadmin", auth._dev_time_password_candidates()[0].decode(), "admin").success


def test_retired_setting_is_not_offered_or_accepted(isolated):
    assert "platform_time_login" not in {item["key"] for item in settings_store.schema()}
    with pytest.raises(ValueError, match="Unknown setting"):
        settings_store.set_values({"platform_time_login": True})
