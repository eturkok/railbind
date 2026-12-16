"""Never use a developer's credentials, network settings or database during unit tests."""
import os

import pytest


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("RB_"):
            monkeypatch.delenv(name)
