from __future__ import annotations

import pytest

from locsearch import paths, store


@pytest.fixture(autouse=True)
def temp_home(tmp_path, monkeypatch):
    """Every test writes to a throwaway folder, never the real data\\ folder."""
    monkeypatch.setattr(paths, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(paths, "DB_PATH", tmp_path / "loc.sqlite")
    monkeypatch.setattr(paths, "THUMBS", tmp_path / "thumbs")
    store.close()
    yield tmp_path
    store.close()


@pytest.fixture
def no_network(monkeypatch):
    """Any attempt to reach the internet fails the test."""
    import urllib.request

    def refuse(*a, **k):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
