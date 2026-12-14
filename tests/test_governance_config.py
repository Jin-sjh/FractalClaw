import pytest

from fractalclaw.agent.loader import ConfigLoader, GlobalSettings
from fractalclaw.common.governance import (
    Authorization,
    GovernanceConfig,
    GovernanceConfigError,
    SecurityConfig,
)


def test_defaults_are_old_behaviour():
    assert GovernanceConfig().mode == "audit"
    assert SecurityConfig().scrub_subprocess_env is False
    assert GlobalSettings().governance == {"mode": "audit"}
    assert GlobalSettings().security == {"scrub_subprocess_env": False}


def test_valid_values():
    assert GovernanceConfig.from_dict({"mode": "enforce"}).mode == "enforce"
    assert SecurityConfig.from_dict({"scrub_subprocess_env": True}).scrub_subprocess_env is True


def test_invalid_mode_names_key():
    with pytest.raises(GovernanceConfigError, match="governance.mode"):
        GovernanceConfig.from_dict({"mode": "strict"})


@pytest.mark.parametrize("bad", ["yes", 1, None])
def test_invalid_scrub_value(bad):
    with pytest.raises(GovernanceConfigError, match="scrub_subprocess_env"):
        SecurityConfig.from_dict({"scrub_subprocess_env": bad})


def test_unknown_keys_rejected():
    with pytest.raises(GovernanceConfigError):
        GovernanceConfig.from_dict({"mod": "audit"})


def test_loader_rejects_bad_settings_at_load(tmp_path):
    (tmp_path / "settings.yaml").write_text("governance:\n  mode: strict\n", encoding="utf-8")
    with pytest.raises(GovernanceConfigError, match="governance.mode"):
        ConfigLoader(tmp_path).load_settings()


def test_loader_merges_defaults(tmp_path):
    text = "security:\n  scrub_subprocess_env: true\n"
    (tmp_path / "settings.yaml").write_text(text, encoding="utf-8")
    s = ConfigLoader(tmp_path).load_settings()
    assert s.security["scrub_subprocess_env"] is True
    assert s.governance["mode"] == "audit"


def test_repo_settings_load():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "configs"
    s = ConfigLoader(root).load_settings()
    assert s.governance["mode"] in ("audit", "enforce")


def test_authorization_is_immutable():
    auth = Authorization(mode="enforce", readable=("/w",), writable=("/w",))
    with pytest.raises(Exception):
        auth.mode = "audit"  # type: ignore[misc]
