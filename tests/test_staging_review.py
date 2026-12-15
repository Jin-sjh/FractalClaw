"""审核转正：默认值、校验失败不落盘、待审核列表（agent-staging 规格）。"""

from datetime import datetime

import pytest

from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.staging.lifecycle import mark, submit
from fractalclaw.staging.review import ReviewError, approve, pending
from fractalclaw.staging.store import STATUS_APPROVED, StagingStore

NOW = datetime(2026, 12, 15, 9, 0, 0)


@pytest.fixture
def env(tmp_path):
    configs = tmp_path / "configs"
    types_dir = configs / "agent_types"
    store = StagingStore(configs / "staged_agents")
    return store, types_dir


def submitted(store, name="helper", tools=("read",), prompt="PROMPT"):
    entry = store.add(
        name,
        "整理日志文件并统计错误",
        {"system_prompt": prompt, "tools": [{"name": t} for t in tools]},
        NOW,
    )
    for _ in range(3):
        mark(store, entry.id, "ok", NOW)
    submit(store, entry.id, NOW)
    return entry.id


def test_pending_lists_only_submitted(env):
    store, _ = env
    sid = submitted(store)
    store.add("other", "d", {"system_prompt": "p", "tools": []}, NOW)
    assert [e.id for e in pending(store)] == [sid]


def test_approve_writes_loadable_type_with_defaults(env):
    store, types_dir = env
    sid = submitted(store)
    target = approve(store, sid, types_dir)
    assert target == types_dir / f"{sid}.yaml"
    catalog = load_catalog(types_dir)
    agent_type = catalog.types[sid]
    assert agent_type.tier == "small"
    assert agent_type.command_level == "restricted"
    assert agent_type.command_allowlist == ("python",)
    assert agent_type.tools == ["read"]
    assert agent_type.prompt_template == "PROMPT"
    assert store.get(sid).status == STATUS_APPROVED


def test_approve_accepts_explicit_values(env):
    store, types_dir = env
    sid = submitted(store)
    approve(
        store,
        sid,
        types_dir,
        tier="strong",
        command_level="restricted",
        allowlist=("python", "pytest"),
    )
    agent_type = load_catalog(types_dir).types[sid]
    assert agent_type.tier == "strong"
    assert agent_type.command_allowlist == ("python", "pytest")


def test_non_builtin_tool_rejected_nothing_written(env):
    store, types_dir = env
    sid = submitted(store, tools=("not_a_tool",))
    with pytest.raises(ReviewError, match="not_a_tool"):
        approve(store, sid, types_dir)
    assert not (types_dir / f"{sid}.yaml").exists()
    assert not list(types_dir.glob(".review-*"))
    assert store.get(sid).status == "submitted"


def test_unsubmitted_cannot_be_approved(env):
    store, types_dir = env
    entry = store.add("raw", "d", {"system_prompt": "p", "tools": []}, NOW)
    with pytest.raises(ReviewError, match="不是待审核状态"):
        approve(store, entry.id, types_dir)
    assert not (types_dir / f"{entry.id}.yaml").exists()


def test_existing_type_is_not_overwritten(env):
    store, types_dir = env
    sid = submitted(store)
    types_dir.mkdir(parents=True)
    (types_dir / f"{sid}.yaml").write_text("keep", encoding="utf-8")
    with pytest.raises(ReviewError, match="不覆盖"):
        approve(store, sid, types_dir)
    assert (types_dir / f"{sid}.yaml").read_text(encoding="utf-8") == "keep"
