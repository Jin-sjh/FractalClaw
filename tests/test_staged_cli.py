"""fractal staged 命令组（agent-staging 规格），在 tmp_path 的配置副本上运行。"""

import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fractalclaw.entry import cli as cli_module
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.staging.store import StagingStore

REAL_CONFIGS = Path(__file__).parent.parent / "configs"
runner = CliRunner()
NOW = datetime.now()


@pytest.fixture
def root(tmp_path, monkeypatch):
    configs = tmp_path / "configs"
    shutil.copytree(REAL_CONFIGS / "agent_types", configs / "agent_types")
    monkeypatch.setattr(cli_module, "PROJECT_ROOT", tmp_path)
    return tmp_path


def invoke(*args):
    return runner.invoke(cli_module.app, ["staged", *args])


def add(root, name="helper", created=NOW):
    store = StagingStore(root / "configs" / "staged_agents")
    payload = {"system_prompt": "P", "tools": [{"name": "read"}]}
    return store.add(name, "整理日志文件并统计错误", payload, created)


def test_list_empty(root):
    result = invoke("list")
    assert result.exit_code == 0 and "暂存为空" in result.output


def test_mark_rejects_other_values(root):
    entry = add(root)
    result = invoke("mark", entry.id, "maybe")
    assert result.exit_code == 1


def test_full_flow_mark_submit_review_approve(root):
    entry = add(root)
    for _ in range(3):
        assert invoke("mark", entry.id, "ok").exit_code == 0
    assert invoke("submit", entry.id).exit_code == 0
    assert entry.id in invoke("review").output

    refused = invoke("approve", entry.id)
    assert refused.exit_code == 1 and "--confirm" in refused.output
    assert not (root / "configs" / "agent_types" / f"{entry.id}.yaml").exists()

    done = invoke("approve", entry.id, "--confirm")
    assert done.exit_code == 0
    assert entry.id in load_catalog(root / "configs" / "agent_types").types


def test_submit_below_threshold_fails(root):
    entry = add(root)
    invoke("mark", entry.id, "ok")
    result = invoke("submit", entry.id)
    assert result.exit_code == 1 and "还差" in result.output


def test_clean_is_dry_run_without_yes(root):
    old = add(root, created=NOW - timedelta(days=40))
    result = invoke("clean")
    assert result.exit_code == 0 and old.id in result.output
    assert StagingStore(root / "configs" / "staged_agents").config_path(old.id).exists()


def test_clean_with_yes_removes_config_keeps_metadata(root):
    old = add(root, created=NOW - timedelta(days=40))
    result = invoke("clean", "--yes")
    assert result.exit_code == 0
    store = StagingStore(root / "configs" / "staged_agents")
    assert not store.config_path(old.id).exists()
    assert store.get(old.id).cleared_at is not None
