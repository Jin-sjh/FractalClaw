"""密钥脱敏。"""

from fractalclaw.common.redact import PLACEHOLDER, is_secret_name, redact, secret_values


def test_secret_name_patterns():
    for name in ["OPENAI_API_KEY", "github_token", "Client_Secret", "DB_PASSWORD", "apikey"]:
        assert is_secret_name(name), name
    for name in ["PATH", "HOME", "OPENAI_API_BASE", "LANG"]:
        assert not is_secret_name(name), name


def test_secret_values_from_env():
    env = {"OPENAI_API_KEY": "sk-abcdefgh1234", "SHORT_TOKEN": "abc", "PATH": "/usr/bin:/bin"}
    values = secret_values(env)
    assert "sk-abcdefgh1234" in values
    assert "abc" not in values
    assert "/usr/bin:/bin" not in values


def test_redact_text():
    env = {"TEST_API_KEY": "secret-value-123"}
    out = redact("token is secret-value-123 here", secret_values(env))
    assert "secret-value-123" not in out
    assert PLACEHOLDER in out


def test_redact_nested_structures():
    secrets = ["secret-value-123"]
    data = {
        "messages": [{"role": "user", "content": "x secret-value-123"}],
        "tuple": ("secret-value-123",),
        "number": 5,
        "none": None,
    }
    out = redact(data, secrets)
    assert "secret-value-123" not in repr(out)
    assert out["number"] == 5
    assert out["none"] is None
    assert data["messages"][0]["content"] == "x secret-value-123"


def test_redact_uses_process_env_by_default(monkeypatch):
    monkeypatch.setenv("FAKE_SERVICE_TOKEN", "tok-zzzzzzzzzz")
    assert "tok-zzzzzzzzzz" not in redact("value tok-zzzzzzzzzz")


def test_longer_secret_replaced_before_shorter_overlap():
    out = redact("AAAABBBBCCCC", ["AAAABBBB", "AAAABBBBCCCC"])
    assert out == PLACEHOLDER
