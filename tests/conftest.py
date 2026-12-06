import pytest

import app


@pytest.fixture(autouse=True)
def never_switch_off_this_pc(monkeypatch):
    """Nothing a test runs may shut this PC down: the real switch is replaced in every test ("can't switch off here")."""
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: False)
