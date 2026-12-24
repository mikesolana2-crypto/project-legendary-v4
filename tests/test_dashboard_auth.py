import pytest
from fastapi import HTTPException
from fastapi.security import HTTPBasicCredentials

from app.main import require_dashboard_auth


def test_development_allows_no_credentials_when_auth_is_not_configured(monkeypatch):
    monkeypatch.delenv("DASHBOARD_USERNAME", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    assert require_dashboard_auth(None) is True


def test_production_fails_closed_without_configured_credentials(monkeypatch):
    monkeypatch.delenv("DASHBOARD_USERNAME", raising=False)
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(HTTPException) as error:
        require_dashboard_auth(None)
    assert error.value.status_code == 503


def test_configured_credentials_are_required_and_compared(monkeypatch):
    monkeypatch.setenv("DASHBOARD_USERNAME", "research-user")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-only-password")
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(HTTPException) as missing:
        require_dashboard_auth(None)
    assert missing.value.status_code == 401

    credentials = HTTPBasicCredentials(
        username="research-user", password="test-only-password"
    )
    assert require_dashboard_auth(credentials) is True

    wrong = HTTPBasicCredentials(username="research-user", password="wrong")
    with pytest.raises(HTTPException) as invalid:
        require_dashboard_auth(wrong)
    assert invalid.value.status_code == 401



def test_configured_unicode_credentials_are_supported(monkeypatch):
    monkeypatch.setenv("DASHBOARD_USERNAME", "კვლევის-მომხმარებელი")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "უსაფრთხო-პაროლი-🔐")
    monkeypatch.setenv("APP_ENV", "production")
    credentials = HTTPBasicCredentials(
        username="კვლევის-მომხმარებელი",
        password="უსაფრთხო-პაროლი-🔐",
    )
    assert require_dashboard_auth(credentials) is True
