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

        # 留足 Python 启动时间：负载高时 2 秒内子进程可能还没写出 pid
        call = await manager.execute("bash", {"command": f'"{sys.executable}" "{script}"', "timeout": 6})

        assert "timed out" in call.result.output
        await asyncio.sleep(0.3)
        assert not _pid_alive(int(pid_file.read_text()))

    async def test_timeout_kills_background_child_after_shell_exits(self, tmp_path):
        # shell 立即退出，后台子进程仍持有输出管道：超时后它也要被结束
        pid_file = tmp_path / "pid.txt"
        script = tmp_path / "sleeper.py"
        script.write_text(
            "import os, time\n"
            f"open(r'{pid_file}', 'w').write(str(os.getpid()))\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        if os.name == "nt":
            command = f'start /b "" "{sys.executable}" "{script}"'
        else:
            command = f'"{sys.executable}" "{script}" &'
        manager = ToolManager(ToolConfig(), workspace_path=str(tmp_path))
        manager.register_tool(BashTool())

        call = await manager.execute("bash", {"command": command, "timeout": 6})

        assert "timed out" in call.result.output
        await asyncio.sleep(0.3)
        assert not _pid_alive(int(pid_file.read_text()))


# ---- Agent 树：运行上下文、结束状态与停止（任务 4.4）

from fractalclaw.agent.base import AgentConfig, AgentContext, AgentRole, BaseAgent
from fractalclaw.llm.engine import LLMConfig, LLMEngine
from fractalclaw.memory.manager import MemoryManager
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.plan.manager import PlanConfig

from tests.fakes import ScriptedProvider, text, tool_call

USAGE_400 = {"prompt_tokens": 300, "completion_tokens": 100, "total_tokens": 400}


def make_root(script, tools=None, name="Node"):
    provider = ScriptedProvider(script)
    engine = LLMEngine(LLMConfig(model="m", stream=False, max_retries=0), provider=provider)
    manager = ToolManager()
    for tool in tools if tools is not None else [make_fake_tool("fake", output="ok")]:
        manager.register_tool(tool)
    memory = MemoryManager(
        MemoryConfig(enable_persistence=False, enable_session_save=False, enable_daily_log=False)
    )
    config = AgentConfig(
        name=name,
        role=AgentRole.WORKER,
        max_iterations=50,
        enable_reflection=False,
        plan_config=PlanConfig(max_depth=0),
    )
    agent = BaseAgent(config, llm_engine=engine, memory_manager=memory, tool_manager=manager)
    return agent, provider


def endless_tool_calls(n=40, usage=None):
    return [tool_call("fake", {"value": str(i)}, usage=usage) for i in range(n)]


class TestEndStates:
    async def test_completed(self):
        agent, _ = make_root([text("answer")])
        result = await agent.run(AgentContext(task="t"))
        assert result.success
        assert result.metadata["run_status"] == "completed"

    async def test_failed(self):
        agent, _ = make_root([RuntimeError("boom")])
        result = await agent.run(AgentContext(task="t"))
        assert not result.success
        assert result.metadata["run_status"] == "failed"

    async def test_run_context_created_when_missing(self):
        agent, _ = make_root([text("answer")])
        context = AgentContext(task="t")
        await agent.run(context)
        run = context.metadata["run_context"]
        assert isinstance(run, RunContext)
        assert run.ledger.totals().calls == 1


class TestCancelDuringRun:
    async def test_cancel_during_second_tool_call(self):
        tool = make_fake_tool("fake", output="ok", duration=0.3)
        agent, provider = make_root(endless_tool_calls(), tools=[tool])
        run = RunContext(run_id="r")

        async def cancel_on_second_call():
            while len(tool.calls) < 2:
                await asyncio.sleep(0.01)
            run.cancel_token.cancel()

        canceller = asyncio.create_task(cancel_on_second_call())
        result = await agent.run(AgentContext(task="t", metadata={"run_context": run}))
        await canceller

        assert result.metadata["run_status"] == "cancelled"
        assert result.metadata["termination_reason"] == "cancelled"
        assert not result.success
        assert len(tool.calls) == 2
        assert provider.call_count == 2


class TestBudget:
    async def test_token_limit(self):
        agent, provider = make_root(endless_tool_calls(usage=USAGE_400))
        run = RunContext(run_id="r", limits=BudgetLimits(max_tokens=1000))

        result = await agent.run(AgentContext(task="t", metadata={"run_context": run}))

        assert provider.call_count == 3
        assert result.metadata["run_status"] == "budget_exceeded"
        assert result.metadata["termination_reason"] == "budget_exceeded"
        assert result.metadata["budget_exceeded"]["item"] == "tokens"
        assert "超出预算" in result.error

    async def test_time_limit(self):
        tool = make_fake_tool("fake", output="ok", duration=0.6)
        agent, _ = make_root(endless_tool_calls(), tools=[tool])
        run = RunContext(run_id="r", limits=BudgetLimits(max_seconds=1))

        started = time.monotonic()
        result = await agent.run(AgentContext(task="t", metadata={"run_context": run}))
        elapsed = time.monotonic() - started

        assert result.metadata["run_status"] == "budget_exceeded"
        assert result.metadata["budget_exceeded"]["item"] == "seconds"
        assert elapsed < 1 + 0.6 + 0.5

    async def test_no_limits_never_stops(self):
        script = endless_tool_calls(5, usage={"prompt_tokens": 10**6, "completion_tokens": 10**6, "total_tokens": 2 * 10**6})
        agent, _ = make_root(script + [text("done")] * 3)
        result = await agent.run(AgentContext(task="t"))
        assert result.metadata["run_status"] in ("completed", "failed")
        assert result.metadata.get("budget_exceeded") is None

    async def test_parallel_children_both_stop(self):
        run = RunContext(run_id="r", limits=BudgetLimits(max_tokens=1000))
        heavy_tool = make_fake_tool("fake", output="ok", duration=0.05)
        light_tool = make_fake_tool("fake", output="ok", duration=0.05)
        heavy, heavy_provider = make_root(endless_tool_calls(usage=USAGE_400), tools=[heavy_tool], name="Heavy")
        light, light_provider = make_root(endless_tool_calls(usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}), tools=[light_tool], name="Light")

        def child_ctx():
            return AgentContext(task="t", parent_id="root", depth=1, metadata={"run_context": run})

        results = await asyncio.gather(heavy.run(child_ctx()), light.run(child_ctx()))

        assert [r.metadata["run_status"] for r in results] == ["budget_exceeded", "budget_exceeded"]
        assert heavy_provider.call_count == 3
        assert light_provider.call_count < 40

    async def test_shared_ledger_by_node(self):
        run = RunContext(run_id="r")
        root, root_provider = make_root([text("root answer")], name="Root")
        child, child_provider = make_root([tool_call("fake", {}), text("child answer")] + [text("ok")] * 3, name="Child")

        await root.run(AgentContext(task="t", metadata={"run_context": run}))
        await child.run(AgentContext(task="c", parent_id=root.id, depth=1, metadata={"run_context": run}))

        assert run.ledger.node(root.id).calls == root_provider.call_count == 1
        assert run.ledger.node(child.id).calls == child_provider.call_count >= 2
        assert run.ledger.totals().calls == root_provider.call_count + child_provider.call_count


