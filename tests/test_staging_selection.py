"""规划者只看索引；计划引用不存在的名称整体作废（agent-staging 规格）。"""

import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from fractalclaw.agent.base import BaseAgent
from fractalclaw.staging.index_view import (
    SOURCE_BUILTIN,
    SOURCE_PROMOTED,
    SOURCE_STAGED,
    build_index,
    render_index,
)
from fractalclaw.staging.store import StagingStore

REAL_CONFIGS = Path(__file__).parent.parent / "configs"


def test_index_lists_builtin_and_staged_without_prompts(tmp_path):
    config_dir = tmp_path / "configs"
    shutil.copytree(REAL_CONFIGS / "agent_types", config_dir / "agent_types")
    store = StagingStore(config_dir / "staged_agents")
    entry = store.add(
        "helper", "整理日志文件并统计错误", {"system_prompt": "SECRET PROMPT TEXT", "tools": []},
        datetime(2026, 12, 15),
    )
    items = build_index(config_dir, store)
    by_id = {item.id: item for item in items}
    assert by_id[entry.id].source == SOURCE_STAGED
    assert by_id["research"].source == SOURCE_BUILTIN
    text = render_index(items)
    assert "SECRET PROMPT TEXT" not in text
    assert f"- {entry.id}: 整理日志文件并统计错误 [staged]" in text


def test_promoted_type_is_labelled_promoted(tmp_path):
    config_dir = tmp_path / "configs"
    types = config_dir / "agent_types"
    types.mkdir(parents=True)
    (types / "legal_review.yaml").write_text(
        "id: legal_review\nversion: 1\nprotocol_version: 1\ndescription: 审阅合同条款\n"
        "prompt_template: |\n  Review.\ntools: [read]\ntier: small\n",
        encoding="utf-8",
    )
    items = build_index(config_dir, None)
    assert [(i.id, i.source) for i in items] == [("legal_review", SOURCE_PROMOTED)]


def test_index_empty_when_nothing(tmp_path):
    assert build_index(tmp_path, None) == []
    assert render_index([]).startswith("（当前没有")


def _stub_agent(index_ids):
    factory = SimpleNamespace(
        staging_index=lambda: [SimpleNamespace(id=i) for i in index_ids],
    )
    return SimpleNamespace(
        _factory=factory,
        _trace_task_id=lambda: None,
        _id="root",
        name="Root",
    )


def test_plan_naming_unknown_agent_is_rejected_whole():
    result = {"needs_subagents": True, "reasoning": "r", "agents": [
        {"name": "A", "role": "x", "task": "t", "stored_agent": "known-1"},
        {"name": "B", "role": "x", "task": "t", "stored_agent": "ghost-9"},
    ]}
    out = BaseAgent._validate_stored_choices(_stub_agent(["known-1"]), result)
    assert out["needs_subagents"] is False and out["agents"] == []


def test_plan_naming_known_agent_is_kept():
    result = {"needs_subagents": True, "reasoning": "r", "agents": [
        {"name": "A", "role": "x", "task": "t", "stored_agent": "known-1"},
    ]}
    out = BaseAgent._validate_stored_choices(_stub_agent(["known-1"]), result)
    assert out is result


def test_no_index_means_no_validation():
    result = {
        "needs_subagents": True,
        "reasoning": "r",
        "agents": [{"name": "A", "stored_agent": "x"}],
    }
    stub = SimpleNamespace(_factory=SimpleNamespace(staging_index=lambda: None))
    assert BaseAgent._validate_stored_choices(stub, result) is result
