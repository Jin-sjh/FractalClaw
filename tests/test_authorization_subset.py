"""I2：子授权是父授权的子集，创建时校验（M2 不变量）。"""

from pathlib import Path

import pytest

from fractalclaw.agent.base import AgentConfig
from fractalclaw.agent.factory import AgentFactory
from fractalclaw.common.governance import Authorization, AuthorizationError, check_subset
from fractalclaw.llm import LLMConfig
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.orchestration.providers import ResolvedModel
from tests.fakes import ScriptedProvider

REPO_CONFIGS = Path(__file__).parent.parent / "configs"


def auth(root, **kw):
    base = dict(
        mode="enforce",
        readable=(str(root),),
        writable=(str(root),),
        command_level="restricted",
        command_allowlist=("python",),
    )
    base.update(kw)
    return Authorization(**base)


def test_equal_authorization_is_a_subset(tmp_path):
    check_subset(auth(tmp_path), auth(tmp_path))


def test_narrower_workspace_is_a_subset(tmp_path):
    check_subset(auth(tmp_path / "a"), auth(tmp_path))


def test_path_outside_parent_is_rejected(tmp_path):
    with pytest.raises(AuthorizationError, match="可写路径"):
        child = auth(tmp_path / "x", writable=(str(tmp_path / "other"),))
        check_subset(child, auth(tmp_path / "x"))


def test_readable_outside_parent_is_rejected(tmp_path):
    with pytest.raises(AuthorizationError, match="可读路径"):
        check_subset(auth(tmp_path, readable=(str(tmp_path.parent / "elsewhere"),)), auth(tmp_path))


def test_higher_command_level_is_rejected(tmp_path):
    parent = auth(tmp_path, command_level="closed", command_allowlist=())
    with pytest.raises(AuthorizationError, match="命令级别"):
        check_subset(auth(tmp_path), parent)


def test_extra_allowlisted_program_is_rejected(tmp_path):
    parent = auth(tmp_path, command_allowlist=("python",))
    with pytest.raises(AuthorizationError, match="白名单"):
        check_subset(auth(tmp_path, command_allowlist=("python", "curl")), parent)


def test_weaker_mode_than_enforcing_parent_is_rejected(tmp_path):
    with pytest.raises(AuthorizationError, match="强制模式"):
        check_subset(auth(tmp_path, mode="audit"), auth(tmp_path, mode="enforce"))


def test_executor_creation_checks_parent(tmp_path):
    catalog = load_catalog(REPO_CONFIGS / "agent_types")
    agent_type = catalog.get("code_write")
    model = ResolvedModel(
        model_id="m", api_model="m", provider=ScriptedProvider([]), provider_name="x"
    )
    factory = AgentFactory(config_dir=REPO_CONFIGS)
    root = AgentConfig(
        name="Root",
        llm_config=LLMConfig(model="strong-x", stream=False, max_retries=0, max_tokens=4096),
        memory_config=MemoryConfig(
            enable_persistence=False, enable_session_save=False, enable_daily_log=False
        ),
    )
    ws = tmp_path / "ws"
    ws.mkdir()
    # 父授权只允许 closed：类型要求 restricted，必须被拒绝
    closed_parent = auth(tmp_path, command_level="closed", command_allowlist=())
    with pytest.raises(AuthorizationError):
        factory.create_executor(
            agent_type,
            model,
            ws,
            root_config=root,
            tier="small",
            parent_authorization=closed_parent,
        )
    # 父授权足够大时创建成功
    ok_parent = auth(tmp_path, command_level="restricted", command_allowlist=("python", "pytest"))
    agent = factory.create_executor(
        agent_type, model, ws, root_config=root, tier="small", parent_authorization=ok_parent
    )
    assert agent.tools.authorization is not None
