"""子进程环境清除密钥（access-control 规格），legacy 路径（无授权）。"""

import sys

import pytest

from fractalclaw.tools.builtin import BashTool
from fractalclaw.tools.manager import ToolConfig, ToolManager

SECRET = "sk-test-value-1234567890"
PRINT = (
    f'"{sys.executable}" -c "import os; '
    "print(os.environ.get('OPENAI_API_KEY')); print(os.environ.get('MY_TOKEN'))\""
)


def _manager(tmp_path, audits, scrub):
    manager = ToolManager(ToolConfig(), workspace_path=str(tmp_path))
    manager.register_tool(BashTool())
    manager.set_audit_callback(audits.append)
    manager.scrub_env = scrub
    return manager


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)


async def test_scrubbed_child_cannot_read_secret(tmp_path):
    audits = []
    call = await _manager(tmp_path, audits, True).execute("bash", {"command": PRINT})
    assert SECRET not in call.result.output
    scrubbed = [a for a in audits if a["kind"] == "secret_env_scrubbed"]
    assert len(scrubbed) == 1 and "OPENAI_API_KEY" in scrubbed[0]["names"]
    assert SECRET not in repr(scrubbed[0])
    assert [a for a in audits if a["kind"] == "secret_env_inherited"] == []


async def test_explicit_env_is_kept(tmp_path):
    call = await _manager(tmp_path, [], True).execute(
        "bash", {"command": PRINT, "env": {"MY_TOKEN": "abc"}}
    )
    assert "abc" in call.result.output
    assert SECRET not in call.result.output


async def test_scrub_off_inherits_and_audits(tmp_path):
    audits = []
    call = await _manager(tmp_path, audits, False).execute("bash", {"command": PRINT})
    assert SECRET in call.result.output
    assert len([a for a in audits if a["kind"] == "secret_env_inherited"]) == 1
    assert [a for a in audits if a["kind"] == "secret_env_scrubbed"] == []


async def test_scrubbed_once_per_manager_without_run_context(tmp_path):
    audits = []
    manager = _manager(tmp_path, audits, True)
    await manager.execute("bash", {"command": PRINT})
    await manager.execute("bash", {"command": PRINT})
    assert len([a for a in audits if a["kind"] == "secret_env_scrubbed"]) == 1