class TestParentStopsWithChild:
    async def test_delegated_child_stop_raises_in_parent(self):
        from fractalclaw.common.run_context import RunStopped
        from fractalclaw.plan.manager import Task

        run = RunContext(run_id="r")
        run.cancel_token.cancel()
        parent, _ = make_root([text("unused")], name="Parent")
        child, child_provider = make_root([text("unused")], name="Child")
        parent_ctx = AgentContext(task="t", metadata={"run_context": run})

        with pytest.raises(RunStopped):
            await parent._execute_delegated_task(child, Task(id="t1", name="sub", description="sub"), parent_ctx)
        assert child_provider.call_count == 0


# ---- 并行批次中的异常隔离（任务 4.5）

from fractalclaw.agent.base import AgentResult
from fractalclaw.agent.execution import DelegationGovernance, ExecutionWavePlan, PlanExecutionEngine
from fractalclaw.plan.manager import Plan, Task as PlanTask
from fractalclaw.plan import TaskStatus


class _StubAgent:
    def __init__(self, raise_for=None, stop_for=None):
        self.raise_for = raise_for
        self.stop_for = stop_for

    async def _execute_subtask(self, task, context):
        await asyncio.sleep(0.05)
        if task.id == self.raise_for:
            raise ValueError(f"exploded in {task.id}")
        if task.id == self.stop_for:
            raise RunCancelled()
        return AgentResult(success=True, output=f"ok-{task.id}", metadata={"task_id": task.id})


def _batch(n=3):
    root = PlanTask(id="root", name="root", description="root")
    tasks = [PlanTask(id=f"t{i}", name=f"t{i}", description=f"t{i}") for i in range(1, n + 1)]
    root.subtasks.extend(tasks)
    plan = Plan(id="p", name="p", description="p", root_task=root)
    return plan, ExecutionWavePlan(wave_id="w1", parallel_tasks=tasks)


def _engine(fail_fast=False):
    config = PlanConfig(enable_parallel=True, max_parallel_subtasks=3, fail_fast_on_parallel_error=fail_fast)
    return PlanExecutionEngine(config, DelegationGovernance(config))


