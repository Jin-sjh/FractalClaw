"""harness.ceiling：根节点授权上限（I2）。默认值静态、显式写进配置、不能被新增类型放宽。"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from fractalclaw.agent.factory import AgentFactory
from fractalclaw.agent.harness_config import (
    DEFAULT_CEILING_COMMAND_ALLOWLIST,
    DEFAULT_CEILING_COMMAND_LEVEL,
    CeilingConfig,
    HarnessConfig,
    HarnessConfigError,
)
from fractalclaw.agent.loader import ConfigLoader
from fractalclaw.common.governance import Authorization, AuthorizationError, check_subset
from fractalclaw.orchestration.orchestrator import V2Orchestrator

REPO_CONFIGS = Path(__file__).parent.parent / "configs"


def test_default_ceiling_is_static_and_restricted_python():
    cfg = HarnessConfig.from_dict(None).ceiling
    assert cfg == CeilingConfig("restricted", ("python",))
    assert DEFAULT_CEILING_COMMAND_LEVEL == "restricted"
    assert DEFAULT_CEILING_COMMAND_ALLOWLIST == ("python",)


def test_settings_file_states_the_same_ceiling():
    settings = ConfigLoader(REPO_CONFIGS).load_settings()
    assert HarnessConfig.from_dict(settings.harness).ceiling == CeilingConfig()


@pytest.mark.parametrize(
    "raw,match",
    [
        ({"command_level": "open"}, "command_level"),
        ({"command_allowlist": ["bin/curl"]}, "command_allowlist"),
        ({"command_allowlist": ["bin\\curl"]}, "command_allowlist"),
        ({"command_level": "restricted", "command_allowlist": []}, "不能为空"),
        ({"command_allowlist": "python"}, "command_allowlist"),
        ({"ttl": 3}, "未知的键"),
    ],
)
def test_invalid_ceiling_is_rejected(raw, match):
    with pytest.raises(HarnessConfigError, match=match):
        HarnessConfig.from_dict({"ceiling": raw})


def test_closed_ceiling_may_have_empty_allowlist():
    cfg = CeilingConfig.from_dict({"command_level": "closed", "command_allowlist": []})
    assert cfg.command_level == "closed"


def _root_auth(tmp_path, ceiling_raw=None):
    harness = HarnessConfig.from_dict({"protocol": "v2", "ceiling": ceiling_raw})
    stub = SimpleNamespace(
        root_workspace=tmp_path / "root",
        harness=harness,
        _factory=lambda: AgentFactory(config_dir=REPO_CONFIGS),
    )
    (tmp_path / "root").mkdir(exist_ok=True)
    return V2Orchestrator._root_authorization(stub)


def test_root_authorization_comes_from_ceiling_and_root_workspace(tmp_path):
    root = _root_auth(tmp_path)
    assert root.command_level == "restricted"
    assert root.command_allowlist == ("python",)
    assert root.readable == root.writable == (str((tmp_path / "root").resolve()),)


def test_type_wider_than_ceiling_is_rejected(tmp_path):
    """新增一个要 curl 的类型不能放宽上限：子授权超出即拒绝。"""
    root = _root_auth(tmp_path)
    wide = Authorization(
        mode=root.mode,
        readable=root.readable,
        writable=root.writable,
        command_level="restricted",
        command_allowlist=("python", "curl"),
    )
    with pytest.raises(AuthorizationError, match="白名单"):
        check_subset(wide, root)


def test_executor_inside_root_workspace_passes(tmp_path):
    root = _root_auth(tmp_path)
    inside = Authorization(
        mode=root.mode,
        readable=(str((tmp_path / "root" / "attempt_1").resolve()),),
        writable=(str((tmp_path / "root" / "attempt_1").resolve()),),
        command_level="restricted",
        command_allowlist=("python",),
    )
    check_subset(inside, root)
