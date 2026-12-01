from pathlib import Path

ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


def test_env_example_has_no_inline_comments():
    offenders = [line for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
                 if not line.startswith("#") and "=" in line and " #" in line]
    assert offenders == []