class TestParallelIsolation:
    @pytest.mark.parametrize("fail_fast", [False, True])
    async def test_one_task_raises(self, fail_fast):
        plan, wave = _batch()
        results = await _engine(fail_fast)._execute_parallel_batch(
            _StubAgent(raise_for="t2"), plan, wave, AgentContext(task="t")
        )

        by_id = {r.metadata["task_id"]: r for r in results}
        assert set(by_id) == {"t1", "t2", "t3"}
        assert not by_id["t2"].success
        assert "exploded in t2" in by_id["t2"].error
        assert by_id["t1"].output == "ok-t1" and by_id["t3"].output == "ok-t3"
        assert plan.get_task_by_id("t2").status == TaskStatus.FAILED

    async def test_stop_signal_still_propagates(self):
        plan, wave = _batch()
        with pytest.raises(RunCancelled):
            await _engine()._execute_parallel_batch(
                _StubAgent(stop_for="t2"), plan, wave, AgentContext(task="t")
            )

    @pytest.mark.parametrize("fail_fast", [False, True])
    async def test_stop_waits_for_running_siblings(self, fail_fast):
        # 停止信号向上抛出前，同批仍在运行的兄弟任务要先结束，否则它们会在运行结束后继续消耗和发事件
        finished = []

        class _SlowSiblings(_StubAgent):
            async def _execute_subtask(self, task, context):
                if task.id == "t2":
                    await asyncio.sleep(0.01)
                    raise RunCancelled()
                await asyncio.sleep(0.3)
                finished.append(task.id)
                return AgentResult(success=True, output="ok", metadata={"task_id": task.id})

        plan, wave = _batch()
        with pytest.raises(RunCancelled):
            await _engine(fail_fast)._execute_parallel_batch(
                _SlowSiblings(), plan, wave, AgentContext(task="t")
            )
        assert sorted(finished) == ["t1", "t3"]


# ---- Scheduler 的预算设置、状态对应与取消（任务 4.6）

from fractalclaw.common.types import TaskStatus as ProjectStatus
from fractalclaw.scheduler.scheduler import Scheduler, SchedulerConfig


class _StubFactory:
    def __init__(self, agent):
        self.agent = agent

    def set_workspace_manager(self, manager):
        pass

    def create_from_config(self, config):
        return self.agent


def _scheduler(tmp_path, agent, **config_kwargs):
    scheduler = Scheduler(SchedulerConfig(workspace_root=str(tmp_path), **config_kwargs))
    scheduler.set_agent_factory(_StubFactory(agent))
    project = scheduler.create_project("do something", name="demo")
    return scheduler, project.id


class TestScheduler:
    async def test_completed_status(self, tmp_path):
        agent, _ = make_root([text("answer")])
        scheduler, task_id = _scheduler(tmp_path, agent)
        result = await scheduler.execute_task(task_id)
        assert result.metadata["run_status"] == "completed"
        assert scheduler.get_task(task_id).status == ProjectStatus.COMPLETED

    async def test_budget_section_sets_limits(self, tmp_path):
        agent, provider = make_root(endless_tool_calls(usage=USAGE_400))
        scheduler, task_id = _scheduler(tmp_path, agent, budget={"max_tokens": 1000})

        result = await scheduler.execute_task(task_id)

        assert provider.call_count == 3
        assert result.metadata["run_status"] == "budget_exceeded"
        task = scheduler.get_task(task_id)
        assert task.status == ProjectStatus.FAILED
        assert "超出预算" in task.error

    async def test_run_id_and_prices(self, tmp_path):
        models = tmp_path / "models.yaml"
        models.write_text(
            "models:\n  - id: m\n    name: m\n    pricing:\n      input_price_per_1k: 0.01\n      output_price_per_1k: 0.03\n",
            encoding="utf-8",
        )
        agent, _ = make_root([text("answer", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})])
        scheduler, task_id = _scheduler(tmp_path / "ws", agent, models_config_path=str(models))
        captured = {}
        original = agent._attach_run_context

        def capture(context):
            run = original(context)
            captured["run"] = run
            return run

        agent._attach_run_context = capture
        await scheduler.execute_task(task_id)

        run = captured["run"]
        assert run.run_id == task_id
        assert run.ledger.totals().cost == pytest.approx(0.0016)

    async def test_cancel_task_stops_agent_tree(self, tmp_path):
        tool = make_fake_tool("fake", output="ok", duration=0.2)
        agent, provider = make_root(endless_tool_calls(), tools=[tool])
        scheduler, task_id = _scheduler(tmp_path, agent)

        running = asyncio.create_task(scheduler.execute_task(task_id))
        while len(tool.calls) < 1:
            await asyncio.sleep(0.01)
        assert scheduler.cancel_task(task_id)
        result = await asyncio.wait_for(running, timeout=5)

        assert result.metadata["run_status"] == "cancelled"
        assert scheduler.get_task(task_id).status == ProjectStatus.CANCELLED
        calls_at_end = provider.call_count
        await asyncio.sleep(0.5)
        assert provider.call_count == calls_at_end <= 2
