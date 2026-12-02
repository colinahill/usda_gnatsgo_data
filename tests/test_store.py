import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from usda_gnatsgo import store


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    """Put a fake `source-coop` on PATH that prints credentials expiring at the given time."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    def install(expiration: datetime) -> None:
        keys = {"AccessKeyId": "AK", "SecretAccessKey": "SK", "SessionToken": "ST"}
        payload = {**keys, "Expiration": expiration.isoformat()}
        cli = tmp_path / "source-coop"
        cli.write_text(f"#!/bin/sh\necho '{json.dumps(payload)}'\n")
        cli.chmod(0o755)

    return install


def test_credentials_are_re_read_by_their_own_expiry_when_it_is_sooner(fake_cli):
    expiration = datetime.now(UTC) + timedelta(minutes=4)
    fake_cli(expiration)
    assert store._RefreshableCredentials(None)().expires_after == expiration


def test_credentials_are_re_read_within_15_minutes_when_they_last_longer(fake_cli):
    fake_cli(datetime.now(UTC) + timedelta(hours=1))
    before = datetime.now(UTC)
    refresh_at = store._RefreshableCredentials(None)().expires_after
    assert before + timedelta(minutes=15) <= refresh_at <= datetime.now(UTC) + timedelta(minutes=15)
