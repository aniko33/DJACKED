import pytest

import djacked.util as util


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    """Every test starts with default settings in a temp file: the user's real ones (vim keys, a USB stick as
    download / export folder) must neither change a test's result nor be overwritten by one."""
    monkeypatch.setattr(util, "SETTINGS", tmp_path / "config" / "settings.json")
