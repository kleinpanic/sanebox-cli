"""Shared fixtures: keep tests off the real config dir and off the network."""

import pytest
import requests

import sanebox_cli.auth as auth_module


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "sanebox-cli"
    monkeypatch.setattr(auth_module, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(auth_module, "CREDENTIALS_FILE", cfg_dir / "credentials.json")
    monkeypatch.setattr(auth_module, "CONFIG_FILE", cfg_dir / "config.json")
    monkeypatch.delenv("SANEBOX_ALLOWED_ACCOUNTS", raising=False)

    def _no_network(*args, **kwargs):
        raise RuntimeError("tests must not reach the real SaneBox API")

    monkeypatch.setattr(requests.Session, "request", _no_network)
