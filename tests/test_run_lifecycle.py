"""运行生命周期：取消、预算停止、结束状态（run-lifecycle、resource-budget 规格）。"""

import asyncio
import os
import subprocess
import sys
import time

import pytest

from fractalclaw.common.run_context import BudgetExceeded, BudgetLimits, RunCancelled, RunContext
from fractalclaw.tools.builtin.bash import BashTool
from fractalclaw.tools.manager import ToolConfig, ToolManager, ToolStatus

from tests.fakes import make_fake_tool


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
        ).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


class TestToolCheckpoints:
    async def test_cancelled_run_does_not_execute_tool(self):
        tool = make_fake_tool("fake")
        manager = ToolManager(ToolConfig())
        manager.register_tool(tool)
        run = RunContext(run_id="r")
        manager.set_run_context(run, "n")
        run.cancel_token.cancel()

        with pytest.raises(RunCancelled):
            await manager.execute("fake", {})
        assert tool.calls == []

    async def test_exceeded_budget_does_not_execute_tool(self):
        tool = make_fake_tool("fake")
        manager = ToolManager(ToolConfig())
        manager.register_tool(tool)
        run = RunContext(run_id="r", limits=BudgetLimits(max_tokens=1))
        run.ledger.record("n", 5, 0, None, 0)
        manager.set_run_context(run, "n")

        with pytest.raises(BudgetExceeded):
            await manager.execute("fake", {})
        assert tool.calls == []


class TestBashCancellation:
    async def test_cancel_kills_running_command(self, tmp_path):
        pid_file = tmp_path / "pid.txt"
        script = tmp_path / "sleeper.py"
        script.write_text(
            "import os, time\n"
            f"open(r'{pid_file}', 'w').write(str(os.getpid()))\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        manager = ToolManager(ToolConfig(), workspace_path=str(tmp_path))
        manager.register_tool(BashTool())
        run = RunContext(run_id="r")
        manager.set_run_context(run, "n")

        task = asyncio.create_task(
            manager.execute("bash", {"command": f'"{sys.executable}" "{script}"', "timeout": 60})
        )
        for _ in range(100):
            if pid_file.exists() and pid_file.read_text():
                break
            await asyncio.sleep(0.1)
        pid = int(pid_file.read_text())

        started = time.monotonic()
        run.cancel_token.cancel()
        call = await asyncio.wait_for(task, timeout=10)
        elapsed = time.monotonic() - started

        assert elapsed < 2
        assert call.status == ToolStatus.CANCELLED
        await asyncio.sleep(0.3)
        assert not _pid_alive(pid)

    async def test_command_timeout_kills_child(self, tmp_path):
        pid_file = tmp_path / "pid.txt"
        script = tmp_path / "sleeper.py"
        script.write_text(
            "import os, time\n"
            f"open(r'{pid_file}', 'w').write(str(os.getpid()))\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        manager = ToolManager(ToolConfig(), workspace_path=str(tmp_path))
        manager.register_tool(BashTool())

        call = await manager.execute("bash", {"command": f'"{sys.executable}" "{script}"', "timeout": 2})

        assert "timed out" in call.result.output
        await asyncio.sleep(0.3)
        assert not _pid_alive(int(pid_file.read_text()))
