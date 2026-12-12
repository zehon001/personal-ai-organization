"""The production locator and live adapters must never be inherited by the suite."""

import pytest


@pytest.fixture(autouse=True)
def isolated_installation(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    monkeypatch.delenv("PAO_RESTORED_ROOT", raising=False)
    monkeypatch.setenv("PAO_LOCATOR", str(base / "location"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(base / "data"))
