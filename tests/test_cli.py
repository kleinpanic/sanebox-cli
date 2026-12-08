"""Tests for the SaneBox CLI command layer."""

from unittest.mock import MagicMock, Mock, patch

from click.testing import CliRunner

from sanebox_cli.auth import AuthManager, SaneBoxCredentials
from sanebox_cli.cli import folders


def _mock_api_auth():
    """Auth manager stub so SaneBoxAPI() works without a credentials file."""
    mock_auth = MagicMock(spec=AuthManager)
    mock_auth.is_authenticated.return_value = True
    mock_auth.get_auth_headers.return_value = {"Cookie": "session=abc"}
    mock_auth.credentials = SaneBoxCredentials(
        auth_method="session",
        session_cookie="session=abc",
        active_account="you@example.com",
    )
    return mock_auth


def test_folders_show_handles_null_subject(monkeypatch):
    """A null subject must render an empty cell instead of failing the command."""
    monkeypatch.setenv("SANEBOX_ALLOWED_ACCOUNTS", "you@example.com")

    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "emails": [
            {"from": "news@example.com", "subject": None, "date": "Mon"},
            {"from": "dig@example.com", "subject": "Weekly digest", "date": "Tue"},
        ]
    }

    with (
        patch("sanebox_cli.api.requests.request", return_value=mock_response),
        patch("sanebox_cli.api.AuthManager", return_value=_mock_api_auth()),
    ):
        result = CliRunner().invoke(folders, ["SaneLater", "--limit", "5"])

    assert result.exit_code == 0, result.output
    assert "Weekly digest" in result.output
