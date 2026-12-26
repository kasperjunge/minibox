"""Never inherit a developer's saved remote destination."""

import pytest

from minibox import routes, runtime


@pytest.fixture(autouse=True)
def isolated_server_state(monkeypatch, tmp_path):
    monkeypatch.setattr(routes, "discover", lambda: ([], []))
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    monkeypatch.delenv("MINIBOX_LOCAL", raising=False)
