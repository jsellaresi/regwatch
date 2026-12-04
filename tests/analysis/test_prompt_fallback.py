import importlib
import types

import pytest

from regwatch.platform import config
from regwatch.analysis.prompts import ANALYZER_PROMPT

analyze_mod = importlib.import_module("regwatch.analysis.analyze_compliance")


@pytest.mark.parametrize("public, secret, expected", [
    ("pk-lf-abc", "sk-lf-abc", True),
    ("", "sk-lf-abc", False),
    ("pk-lf-abc", "", False),
    ("pk-lf-...", "sk-lf-...", False),
])
def test_langfuse_configured_needs_two_real_keys(monkeypatch, public, secret, expected):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", public)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", secret)
    assert config.langfuse_configured() is expected


def test_langfuse_keys_are_no_longer_required_to_start(monkeypatch):
    for key in config._REQUIRED_KEYS:
        monkeypatch.setenv(key, "x")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    config.validate_required()
    with pytest.raises(RuntimeError, match="LANGFUSE_PUBLIC_KEY"):
        config.require_langfuse()


def test_without_langfuse_the_analyzer_uses_the_local_prompt(monkeypatch):
    monkeypatch.setattr(analyze_mod, "langfuse_configured", lambda: False)
    monkeypatch.setattr(analyze_mod, "get_langfuse", lambda: pytest.fail("Langfuse must not be called"))
    assert analyze_mod._get_versioned_prompt() == (ANALYZER_PROMPT, "local")


def test_a_langfuse_failure_falls_back_to_the_local_prompt(monkeypatch):
    class Down:
        def get_prompt(self, *_a, **_k):
            raise ConnectionError("down")

    monkeypatch.setattr(analyze_mod, "langfuse_configured", lambda: True)
    monkeypatch.setattr(analyze_mod, "get_langfuse", lambda: Down())
    assert analyze_mod._get_versioned_prompt() == (ANALYZER_PROMPT, "local")


def test_with_langfuse_the_production_prompt_wins(monkeypatch):
    fake = types.SimpleNamespace(get_prompt=lambda *_a, **_k: types.SimpleNamespace(prompt="registrado", version=7))
    monkeypatch.setattr(analyze_mod, "langfuse_configured", lambda: True)
    monkeypatch.setattr(analyze_mod, "get_langfuse", lambda: fake)
    assert analyze_mod._get_versioned_prompt() == ("registrado", "7")
