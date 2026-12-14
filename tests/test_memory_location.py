"""全局记忆的位置解析，以及测试不碰真实用户目录的守卫。"""

import os
from pathlib import Path

from fractalclaw.memory import location
from fractalclaw.memory.global_store import GlobalMemoryStore, default_base_path


def test_env_overrides_default(monkeypatch, tmp_path):
    monkeypatch.setenv("FRACTALCLAW_HOME", str(tmp_path))
    assert location.user_home() == tmp_path


def test_default_is_dot_fractalclaw(monkeypatch):
    monkeypatch.delenv("FRACTALCLAW_HOME", raising=False)
    assert location.user_home() == Path.home() / ".fractalclaw"


def test_default_content_path_follows_flag(monkeypatch):
    monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", False)
    assert location.default_content_path() == location.LEGACY_CONTENT_PATH
    monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", True)
    assert location.default_content_path() == location.user_home()


def test_guard_suite_never_resolves_to_real_home(monkeypatch):
    """套件运行期间，默认位置不能解析到真实的用户目录。"""
    real_home = (Path.home() / ".fractalclaw").resolve()
    assert os.environ["FRACTALCLAW_HOME"]
    assert real_home not in location.user_home().resolve().parents
    assert location.user_home().resolve() != real_home
    monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", True)
    assert real_home not in default_base_path().resolve().parents
    assert default_base_path().resolve() != real_home / "memory"


def test_explicit_path_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", True)
    store = GlobalMemoryStore(tmp_path / "p")
    assert store.base_path == tmp_path / "p" / "memory"
