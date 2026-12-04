import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROBE = "from regwatch.platform import config; import os; print(os.environ.get('LANGFUSE_TRACING_ENABLED', 'unset'))"


def _tracing_flag(**langfuse_env):
    env = {k: v for k, v in os.environ.items() if not k.startswith("LANGFUSE_")}
    env.update(PYTHON_DOTENV_DISABLED="1", **langfuse_env)
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return out.stdout.strip()


def test_tracing_is_disabled_when_langfuse_is_not_configured():
    assert _tracing_flag() == "false"
    assert _tracing_flag(LANGFUSE_PUBLIC_KEY="pk-lf-...", LANGFUSE_SECRET_KEY="sk-lf-...") == "false"


def test_tracing_is_left_alone_when_langfuse_is_configured():
    assert _tracing_flag(LANGFUSE_PUBLIC_KEY="pk-lf-abc", LANGFUSE_SECRET_KEY="sk-lf-abc") == "unset"


def test_an_explicit_setting_is_respected():
    assert _tracing_flag(LANGFUSE_TRACING_ENABLED="true") == "true"
