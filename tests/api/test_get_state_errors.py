from regwatch.platform import config
from fastapi.testclient import TestClient

from regwatch.api import main


class _BrokenGraph:
    async def aget_state(self, config):
        raise ConnectionError("db down")


class _EmptyGraph:
    async def aget_state(self, config):
        return None


def _client(monkeypatch, graph):
    monkeypatch.setattr(config, "API_KEY", "k")
    monkeypatch.setattr(main, "get_graph", lambda: graph)
    return TestClient(main.app)


def test_state_returns_503_when_the_checkpoint_read_fails(monkeypatch):
    resp = _client(monkeypatch, _BrokenGraph()).get("/state/t1", headers={"X-API-Key": "k"})
    assert resp.status_code == 503
    assert resp.json()["status"] == "error"


def test_state_still_returns_null_for_a_thread_that_never_started(monkeypatch):
    resp = _client(monkeypatch, _EmptyGraph()).get("/state/t1", headers={"X-API-Key": "k"})
    assert resp.status_code == 200
    assert resp.json() is None
